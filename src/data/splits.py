"""Strict data separation: train / validation / holdout (chronological).

The holdout is locked: access only with allow_holdout=True, logged in the DB
(holdout_access), and intended only ONCE at the end of the project.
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
            "The holdout is locked. Open it only once at the end of the project with "
            "allow_holdout=True; access is logged."
        )
    start, end = bounds[segment]
    # Indicator warm-up: optionally include history BEFORE the segment so that long
    # lookbacks (e.g. 200-day SMA) are correct at the segment start. Metrics must
    # then be trimmed to the real segment (from `start`).
    if warmup_days:
        start = max(df.index[0], start - pd.Timedelta(days=warmup_days))
    return df.loc[start:end]
