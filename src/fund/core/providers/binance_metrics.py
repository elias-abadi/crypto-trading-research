"""Provider: Mikrostruktur-Merkmale aus dem Binance-Archiv.

Liest die verdichteten Tagesdaten aus data/archive/metrics und macht daraus
Panel-Merkmale.

## Warum Rohgroessen nicht direkt taugen

Open Interest in USD ist bei BTC dreistellig milliardenschwer und bei einem
kleinen Altcoin siebenstellig. Ein Querschnittsvergleich der NIVEAUS misst
Marktgroesse, nicht Positionierung. Deshalb wird alles gegen die eigene
Historie z-standardisiert oder als Veraenderungsrate gebildet.

## Die interessanten Konstruktionen

Nicht die Einzelgroessen, sondern ihr Zusammenspiel:

    oi_price_div    Open Interest waechst, Preis nicht (oder umgekehrt).
                    Steigendes OI bei steigendem Preis = neue Longs stroemen
                    rein. Steigendes OI bei fallendem Preis = neue Shorts.
                    Fallendes OI = Positionen werden geschlossen, egal wohin
                    der Preis laeuft. Das sind vier verschiedene Regime, die
                    der Preis allein nicht unterscheidet.

    tt_vs_crowd     Top-Trader gegen die Masse. Wenn die groessten Konten
                    anders positioniert sind als die Vielen, ist das die
                    interessanteste Konstellation im ganzen Datensatz.

    taker_persist   Wird ueber mehrere Tage anhaltend aggressiv gekauft?
                    Einzelne Tage sind Rauschen, Persistenz ist Absicht.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.config import ROOT
from src.fund.core.panel import Asset
from src.fund.core.provider import (Provider, ProviderError, ProviderSpec,
                                    register_provider)

ARCHIVE = ROOT / "data" / "archive" / "metrics"
WINDOW = 180


def _z(df: pd.DataFrame, window: int = WINDOW) -> pd.DataFrame:
    m = df.rolling(window, min_periods=60).mean()
    s = df.rolling(window, min_periods=60).std()
    return ((df - m) / s.replace(0, np.nan)).replace([np.inf, -np.inf], np.nan)


def load_archive() -> pd.DataFrame:
    if not ARCHIVE.exists():
        raise ProviderError(f"kein Archiv unter {ARCHIVE}")
    files = sorted(ARCHIVE.glob("*.parquet"))
    if not files:
        raise ProviderError("Archiv leer — erst backfill laufen lassen")
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)


@register_provider
class BinanceMetricsProvider(Provider):
    spec = ProviderSpec(
        name="micro",
        provides=("oi_z", "oi_growth_7", "oi_growth_30", "oi_intraday_range",
                  "oi_price_div_7", "oi_price_div_30",
                  "tt_pos_z", "tt_acc_z", "crowd_z", "tt_vs_crowd",
                  "taker_z", "taker_persist", "taker_std_z"),
        description="Open Interest, Positionierung und Taker-Flow aus dem Archiv",
        depends_on=("perp",),
    )

    def fetch(self, universe: list[Asset], start: str,
              built: dict[str, pd.DataFrame] | None = None
              ) -> dict[str, pd.DataFrame]:
        if not built or "close" not in built:
            raise ProviderError("'close' fehlt — perp-Provider ausgefallen?")
        close = built["close"]
        raw = load_archive()

        by_id = {a.ticker: a.asset_id for a in universe if a.asset_class == "crypto"}
        raw = raw[raw["symbol"].isin(by_id)].copy()
        if raw.empty:
            raise ProviderError("keine Archivdaten fuer das Universum")
        raw["asset_id"] = raw["symbol"].map(by_id)

        def pivot(col: str) -> pd.DataFrame:
            if col not in raw.columns:
                return pd.DataFrame(index=close.index)
            df = raw.pivot_table(index="date", columns="asset_id", values=col,
                                 aggfunc="last").sort_index()
            # PIT: der Tageswert ist erst am Folgetag vollstaendig bekannt.
            df.index = pd.DatetimeIndex(df.index).tz_convert("UTC") \
                if df.index.tz is not None else pd.DatetimeIndex(df.index).tz_localize("UTC")
            df.index = df.index + pd.Timedelta(days=1)
            return df.reindex(close.index.union(df.index)).ffill(limit=3) \
                     .reindex(close.index)

        oi = pivot("oi_usd_close")
        out: dict[str, pd.DataFrame] = {}
        out["oi_z"] = _z(np.log(oi.where(oi > 0)))
        out["oi_growth_7"] = oi.pct_change(7)
        out["oi_growth_30"] = oi.pct_change(30)
        out["oi_intraday_range"] = pivot("oi_intraday_range")

        # Divergenz Open Interest gegen Preis
        px = close.reindex(columns=oi.columns)
        for h in (7, 30):
            out[f"oi_price_div_{h}"] = oi.pct_change(h) - px.pct_change(h)

        tt_pos = pivot("tt_pos_ratio_mean")
        tt_acc = pivot("tt_acc_ratio_mean")
        crowd = pivot("acc_ratio_mean")
        out["tt_pos_z"] = _z(tt_pos)
        out["tt_acc_z"] = _z(tt_acc)
        out["crowd_z"] = _z(crowd)
        # Grosse Konten gegen die Masse — Differenz der standardisierten Werte,
        # damit strukturell unterschiedliche Niveaus je Coin herausfallen.
        out["tt_vs_crowd"] = out["tt_pos_z"] - out["crowd_z"]

        taker = pivot("taker_ratio_mean")
        out["taker_z"] = _z(taker)
        out["taker_persist"] = taker.rolling(7, min_periods=4).mean() \
            .pipe(lambda d: _z(d, 120))
        out["taker_std_z"] = _z(pivot("taker_ratio_std"))

        for k, v in out.items():
            out[k] = v.replace([np.inf, -np.inf], np.nan)
        return out
