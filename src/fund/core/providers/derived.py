"""Provider: abgeleitete Merkmale aus Preisen.

Rein gerechnet, kein Netzzugriff. Der knowledge_date-Index wird von `close`
geerbt — abgeleitete Werte sind genau dann bekannt, wenn ihre Eingaben es sind.

Alle Fenster sind rollierend und enden auf der jeweiligen Zeile: der Wert einer
Zeile nutzt nur Daten bis zu dieser Zeile.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.fund.core.panel import Asset
from src.fund.core.provider import (Provider, ProviderError, ProviderSpec,
                                    register_provider)

TRADING_DAYS = 252


@register_provider
class DerivedProvider(Provider):
    spec = ProviderSpec(
        name="derived",
        provides=("ret_1d", "vol_60d", "mom_12_1", "mom_1m", "beta_spy",
                  "dollar_volume", "drawdown"),
        description="Renditen, Volatilitaet, Momentum, Beta, Liquiditaet",
        depends_on=("prices",),
    )

    def fetch(self, universe: list[Asset], start: str,
              built: dict[str, pd.DataFrame] | None = None) -> dict[str, pd.DataFrame]:
        if not built or "close" not in built:
            raise ProviderError("'close' fehlt — prices-Provider ausgefallen?")
        close = built["close"].sort_index()
        volume = built.get("volume")

        ret = close.pct_change()
        out = {
            "ret_1d": ret,
            "vol_60d": ret.rolling(60, min_periods=30).std() * np.sqrt(TRADING_DAYS),
            # 12-1-Momentum: 12 Monate Rendite OHNE den letzten Monat. Der
            # Ausschluss ist Standard — der juengste Monat traegt kurzfristige
            # Umkehr und wuerde das Signal verwaessern.
            "mom_12_1": close.shift(21) / close.shift(252) - 1.0,
            "mom_1m": close / close.shift(21) - 1.0,
            "drawdown": close / close.cummax() - 1.0,
        }

        # Beta gegen den breiten US-Aktienmarkt, rollierend ueber ein Jahr.
        spy = "ETF:SPY"
        if spy in ret.columns:
            mkt = ret[spy]
            var = mkt.rolling(252, min_periods=120).var()
            out["beta_spy"] = ret.rolling(252, min_periods=120).cov(mkt).div(var, axis=0)
        else:
            out["beta_spy"] = pd.DataFrame(np.nan, index=close.index,
                                           columns=close.columns)

        if volume is not None:
            out["dollar_volume"] = (close * volume).rolling(21, min_periods=10).mean()
        else:
            out["dollar_volume"] = pd.DataFrame(np.nan, index=close.index,
                                                columns=close.columns)
        return out
