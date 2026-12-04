"""Wochenbericht — die Lernschleife.

Bewusst **deterministisch**. Dieses Modul erzeugt Fakten, keine Deutungen: was
das Konto gemacht hat, welcher Pod was beigetragen hat, ob die Maschine sauber
lief, und wie sich die gemessenen Ausfuehrungskosten zur Modellannahme
verhalten. Die Deutung passiert danach, im Gespraech, mit diesem Bericht als
Grundlage.

Der Grund fuer die Trennung: ein Agent, der Zahlen erzeugt UND interpretiert
UND daraus Parameter aendert, ist keine Lernschleife, sondern eine
Ueberanpassungsmaschine mit Prosa. Dieser Bericht darf nichts aendern.

## Was in Woche 1-4 tatsaechlich beantwortbar ist

    Ausfuehrungskosten     ja  — jede Order liefert einen Spread-Messpunkt
    Divergenz / Lookahead  ja  — 30-Tage-Fenster, taeglich geprueft
    Datenintegritaet       ja  — Luecken, veraltete Symbole, defekte Dateien
    Limittreue             ja  — jeder Guard-Eingriff ist protokolliert
    Umschlag vs. Modell    ja
    ALPHA                  NEIN — bei 4 Wochen liegt der Standardfehler auf dem
                                 gemessenen Sharpe bei etwa +-3

Die letzte Zeile steht hier, damit sie in jedem Bericht mitgelesen wird.
"""
from __future__ import annotations

import json
from datetime import timezone

import numpy as np
import pandas as pd

from src.config import ROOT
from src.live import ledger, perpdata

REPORT_DIR = ROOT / "runs" / "live"


def _sharpe(s: pd.Series) -> float:
    s = s.dropna()
    return float(s.mean() / s.std() * np.sqrt(365)) if len(s) > 5 and s.std() else 0.0


def collect(conn, days: int = 7) -> dict:
    cutoff = pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=days)
    book = ledger.curve(conn, ledger.BOOK)
    recent = book[book.index >= cutoff] if len(book) else book

    pods = {}
    for r in ledger.pods(conn):
        c = ledger.curve(conn, r["name"])
        c = c[c.index >= cutoff] if len(c) else c
        if len(c):
            pods[r["name"]] = {
                "tage": int(len(c)),
                "rendite": float((1 + c).prod() - 1),
                "sharpe_fenster": _sharpe(c),
                "status": r["status"]}

    eq = (1 + book.fillna(0)).cumprod() if len(book) else pd.Series(dtype=float)
    events = [dict(r) for r in ledger.recent_events(conn, 100)
              if pd.Timestamp(r["ts"]) >= cutoff]

    return {
        "erzeugt": pd.Timestamp.now(tz=timezone.utc).isoformat(),
        "fenster_tage": days,
        "handelstage_gesamt": int(len(book)),
        "equity": float(eq.iloc[-1]) if len(eq) else 1.0,
        "drawdown": (float(eq.iloc[-1] / eq.cummax().iloc[-1] - 1)
                     if len(eq) else 0.0),
        "rendite_fenster": float((1 + recent).prod() - 1) if len(recent) else 0.0,
        "pods": pods,
        "ausfuehrung": ledger.quote_stats(conn, days=max(days, 30)),
        "daten": {k: v for k, v in perpdata.health().items() if k != "veraltet"},
        "ereignisse": {
            "kill": sum(1 for e in events if e["kind"] == "kill"),
            "veto": sum(1 for e in events if e["kind"] == "veto"),
            "divergenz": sum(1 for e in events if e["kind"] == "gap"),
            "letzte": events[:8]},
    }


