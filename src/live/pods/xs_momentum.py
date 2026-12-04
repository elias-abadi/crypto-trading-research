"""Pod: Querschnitts-Momentum auf USDT-Perpetuals, marktneutral.

## Was dieser Pod behauptet

Nicht "der Chart von X sieht gut aus", sondern: **innerhalb** des Krypto-
Querschnitts laufen relative Gewinner der letzten Wochen kurzfristig weiter.
Der Pod trifft keine Aussage darueber, ob Krypto steigt oder faellt — er ist
per Konstruktion neutral gegen den gemeinsamen Faktor.

Der Unterschied zur Chartstrategie ist nicht kosmetisch:

| | Chartstrategie | dieser Pod |
|---|---|---|
| Aussage | "X steigt" | "X relativ zu Y" |
| Wetten je Rebalance | 1 | ~40 |
| Ausgang haengt an | Richtung des Marktes | Reihenfolge im Querschnitt |
| BTC faellt 30 % | Totalverlust moeglich | ungefaehr neutral |

## A priori, nicht gesucht

Liu/Tsyvinski/Wu (2022, Journal of Finance): Momentum ist neben Groesse einer
der beiden robusten Querschnittsfaktoren in Krypto. Die Parameter sind aus der
Literatur uebernommen, nicht auf diesen Daten gesucht — das ist der Grund,
warum dieser Pod ueberhaupt ins Gate darf.

## Zwei Konstruktionsdetails, die nicht Geschmack sind

**Skip der letzten Tage.** Gemessen wird die Rendite von t-30 bis t-3. Die
letzten Tage werden ausgelassen, weil dort kurzfristige Umkehr dominiert
(Jegadeesh 1990) und sich mit dem Momentum-Effekt gegenseitig aufhebt.

**Vola-Normierung.** Gerankt wird die Rendite geteilt durch die eigene
Volatilitaet. Ohne das rankt man bei Krypto nur, welcher Coin die hoechste
Vola hat — die Verteilung der Rohrenditen ist zwischen BTC und einem
Mid-Cap-Alt um eine Groessenordnung verschieden.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.live.pods.base import Pod, PodContext, register_pod


@register_pod
class XsMomentumPod(Pod):
    name = "xs_momentum"
    mandate = ("Relative Gewinner der letzten ~4 Wochen laufen weiter. "
               "Marktneutral im Querschnitt, keine Richtungsaussage.")
    reference = "Liu/Tsyvinski/Wu 2022 (Common Risk Factors in Cryptocurrency)"
    uses = ("close",)
    asset_class = "crypto_perp"
    rebalance = "1w"
    market_neutral = True
    min_breadth = 20            # unter 20 Namen ist ein Quintil-Ranking Rauschen
    quantile = 0.25

    LOOKBACK = 30
    SKIP = 3
    VOL_WINDOW = 30

    def signal(self, ctx: PodContext) -> pd.Series:
        close = ctx.history("close", lookback=self.LOOKBACK + self.VOL_WINDOW + 5)
        if close.empty or len(close) < self.LOOKBACK + 5:
            return pd.Series(dtype=float)

        ret = close.pct_change(fill_method=None)
        # Rendite ueber das Fenster, ohne die letzten SKIP Tage.
        past = close.iloc[-(self.LOOKBACK + 1)]
        recent = close.iloc[-(self.SKIP + 1)]
        raw = recent / past - 1.0

        vol = ret.iloc[-self.VOL_WINDOW:].std()
        score = raw / vol.replace(0.0, np.nan)

        # Nur Namen mit vollstaendiger Historie im Fenster — sonst rankt man
        # Neulistungen gegen etablierte Coins.
        complete = close.iloc[-(self.LOOKBACK + 1):].notna().all()
        return score[complete].replace([np.inf, -np.inf], np.nan).dropna()
