"""Faktor-Bewertung: hat ein Desk ueberhaupt Information?

Diese Stufe kommt VOR dem Committee. Ein Ensemble aus Signalen ohne
Einzel-Information ist genau der Fehler des ersten Fund-Layers gewesen: vier
Muenzwuerfe gemittelt bleiben ein Muenzwurf, kosten aber Gebuehren.

## Kennzahlen

**IC (Information Coefficient)** — Rangkorrelation (Spearman) zwischen dem Signal
zum Zeitpunkt t und der realisierten Rendite von t bis t+Horizont, im Querschnitt.
Gemessen wird die Rangfolge, nicht das Niveau: ein Faktor muss nicht die Rendite
treffen, nur die Reihenfolge.

Ein IC von 0.03–0.05 gilt in der Praxis bereits als brauchbar. Entscheidend ist
nicht die Hoehe, sondern die Stabilitaet — deshalb der t-Wert.

**t-Wert** = mean(IC) / std(IC) * sqrt(n). Faustregel |t| > 2. Wichtig: die
Perioden ueberlappen bei Horizonten > Schrittweite, dadurch ist der t-Wert
optimistisch. Wird ausgewiesen, nicht wegdiskutiert.

**Long-Short-Spread** — durchschnittliche Rendite der Long-Views minus der
Short-Views je Periode. Das ist die Groesse, die am Ende Geld verdient.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from src.fund.desks.base import Desk, DeskContext
from src.fund.session import PanelSession
from src.fund.universe import load_universe

TRADING_DAYS = 252


@dataclass
class FactorResult:
    desk: str
    n_periods: int
    mean_ic: float
    ic_t_stat: float
    ic_hit_rate: float
    long_short_mean: float
    long_short_ann: float
    long_short_t: float
    avg_breadth: float
    horizon_days: int
    periods: pd.DataFrame = field(default_factory=pd.DataFrame)
    note: str = ""

    def verdict(self) -> str:
        if self.n_periods < 12:
            return "zu wenig Daten"
        if abs(self.ic_t_stat) < 2.0:
            return "kein Signal"
        return "Signal" if self.mean_ic > 0 else "INVERS"


def _forward_returns(close: pd.DataFrame, start: pd.Timestamp,
                     horizon_days: int) -> pd.Series:
    """Rendite je Asset von `start` ueber `horizon_days` Handelstage."""
    idx = close.index
    pos = idx.searchsorted(start, side="right") - 1
    if pos < 0 or pos + horizon_days >= len(idx):
        return pd.Series(dtype=float)
    p0 = close.iloc[pos]
    p1 = close.iloc[pos + horizon_days]
    return (p1 / p0 - 1.0).replace([np.inf, -np.inf], np.nan)


def evaluate_desk(session: PanelSession, desk: Desk, segment: str = "train",
                  step: str = "1ME", verbose: bool = False) -> FactorResult:
    cfg = load_universe()
    start, end = cfg.segment_bounds(segment)
    dates = session.rebalance_dates(str(start.date()), str(end.date()), step)
    close = session.builder.features.get("close")
    if close is None or close.empty:
        return FactorResult(desk.name, 0, *([float("nan")] * 6), 0.0,
                            desk.horizon_days, note="keine Preisdaten")

    rows = []
    for ts in dates:
        panel = session.panel(ts)
        ctx = DeskContext(panel=panel, as_of=panel.as_of, cfg=cfg)
        ok, why = desk.can_run(ctx)
        if not ok:
            continue
        try:
            views = [v for v in desk.form_views(ctx) if v.kind == "directional"]
        except Exception as exc:  # noqa: BLE001 - ein Termin darf nicht alles kippen
            if verbose:
                print(f"    {ts.date()}: {type(exc).__name__}: {exc}")
            continue
        if len(views) < 4:
            continue

        signal = pd.Series({v.symbol: v.signed for v in views})
        fwd = _forward_returns(close, panel.as_of, desk.horizon_days)
        common = signal.index.intersection(fwd.dropna().index)
        if len(common) < 4:
            continue

        sig, ret = signal[common], fwd[common]
        ic = sig.corr(ret, method="spearman")
        longs = ret[sig > 0]
        shorts = ret[sig < 0]
        spread = (longs.mean() if len(longs) else np.nan) - \
                 (shorts.mean() if len(shorts) else np.nan)
        rows.append({"date": panel.as_of, "ic": ic, "spread": spread,
                     "n": len(common), "n_long": len(longs), "n_short": len(shorts)})

    if not rows:
        return FactorResult(desk.name, 0, *([float("nan")] * 6), 0.0,
                            desk.horizon_days, note="keine auswertbaren Termine")

    df = pd.DataFrame(rows).set_index("date")
    ic = df["ic"].dropna()
    spread = df["spread"].dropna()

    periods_per_year = TRADING_DAYS / max(desk.horizon_days, 1)
    ic_t = (float(ic.mean() / ic.std() * np.sqrt(len(ic)))
            if len(ic) > 1 and ic.std() > 0 else float("nan"))
    sp_t = (float(spread.mean() / spread.std() * np.sqrt(len(spread)))
            if len(spread) > 1 and spread.std() > 0 else float("nan"))

    return FactorResult(
        desk=desk.name, n_periods=len(df),
        mean_ic=float(ic.mean()) if len(ic) else float("nan"),
        ic_t_stat=ic_t,
        ic_hit_rate=float((ic > 0).mean()) if len(ic) else float("nan"),
        long_short_mean=float(spread.mean()) if len(spread) else float("nan"),
        long_short_ann=(float(spread.mean() * periods_per_year)
                        if len(spread) else float("nan")),
        long_short_t=sp_t,
        avg_breadth=float(df["n"].mean()),
        horizon_days=desk.horizon_days,
        periods=df)


def evaluate_all(session: PanelSession, desks: list[Desk], segment: str = "train",
                 step: str = "1ME") -> pd.DataFrame:
    out = []
    for desk in desks:
        print(f"  {desk.name} ...", end="", flush=True)
        r = evaluate_desk(session, desk, segment, step)
        print(f" {r.n_periods} Perioden, IC {r.mean_ic:+.4f} (t {r.ic_t_stat:+.2f})"
              if r.n_periods else f" {r.note}")
        out.append({
            "desk": r.desk, "n": r.n_periods, "breadth": round(r.avg_breadth, 1),
            "horizon": r.horizon_days, "IC": round(r.mean_ic, 4),
            "t(IC)": round(r.ic_t_stat, 2), "IC>0": round(r.ic_hit_rate, 3),
            "LS_ann": round(r.long_short_ann, 4), "t(LS)": round(r.long_short_t, 2),
            "Urteil": r.verdict()})
    return pd.DataFrame(out)
