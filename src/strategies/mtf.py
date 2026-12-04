"""Familie: Multi-Timeframe — HTF-Bias, LTF-Entry, fixes R:R.

Kernidee (Elias' Korrektur des Struktur-Fehlers):
- Der HÖHERE Timeframe (Weekly-EMA, optional Daily) gibt NUR den übergeordneten
  Rahmen/Bias vor: sind wir long-biased (über W-EMA) oder short-biased (darunter)?
- Die eigentlichen TRADES entstehen auf einem KLEINEN Timeframe (1h) über
  häufige Pullback-Entries → Ziel 3–10 Trades/Woche.
- FIXES Risk-Reward (2:1, 3:1): definierter ATR-Stop, definiertes ATR-Ziell —
  kein offenes Trailing. Bei R:R 2:1 reicht schon ~40% Trefferquote für Profit.

Der frühere Fehler: Bias UND Entry lagen auf demselben hohen Timeframe, deshalb
nur 5–18 Trades. Hier ist beides sauber getrennt.
"""
import pandas as pd

from src.strategies.base import Signals, Strategy
from src.strategies.indicators import ema, mtf_ema


class MtfPullback(Strategy):
    name = "mtf_pullback"
    family = "mtf"
    param_grid = {
        "weekly_span": [20],        # HTF-Bias (übergeordneter Rahmen)
        "daily_span": [50],         # HTF-Feinbias (Alignment)
        "fast_ema": [20, 50],       # LTF-Pullback-Level (Entry-Zone)
        "sl_atr": [2.0],            # Stop-Distanz
        "tp_atr": [4.0, 6.0],       # Ziel: 2:1 und 3:1
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        # HTF-Rahmen: Weekly- (und Daily-) EMA auf den 1h-Chart projiziert
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        bias_long = (close > wema) & (close > dema)
        bias_short = (close < wema) & (close < dema)

        # LTF-Entry: Pullback + Resumption. Kurs erobert eine in Trendrichtung
        # LAUFENDE Fast-EMA zurück (Cross-Event, nicht Dauerzustand) — filtert
        # das wahllose "EMA berührt" heraus, das in Chop zerrieben wurde.
        fast = ema(close, int(p["fast_ema"]))
        fast_rising = fast > fast.shift(1)
        fast_falling = fast < fast.shift(1)
        cross_up = (close > fast) & (close.shift(1) <= fast.shift(1))
        cross_down = (close < fast) & (close.shift(1) >= fast.shift(1))
        long_entry = bias_long & fast_rising & cross_up
        short_entry = bias_short & fast_falling & cross_down

        # Exit primär über fixes SL/TP (Engine). Bias-Verlust = Sicherheitsnetz.
        long_exit = close < wema
        short_exit = close > wema
        return Signals(entries=long_entry.fillna(False), exits=long_exit.fillna(False),
                       short_entries=short_entry.fillna(False),
                       short_exits=short_exit.fillna(False))
