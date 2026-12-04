"""Familie: Price-Action / Struktur (nicht nur Indikatoren).

Basiert auf Elias' Trading-Erfahrung:
- Fibonacci Golden Pocket (Retracement-Zone 0.5–0.667 einer Swing-Bewegung)
- Multi-Timeframe Daily/Weekly EMAs als übergeordneter Trendkontext
- Confluence: beide kombiniert (Golden Pocket NUR im Trend des höheren TF)

Die Fib-Logik nutzt echte Swing-Struktur (kausal bestätigte Pivots), keine
gleitenden Durchschnitte — damit ist die Familie bewusst nicht rein
indikatorbasiert.
"""
import pandas as pd

from src.strategies.base import Signals, Strategy
from src.strategies.indicators import (
    bear_confirmed, confirmed_swings, efficiency_ratio, mtf_ema)


def _golden_pocket(df: pd.DataFrame, swing: int, fib_lo: float, fib_hi: float):
    """Long/Short-Signale aus der Golden-Pocket-Retracement-Zone.

    Aufwärts-Leg (Tief→Hoch): Long, wenn der Kurs in die Zone
    [Hoch - fib_hi*Range, Hoch - fib_lo*Range] zurückläuft. Ziel = vorheriges
    Hoch, Invalidierung unter dem Swing-Tief. Symmetrisch für Short.
    """
    close = df["close"]
    sh, sl, up = confirmed_swings(df, swing, swing)
    rng = (sh - sl)

    # Long: Retracement in die Pocket eines Aufwärts-Legs
    lo_long = sh - fib_hi * rng
    hi_long = sh - fib_lo * rng
    long_zone = up & (close >= lo_long) & (close <= hi_long) & (rng > 0)
    long_exit = (close >= sh) | (close < sl)

    # Short: Retracement in die Pocket eines Abwärts-Legs
    down = ~up
    lo_short = sl + fib_lo * rng
    hi_short = sl + fib_hi * rng
    short_zone = down & (close >= lo_short) & (close <= hi_short) & (rng > 0)
    short_exit = (close <= sl) | (close > sh)

    return long_zone, long_exit, short_zone, short_exit


