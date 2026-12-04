"""Familie: Smart Money Concepts (SMC) — strukturelle Zonen-Entries.

Adressiert die Kern-Schwäche aller bisherigen Strategien: das ENTRY-Timing.
Statt Indikator-Crossings (EMA-Reclaim, EMA-Cross) nutzen diese Strategien
echte Marktstruktur-Zonen als Entry:

- Order Blocks: institutionelle Zonen, bestätigt durch Struktur-Brüche
- Fair Value Gaps: Angebots-/Nachfrage-Imbalancen (3-Kerzen-Lücken)
- Liquidity Sweeps: Stop-Hunting/Fake-Breakouts an Vor-Extremen

Alle Strategien teilen:
- HTF-Bias: Weekly-EMA (bewährt aus dem gesamten Projekt)
- Strukturelle Stops: eng, am Invalidierungspunkt (nicht ATR-basiert)
- Optionaler Chop-Filter (Efficiency Ratio, Lehre aus Failure Analysis)
"""
import numpy as np
import pandas as pd

from src.strategies.base import Signals, Strategy
from src.strategies.indicators import (
    confirmed_swings, detect_fvg, detect_order_blocks, detect_sweep,
    efficiency_ratio, mtf_ema, volume_poc)


class SmcOrderBlockTrend(Strategy):
    """Order Block + HTF-Trend: Entry an institutionellen Zonen im Trend.

    Der Order Block (letzte Gegenkerze vor einem Struktur-Bruch) markiert
    eine Zone, wo institutionelle Orders lagen. Der Kurs kehrt dorthin zurück,
    weil dort Nachfrage/Angebot sitzt.

    Stop: knapp hinter dem OB (strukturell, eng).
    Exit: R:R via Engine (sl_stop/tp_stop) ODER Bias-Verlust.
    """
    name = "smc_ob_trend"
    family = "smc"
    param_grid = {
        "weekly_span": [20],
        "swing_lb": [15, 25],       # Lookback für Struktur-Bruch
        "max_age": [40, 80],        # Max. Bars bis OB-Rückkehr
        "rr": [2.5, 3.5],           # Risk-Reward-Verhältnis
        "er_min": [0.0, 0.3],       # Chop-Filter (0 = aus)
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        bias_long = close > wema
        bias_short = close < wema

        long_e, short_e, sl_l, sl_s = detect_order_blocks(
            df, int(p["swing_lb"]), int(p["max_age"]))

        # HTF-Bias-Filter
        long_e = long_e & bias_long
        short_e = short_e & bias_short

        # Chop-Filter
        er_min = float(p.get("er_min", 0))
        if er_min > 0:
            er = efficiency_ratio(close, 10).shift(1)
            trending = er >= er_min
            long_e = long_e & trending
            short_e = short_e & trending

        # Strukturelle Stops → sl_stop/tp_stop als Bruchteile
        sl_frac = pd.Series(np.nan, index=df.index)
        tp_frac = pd.Series(np.nan, index=df.index)
        rr = float(p["rr"])

        # Long: Stop = (entry - sl_price) / entry
        mask_l = long_e & sl_l.notna()
        if mask_l.any():
            stop_dist_l = ((close - sl_l) / close).clip(lower=0.003)
            sl_frac[mask_l] = stop_dist_l[mask_l]
            tp_frac[mask_l] = (stop_dist_l * rr)[mask_l]

        # Short: Stop = (sl_price - entry) / entry
        mask_s = short_e & sl_s.notna()
        if mask_s.any():
            stop_dist_s = ((sl_s - close) / close).clip(lower=0.003)
            sl_frac[mask_s] = stop_dist_s[mask_s]
            tp_frac[mask_s] = (stop_dist_s * rr)[mask_s]

        # Bias-Verlust als Sicherheitsnetz-Exit
        long_exit = close < wema
        short_exit = close > wema

        return Signals(
            entries=long_e.fillna(False), exits=long_exit.fillna(False),
            short_entries=short_e.fillna(False), short_exits=short_exit.fillna(False),
            sl_stop=sl_frac, tp_stop=tp_frac)


class SmcFvgFill(Strategy):
    """Fair Value Gap Fill + Trend: Entry wenn der Markt eine Imbalance füllt.

    Eine FVG (3-Kerzen-Lücke) zeigt, wo der Markt zu schnell gelaufen ist.
    Wenn er in die Lücke zurückkehrt ("füllt"), handelt man in Richtung der
    ursprünglichen Bewegung — der Markt bestätigt die Richtung.

    Stop: hinter der FVG-Grenze (strukturell).
    """
    name = "smc_fvg_fill"
    family = "smc"
    param_grid = {
        "weekly_span": [20],
        "max_age": [40, 80],        # Max. Bars bis FVG gefüllt
        "rr": [2.0, 3.0],           # Risk-Reward
        "er_min": [0.0, 0.3],       # Chop-Filter
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        bias_long = close > wema
        bias_short = close < wema

        long_e, short_e, sl_l, sl_s = detect_fvg(df, int(p["max_age"]))

        long_e = long_e & bias_long
        short_e = short_e & bias_short

        er_min = float(p.get("er_min", 0))
        if er_min > 0:
            er = efficiency_ratio(close, 10).shift(1)
            trending = er >= er_min
            long_e = long_e & trending
            short_e = short_e & trending

        sl_frac = pd.Series(np.nan, index=df.index)
        tp_frac = pd.Series(np.nan, index=df.index)
        rr = float(p["rr"])

        mask_l = long_e & sl_l.notna()
        if mask_l.any():
            stop_dist_l = ((close - sl_l) / close).clip(lower=0.003)
            sl_frac[mask_l] = stop_dist_l[mask_l]
            tp_frac[mask_l] = (stop_dist_l * rr)[mask_l]

        mask_s = short_e & sl_s.notna()
        if mask_s.any():
            stop_dist_s = ((sl_s - close) / close).clip(lower=0.003)
            sl_frac[mask_s] = stop_dist_s[mask_s]
            tp_frac[mask_s] = (stop_dist_s * rr)[mask_s]

        long_exit = close < wema
        short_exit = close > wema

        return Signals(
            entries=long_e.fillna(False), exits=long_exit.fillna(False),
            short_entries=short_e.fillna(False), short_exits=short_exit.fillna(False),
            sl_stop=sl_frac, tp_stop=tp_frac)


class SmcSweepReclaim(Strategy):
    """Liquidity Sweep + Reclaim: Entry nach Stop-Hunting an Vor-Extremen.

    VERBESSERUNG vs. Batch 7 SweepReclaim (gescheitert, Sharpe 0.02):
    - ALT: kein Wick-Qualitäts-Filter → zu viel Noise
    - NEU: Docht muss ≥ min_wick_atr × ATR über das Extrem ragen
    - NEU: HTF-Bias (Weekly-EMA) filtert Gegentrend-Sweeps
    - NEU: Struktureller Stop (knapp hinter dem Sweep-Docht, SEHR eng)

    Der enge Stop ist der Schlüssel: kleines 1R → großes R:R bei Erfolg.
    """
    name = "smc_sweep_reclaim"
    family = "smc"
    param_grid = {
        "weekly_span": [20],
        "lookback": [15, 25],           # Bars für Vor-Extrem
        "min_wick_atr": [0.3, 0.7],     # Sweep-Qualität
        "rr": [2.5, 4.0],              # Risk-Reward
        "er_min": [0.0, 0.3],           # Chop-Filter
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        bias_long = close > wema
        bias_short = close < wema

        long_e, short_e, sl_l, sl_s = detect_sweep(
            df, int(p["lookback"]), float(p["min_wick_atr"]))

        long_e = long_e & bias_long
        short_e = short_e & bias_short

        er_min = float(p.get("er_min", 0))
        if er_min > 0:
            er = efficiency_ratio(close, 10).shift(1)
            trending = er >= er_min
            long_e = long_e & trending
            short_e = short_e & trending

        sl_frac = pd.Series(np.nan, index=df.index)
        tp_frac = pd.Series(np.nan, index=df.index)
        rr = float(p["rr"])

        mask_l = long_e & sl_l.notna()
        if mask_l.any():
            stop_dist_l = ((close - sl_l) / close).clip(lower=0.003)
            sl_frac[mask_l] = stop_dist_l[mask_l]
            tp_frac[mask_l] = (stop_dist_l * rr)[mask_l]

        mask_s = short_e & sl_s.notna()
        if mask_s.any():
            stop_dist_s = ((sl_s - close) / close).clip(lower=0.003)
            sl_frac[mask_s] = stop_dist_s[mask_s]
            tp_frac[mask_s] = (stop_dist_s * rr)[mask_s]

        long_exit = close < wema
        short_exit = close > wema

        return Signals(
            entries=long_e.fillna(False), exits=long_exit.fillna(False),
            short_entries=short_e.fillna(False), short_exits=short_exit.fillna(False),
            sl_stop=sl_frac, tp_stop=tp_frac)


class SmcConfluence(Strategy):
    """Confluence: Entry NUR wenn ≥2 der 3 SMC-Muster gleichzeitig vorliegen.

    Die stärkste Erkenntnis des Projekts (Batch 2): Confluence mehrerer
    Signale schlägt Einzelsignale. Hier: OB + FVG + Sweep — mindestens
    2 müssen gleichzeitig feuern.

    Höchste Selektivität, geringste Frequenz, aber (Hypothese) höchste
    Trefferquote.
    """
    name = "smc_confluence"
    family = "smc"
    param_grid = {
        "weekly_span": [20],
        "swing_lb": [20],           # OB-Parameter
        "ob_max_age": [60],
        "fvg_max_age": [60],
        "sweep_lb": [20],
        "min_wick_atr": [0.5],
        "rr": [3.0, 4.0],
        "min_signals": [2],         # Mindest-Confluence
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        bias_long = close > wema
        bias_short = close < wema

        # Alle 3 SMC-Muster erkennen
        ob_l, ob_s, ob_sl_l, ob_sl_s = detect_order_blocks(
            df, int(p["swing_lb"]), int(p["ob_max_age"]))
        fvg_l, fvg_s, fvg_sl_l, fvg_sl_s = detect_fvg(
            df, int(p["fvg_max_age"]))
        sw_l, sw_s, sw_sl_l, sw_sl_s = detect_sweep(
            df, int(p["sweep_lb"]), float(p["min_wick_atr"]))

        # Confluence-Zählung
        min_sig = int(p["min_signals"])
        long_count = ob_l.astype(int) + fvg_l.astype(int) + sw_l.astype(int)
        short_count = ob_s.astype(int) + fvg_s.astype(int) + sw_s.astype(int)

        long_e = (long_count >= min_sig) & bias_long
        short_e = (short_count >= min_sig) & bias_short

        # Stop: engster verfügbarer struktureller Stop
        sl_frac = pd.Series(np.nan, index=df.index)
        tp_frac = pd.Series(np.nan, index=df.index)
        rr = float(p["rr"])

        # Long: besten (engsten) Stop aus verfügbaren SMC-Stops nehmen
        for sl_source in [ob_sl_l, fvg_sl_l, sw_sl_l]:
            mask = long_e & sl_source.notna() & sl_frac.isna()
            if mask.any():
                stop_dist = ((close - sl_source) / close).clip(lower=0.003)
                sl_frac[mask] = stop_dist[mask]
                tp_frac[mask] = (stop_dist * rr)[mask]

        for sl_source in [ob_sl_s, fvg_sl_s, sw_sl_s]:
            mask = short_e & sl_source.notna() & sl_frac.isna()
            if mask.any():
                stop_dist = ((sl_source - close) / close).clip(lower=0.003)
                sl_frac[mask] = stop_dist[mask]
                tp_frac[mask] = (stop_dist * rr)[mask]

        long_exit = close < wema
        short_exit = close > wema

        return Signals(
            entries=long_e.fillna(False), exits=long_exit.fillna(False),
            short_entries=short_e.fillna(False), short_exits=short_exit.fillna(False),
            sl_stop=sl_frac, tp_stop=tp_frac)


# ---------------------------------------------------------------------------
# HYBRID-STRATEGIEN: SMC-Entries + bewährte TrendPocket-Logik
# ---------------------------------------------------------------------------
# Die Kern-Idee: die bestehende TrendPocket hat gutes Risikomanagement
# (ATR-Trailing, Weekly+200d-Regime-Gate, Bear-Slope-Shorts), aber schwaches
# Entry-Timing (EMA-Reclaim). Die SMC-Strategien haben strukturelle Entries
# (OB/FVG/Sweep), aber nutzen nur einfachen Weekly-EMA-Bias.
#
# Die Hybride kombinieren das Beste aus beiden:
# - BIAS: TrendPocket-Regime (Weekly-EMA + 200d-SMA + Bear-Slope für Shorts)
# - ENTRY: SMC-Zonen (OB/FVG/Sweep) statt EMA-Reclaim
# - RISIKO: ATR-Trailing-Stop (bewährt) ODER struktureller Stop (neu)
# ---------------------------------------------------------------------------

from src.strategies.indicators import bear_confirmed


class HybridSmcTrendPocket(Strategy):
    """TrendPocket-Bias + SMC-Entry (OB oder Sweep) + ATR-Trailing.

    Das ist der direkte Vergleich: gleicher Rahmen wie die bewährte
    TrendPocket, aber statt 'Kurs reclaimed Daily-EMA' wird an
    einer Order-Block- oder Sweep-Zone eingestiegen.

    Long:  close > Weekly-EMA UND close > 200d → OB/Sweep-Entry
    Short: Bear-Slope bestätigt → OB/Sweep-Entry
    Stop:  ATR-Trailing (bewährt, 3×ATR)
    """
    name = "hybrid_smc_tp"
    family = "smc"
    param_grid = {
        "daily_span": [20],
        "weekly_span": [20],
        "regime_sma": [200],
        "swing_lb": [15, 25],
        "sweep_lb": [15, 25],
        "min_wick_atr": [0.3, 0.7],
        "sl_atr": [3.0],
        "sl_trail": [True],
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        daily_close = close.resample("D").last()
        sma = daily_close.rolling(int(p["regime_sma"])).mean().shift(1)
        sma = sma.reindex(df.index, method="ffill")

        # Regime: identisch zu TrendPocket
        macro_up = (close > wema) & (close > sma)

        # SMC-Entries: OB + Sweep (die stärksten Einzel-Muster)
        ob_l, ob_s, _, _ = detect_order_blocks(df, int(p["swing_lb"]))
        sw_l, sw_s, _, _ = detect_sweep(
            df, int(p["sweep_lb"]), float(p["min_wick_atr"]))

        # Long: SMC-Entry im Bull-Regime
        entries = macro_up & (ob_l | sw_l)
        exits = close < dema  # Trend-Invalidierung (wie TrendPocket)

        # Short: Bear-Slope-Gate + SMC-Entry
        bear = bear_confirmed(df, int(p["weekly_span"]),
                              int(p["regime_sma"]), slope_weeks=3,
                              mode="slope")
        short_entries = bear & (ob_s | sw_s)
        short_exits = close > dema

        # ATR-Trailing-Stop über die Engine (wie TrendPocket)
        return Signals(
            entries=entries.fillna(False), exits=exits.fillna(False),
            short_entries=short_entries.fillna(False),
            short_exits=short_exits.fillna(False))


class HybridSmcFvgTrend(Strategy):
    """TrendPocket-Bias + FVG-Fill-Entry + ATR-Trailing.

    Fair Value Gaps als Entry-Timing: der Markt hat eine Lücke hinterlassen
    (zu schnell gelaufen), kehrt zurück → Entry in Trendrichtung.
    Kombiniert mit dem bewährten TrendPocket-Regime-Gate.
    """
    name = "hybrid_fvg_tp"
    family = "smc"
    param_grid = {
        "daily_span": [20],
        "weekly_span": [20],
        "regime_sma": [200],
        "max_age": [40, 80],
        "sl_atr": [3.0],
        "sl_trail": [True],
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        daily_close = close.resample("D").last()
        sma = daily_close.rolling(int(p["regime_sma"])).mean().shift(1)
        sma = sma.reindex(df.index, method="ffill")

        macro_up = (close > wema) & (close > sma)

        fvg_l, fvg_s, _, _ = detect_fvg(df, int(p["max_age"]))

        entries = macro_up & fvg_l
        exits = close < dema

        bear = bear_confirmed(df, int(p["weekly_span"]),
                              int(p["regime_sma"]), slope_weeks=3,
                              mode="slope")
        short_entries = bear & fvg_s
        short_exits = close > dema

        return Signals(
            entries=entries.fillna(False), exits=exits.fillna(False),
            short_entries=short_entries.fillna(False),
            short_exits=short_exits.fillna(False))


class HybridSmcAll(Strategy):
    """TrendPocket-Bias + ALLE SMC-Muster (OB|FVG|Sweep) + Chop-Filter.

    Die maximale Kombination: jeder der 3 SMC-Entry-Typen feuert einen
    Trade, ABER nur im richtigen Regime (TrendPocket-Gates) UND nur bei
    ausreichender Trendstärke (Chop-Filter aus der Failure-Analysis).

    Hypothese: mehr Entry-Gelegenheiten (Frequenz!) bei gleichem
    Risikomanagement. Der Chop-Filter kappt die falschen Entries.
    """
    name = "hybrid_smc_all"
    family = "smc"
    param_grid = {
        "daily_span": [20],
        "weekly_span": [20],
        "regime_sma": [200],
        "swing_lb": [20],
        "sweep_lb": [20],
        "fvg_max_age": [60],
        "min_wick_atr": [0.5],
        "er_min": [0.3, 0.5],
        "sl_atr": [3.0],
        "sl_trail": [True],
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        daily_close = close.resample("D").last()
        sma = daily_close.rolling(int(p["regime_sma"])).mean().shift(1)
        sma = sma.reindex(df.index, method="ffill")

        macro_up = (close > wema) & (close > sma)

        # Alle 3 SMC-Muster
        ob_l, ob_s, _, _ = detect_order_blocks(df, int(p["swing_lb"]))
        fvg_l, fvg_s, _, _ = detect_fvg(df, int(p["fvg_max_age"]))
        sw_l, sw_s, _, _ = detect_sweep(
            df, int(p["sweep_lb"]), float(p["min_wick_atr"]))

        any_smc_long = ob_l | fvg_l | sw_l
        any_smc_short = ob_s | fvg_s | sw_s

        # Chop-Filter
        er = efficiency_ratio(close, 10).shift(1)
        trending = er >= float(p["er_min"])

        entries = macro_up & any_smc_long & trending
        exits = close < dema

        bear = bear_confirmed(df, int(p["weekly_span"]),
                              int(p["regime_sma"]), slope_weeks=3,
                              mode="slope")
        short_entries = bear & any_smc_short & trending
        short_exits = close > dema

        return Signals(
            entries=entries.fillna(False), exits=exits.fillna(False),
            short_entries=short_entries.fillna(False),
            short_exits=short_exits.fillna(False))


# ---------------------------------------------------------------------------
# "BEST-OF" — Kombination der staerksten Elemente aus ALLEN Tests
# ---------------------------------------------------------------------------
# Was funktioniert hat (aus 90d Multi-Coin + Discovery):
#   + Confluence (>=2 SMC) → 4/6 positiv, DD -0.5% (BESTER Fund)
#   + FVG allein → aktiv, XRP +24%, ETH +10.8% (aber DD zu hoch)
#   + Weekly-EMA als leichter Bias (nicht 200d Gate → das blockt alles!)
#   + Strukturelle Stops (eng, hinter OB/FVG/Docht)
#   + Chop-Filter ER ≥ 0.3 (reduziert Noise-Trades)
#
# Was NICHT funktioniert hat:
#   - 200d + Weekly-EMA Regime-Gate → 0 Trades im Baermarkt
#   - OB oder Sweep ALLEIN → zu wenig Edge
#   - Kein Chop-Filter → falsche Entries in Seitwaertsphasen
# ---------------------------------------------------------------------------

from src.strategies.indicators import atr, ema


class SmcBestOf(Strategy):
    """Best-of-Everything: leichter Bias + SMC-Entry + Chop-Filter + BE-Stop.

    Kombiniert:
    - BIAS: nur Weekly-EMA (NICHT 200d → wir haben gesehen das blockt alles)
    - ENTRY: jeder SMC-Typ (OB | FVG | Sweep), mindestens 1 Signal
    - FILTER: Efficiency Ratio >= er_min (Chop-Filter)
    - STOP: strukturell (hinter dem SMC-Level) + TP bei R:R
    - SHORTS: erlaubt unter Weekly-EMA (kein Bear-Slope-Gate noetig)
    """
    name = "smc_bestof"
    family = "smc"
    param_grid = {
        "weekly_span": [20],
        "swing_lb": [20],
        "fvg_max_age": [40, 80],
        "sweep_lb": [20],
        "min_wick_atr": [0.5],
        "rr": [2.5, 3.5],
        "er_min": [0.2, 0.4],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        bias_long = close > wema
        bias_short = close < wema

        # Alle 3 SMC-Muster
        ob_l, ob_s, ob_sl_l, ob_sl_s = detect_order_blocks(
            df, int(p["swing_lb"]))
        fvg_l, fvg_s, fvg_sl_l, fvg_sl_s = detect_fvg(
            df, int(p["fvg_max_age"]))
        sw_l, sw_s, sw_sl_l, sw_sl_s = detect_sweep(
            df, int(p["sweep_lb"]), float(p["min_wick_atr"]))

        any_long = ob_l | fvg_l | sw_l
        any_short = ob_s | fvg_s | sw_s

        # Chop-Filter
        er = efficiency_ratio(close, 10).shift(1)
        trending = er >= float(p["er_min"])

        long_e = bias_long & any_long & trending
        short_e = bias_short & any_short & trending

        # Strukturelle Stops
        sl_frac = pd.Series(np.nan, index=df.index)
        tp_frac = pd.Series(np.nan, index=df.index)
        rr = float(p["rr"])

        for sl_src in [ob_sl_l, fvg_sl_l, sw_sl_l]:
            mask = long_e & sl_src.notna() & sl_frac.isna()
            if mask.any():
                sd = ((close - sl_src) / close).clip(lower=0.003)
                sl_frac[mask] = sd[mask]
                tp_frac[mask] = (sd * rr)[mask]

        for sl_src in [ob_sl_s, fvg_sl_s, sw_sl_s]:
            mask = short_e & sl_src.notna() & sl_frac.isna()
            if mask.any():
                sd = ((sl_src - close) / close).clip(lower=0.003)
                sl_frac[mask] = sd[mask]
                tp_frac[mask] = (sd * rr)[mask]

        return Signals(
            entries=long_e.fillna(False),
            exits=(close < wema).fillna(False),
            short_entries=short_e.fillna(False),
            short_exits=(close > wema).fillna(False),
            sl_stop=sl_frac, tp_stop=tp_frac)


class SmcAdaptive(Strategy):
    """Adaptiv: trending → 1 Signal reicht, choppy → braucht Confluence.

    Die Kern-Erkenntnis: Confluence (>=2) hat den besten DD, aber zu
    wenige Trades. Einzelsignale (FVG) haben viele Trades, aber zu viel DD.

    Loesung: im Trend (hoher ER) reicht 1 SMC-Signal, im Chop braucht
    man >=2 Confluence. Das soll beides vereinen.
    """
    name = "smc_adaptive"
    family = "smc"
    param_grid = {
        "weekly_span": [20],
        "swing_lb": [20],
        "fvg_max_age": [40, 80],
        "sweep_lb": [20],
        "min_wick_atr": [0.5],
        "rr": [2.5, 3.5],
        "er_trend": [0.4],       # ab hier = Trend → 1 Signal reicht
        "er_chop": [0.2],        # darunter = Chop → braucht >=2
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        bias_long = close > wema
        bias_short = close < wema

        ob_l, ob_s, ob_sl_l, ob_sl_s = detect_order_blocks(
            df, int(p["swing_lb"]))
        fvg_l, fvg_s, fvg_sl_l, fvg_sl_s = detect_fvg(
            df, int(p["fvg_max_age"]))
        sw_l, sw_s, sw_sl_l, sw_sl_s = detect_sweep(
            df, int(p["sweep_lb"]), float(p["min_wick_atr"]))

        # Confluence-Score
        long_count = ob_l.astype(int) + fvg_l.astype(int) + sw_l.astype(int)
        short_count = ob_s.astype(int) + fvg_s.astype(int) + sw_s.astype(int)

        er = efficiency_ratio(close, 10).shift(1)
        is_trending = er >= float(p["er_trend"])
        is_chop = (er >= float(p["er_chop"])) & ~is_trending

        # Trending: 1 Signal reicht, Chop: braucht >=2
        long_e = bias_long & (
            (is_trending & (long_count >= 1)) |
            (is_chop & (long_count >= 2))
        )
        short_e = bias_short & (
            (is_trending & (short_count >= 1)) |
            (is_chop & (short_count >= 2))
        )

        # Strukturelle Stops
        sl_frac = pd.Series(np.nan, index=df.index)
        tp_frac = pd.Series(np.nan, index=df.index)
        rr = float(p["rr"])

        for sl_src in [ob_sl_l, fvg_sl_l, sw_sl_l]:
            mask = long_e & sl_src.notna() & sl_frac.isna()
            if mask.any():
                sd = ((close - sl_src) / close).clip(lower=0.003)
                sl_frac[mask] = sd[mask]
                tp_frac[mask] = (sd * rr)[mask]

        for sl_src in [ob_sl_s, fvg_sl_s, sw_sl_s]:
            mask = short_e & sl_src.notna() & sl_frac.isna()
            if mask.any():
                sd = ((sl_src - close) / close).clip(lower=0.003)
                sl_frac[mask] = sd[mask]
                tp_frac[mask] = (sd * rr)[mask]

        return Signals(
            entries=long_e.fillna(False),
            exits=(close < wema).fillna(False),
            short_entries=short_e.fillna(False),
            short_exits=(close > wema).fillna(False),
            sl_stop=sl_frac, tp_stop=tp_frac)


class SmcElite(Strategy):
    """Elite: Confluence >=2, KEIN Regime-Gate, rein strukturell.

    Warum kein Regime-Gate? Weil:
    - 200d-Gate → 0 Trades im Baermarkt (getestet, bewiesen)
    - Weekly-EMA als Exit reicht (Sicherheitsnetz)
    - Confluence >=2 IST schon der Filter (4/6 positiv im 90d-Test)

    Das ist die puristischste Variante: nur Marktstruktur, keine
    Indikatoren fuer den Entry. Shorts genauso wie Longs.
    """
    name = "smc_elite"
    family = "smc"
    param_grid = {
        "weekly_span": [20],
        "swing_lb": [15, 25],
        "fvg_max_age": [40, 80],
        "sweep_lb": [15, 25],
        "min_wick_atr": [0.3, 0.7],
        "rr": [2.5, 3.5],
        "min_signals": [2],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))

        ob_l, ob_s, ob_sl_l, ob_sl_s = detect_order_blocks(
            df, int(p["swing_lb"]))
        fvg_l, fvg_s, fvg_sl_l, fvg_sl_s = detect_fvg(
            df, int(p["fvg_max_age"]))
        sw_l, sw_s, sw_sl_l, sw_sl_s = detect_sweep(
            df, int(p["sweep_lb"]), float(p["min_wick_atr"]))

        long_count = ob_l.astype(int) + fvg_l.astype(int) + sw_l.astype(int)
        short_count = ob_s.astype(int) + fvg_s.astype(int) + sw_s.astype(int)

        min_sig = int(p["min_signals"])
        long_e = long_count >= min_sig
        short_e = short_count >= min_sig

        sl_frac = pd.Series(np.nan, index=df.index)
        tp_frac = pd.Series(np.nan, index=df.index)
        rr = float(p["rr"])

        for sl_src in [ob_sl_l, fvg_sl_l, sw_sl_l]:
            mask = long_e & sl_src.notna() & sl_frac.isna()
            if mask.any():
                sd = ((close - sl_src) / close).clip(lower=0.003)
                sl_frac[mask] = sd[mask]
                tp_frac[mask] = (sd * rr)[mask]

        for sl_src in [ob_sl_s, fvg_sl_s, sw_sl_s]:
            mask = short_e & sl_src.notna() & sl_frac.isna()
            if mask.any():
                sd = ((sl_src - close) / close).clip(lower=0.003)
                sl_frac[mask] = sd[mask]
                tp_frac[mask] = (sd * rr)[mask]

        # Weekly-EMA nur als Sicherheitsnetz-Exit, NICHT als Entry-Filter
        return Signals(
            entries=long_e.fillna(False),
            exits=(close < wema).fillna(False),
            short_entries=short_e.fillna(False),
            short_exits=(close > wema).fillna(False),
            sl_stop=sl_frac, tp_stop=tp_frac)


# ---------------------------------------------------------------------------
# FINALE STRATEGIE — eingefrorene Params, deploy-ready
# ---------------------------------------------------------------------------
# Kombiniert die staerksten Elemente aus ALLEN Tests:
#
# Von smc_adaptive (PF 2.53, hoechster):
#   → ER-basierter Regime-Switch (Trend: 1 Signal, Chop: >=2)
# Von smc_elite (Sharpe +1.42, konsistentester):
#   → Confluence-Filter als Kern-Qualitaetsgate
# Von smc_bestof (Ret +9.6%, hoechste Rendite):
#   → Alle 3 SMC-Muster (OB+FVG+Sweep) als Entry-Pool
# Von allen Tests:
#   → Weekly-EMA als leichter Bias (NICHT 200d!)
#   → Strukturelle Stops (eng, hinter SMC-Level)
#   → 8h als primaerer Timeframe
#
# EINGEFRORENE PARAMS — nicht mehr optimieren!
# ---------------------------------------------------------------------------

class SmcFinal(Strategy):
    """FINALE Strategie: Adaptive SMC-Confluence, eingefrorene Params.

    Regelwerk:
    1. BIAS: Weekly-EMA-20 → Long darueber, Short darunter
    2. REGIME: ER(10) >= 0.4 = Trend, 0.2-0.4 = Chop, <0.2 = kein Trade
    3. ENTRY (Trend): 1 SMC-Signal reicht (OB oder FVG oder Sweep)
    4. ENTRY (Chop): mindestens 2 SMC-Signale gleichzeitig (Confluence)
    5. STOP: strukturell, knapp hinter dem SMC-Level (OB/FVG/Docht)
    6. TARGET: 3.5:1 R:R (fixes Take-Profit)
    7. EXIT: Bias-Verlust (Close unter Weekly-EMA) als Sicherheitsnetz
    """
    name = "smc_final"
    family = "smc"

    # EINGEFRORENE Params — 1 Kombination, kein Grid mehr
    param_grid = {
        "weekly_span": [20],
        "swing_lb": [20],
        "fvg_max_age": [40],
        "sweep_lb": [20],
        "min_wick_atr": [0.5],
        "rr": [3.5],
        "er_trend": [0.4],
        "er_chop": [0.2],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", 20)
        bias_long = close > wema
        bias_short = close < wema

        # Alle 3 SMC-Muster erkennen
        ob_l, ob_s, ob_sl_l, ob_sl_s = detect_order_blocks(df, 20)
        fvg_l, fvg_s, fvg_sl_l, fvg_sl_s = detect_fvg(df, 40)
        sw_l, sw_s, sw_sl_l, sw_sl_s = detect_sweep(df, 20, 0.5)

        # Confluence-Score
        long_count = ob_l.astype(int) + fvg_l.astype(int) + sw_l.astype(int)
        short_count = ob_s.astype(int) + fvg_s.astype(int) + sw_s.astype(int)

        # Regime-Erkennung
        er = efficiency_ratio(close, 10).shift(1)
        is_trend = er >= 0.4
        is_chop = (er >= 0.2) & (er < 0.4)
        # ER < 0.2 = Dead Zone, kein Trade

        # Adaptiver Entry
        long_e = bias_long & (
            (is_trend & (long_count >= 1)) |
            (is_chop & (long_count >= 2))
        )
        short_e = bias_short & (
            (is_trend & (short_count >= 1)) |
            (is_chop & (short_count >= 2))
        )

        # Strukturelle Stops + R:R Target
        sl_frac = pd.Series(np.nan, index=df.index)
        tp_frac = pd.Series(np.nan, index=df.index)
        rr = 3.5

        for sl_src in [ob_sl_l, fvg_sl_l, sw_sl_l]:
            mask = long_e & sl_src.notna() & sl_frac.isna()
            if mask.any():
                sd = ((close - sl_src) / close).clip(lower=0.003)
                sl_frac[mask] = sd[mask]
                tp_frac[mask] = (sd * rr)[mask]

        for sl_src in [ob_sl_s, fvg_sl_s, sw_sl_s]:
            mask = short_e & sl_src.notna() & sl_frac.isna()
            if mask.any():
                sd = ((sl_src - close) / close).clip(lower=0.003)
                sl_frac[mask] = sd[mask]
                tp_frac[mask] = (sd * rr)[mask]

        return Signals(
            entries=long_e.fillna(False),
            exits=(close < wema).fillna(False),
            short_entries=short_e.fillna(False),
            short_exits=(close > wema).fillna(False),
            sl_stop=sl_frac, tp_stop=tp_frac)



class SmcVpoc(SmcFinal):
    """smc_final + Volume-Profile-POC-Confluence (Elias' Input).

    Zusätzliche Bedingung: Ein SMC-Setup wird NUR gehandelt, wenn der Kurs nahe
    am POC (Point of Control = Preislevel mit dem meisten Volumen) liegt — also
    an einem echten, volumen-bestätigten Support/Resistance. Ziel: Entry-Qualität
    heben (weniger Fehlsignale in strukturell irrelevanten Zonen).
    """
    name = "smc_vpoc"
    family = "smc"
    param_grid = {
        "weekly_span": [20], "swing_lb": [20], "fvg_max_age": [40], "sweep_lb": [20],
        "min_wick_atr": [0.5], "rr": [3.5], "er_trend": [0.4], "er_chop": [0.2],
        "poc_window": [120], "poc_tol": [0.02],
    }

    def signals(self, df, p):
        sig = super().signals(df, p)
        poc = volume_poc(df, int(p.get("poc_window", 120)), 24)
        near_poc = ((df["close"] - poc).abs() / df["close"] <= float(p.get("poc_tol", 0.02)))
        near_poc = near_poc.fillna(False)
        # Entries nur bei POC-Confluence; Stops/Ziele/Exits unverändert
        entries = sig.entries & near_poc
        shorts = sig.short_entries & near_poc if sig.short_entries is not None else None
        # sl/tp nur behalten, wo ein Entry bleibt
        sl = sig.sl_stop.where(entries | (shorts if shorts is not None else False))
        tp = sig.tp_stop.where(entries | (shorts if shorts is not None else False))
        return Signals(entries=entries, exits=sig.exits,
                       short_entries=shorts, short_exits=sig.short_exits,
                       sl_stop=sl, tp_stop=tp)


# ---------------------------------------------------------------------------
# ELIAS-INPUT (2026-07): Exit-Mechanik + Struktur-/Equilibrium-Filter
# ---------------------------------------------------------------------------
# Drei ISOLIERTE Varianten von smc_final. Jede aendert GENAU EINE Sache
# gegenueber smc_final, damit der Effekt sauber attribuierbar ist (A/B vs.
# smc_final). NICHT bündeln — sonst steigt die DSR-Latte ohne Zurechenbarkeit.
# ---------------------------------------------------------------------------

class SmcFinalTrail(SmcFinal):
    """smc_final, aber Exit via Trailing-Stop statt fixem 3.5R-Target.

    Adressiert Elias' #1-Beobachtung: "Trades waren im Profit, liefen durch
    zu hohe Targets in SL". Der strukturelle Stop wird nachgezogen (struct_trail),
    sichert also Gewinne im Lauf ab. no_tp=True testet reines Trailing (kein
    Fern-Target), no_tp=False = Trailing + 3.5R-Cap (was zuerst kommt).

    Entries/Stops IDENTISCH zu smc_final — nur die Exit-Mechanik aendert sich.
    """
    name = "smc_final_trail"
    family = "smc"
    param_grid = {**SmcFinal.param_grid,
                  "struct_trail": [True], "no_tp": [False, True]}
    # signals() geerbt von SmcFinal — Trailing/no_tp greifen in der Engine.


class SmcStruct(SmcFinal):
    """smc_final + Marktstruktur-Gate (Higher-High/Lower-Low).

    Adressiert Elias' Punkt: "nicht shorten bei Higher Highs, auf Bestaetigung
    der Trendwende warten". Nutzt confirmed_swings (kausale Zickzack-Struktur):
      - Long  nur im Aufwaerts-Leg (letztes Tief vor letztem Hoch)
      - Short nur im Abwaerts-Leg  (kein Short gegen eine HH-Struktur)

    Nur der Entry wird zusaetzlich gefiltert; Stops/Ziele/Exits wie smc_final.
    """
    name = "smc_struct"
    family = "smc"
    param_grid = {**SmcFinal.param_grid,
                  "swing_left": [5], "swing_right": [5]}

    def signals(self, df, p):
        sig = super().signals(df, p)
        _, _, up_leg = confirmed_swings(
            df, int(p.get("swing_left", 5)), int(p.get("swing_right", 5)))
        up_leg = up_leg.fillna(False)
        entries = sig.entries & up_leg            # Long nur mit der Struktur
        shorts = sig.short_entries & (~up_leg)    # Short nur im Abwaerts-Leg
        keep = entries | shorts
        return Signals(entries=entries, exits=sig.exits,
                       short_entries=shorts, short_exits=sig.short_exits,
                       sl_stop=sig.sl_stop.where(keep),
                       tp_stop=sig.tp_stop.where(keep))


class SmcEquilibrium(SmcFinal):
    """smc_final + Equilibrium-Filter (Premium/Discount, 0.5-Fib).

    Adressiert Elias' Punkt: Equilibrium = Mitte zwischen letztem bestaetigtem
    Swing-Hoch und -Tief. Long nur im Discount (Kurs < EQ = "billig"), Short
    nur im Premium (Kurs > EQ = "teuer"). Damit werden Longs NACH einem
    massiven Impuls (Kurs schon tief im Premium) und Shorts nach einem
    Abverkauf (tief im Discount) vermieden.

    Nur der Entry wird gefiltert; Stops/Ziele/Exits wie smc_final.
    """
    name = "smc_equilibrium"
    family = "smc"
    param_grid = {**SmcFinal.param_grid,
                  "swing_left": [5], "swing_right": [5], "eq_tol": [0.0]}

    def signals(self, df, p):
        sig = super().signals(df, p)
        sh, sl_sw, _ = confirmed_swings(
            df, int(p.get("swing_left", 5)), int(p.get("swing_right", 5)))
        eq = (sh + sl_sw) / 2.0
        tol = float(p.get("eq_tol", 0.0))
        discount = (df["close"] <= eq * (1 + tol)).fillna(False)  # billig -> Long
        premium = (df["close"] >= eq * (1 - tol)).fillna(False)   # teuer -> Short
        entries = sig.entries & discount
        shorts = sig.short_entries & premium
        keep = entries | shorts
        return Signals(entries=entries, exits=sig.exits,
                       short_entries=shorts, short_exits=sig.short_exits,
                       sl_stop=sig.sl_stop.where(keep),
                       tp_stop=sig.tp_stop.where(keep))


class SmcCombo(SmcFinal):
    """smc_final + zuschaltbare Entry-Filter (Struktur + Equilibrium).

    Ein Baustein fuer den Combo-Sweep: use_struct/use_equi als 0/1-Flags, damit
     dieselbe Klasse alle 4 Entry-Kombinationen erzeugt. Die Exit-Verbesserungen
    (BE / Teilverkauf / Trailing) kommen NICHT hier rein, sondern im managed
    Simulator (simulate_managed) — Trennung Entry-Qualitaet vs. Trade-Management.
    """
    name = "smc_combo"
    family = "smc"
    param_grid = {**SmcFinal.param_grid,
                  "swing_left": [5], "swing_right": [5], "eq_tol": [0.0],
                  "use_struct": [1], "use_equi": [1]}

    def signals(self, df, p):
        sig = super().signals(df, p)
        entries, shorts = sig.entries, sig.short_entries
        if int(p.get("use_struct", 0)):
            _, _, up_leg = confirmed_swings(
                df, int(p.get("swing_left", 5)), int(p.get("swing_right", 5)))
            up_leg = up_leg.fillna(False)
            entries = entries & up_leg
            shorts = shorts & (~up_leg)
        if int(p.get("use_equi", 0)):
            sh, sl_sw, _ = confirmed_swings(
                df, int(p.get("swing_left", 5)), int(p.get("swing_right", 5)))
            eq = (sh + sl_sw) / 2.0
            tol = float(p.get("eq_tol", 0.0))
            discount = (df["close"] <= eq * (1 + tol)).fillna(False)
            premium = (df["close"] >= eq * (1 - tol)).fillna(False)
            entries = entries & discount
            shorts = shorts & premium
        keep = entries | shorts
        return Signals(entries=entries, exits=sig.exits,
                       short_entries=shorts, short_exits=sig.short_exits,
                       sl_stop=sig.sl_stop.where(keep),
                       tp_stop=sig.tp_stop.where(keep))
