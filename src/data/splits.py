"""Strikte Datentrennung: Train / Validation / Holdout (chronologisch).

Holdout ist gesperrt — Zugriff nur mit allow_holdout=True, wird in der DB
protokolliert (holdout_access) und ist nur EINMAL am Projektende vorgesehen.
"""
import pandas as pd


class HoldoutLocked(Exception):
    pass


def split_bounds(df: pd.DataFrame, train: float = 0.6, validation: float = 0.2) -> dict:
    n = len(df)
    t_end = int(n * train)
    v_end = int(n * (train + validation))
    return {
        "train": (df.index[0], df.index[t_end - 1]),
        "validation": (df.index[t_end], df.index[v_end - 1]),
        "holdout": (df.index[v_end], df.index[-1]),
    }


def get_segment(df: pd.DataFrame, segment: str, train: float = 0.6,
                validation: float = 0.2, allow_holdout: bool = False,
                warmup_days: int = 0) -> pd.DataFrame:
    bounds = split_bounds(df, train, validation)
    if segment == "holdout" and not allow_holdout:
        raise HoldoutLocked(
            "Holdout ist gesperrt. Nur einmal am Projektende mit "
            "allow_holdout=True öffnen — Zugriff wird geloggt."
        )
    start, end = bounds[segment]
    # Indikator-Warmup: optional Historie VOR dem Segment mitliefern, damit lange
    # Lookbacks (z.B. 200-Tage-SMA) am Segmentanfang korrekt sind. Metriken müssen
    # danach auf das echte Segment (ab `start`) geschnitten werden.
    if warmup_days:
        start = max(df.index[0], start - pd.Timedelta(days=warmup_days))
    return df.loc[start:end]