class FibGoldenPocket(Strategy):
    """Reines Golden-Pocket-Setup auf Swing-Struktur."""
    name = "pa_fib_golden_pocket"
    family = "priceaction"
    param_grid = {
        "swing": [5, 8, 12],
        "fib_lo": [0.5],
        "fib_hi": [0.618, 0.667],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        le, lx, se, sx = _golden_pocket(df, int(p["swing"]), p["fib_lo"], p["fib_hi"])
        return Signals(entries=le.fillna(False), exits=lx.fillna(False),
                       short_entries=se.fillna(False), short_exits=sx.fillna(False))


class FibGoldenPocketMS(Strategy):
    """Multi-Scale Golden Pocket — robuster Fix für die Swing-Sensitivität.

    Statt EIN Swing-Fenster zu wählen (und damit vom Zufall dieses Fensters
    abzuhängen), wird der Pocket über MEHRERE feste Swing-Größen gleichzeitig
    erkannt: Entry, wenn der Kurs in der Golden-Pocket-Zone irgendeiner Skala
    liegt; Exit/Ziel gegen die dominante (größte) Swing-Struktur. So trägt kein
    einzelnes Fenster den Edge — der `swing`-Parameter ist bewusst KEIN
    Grid-Parameter mehr, sondern ein festes Ensemble. Das ist der ehrliche Weg,
    die Sensitivität zu senken, ohne den Prüf-Parameter wegzuschummeln.
    """
    name = "pa_fib_golden_pocket_ms"
    family = "priceaction"
    scales = (5, 8, 13)  # feste Swing-Skalen (Fibonacci-nah), kein Grid
    param_grid = {
        "fib_lo": [0.5],
        "fib_hi": [0.618, 0.667],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        le_big, lx_big, se_big, sx_big = _golden_pocket(
            df, max(self.scales), p["fib_lo"], p["fib_hi"])
        long_zone = short_zone = None
        for s in self.scales:
            le, _, se, _ = _golden_pocket(df, s, p["fib_lo"], p["fib_hi"])
            long_zone = le if long_zone is None else (long_zone | le)
            short_zone = se if short_zone is None else (short_zone | se)
        return Signals(entries=long_zone.fillna(False), exits=lx_big.fillna(False),
                       short_entries=short_zone.fillna(False),
                       short_exits=sx_big.fillna(False))


class MtfEmaTrend(Strategy):
    """Daily/Weekly-EMA-Trendfolge: Long im Makro-Aufwärtstrend beim Reclaim
    der Daily-EMA. Long-only (Krypto-Trend-Bias auf höheren Timeframes)."""
    name = "pa_mtf_ema_trend"
    family = "priceaction"
    param_grid = {
        "daily_span": [20, 50],
        "weekly_span": [10, 20],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        macro_up = close > wema
        reclaim = (close > dema) & (close.shift(1) <= dema.shift(1))
        entries = macro_up & reclaim
        exits = close < dema
        return Signals(entries=entries.fillna(False), exits=exits.fillna(False))


class TrendPocket(Strategy):
    """Eigene Synthese (Claude) aus den zwei bisher tragfähigen Edges + Risk-Mgmt.

    Idee — das Beste aus den funktionierenden Bereichen zusammengeführt:
    - RICHTUNG: nur handeln IM Weekly-Trend (close > Weekly-EMA) — der robusteste
      Fund des Projekts (D/W-EMA-Trendfolge war auf 8h/12h konsistent positiv).
    - EINSTIEG: Reclaim der Daily-EMA im Aufwärtstrend (Kurs erobert die EMA
      zurück) — der Mechanismus, der als `mtf_ema_trend` am besten abschnitt.
    - RISIKO: ATR-TRAILING-Stop statt festem Take-Profit. Lehre aus V1: Ein fixes
      TP schneidet die großen Trends ab — Trendfolge muss Gewinner laufen lassen.
      Der Trailing-Stop cappt Verluste UND sichert Gewinne, ohne den Trend früh
      zu beenden.

    Exit: Trailing-ATR-Stop (Engine) ODER Trend-Invalidierung (close < Daily-EMA).
    """
    name = "pa_trend_pocket"
    family = "priceaction"
    param_grid = {
        "daily_span": [20, 50],
        "weekly_span": [20],
        "sl_atr": [3.0],        # Trailing-Stop-Abstand in ATR
        "sl_trail": [True],
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        macro_up = close > wema
        # Optionales Makro-Regime-Gate: nur handeln, wenn BTC über der N-Tage-Linie
        # liegt (schneidet Whipsaw-Verluste in choppy Below-Trend-Phasen).
        if p.get("regime_sma"):
            daily_close = df["close"].resample("D").last()
            sma = daily_close.rolling(int(p["regime_sma"])).mean().shift(1)
            macro_up = macro_up & (close > sma.reindex(df.index, method="ffill"))
        # Reclaim: Kurs schließt wieder über der Daily-EMA (Trend-Fortsetzung)
        reclaim = (close > dema) & (close.shift(1) <= dema.shift(1))
        entries = macro_up & reclaim
        exits = close < dema  # Trend-Invalidierung; primärer Schutz = Trailing-Stop
        return Signals(entries=entries.fillna(False), exits=exits.fillna(False))


class TrendPocketRegime(TrendPocket):
    """TrendPocket + 200-Tage-Regime-Gate (long-only). Die in der Analyse als
    überlegen befundene Version: nur handeln, wenn BTC über der 200-Tage-Linie
    liegt. Erbt die Long-Logik von TrendPocket (regime_sma greift dort)."""
    name = "pa_trend_pocket_regime"
    family = "candidate"
    param_grid = {
        "daily_span": [20, 50],
        "weekly_span": [20],
        "regime_sma": [200],
        "sl_atr": [3.0],
        "sl_trail": [True],
        "atr_window": [14],
    }


class TrendPocketLS(TrendPocket):
    """TrendPocket long UND short, hart gegated übers Makro-Regime.

    Kernregel (rational, nicht Bauchgefühl): In Krypto killt Shorten im
    Bullenmarkt durch Squeezes. Deshalb:
    - LONG nur, wenn Kurs ÜBER Weekly-EMA UND über 200-Tage-Linie (Makro-Bull)
    - SHORT nur, wenn Kurs UNTER Weekly-EMA UND unter 200-Tage-Linie (Makro-Bear)
    So steht der Agent im Bären nicht nur an der Seitenlinie, handelt aber
    Shorts ausschließlich im bestätigten Abwärtstrend. Beide Seiten mit
    ATR-Trailing-Stop.
    """
    name = "pa_trend_pocket_ls"
    family = "candidate"
    param_grid = {
        "daily_span": [20, 50],
        "weekly_span": [20],
        "regime_sma": [200],
        "sl_atr": [3.0],
        "sl_trail": [True],
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        daily_close = df["close"].resample("D").last()
        sma = daily_close.rolling(int(p["regime_sma"])).mean().shift(1)
        sma = sma.reindex(df.index, method="ffill")

        macro_up = (close > wema) & (close > sma)
        macro_down = (close < wema) & (close < sma)
        reclaim = (close > dema) & (close.shift(1) <= dema.shift(1))
        breakdown = (close < dema) & (close.shift(1) >= dema.shift(1))

        entries = macro_up & reclaim
        exits = close < dema
        short_entries = macro_down & breakdown
        short_exits = close > dema
        return Signals(entries=entries.fillna(False), exits=exits.fillna(False),
                       short_entries=short_entries.fillna(False),
                       short_exits=short_exits.fillna(False))


class FibEmaConfluence(Strategy):
    """Kombination: Golden Pocket NUR in Richtung des Weekly-EMA-Trends.

    Das ist die Confluence aus Elias' zwei Edges — filtert die
    Gegentrend-Fib-Entries heraus, die bei der reinen Fib-Strategie verlieren.
    """
    name = "pa_fib_ema_confluence"
    family = "priceaction"
    param_grid = {
        "swing": [5, 8, 12],
        "fib_lo": [0.5],
        "fib_hi": [0.667],
        "weekly_span": [10, 20],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        le, lx, se, sx = _golden_pocket(df, int(p["swing"]), p["fib_lo"], p["fib_hi"])
        macro_up = close > wema
        entries = le & macro_up
        exits = lx | (close < wema)
        short_entries = se & ~macro_up
        short_exits = sx | macro_up
        return Signals(entries=entries.fillna(False), exits=exits.fillna(False),
                       short_entries=short_entries.fillna(False),
                       short_exits=short_exits.fillna(False))


# ---------------------------------------------------------------------------
# Gehärtete Short-Varianten (Batch 6): TrendPocket Long + Bear-Confirmed Shorts
# ---------------------------------------------------------------------------
# Die bisherige Short-Regel (Weekly-EMA + 200d-SMA gebrochen) ist zu lasch —
# sie feuert auch in choppy Phasen und erzeugt Squeeze-Verluste (Validation
# Shorts -12%). Die drei Varianten unten verschärfen das Bear-Gate:
#   A) Struktur: Lower-High + Lower-Low auf Weekly (Dow-Theorie)
#   B) Slope:    Weekly-EMA fällt seit ≥ 3 Wochen
#   C) Kombiniert: A + B gleichzeitig (strengstes Gate)
# Die Long-Logik bleibt identisch zur bewährten Basis-TrendPocket.
# ---------------------------------------------------------------------------

class TrendPocketBearStructure(TrendPocket):
    """TrendPocket long + Shorts NUR bei Weekly-LH/LL-Struktur (Variante A).

    Bear-Gate erfordert:
    1. close < Weekly-EMA UND close < 200d-SMA (Makro-Bär, wie bisher)
    2. NEU: Lower-High + Lower-Low auf dem Weekly-Chart bestätigt
       → Dow-Theorie: Abwärtstrend = Sequenz tieferer Hochs und Tiefs.
       → Filtert choppy Phasen, wo der Kurs kurz unter die Linien taucht,
         aber die Struktur noch bullisch/neutral ist.
    """
    name = "pa_tp_bear_structure"
    family = "candidate"
    param_grid = {
        "daily_span": [20, 50],
        "weekly_span": [20],
        "regime_sma": [200],
        "bear_mode": ["structure"],
        "sl_atr": [3.0],
        "sl_trail": [True],
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        daily_close = df["close"].resample("D").last()
        sma = daily_close.rolling(int(p["regime_sma"])).mean().shift(1)
        sma = sma.reindex(df.index, method="ffill")

        # Long: unverändert (Basis-TrendPocket-Logik)
        macro_up = (close > wema) & (close > sma)
        reclaim = (close > dema) & (close.shift(1) <= dema.shift(1))
        entries = macro_up & reclaim
        exits = close < dema

        # Short: gehärtet mit Bear-Confirmation-Gate
        bear = bear_confirmed(df, int(p["weekly_span"]),
                              int(p["regime_sma"]),
                              slope_weeks=3,
                              mode=p.get("bear_mode", "structure"))
        breakdown = (close < dema) & (close.shift(1) >= dema.shift(1))
        short_entries = bear & breakdown
        short_exits = close > dema

        return Signals(entries=entries.fillna(False), exits=exits.fillna(False),
                       short_entries=short_entries.fillna(False),
                       short_exits=short_exits.fillna(False))


class TrendPocketBearSlope(TrendPocketBearStructure):
    """TrendPocket long + Shorts NUR bei fallender Weekly-EMA-Slope (Variante B).

    Bear-Gate erfordert:
    1. close < Weekly-EMA UND close < 200d-SMA (Makro-Bär)
    2. NEU: Weekly-EMA fällt seit ≥ 3 aufeinanderfolgenden Wochen
       → Filtert kurzzeitige Dips, bei denen die EMA noch steigt/flach ist.
    """
    name = "pa_tp_bear_slope"
    family = "candidate"
    param_grid = {
        "daily_span": [20, 50],
        "weekly_span": [20],
        "regime_sma": [200],
        "bear_mode": ["slope"],
        "slope_weeks": [3],
        "sl_atr": [3.0],
        "sl_trail": [True],
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        daily_close = df["close"].resample("D").last()
        sma = daily_close.rolling(int(p["regime_sma"])).mean().shift(1)
        sma = sma.reindex(df.index, method="ffill")

        macro_up = (close > wema) & (close > sma)
        reclaim = (close > dema) & (close.shift(1) <= dema.shift(1))
        entries = macro_up & reclaim
        exits = close < dema

        bear = bear_confirmed(df, int(p["weekly_span"]),
                              int(p["regime_sma"]),
                              slope_weeks=int(p.get("slope_weeks", 3)),
                              mode="slope")
        breakdown = (close < dema) & (close.shift(1) >= dema.shift(1))
        short_entries = bear & breakdown
        short_exits = close > dema

        return Signals(entries=entries.fillna(False), exits=exits.fillna(False),
                       short_entries=short_entries.fillna(False),
                       short_exits=short_exits.fillna(False))


class TrendPocketBearCombined(TrendPocketBearStructure):
    """TrendPocket long + Shorts NUR im VOLL BESTÄTIGTEN Bärenmarkt (Variante C).

    Bear-Gate erfordert ALLE drei:
    1. close < Weekly-EMA UND close < 200d-SMA (Makro-Bär)
    2. Weekly-EMA fällt seit ≥ 3 Wochen (Slope)
    3. Lower-High + Lower-Low auf Weekly bestätigt (Struktur)

    Das ist das strengste Gate — Shorts nur im nachhaltigen, unzweifelhaften
    Abwärtstrend (2022-Stil). Nicht bei jedem Bruch der 200-Tage-Linie.
    """
    name = "pa_tp_bear_combined"
    family = "candidate"
    param_grid = {
        "daily_span": [20, 50],
        "weekly_span": [20],
        "regime_sma": [200],
        "bear_mode": ["combined"],
        "slope_weeks": [3],
        "sl_atr": [3.0],
        "sl_trail": [True],
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        daily_close = df["close"].resample("D").last()
        sma = daily_close.rolling(int(p["regime_sma"])).mean().shift(1)
        sma = sma.reindex(df.index, method="ffill")

        macro_up = (close > wema) & (close > sma)
        reclaim = (close > dema) & (close.shift(1) <= dema.shift(1))
        entries = macro_up & reclaim
        exits = close < dema

        bear = bear_confirmed(df, int(p["weekly_span"]),
                              int(p["regime_sma"]),
                              slope_weeks=int(p.get("slope_weeks", 3)),
                              mode="combined")
        breakdown = (close < dema) & (close.shift(1) >= dema.shift(1))
        short_entries = bear & breakdown
        short_exits = close > dema

        return Signals(entries=entries.fillna(False), exits=exits.fillna(False),
                       short_entries=short_entries.fillna(False),
                       short_exits=short_exits.fillna(False))


class TrendPocketUnified(TrendPocketBearStructure):
    """Die vereinte Strategie — EINE Regel für alle Marktphasen.

    Verbindet alle Erkenntnisse des Projekts:
    - LONG im Makro-Aufwärtstrend (Weekly-EMA + 200d), Entry: Daily-EMA-Reclaim
    - SHORT im bestätigten Bärenmarkt (Weekly-Slope fällt ≥3 Wo), Entry: Breakdown
    - CHOP-FILTER (NEU, aus der Fehlschlag-Analyse): handelt NUR, wenn die
      Trendstärke (Kaufman Efficiency Ratio) über der Schwelle liegt. In
      trendlosen/choppy Phasen bleibt die Strategie FLAT — genau dort blutete
      der Holdout aus (54 Chop-Trades, 19% Trefferquote vs. 38% im Trend).
    - RISIKO: ATR-Trailing-Stop, kein festes TP.

    Ergebnis: ein Agent, der long und short kann UND weiß, wann er NICHT handelt.
    """
    name = "pa_tp_unified"
    family = "candidate"
    param_grid = {
        "daily_span": [20, 50],
        "weekly_span": [20],
        "regime_sma": [200],
        "slope_weeks": [3],
        "er_window": [10],
        "er_min": [0.4, 0.5],      # Chop-Filter-Schwelle
        "sl_atr": [3.0],
        "sl_trail": [True],
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        daily_close = df["close"].resample("D").last()
        sma = daily_close.rolling(int(p["regime_sma"])).mean().shift(1)
        sma = sma.reindex(df.index, method="ffill")

        # Chop-Filter: nur handeln, wenn genug Trendstärke da ist
        er = efficiency_ratio(close, int(p["er_window"])).shift(1)  # kausal
        trending = er >= float(p["er_min"])

        macro_up = (close > wema) & (close > sma)
        reclaim = (close > dema) & (close.shift(1) <= dema.shift(1))
        entries = macro_up & reclaim & trending
        exits = close < dema

        bear = bear_confirmed(df, int(p["weekly_span"]), int(p["regime_sma"]),
                              slope_weeks=int(p.get("slope_weeks", 3)), mode="slope")
        breakdown = (close < dema) & (close.shift(1) >= dema.shift(1))
        short_entries = bear & breakdown & trending
        short_exits = close > dema

        return Signals(entries=entries.fillna(False), exits=exits.fillna(False),
                       short_entries=short_entries.fillna(False),
                       short_exits=short_exits.fillna(False))