def render(rep: dict) -> str:
    L = "-" * 88
    out = [L, f"WOCHENBERICHT   {rep['erzeugt'][:10]}   "
              f"Fenster {rep['fenster_tage']} Tage", L]
    out.append(f"Equity {rep['equity']:.4f}   Drawdown {rep['drawdown']:+.2%}   "
               f"Fensterrendite {rep['rendite_fenster']:+.2%}   "
               f"Handelstage gesamt {rep['handelstage_gesamt']}")
    out.append("")

    out.append("POD-BEITRAG (Schattenkurven, volles Notional)")
    if rep["pods"]:
        out.append(f"  {'Pod':<18}{'Status':<10}{'Tage':>6}{'Rendite':>10}")
        for name, p in sorted(rep["pods"].items()):
            out.append(f"  {name:<18}{p['status']:<10}{p['tage']:>6}"
                       f"{p['rendite']:>+10.2%}")
    else:
        out.append("  noch keine Kurven")
    out.append("")

    a = rep["ausfuehrung"]
    out.append("AUSFUEHRUNGSKOSTEN — der eigentliche Zweck dieser Phase")
    if a.get("n"):
        out.append(f"  {a['n']} Messpunkte | Halbspread Median "
                   f"{a['spread_median_bps']:.1f} bp | umschlaggewichtet "
                   f"{a['spread_gewichtet_bps']:.1f} bp | P90 "
                   f"{a['spread_p90_bps']:.1f} bp")
        out.append(f"  Kommission {a['kommission_bps']:.0f} bp + Spread "
                   f"{a['spread_gewichtet_bps']:.1f} bp = effektiv "
                   f"{a['effektiv_bps']:.1f} bp gegen Modell "
                   f"{a['modell_bps']:.0f} bp  ->  Faktor {a['faktor']:.2f}"
                   if a.get("faktor") else "")
        if a.get("faktor") and a["faktor"] > 1.3:
            out.append("  ACHTUNG: effektive Kosten deutlich ueber Modell — "
                       "Backtest-Netto ist zu optimistisch")
        elif a.get("faktor") and a["faktor"] < 0.7:
            out.append("  Modell ist konservativ — Netto-Sharpe eher besser "
                       "als gerechnet")
        out.append("  Vorbehalt: Binance-Spreads als Naeherung fuer Kraken.")
    else:
        out.append("  noch keine Messpunkte (es wurde noch nicht gehandelt)")
    out.append("")

    d = rep["daten"]
    out.append(f"MASCHINE   Daten {d.get('aktuell', 0)}/{d.get('symbole', 0)} "
               f"aktuell, {d.get('n_veraltet', 0)} veraltet, "
               f"{len(d.get('defekt', []))} defekt")
    e = rep["ereignisse"]
    out.append(f"           Kill-Switch {e['kill']}x | Pod-Veto {e['veto']}x | "
               f"Divergenz {e['divergenz']}x")
    if e["divergenz"]:
        out.append("           DIVERGENZ AUFGETRETEN — Live-Zahlen bis zur "
                   "Klaerung nicht verwenden")
    out.append("")
    out.append("NICHT beantwortbar in diesem Fenster: ob die Pods Alpha haben.")
    out.append("Bei vier Wochen liegt der Standardfehler auf dem gemessenen")
    out.append("Sharpe bei etwa +-3. Diese Zeile steht hier absichtlich.")
    out.append(L)
    return "\n".join(x for x in out if x is not None)


def run(days: int = 7, db_path=None, save: bool = True) -> dict:
    conn = ledger.connect(db_path)
    rep = collect(conn, days)
    conn.close()
    if save:
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        stamp = pd.Timestamp.now(tz="UTC").strftime("%Y%m%d")
        (REPORT_DIR / f"wochenbericht_{stamp}.json").write_text(
            json.dumps(rep, indent=1, default=str), encoding="utf-8")
        (REPORT_DIR / f"wochenbericht_{stamp}.txt").write_text(
            render(rep), encoding="utf-8")
    return rep


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--days", type=int, default=7)
    a = ap.parse_args()
    print(render(run(days=a.days)))
