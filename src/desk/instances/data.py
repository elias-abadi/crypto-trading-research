"""Dateninstanz — der Torwaechter.

Sie handelt nicht und forscht nicht. Sie beantwortet eine einzige Frage:
*ist der Datenstand gut genug, dass die nachgelagerten Instanzen heute
ueberhaupt arbeiten duerfen?* Faellt die Antwort negativ aus, blockiert sie den
Zyklus. Das ist die einzige Instanz mit diesem Recht.

## Warum das die wichtigste Instanz ist

Alle anderen produzieren Ergebnisse, die falsch sein KOENNEN. Diese produziert
Ergebnisse, die falsch AUSSEHEN wie richtige. Ein Pod, der auf einer Datenreihe
mit einer stillen Luecke rechnet, gibt keine Fehlermeldung — er gibt ein
Signal. Der Stablecoin-Vorfall im Juli 2026 ist der Beleg: ein Produkt mit
0,8 % Jahresvola bekam durch 1/Vola-Gewichtung das Hundertfache an Gewicht,
und gefunden hat es nicht der Backtest, sondern die Orderliste.

## Vier Pruefungen, die stille Fehler laut machen

    Aktualitaet    wie viele Symbole haengen hinterher
    Luecken        fehlende Handelstage im Index
    Ausreisser     Tagesrenditen jenseits von N Sigma (Splits, Feed-Fehler)
    Erstarrung     Serien ohne Bewegung — delistet, aber noch im Universum

Keine dieser Pruefungen wirft etwas weg. Sie erzeugen Befunde; das Aussortieren
passiert an einer Stelle (`perpdata.load`) und nach Regeln, die im Code stehen.
Zwei Filterstellen waeren ein Bug.

## Die Vorhersage

Die Instanz sagt woechentlich voraus, wieviel Abdeckung sie in sieben Tagen
haben wird. Das klingt trivial und ist es nicht: eine Datenpipeline, deren
Betreiber die eigene Ausfallrate nicht kennt, ist eine Pipeline ohne
Betriebsverstaendnis. Und es ist die billigste Kalibrierungsuebung im ganzen
System — der Horizont ist kurz, das Ergebnis eindeutig.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.desk import settings, store
from src.desk.contracts import InstanceReport
from src.live import perpdata

INSTANCE = "data"


def _gaps(frame: pd.DataFrame, tail: int = 120) -> dict:
    """Fehlende Kalendertage im gemeinsamen Index der letzten `tail` Tage."""
    if frame.empty:
        return {"fehlend": 0, "erwartet": 0}
    idx = frame.index[-tail:]
    if len(idx) < 2:
        return {"fehlend": 0, "erwartet": len(idx)}
    voll = pd.date_range(idx[0], idx[-1], freq="D", tz=idx.tz)
    return {"fehlend": int(len(voll) - len(idx)), "erwartet": int(len(voll))}


def _outliers(close: pd.DataFrame, sigma: float, tail: int = 30) -> list[dict]:
    """Tagesrenditen jenseits von N Sigma der eigenen Historie.

    Nicht als Fehler gemeldet, sondern als Pruefpunkt: in Krypto ist ein
    12-Sigma-Tag selten, aber nicht unmoeglich. Ein Split oder ein Feed-Fehler
    sieht allerdings genauso aus, und der Unterschied entscheidet darueber, ob
    ein Pod morgen Unsinn rechnet.
    """
    rets = close.pct_change(fill_method=None)
    if len(rets) < 60:
        return []
    std = rets.std()
    recent = rets.tail(tail)
    out = []
    for sym in recent.columns:
        s = float(std.get(sym, np.nan))
        if not np.isfinite(s) or s <= 0:
            continue
        hits = recent[sym][recent[sym].abs() > sigma * s].dropna()
        for ts, val in hits.items():
            out.append({"symbol": sym, "tag": str(ts.date()),
                        "rendite": round(float(val), 4),
                        "sigma": round(float(val) / s, 1)})
    return sorted(out, key=lambda d: -abs(d["sigma"]))[:20]


def _frozen(close: pd.DataFrame, tail: int = 20) -> list[str]:
    """Serien ohne jede Bewegung — praktisch immer ein totes Symbol."""
    if len(close) < tail:
        return []
    sub = close.tail(tail)
    std = sub.std()
    return sorted(std[std.fillna(0.0) == 0.0].index.tolist())


def run(conn, update: bool = True, verbose: bool = False,
        predict_weekly: bool = False) -> InstanceReport:
    cfg = settings.section("daten")
    rep = InstanceReport(INSTANCE)

    # --- 1. Fortschreiben --------------------------------------------------
    if update:
        st = perpdata.update(verbose=verbose)
        rep.facts["ingest"] = st
        rep.note(f"Ingest: {st['aktualisiert']} aktualisiert, "
                 f"{st['neue_bars']} neue Bars, "
                 f"{st['fehlgeschlagen']} fehlgeschlagen")
        if st["fehlgeschlagen"] > max(5, 0.05 * max(st["aktualisiert"], 1)):
            rep.finding("ingest_ausfaelle", "warn",
                        anzahl=st["fehlgeschlagen"])

    # --- 2. Aktualitaet ----------------------------------------------------
    h = perpdata.health(max_stale_days=int(cfg.get("max_stale_tage", 3)))
    symbole = int(h["symbole"])
    aktuell = int(h["aktuell"])
    abdeckung = aktuell / symbole if symbole else 0.0
    rep.facts.update({"symbole": symbole, "aktuell": aktuell,
                      "abdeckung": round(abdeckung, 4),
                      "veraltet": int(h["n_veraltet"]),
                      "defekt": len(h["defekt"])})
    rep.note(f"Bestand: {aktuell}/{symbole} aktuell ({abdeckung:.1%}), "
             f"{h['n_veraltet']} veraltet, {len(h['defekt'])} defekt")

    if h["defekt"]:
        rep.finding("defekte_dateien", "warn", symbole=h["defekt"][:20])

    min_symbole = int(cfg.get("min_symbole", 200))
    min_abdeckung = float(cfg.get("min_abdeckung", 0.95))
    if symbole < min_symbole:
        rep.finding("universum_zu_klein", "block", ist=symbole, soll=min_symbole)
        rep.blocking = True
    if abdeckung < min_abdeckung:
        rep.finding("abdeckung_zu_gering", "block",
                    ist=round(abdeckung, 4), soll=min_abdeckung)
        rep.blocking = True

    # --- 3. Inhaltliche Pruefungen -----------------------------------------
    frames = perpdata.load(
        shift_knowledge=False,
        min_dollar_volume=float(cfg.get("min_dollar_volumen", 1e6)),
        min_days=int(cfg.get("min_tage", 500)),
        min_annual_vol=float(cfg.get("min_jahresvola", 0.20)))

    if not frames or "close" not in frames:
        rep.finding("kein_frame", "block", grund="perpdata.load lieferte nichts")
        rep.blocking = True
        rep.ok = False
        rep.summary = "Datenstand unbrauchbar — Zyklus blockiert"
        _persist(conn, rep)
        return rep

    close = frames["close"]
    rep.facts["handelbar"] = int(close.shape[1])
    rep.facts["bars"] = int(close.shape[0])
    rep.facts["letzter_bar"] = str(close.index[-1].date())

    luecken = _gaps(close)
    rep.facts["luecken"] = luecken
    if luecken["fehlend"] > 0:
        rep.finding("index_luecken", "warn", **luecken)
        rep.note(f"Index: {luecken['fehlend']} fehlende Tage in den letzten "
                 f"{luecken['erwartet']}")

    ausreisser = _outliers(close, float(cfg.get("ausreisser_sigma", 12.0)))
    rep.facts["ausreisser"] = len(ausreisser)
    if ausreisser:
        rep.finding("ausreisser", "warn", treffer=ausreisser[:10])
        top = ausreisser[0]
        rep.note(f"Ausreisser: {len(ausreisser)} Punkte, groesster "
                 f"{top['symbol']} {top['rendite']:+.1%} ({top['sigma']} Sigma)")

    erstarrt = _frozen(close)
    rep.facts["erstarrt"] = len(erstarrt)
    if erstarrt:
        rep.finding("erstarrte_serien", "warn", symbole=erstarrt[:20])
        rep.note(f"Erstarrt: {len(erstarrt)} Serien ohne Bewegung "
                 f"({', '.join(erstarrt[:5])}...)")

    # --- 4. Vorhersage -----------------------------------------------------
    if predict_weekly and not rep.blocking:
        pid = store.predict(
            conn, INSTANCE, "abdeckung",
            f"In 7 Tagen sind mindestens {min_abdeckung:.0%} der Symbole aktuell",
            "abdeckung", ">=", min_abdeckung, horizon_days=7,
            confidence=0.9 if abdeckung >= min_abdeckung else 0.5)
        rep.predictions.append(pid)
        rep.note(f"Vorhersage #{pid}: Abdeckung in 7 Tagen >= {min_abdeckung:.0%}")

    rep.ok = not rep.blocking
    rep.summary = (f"{aktuell}/{symbole} aktuell ({abdeckung:.1%}), "
                   f"{close.shape[1]} handelbar"
                   + (" — BLOCKIERT" if rep.blocking else ""))
    _persist(conn, rep)
    return rep


def _persist(conn, rep: InstanceReport) -> None:
    for f in rep.findings:
        store.add_finding(conn, INSTANCE, f["kind"], f["severity"], **f["payload"])
