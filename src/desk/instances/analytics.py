"""Analytikinstanz — macht aus Zahlen Befunde, aber keine Entscheidungen.

Sie darf Ueberzeugungen ins Ledger schreiben und Vorhersagen abgeben. Sie darf
kein Kapital bewegen und keine Strategie befoerdern. Der Grund ist derselbe wie
ueberall hier: wer misst, deutet und entscheidet, hat keine Kontrollinstanz
mehr, sondern eine Meinung mit Datenbankzugriff.

## Vier Auswertungen, jede aus einem konkreten Fehler geboren

**Kostenkalibrierung.** Ein Paper-Ledger rechnet mit dem eigenen Kostenmodell
und bestaetigt es damit zwangslaeufig. Die einzige ehrliche Messung ist der
tatsaechliche Spread zum Entscheidungszeitpunkt, festgehalten bevor bekannt
ist, wie der Trade ausgeht. Verhaeltnis gemessen/modelliert ist die Zahl,
wegen der die Paper-Phase ueberhaupt laeuft.

**Stress-Korrelation.** Die Vollstichproben-Korrelation der Pods lag bei 0,03
und war wertlos: im gemeinsamen Verlustjahr stieg sie auf 0,36. Unkorreliert im
Mittel heisst nicht unabhaengig im Stress — und nur der Stressfall entscheidet,
ob ein Buch aus mehreren Bausteinen traegt. Gemessen wird deshalb die
Korrelation in den schlechtesten Tagen des Buches, nicht ueber alles.

**Attribution.** Im realen Buch netten sich Positionen weg. Wer hinterher
wissen will, welcher Baustein verdient hat, braucht die ungenettete
Schattenkurve — und die Differenz zwischen Summe und Buch ist selbst ein
Ergebnis: sie ist die eingesparte Finanzierung.

**Regime.** Nicht als Prognose, sondern als Kontext. Ein Pod, der in
Seitwaertsmaerkten verliert, ist kein defekter Pod — das ist die
Auszahlungsform von Trendfolge. Ohne Regime-Notiz im Ledger wird aus dieser
Eigenschaft nach drei schlechten Monaten faelschlich ein Befund.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.desk import settings, store
from src.desk.contracts import InstanceReport
from src.live import ledger, perpdata

INSTANCE = "analytics"


# --------------------------------------------------------------------------
# Bausteine
# --------------------------------------------------------------------------

def cost_calibration(conn_live, days: int = 30) -> dict:
    """Gemessene Ausfuehrungskosten gegen Modellannahme."""
    st = ledger.quote_stats(conn_live, days=days)
    if not st.get("n"):
        return {"n": 0, "status": "keine Messpunkte"}
    faktor = st.get("faktor")
    st["urteil"] = (
        "Modell zu optimistisch" if faktor and faktor > 1.3 else
        "Modell konservativ" if faktor and faktor < 0.7 else
        "Modell trifft")
    return st


def stress_correlation(curves: pd.DataFrame, quantile: float = 0.10) -> dict:
    """Korrelation in den schlechtesten Tagen gegen Korrelation ueber alles.

    Der Stresstag wird an der SUMME der Pods definiert, nicht an jedem einzeln:
    gesucht ist, wie sich die Bausteine verhalten, wenn das Buch leidet — nicht,
    ob jeder fuer sich schlechte Tage hat.
    """
    if curves.shape[1] < 2 or len(curves) < 40:
        return {"status": "zu wenig Daten", "n": int(len(curves)),
                "pods": int(curves.shape[1])}

    voll = curves.corr()
    book = curves.mean(axis=1)
    cut = book.quantile(quantile)
    stress = curves[book <= cut]
    if len(stress) < 10:
        return {"status": "zu wenig Stresstage", "n": int(len(stress))}
    stress_corr = stress.corr()

    paare = []
    cols = list(curves.columns)
    for i, a in enumerate(cols):
        for b in cols[i + 1:]:
            v, s = float(voll.loc[a, b]), float(stress_corr.loc[a, b])
            paare.append({"paar": f"{a}|{b}", "voll": round(v, 3),
                          "stress": round(s, 3), "delta": round(s - v, 3)})
    paare.sort(key=lambda d: -d["delta"])
    return {"status": "ok", "n_stresstage": int(len(stress)),
            "quantil": quantile, "paare": paare,
            "groesster_anstieg": paare[0] if paare else None}


def attribution(conn_live, days: int = 30) -> dict:
    """Beitrag je Pod plus die Nettungsquote des Buches."""
    cutoff = (pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=days)).isoformat()
    rows = conn_live.execute(
        "SELECT pod, COUNT(*) n, SUM(net_ret) ret, SUM(cost) kosten,"
        " AVG(gross) brutto, AVG(turnover) umschlag FROM marks"
        " WHERE as_of >= ? GROUP BY pod", (cutoff,)).fetchall()
    if not rows:
        return {"n": 0}

    pods, buch = {}, None
    for r in rows:
        d = {"tage": int(r["n"]), "netto": round(float(r["ret"] or 0), 6),
             "kosten": round(float(r["kosten"] or 0), 6),
             "brutto_schnitt": round(float(r["brutto"] or 0), 4),
             "umschlag_schnitt": round(float(r["umschlag"] or 0), 4)}
        if r["pod"] == ledger.BOOK:
            buch = d
        else:
            pods[r["pod"]] = d

    out = {"pods": pods, "buch": buch, "fenster_tage": days}
    if buch and pods:
        summe = sum(p["brutto_schnitt"] for p in pods.values())
        if summe > 0:
            # Unter einer Gebuehr auf das Brutto ist die Nettung ein echter
            # Ertrag, kein Buchhaltungseffekt.
            out["nettungsquote"] = round(buch["brutto_schnitt"] / summe, 4)
    return out


def regime(close: pd.DataFrame) -> dict:
    """Marktzustand als Kontext, nicht als Prognose."""
    if close.empty or len(close) < 220:
        return {"status": "zu wenig Historie"}
    sma200 = close.rolling(200).mean()
    breite = float((close.iloc[-1] > sma200.iloc[-1]).mean())

    rets = close.pct_change(fill_method=None)
    vol_jetzt = float(rets.tail(30).std().median() * np.sqrt(365))
    vol_lang = float(rets.tail(365).std().median() * np.sqrt(365))
    vol_rel = vol_jetzt / vol_lang if vol_lang else 1.0

    # Efficiency Ratio auf dem Querschnittsmittel: unterscheidet gerichtete
    # Bewegung von Hin und Her bei gleicher Vola.
    mittel = (1 + rets.mean(axis=1)).cumprod()
    fenster = mittel.tail(60)
    weg = float(abs(fenster.iloc[-1] - fenster.iloc[0]))
    strecke = float(fenster.diff().abs().sum())
    er = weg / strecke if strecke > 0 else 0.0

    return {"status": "ok",
            "breite_ueber_200d": round(breite, 3),
            "vola_jetzt_pa": round(vol_jetzt, 3),
            "vola_relativ": round(vol_rel, 3),
            "efficiency_ratio_60d": round(er, 3),
            "etikett": ("Trend" if er > 0.30 else
                        "Seitwaerts" if er < 0.15 else "gemischt"),
            "richtung": ("aufwaerts" if breite > 0.55 else
                         "abwaerts" if breite < 0.45 else "uneinheitlich")}


def divergence_history(conn_live, days: int = 30) -> dict:
    cutoff = (pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=days)).isoformat()
    rows = conn_live.execute(
        "SELECT COUNT(*) n FROM events WHERE kind = 'gap' AND ts >= ?",
        (cutoff,)).fetchone()
    return {"divergenzen": int(rows["n"] if rows else 0), "fenster_tage": days}


# --------------------------------------------------------------------------
# Lauf
# --------------------------------------------------------------------------

def run(conn, deep: bool = False, predict: bool = False) -> InstanceReport:
    """`deep=False` ist der taegliche Kurzlauf, `True` der woechentliche."""
    rep = InstanceReport(INSTANCE)
    conn_live = ledger.connect()

    try:
        # --- Kosten --------------------------------------------------------
        kosten = cost_calibration(conn_live)
        rep.facts["kosten"] = kosten
        if kosten.get("n"):
            rep.note(f"Kosten: {kosten['n']} Messpunkte, effektiv "
                     f"{kosten['effektiv_bps']:.1f} bp gegen Modell "
                     f"{kosten['modell_bps']:.0f} bp "
                     f"(Faktor {kosten.get('faktor', 0):.2f}) — "
                     f"{kosten['urteil']}")
            if kosten.get("faktor", 1.0) > 1.3:
                rep.finding("kostenmodell_zu_optimistisch", "warn", **{
                    k: v for k, v in kosten.items() if k != "urteil"})
        else:
            rep.note("Kosten: noch keine Messpunkte")

        # --- Divergenz -----------------------------------------------------
        div = divergence_history(conn_live)
        rep.facts["divergenz"] = div
        if div["divergenzen"]:
            rep.finding("divergenz", "block", **div)
            rep.note(f"DIVERGENZ: {div['divergenzen']} Faelle in "
                     f"{div['fenster_tage']} Tagen — Live-Zahlen unbrauchbar")

        # --- Attribution ---------------------------------------------------
        attr = attribution(conn_live)
        rep.facts["attribution"] = attr
        if attr.get("pods"):
            best = max(attr["pods"].items(), key=lambda kv: kv[1]["netto"])
            rep.note(f"Attribution: {len(attr['pods'])} Pods, bester "
                     f"{best[0]} {best[1]['netto']:+.2%}"
                     + (f", Nettungsquote {attr['nettungsquote']:.1%}"
                        if attr.get("nettungsquote") else ""))

        if not deep:
            rep.summary = _summary(rep)
            _persist(conn, rep)
            return rep

        # --- Wochenlauf: Stress-Korrelation und Regime ----------------------
        curves = ledger.curves(conn_live).drop(columns=[ledger.BOOK],
                                               errors="ignore")
        stress = stress_correlation(curves)
        rep.facts["stress_korrelation"] = stress
        if stress.get("status") == "ok" and stress.get("groesster_anstieg"):
            g = stress["groesster_anstieg"]
            rep.note(f"Stress-Korrelation: {g['paar']} steigt "
                     f"{g['voll']:+.2f} -> {g['stress']:+.2f} "
                     f"({stress['n_stresstage']} Stresstage)")
            if g["stress"] >= 0.5:
                rep.finding("stress_korrelation_hoch", "warn", **g)
                store.add_belief(
                    conn, "strategie",
                    f"{g['paar']} laufen im Stress gleich "
                    f"(Korrelation {g['stress']:+.2f} gegen {g['voll']:+.2f} "
                    "ueber die Vollstichprobe)",
                    confidence=0.7, evidence=g, source="analytics/stress",
                    ttl_days=365)
        else:
            rep.note(f"Stress-Korrelation: {stress.get('status')}")

        frames = perpdata.load(shift_knowledge=False)
        if frames.get("close") is not None:
            reg = regime(frames["close"])
            rep.facts["regime"] = reg
            if reg.get("status") == "ok":
                rep.note(f"Regime: {reg['etikett']}/{reg['richtung']}, "
                         f"Breite {reg['breite_ueber_200d']:.0%} ueber 200d, "
                         f"Vola {reg['vola_jetzt_pa']:.0%} p.a. "
                         f"(x{reg['vola_relativ']:.2f} zum Jahr)")

        # --- Vorhersage ----------------------------------------------------
        if predict and kosten.get("n"):
            pid = store.predict(
                conn, INSTANCE, "kostenmodell",
                "Der Kostenfaktor bleibt in 30 Tagen unter 1,3",
                "kostenfaktor", "<", 1.3, horizon_days=30,
                confidence=0.8 if kosten.get("faktor", 1) < 1.1 else 0.6)
            rep.predictions.append(pid)
            rep.note(f"Vorhersage #{pid}: Kostenfaktor in 30 Tagen < 1,30")

        rep.summary = _summary(rep)
        _persist(conn, rep)
        return rep
    finally:
        conn_live.close()


def _summary(rep: InstanceReport) -> str:
    k = rep.facts.get("kosten", {})
    parts = []
    if k.get("n"):
        parts.append(f"Kostenfaktor {k.get('faktor', 0):.2f}")
    d = rep.facts.get("divergenz", {})
    if d.get("divergenzen"):
        parts.append(f"{d['divergenzen']} Divergenzen")
    r = rep.facts.get("regime", {})
    if r.get("status") == "ok":
        parts.append(f"Regime {r['etikett']}/{r['richtung']}")
    return ", ".join(parts) or "keine Auffaelligkeiten"


def _persist(conn, rep: InstanceReport) -> None:
    for f in rep.findings:
        store.add_finding(conn, INSTANCE, f["kind"], f["severity"], **f["payload"])
