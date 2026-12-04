"""Datenauswertung: Redundanz und vorlaufende Information.

Zwei Auswertungen, die verwechselt werden und Verschiedenes messen.

## 1. Redundanz zwischen Merkmalen

Wenn fuenf Kennzahlen dasselbe messen, sind es nicht fuenf Hypothesen sondern
eine. Das ist keine Kosmetik: die Bonferroni-Schwelle haengt an der Zahl der
UNABHAENGIGEN Tests. Wer 20 redundante Merkmale testet und mit 0.05/20
korrigiert, korrigiert zu hart und wirft echte Signale weg. Wer gar nicht
korrigiert, findet Rauschen.

Gemessen wird die mittlere Querschnittskorrelation ueber die Zeit, danach
Clusterbildung ueber einen Schwellenwert.

## 2. Vorlaufende Information

Die einzige Korrelation, die fuer Handel zaehlt: Merkmal bei t gegen Rendite
von t bis t+h.

GLEICHZEITIGE Korrelation ist wertlos und wird hier bewusst mit ausgewiesen —
als Kontrast. Dass Open Interest mit dem Preis korreliert, ist eine
Tautologie: beide reagieren auf dieselbe Marktaktivitaet. Wer das fuer ein
Signal haelt, handelt die Vergangenheit.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

TRADING_DAYS = 252


def redundancy(features: dict[str, pd.DataFrame], min_obs: int = 30
               ) -> tuple[pd.DataFrame, list[list[str]]]:
    """Mittlere Querschnittskorrelation zwischen Merkmalen + Cluster."""
    names = sorted(features)
    dates = None
    for n in names:
        idx = features[n].dropna(how="all").index
        dates = idx if dates is None else dates.intersection(idx)
    if dates is None or len(dates) < min_obs:
        return pd.DataFrame(), []
    sample = dates[:: max(len(dates) // 200, 1)]

    corr = pd.DataFrame(np.nan, index=names, columns=names)
    for i, a in enumerate(names):
        for b in names[i:]:
            vals = []
            for d in sample:
                x = features[a].loc[d].dropna()
                y = features[b].loc[d].dropna()
                common = x.index.intersection(y.index)
                if len(common) >= 8:
                    c = x[common].corr(y[common], method="spearman")
                    if pd.notna(c):
                        vals.append(c)
            v = float(np.mean(vals)) if vals else np.nan
            corr.loc[a, b] = corr.loc[b, a] = v
    np.fill_diagonal(corr.values, 1.0)

    # Cluster: alles ueber |0.7| gilt als dasselbe Merkmal
    clusters: list[list[str]] = []
    assigned: set[str] = set()
    for a in names:
        if a in assigned:
            continue
        group = [a]
        assigned.add(a)
        for b in names:
            if b in assigned:
                continue
            if abs(corr.loc[a, b]) >= 0.7:
                group.append(b)
                assigned.add(b)
        clusters.append(group)
    return corr, clusters


def lead_lag(feature: pd.DataFrame, close: pd.DataFrame,
             horizons: tuple[int, ...] = (0, 1, 5, 10, 21, 42),
             step: int = 5, min_breadth: int = 8) -> pd.DataFrame:
    """Querschnitts-IC je Horizont. Horizont 0 = gleichzeitig (Kontrast)."""
    idx = feature.dropna(how="all").index.intersection(close.index)
    if len(idx) < 60:
        return pd.DataFrame()
    sample = idx[::step]
    rows = []
    for h in horizons:
        ics = []
        for d in sample:
            pos = close.index.searchsorted(d, side="right") - 1
            if pos < 0 or pos + h >= len(close):
                continue
            sig = feature.loc[d].replace([np.inf, -np.inf], np.nan).dropna()
            if h == 0:
                # gleichzeitig: Rendite des Tages selbst
                fwd = (close.iloc[pos] / close.iloc[max(pos - 1, 0)] - 1.0)
            else:
                fwd = (close.iloc[pos + h] / close.iloc[pos] - 1.0)
            fwd = fwd.replace([np.inf, -np.inf], np.nan).dropna()
            common = sig.index.intersection(fwd.index)
            if len(common) < min_breadth:
                continue
            c = sig[common].corr(fwd[common], method="spearman")
            if pd.notna(c):
                ics.append(c)
        if len(ics) < 20:
            continue
        arr = np.array(ics)
        t = arr.mean() / arr.std(ddof=1) * np.sqrt(len(arr)) if arr.std(ddof=1) else 0
        rows.append({"horizont": h, "n": len(arr), "IC": arr.mean(), "t": t,
                     "art": "gleichzeitig" if h == 0 else "vorlaufend"})
    return pd.DataFrame(rows)


def report_redundancy(corr: pd.DataFrame, clusters: list[list[str]]) -> None:
    if corr.empty:
        print("  Zu wenig gemeinsame Beobachtungen.")
        return
    print(f"  {len(corr)} Merkmale -> {len(clusters)} unabhaengige Gruppen")
    print(f"  Bonferroni-Schwelle also 0.05/{len(clusters)} = "
          f"{0.05 / len(clusters):.4f} statt 0.05/{len(corr)} = "
          f"{0.05 / len(corr):.4f}\n")
    for i, g in enumerate(clusters, 1):
        if len(g) == 1:
            print(f"  Gruppe {i}: {g[0]}")
        else:
            print(f"  Gruppe {i}: {', '.join(g)}   <- messen dasselbe")


def neutralized_ic(feature: pd.DataFrame, close: pd.DataFrame,
                   controls: dict[str, pd.DataFrame] | None = None,
                   horizon: int = 21, step: int = 5, min_breadth: int = 8,
                   block: int = 8, n_boot: int = 3000, seed: int = 17) -> dict:
    """IC mit Neutralisierung gegen Kontrollvariablen und Block-Bootstrap.

    Die Standardpruefung fuer jeden Kandidaten. Meldet roh UND bereinigt: faellt
    der IC durch die Neutralisierung stark, war das Merkmal eine Verkleidung
    einer Kontrollvariablen (so geschehen bei oi_intraday_range, das sich als
    Low-Vol-Anomalie herausstellte).
    """
    rng = np.random.default_rng(seed)
    controls = controls or {}

    def _ranks(x):
        return x.rank(pct=True) - 0.5

    def _resid(y, ctrls):
        if not ctrls:
            return y
        X = np.column_stack([np.ones(len(y))] + [c.reindex(y.index).values
                                                 for c in ctrls])
        m = np.isfinite(X).all(axis=1) & np.isfinite(y.values)
        if m.sum() < 8:
            return y
        beta, *_ = np.linalg.lstsq(X[m], y.values[m], rcond=None)
        out = pd.Series(np.nan, index=y.index)
        out[m] = y.values[m] - X[m] @ beta
        return out

    idx = feature.dropna(how="all").index.intersection(close.index)[::step]
    raw_ics, adj_ics, breadths = [], [], []
    for d in idx:
        pos = close.index.searchsorted(d, side="right") - 1
        if pos < 0 or pos + horizon >= len(close):
            continue
        sig = feature.loc[d].replace([np.inf, -np.inf], np.nan).dropna()
        fwd = (close.iloc[pos + horizon] / close.iloc[pos] - 1.0).dropna()
        common = sig.index.intersection(fwd.index)
        ctrl_series = []
        for c in controls.values():
            if d not in c.index:
                continue
            cs = c.loc[d].dropna()
            common = common.intersection(cs.index)
            ctrl_series.append(cs)
        if len(common) < min_breadth:
            continue
        y, f = _ranks(sig[common]), fwd[common]
        raw_ics.append(y.corr(f, method="spearman"))
        adj_ics.append(_resid(y, [_ranks(c[common]) for c in ctrl_series])
                       .corr(f, method="spearman"))
        breadths.append(len(common))

    a = pd.Series(adj_ics).dropna().to_numpy()
    if len(a) < 25:
        return {"n": len(a), "ic_raw": np.nan, "ic_adj": np.nan,
                "p_boot": np.nan, "breadth": 0}
    c = a - a.mean()
    nbk = int(np.ceil(len(a) / block))
    boot = np.array([np.concatenate(
        [c[k:k + block] for k in rng.integers(0, max(len(c) - block, 1), nbk)]
    )[:len(a)].mean() for _ in range(n_boot)])
    return {"n": len(a), "breadth": float(np.mean(breadths)),
            "ic_raw": float(pd.Series(raw_ics).mean()), "ic_adj": float(a.mean()),
            "p_boot": float((np.abs(boot) >= abs(a.mean())).mean())}


def clip_to_segment(frame: pd.DataFrame, segment: str,
                    allow_holdout: bool = False) -> pd.DataFrame:
    """Merkmalsframe auf ein Krypto-Segment beschneiden.

    Entstanden aus einem Fehler: eine Auswertung lief ueber 2023-01 bis 2026-07
    und schloss damit den Holdout ab 2025-07 ein, weil im Analyseskript schlicht
    die Datumsgrenze fehlte. Der Riegel im PanelSession greift dort nicht — der
    schuetzt den Panel-Aufbau, nicht ein Skript, das anschliessend frei auf den
    Frames rechnet.

    Deshalb hier explizit und laut: Holdout ohne Freigabe wirft, statt still
    abzuschneiden. Stilles Abschneiden waere schlimmer — man merkt nicht, dass
    das Ergebnis auf einem anderen Zeitraum beruht als gedacht.
    """
    import yaml

    from src.config import ROOT
    with open(ROOT / "config" / "fund_universe.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    splits = cfg.get("crypto_splits") or cfg["splits"]
    if segment not in splits:
        raise KeyError(f"Unbekanntes Segment '{segment}'. Erlaubt: {list(splits)}")
    if segment == "holdout" and not allow_holdout:
        raise PermissionError(
            "Holdout gesperrt. Bewusst oeffnen mit allow_holdout=True — "
            "der Zugriff gehoert dann ins Protokoll.")

    start, end = splits[segment]
    start = pd.Timestamp(start, tz="UTC")
    end = pd.Timestamp(end, tz="UTC") if end else pd.Timestamp.now(tz="UTC")
    if not allow_holdout:
        h_start = pd.Timestamp(splits["holdout"][0], tz="UTC")
        end = min(end, h_start - pd.Timedelta(days=1))
    return frame.loc[(frame.index >= start) & (frame.index <= end)]
