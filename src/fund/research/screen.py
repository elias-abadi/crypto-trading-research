"""Datenanalyse-Agent: systematisches Screening aller Merkmale.

Prueft jede Metrik in mehreren Transformationen gegen die Folgerendite und
meldet, was uebrig bleibt — nachdem die Mehrfachvergleiche eingepreist sind.

## Warum die Korrektur nicht optional ist

Bei 100 Tests auf reinem Rauschen sind rund 5 Ergebnisse bei p<0.05
"signifikant". Wer die besten drei davon herauspickt und handelt, handelt
Zufall. Das ist der Kernfehler, gegen den dieses ganze Projekt gebaut ist —
und beim Screening tritt er am schaerfsten auf, weil hier per Konstruktion
hunderte Tests laufen.

Zwei Korrekturen werden ausgewiesen:

  Bonferroni   p-Schwelle / Anzahl Tests. Sehr streng, kontrolliert die
               Wahrscheinlichkeit AUCH NUR EINES Fehlalarms.
  Benjamini-Hochberg (FDR)  laesst einen kontrollierten Anteil Fehlalarme zu.
               Fuer Screening die brauchbarere Wahl.

## Transformationen

Eine Rohmetrik ist selten das Signal. Die aktive Adresszahl von Bitcoin ist
langfristig gestiegen — ihr NIVEAU sagt nichts. Interessant ist die
Abweichung vom eigenen Trend. Deshalb je Metrik:

  level_z   Z-Score gegen die eigenen letzten 365 Tage
  chg_30    prozentuale Veraenderung ueber 30 Tage
  chg_90    ueber 90 Tage
  div_price Divergenz: Veraenderung der Metrik minus Veraenderung des Preises
            (das klassische On-Chain-Muster: Netzwerk waechst, Preis nicht)
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.fund.session import PanelSession
from src.fund.universe import load_universe

TRANSFORMS = ("level_z", "chg_30", "chg_90", "div_price")


@dataclass
class ScreenHit:
    feature: str
    transform: str
    n_periods: int
    breadth: float
    ic: float
    t_stat: float
    p_value: float
    survives_bonferroni: bool
    survives_fdr: bool


def _transform(hist: pd.DataFrame, kind: str,
               price: pd.DataFrame | None) -> pd.Series | None:
    """Letzte Zeile der transformierten Reihe -> Querschnitt je Asset."""
    if hist.empty or len(hist) < 130:
        return None
    if kind == "level_z":
        window = hist.tail(365)
        mean, std = window.mean(), window.std()
        return ((hist.iloc[-1] - mean) / std.replace(0, np.nan))
    if kind == "chg_30":
        return hist.iloc[-1] / hist.iloc[-31].replace(0, np.nan) - 1.0
    if kind == "chg_90":
        if len(hist) < 95:
            return None
        return hist.iloc[-1] / hist.iloc[-91].replace(0, np.nan) - 1.0
    if kind == "div_price":
        if price is None or price.empty or len(price) < 95:
            return None
        m = hist.iloc[-1] / hist.iloc[-91].replace(0, np.nan) - 1.0
        cols = [c for c in m.index if c in price.columns]
        p = price[cols].iloc[-1] / price[cols].iloc[-91].replace(0, np.nan) - 1.0
        return m[cols] - p
    return None


def _forward(close: pd.DataFrame, as_of: pd.Timestamp, horizon: int) -> pd.Series:
    pos = close.index.searchsorted(as_of, side="right") - 1
    if pos < 0 or pos + horizon >= len(close):
        return pd.Series(dtype=float)
    return (close.iloc[pos + horizon] / close.iloc[pos] - 1.0).replace(
        [np.inf, -np.inf], np.nan)


def screen(session: PanelSession, features: list[str], segment: str = "train",
           horizon: int = 21, step: str = "1ME", min_breadth: int = 5,
           verbose: bool = True) -> pd.DataFrame:
    cfg = load_universe()
    start, end = cfg.segment_bounds(segment)
    dates = session.rebalance_dates(str(start.date()), str(end.date()), step)
    close = session.builder.features.get("close")
    if close is None or close.empty:
        raise ValueError("keine Preisdaten im Panel")

    panels = [session.panel(d) for d in dates]
    rows = []
    for i, feature in enumerate(features, 1):
        for kind in TRANSFORMS:
            ics = []
            breadths = []
            for p in panels:
                hist = p.history(feature)
                sig = _transform(hist, kind, p.history("close"))
                if sig is None:
                    continue
                sig = sig.replace([np.inf, -np.inf], np.nan).dropna()
                fwd = _forward(close, p.as_of, horizon).dropna()
                common = sig.index.intersection(fwd.index)
                if len(common) < min_breadth:
                    continue
                ics.append(sig[common].corr(fwd[common], method="spearman"))
                breadths.append(len(common))
            ic = pd.Series(ics).dropna()
            if len(ic) < 20:
                continue
            t = float(ic.mean() / ic.std() * np.sqrt(len(ic))) if ic.std() > 0 else 0.0
            # zweiseitiger p-Wert, Normalapproximation
            from scipy import stats
            p_val = float(2 * (1 - stats.norm.cdf(abs(t))))
            rows.append({"feature": feature, "transform": kind,
                         "n": len(ic), "breadth": float(np.mean(breadths)),
                         "IC": float(ic.mean()), "t": t, "p": p_val})
        if verbose and i % 5 == 0:
            print(f"    ... {i}/{len(features)} Merkmale")

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows).sort_values("p").reset_index(drop=True)
    n_tests = len(df)

    # Bonferroni
    df["bonferroni"] = df["p"] < (0.05 / n_tests)
    # Benjamini-Hochberg
    ranks = np.arange(1, n_tests + 1)
    thresholds = 0.05 * ranks / n_tests
    passed = df["p"].to_numpy() <= thresholds
    cutoff = np.max(np.flatnonzero(passed)) if passed.any() else -1
    df["fdr"] = df.index <= cutoff if cutoff >= 0 else False
    df.attrs["n_tests"] = n_tests
    df.attrs["expected_false_positives"] = 0.05 * n_tests
    return df


def report(df: pd.DataFrame) -> None:
    if df.empty:
        print("  Keine auswertbaren Tests.")
        return
    n = df.attrs.get("n_tests", len(df))
    exp_fp = df.attrs.get("expected_false_positives", 0.05 * n)
    naive = int((df["p"] < 0.05).sum())

    print(f"\n  {n} Tests durchgefuehrt.")
    print(f"  Bei reinem Zufall waeren ~{exp_fp:.0f} davon 'signifikant' (p<0.05).")
    print(f"  Tatsaechlich unter p<0.05: {naive}")
    if naive <= exp_fp:
        print("  -> nicht mehr als der Zufall liefert. Kein Befund.")
    print(f"  Bonferroni-Schwelle: p < {0.05 / n:.5f}")
    print(f"  Ueberlebende: Bonferroni {int(df['bonferroni'].sum())}, "
          f"FDR {int(df['fdr'].sum())}")

    print(f"\n  {'MERKMAL':<26}{'TRANSFORM':<11}{'N':>4}{'BREITE':>8}"
          f"{'IC':>9}{'t':>7}{'p':>9}  BESTEHT")
    for r in df.head(15).itertuples():
        flag = ("Bonferroni" if r.bonferroni else "FDR" if r.fdr else "-")
        print(f"  {r.feature[:25]:<26}{r.transform:<11}{r.n:>4}{r.breadth:>8.1f}"
              f"{r.IC:>+9.4f}{r.t:>+7.2f}{r.p:>9.4f}  {flag}")
