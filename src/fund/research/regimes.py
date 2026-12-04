"""Vier-Felder-Analyse: Open Interest gegen Preis.

## Warum ein linearer Test das nicht findet

Alle bisherigen Tests suchten monotone Zusammenhaenge: "mehr Merkmal -> mehr
Rendite". Die Positionierungsdynamik ist aber nicht monoton, sondern ein
Interaktionseffekt. Dieselbe OI-Veraenderung bedeutet Gegensaetzliches, je
nachdem wohin der Preis lief:

    OI hoch, Preis hoch     neue Longs stroemen herein
    OI hoch, Preis runter   neue Shorts werden aufgebaut
    OI runter, Preis hoch   Shorts decken sich ein (Short Squeeze)
    OI runter, Preis runter Longs werden liquidiert

Ein Korrelationstest ueber alle vier Felder hinweg mittelt sie gegeneinander
weg. Deshalb wird jedes Feld einzeln gegen seine Folgerendite gemessen.

## Disziplin

Vier Felder x mehrere Horizonte sind viele Tests — die Bonferroni-Schwelle
waechst entsprechend. Und Volatilitaets-/Groessenneutralisierung ist Pflicht,
seit oi_intraday_range sich als verkleidete Low-Vol-Anomalie herausgestellt hat:
kleine, volatile Coins haben andere OI-Dynamik UND andere Renditen, ohne dass
das eine das andere verursacht.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

QUADRANTS = {
    (1, 1): "neue Longs      (OI+ Preis+)",
    (1, -1): "neue Shorts     (OI+ Preis-)",
    (-1, 1): "Short-Squeeze   (OI- Preis+)",
    (-1, -1): "Long-Liquidation(OI- Preis-)",
}


def _ranks(x: pd.Series) -> pd.Series:
    return x.rank(pct=True) - 0.5


def _residual(y: pd.Series, controls: list[pd.Series]) -> pd.Series:
    if not controls:
        return y
    X = np.column_stack([np.ones(len(y))] + [c.reindex(y.index).values
                                             for c in controls])
    mask = np.isfinite(X).all(axis=1) & np.isfinite(y.values)
    if mask.sum() < 8:
        return y
    beta, *_ = np.linalg.lstsq(X[mask], y.values[mask], rcond=None)
    out = pd.Series(np.nan, index=y.index)
    out[mask] = y.values[mask] - X[mask] @ beta
    return out


def quadrant_returns(oi: pd.DataFrame, close: pd.DataFrame,
                     lookback: int = 7, horizon: int = 21, step: int = 5,
                     vol: pd.DataFrame | None = None,
                     size: pd.DataFrame | None = None,
                     min_per_cell: int = 3) -> pd.DataFrame:
    """Je Termin und Feld die durchschnittliche neutralisierte Folgerendite.

    Neutralisiert wird die RENDITE, nicht das Signal: die Frage ist, ob ein
    Feld ueber das hinaus Rendite bringt, was Volatilitaet und Groesse ohnehin
    erklaeren.
    """
    idx = oi.dropna(how="all").index.intersection(close.index)
    if len(idx) < 100:
        return pd.DataFrame()
    sample = idx[::step]

    rows = []
    for d in sample:
        pos = close.index.searchsorted(d, side="right") - 1
        if pos < lookback or pos + horizon >= len(close):
            continue
        oi_now = oi.loc[d]
        oi_prev_idx = oi.index[oi.index.searchsorted(d) - lookback] \
            if oi.index.searchsorted(d) >= lookback else None
        if oi_prev_idx is None:
            continue
        d_oi = (oi_now / oi.loc[oi_prev_idx] - 1.0)
        d_px = (close.iloc[pos] / close.iloc[pos - lookback] - 1.0)
        fwd = (close.iloc[pos + horizon] / close.iloc[pos] - 1.0)

        frame = pd.DataFrame({"d_oi": d_oi, "d_px": d_px, "fwd": fwd}).dropna()
        frame = frame.replace([np.inf, -np.inf], np.nan).dropna()
        if len(frame) < 12:
            continue

        controls = []
        if vol is not None and d in vol.index:
            controls.append(_ranks(vol.loc[d].reindex(frame.index).dropna()))
        if size is not None and d in size.index:
            sz = size.loc[d].reindex(frame.index).dropna()
            if not sz.empty:
                controls.append(_ranks(np.log(sz.clip(lower=1))))
        controls = [c for c in controls if len(c) >= len(frame) * 0.8]
        frame["fwd_adj"] = _residual(frame["fwd"], controls)
        frame = frame.dropna(subset=["fwd_adj"])
        if len(frame) < 12:
            continue

        # Vorzeichen relativ zum Median des Tages, nicht absolut: sonst
        # klassifiziert ein Markttag mit breitem Anstieg alles in ein Feld.
        s_oi = np.sign(frame["d_oi"] - frame["d_oi"].median())
        s_px = np.sign(frame["d_px"] - frame["d_px"].median())
        for (a, b), label in QUADRANTS.items():
            cell = frame[(s_oi == a) & (s_px == b)]
            if len(cell) < min_per_cell:
                continue
            rows.append({"date": d, "quadrant": label,
                         "n": len(cell), "ret": float(cell["fwd_adj"].mean())})
    return pd.DataFrame(rows)


def summarize(df: pd.DataFrame, horizon: int, n_tests: int,
              block: int = 8, n_boot: int = 3000, seed: int = 3) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame()
    rng = np.random.default_rng(seed)
    out = []
    for quad, g in df.groupby("quadrant"):
        a = g.sort_values("date")["ret"].to_numpy()
        if len(a) < 30:
            continue
        c = a - a.mean()
        nbk = int(np.ceil(len(a) / block))
        boot = np.array([np.concatenate(
            [c[k:k + block] for k in rng.integers(0, max(len(c) - block, 1), nbk)]
        )[:len(a)].mean() for _ in range(n_boot)])
        p = float((np.abs(boot) >= abs(a.mean())).mean())
        out.append({"quadrant": quad, "termine": len(a),
                    "avg_ret": a.mean(), "p_boot": p,
                    "besteht": p < 0.05 / max(n_tests, 1)})
    return pd.DataFrame(out).sort_values("p_boot")
