"""Kausale Indikatoren (kein Lookahead: nur rolling/ewm auf Vergangenheit)."""
import numpy as np
import pandas as pd


def ema(s: pd.Series, span: int) -> pd.Series:
    return s.ewm(span=span, adjust=False).mean()


def rsi(close: pd.Series, window: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / window, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / window, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    return 100 - 100 / (1 + rs)


def atr(df: pd.DataFrame, window: int = 14) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat([
        df["high"] - df["low"],
        (df["high"] - prev_close).abs(),
        (df["low"] - prev_close).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / window, adjust=False).mean()


def bollinger_z(close: pd.Series, window: int = 20) -> pd.Series:
    ma = close.rolling(window).mean()
    sd = close.rolling(window).std()
    return (close - ma) / sd


def donchian(df: pd.DataFrame, window: int) -> tuple[pd.Series, pd.Series]:
    """Prior-Bar Donchian: High/Low der letzten `window` Bars OHNE aktuelle Bar."""
    upper = df["high"].rolling(window).max().shift(1)
    lower = df["low"].rolling(window).min().shift(1)
    return upper, lower


def efficiency_ratio(close: pd.Series, window: int = 10) -> pd.Series:
    """Kaufman ER: |Netto-Bewegung| / Summe absoluter Bewegungen. ~1 = Trend, ~0 = Range."""
    change = (close - close.shift(window)).abs()
    volatility = close.diff().abs().rolling(window).sum()
    return change / volatility.replace(0, np.nan)


def vol_percentile(close: pd.Series, window: int = 20, lookback: int = 200) -> pd.Series:
    """Perzentil der realisierten Vola relativ zu den letzten `lookback` Bars."""
    vol = close.pct_change().rolling(window).std()
    return vol.rolling(lookback).rank(pct=True)


def volume_poc(df: pd.DataFrame, window: int = 120, bins: int = 24) -> pd.Series:
    """Rolling Volume Profile POC (Point of Control) — Preislevel mit dem meisten
    gehandelten Volumen im Trailing-Fenster. Starkes Support/Resistance-Level.
    Kausal: nutzt nur die letzten `window` abgeschlossenen Bars (kein aktueller).
    """
    tp = ((df["high"] + df["low"] + df["close"]) / 3).values
    vol = df["volume"].values
    n = len(df)
    poc = np.full(n, np.nan)
    for i in range(window, n):
        p = tp[i - window:i]
        v = vol[i - window:i]
        lo, hi = p.min(), p.max()
        if hi <= lo:
            continue
        idx = ((p - lo) / (hi - lo) * (bins - 1)).astype(int)
        vb = np.bincount(idx, weights=v, minlength=bins)
        b = int(vb.argmax())
        poc[i] = lo + (b + 0.5) / bins * (hi - lo)
    return pd.Series(poc, index=df.index)


def confirmed_swings(df: pd.DataFrame, left: int = 5, right: int = 5):
    """Kausale Swing-Hochs/-Tiefs (Zickzack-Struktur, Basis für Fib-Levels).

    Ein Pivot in der Mitte eines (left+right+1)-Fensters wird erst `right` Bars
    SPÄTER bestätigt — d.h. an jedem Bar t kennen wir nur Pivots, deren
    Bestätigung bereits stattgefunden hat. Kein Lookahead.

    Rückgabe (alle auf df.index ausgerichtet):
      swing_high  letzter bestätigter Swing-Hoch-Preis (ffill)
      swing_low   letzter bestätigter Swing-Tief-Preis (ffill)
      up_leg      True, wenn das letzte Tief VOR dem letzten Hoch liegt
                  (aktuelle Struktur = Aufwärts-Leg → Long-Retracement möglich)
    """
    high = df["high"].values
    low = df["low"].values
    n = len(df)
    last_sh = last_sl = np.nan
    last_sh_i = last_sl_i = -1
    out_sh = np.full(n, np.nan)
    out_sl = np.full(n, np.nan)
    out_up = np.zeros(n, dtype=bool)
    for t in range(n):
        c = t - right  # Kandidat-Pivot wird jetzt (bei t) bestätigt
        if c - left >= 0:
            if high[c] == high[c - left:t + 1].max():
                last_sh, last_sh_i = high[c], c
            if low[c] == low[c - left:t + 1].min():
                last_sl, last_sl_i = low[c], c
        out_sh[t] = last_sh
        out_sl[t] = last_sl
        out_up[t] = last_sl_i < last_sh_i
    idx = df.index
    return (pd.Series(out_sh, index=idx),
            pd.Series(out_sl, index=idx),
            pd.Series(out_up, index=idx))


def mtf_ema(df: pd.DataFrame, rule: str, span: int) -> pd.Series:
    """EMA eines höheren Timeframes, kausal auf den Basis-Chart projiziert.

    rule: Pandas-Resample-Regel ('D' = täglich, 'W' = wöchentlich).
    shift(1) sorgt dafür, dass innerhalb eines laufenden Tages/Woche nur die
    EMA des zuletzt ABGESCHLOSSENEN höheren Bars sichtbar ist (kein Lookahead).
    """
    higher = df["close"].resample(rule).last()
    e = higher.ewm(span=span, adjust=False).mean().shift(1)
    return e.reindex(df.index, method="ffill")


# ---------------------------------------------------------------------------
# Bear-Confirmation-Indikatoren (für gehärtete Short-Logik)
# ---------------------------------------------------------------------------

def weekly_ema_slope(df: pd.DataFrame, span: int = 20,
                     n_weeks: int = 3) -> pd.Series:
    """True wenn die Weekly-EMA seit >= n_weeks aufeinanderfolgenden Wochen fällt.

    Filtert kurzzeitige Dips unter die EMA, bei denen der übergeordnete Trend
    noch intakt (steigend/flach) ist. Kausal: nutzt nur abgeschlossene Wochen.
    """
    higher = df["close"].resample("W").last()
    wema = higher.ewm(span=span, adjust=False).mean()
    # shift(1): nur abgeschlossene Wochen-EMAs vergleichen
    falling = wema < wema.shift(1)
    # Mindestens n_weeks in Folge fallend
    consecutive_falling = falling.rolling(n_weeks, min_periods=n_weeks).sum() >= n_weeks
    # shift(1) für Kausalität: aktuelle Woche sieht nur den Stand der Vorwoche
    consecutive_falling = consecutive_falling.shift(1)
    return consecutive_falling.reindex(df.index, method="ffill").fillna(False)


def weekly_lower_structure(df: pd.DataFrame) -> pd.Series:
    """True wenn der Weekly-Chart Lower-High + Lower-Low zeigt (Dow-Theorie).

    Kausal: Pivot-Bestätigung über abgeschlossene Wochen. Ein neues Weekly-High
    ist bestätigt, wenn die folgende Woche ein tieferes High hat (und umgekehrt
    für Lows). Dann prüfen wir: letztes bestätigtes High < vorheriges bestätigtes
    High UND letztes bestätigtes Low < vorheriges bestätigtes Low.
    """
    weekly = df[["open", "high", "low", "close"]].resample("W").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"})
    weekly = weekly.dropna()

    n = len(weekly)
    if n < 5:
        return pd.Series(False, index=df.index)

    highs = weekly["high"].values
    lows = weekly["low"].values

    # Einfache kausale Pivot-Erkennung: ein Pivot-High bei Woche t ist
    # bestätigt bei t+1 wenn highs[t] > highs[t-1] und highs[t] > highs[t+1].
    # Analog für Pivot-Lows.
    last_ph = np.full(n, np.nan)   # letzter bestätigter Pivot-High-Preis
    prev_ph = np.full(n, np.nan)   # vorheriger Pivot-High-Preis
    last_pl = np.full(n, np.nan)
    prev_pl = np.full(n, np.nan)

    cur_ph = cur_prev_ph = np.nan
    cur_pl = cur_prev_pl = np.nan

    for t in range(2, n):
        # Pivot-High bei t-1 bestätigt bei t
        if highs[t - 1] > highs[t - 2] and highs[t - 1] > highs[t]:
            cur_prev_ph = cur_ph
            cur_ph = highs[t - 1]
        # Pivot-Low bei t-1 bestätigt bei t
        if lows[t - 1] < lows[t - 2] and lows[t - 1] < lows[t]:
            cur_prev_pl = cur_pl
            cur_pl = lows[t - 1]

        last_ph[t] = cur_ph
        prev_ph[t] = cur_prev_ph
        last_pl[t] = cur_pl
        prev_pl[t] = cur_prev_pl

    # Lower-High + Lower-Low: Dow-Theorie-Abwärtstrend
    lh = (last_ph < prev_ph) & ~np.isnan(last_ph) & ~np.isnan(prev_ph)
    ll = (last_pl < prev_pl) & ~np.isnan(last_pl) & ~np.isnan(prev_pl)
    bear_struct = pd.Series(lh & ll, index=weekly.index)
    # shift(1): aktuelle Woche sieht nur den Stand der Vorwoche
    bear_struct = bear_struct.shift(1)
    return bear_struct.reindex(df.index, method="ffill").fillna(False)


def bear_confirmed(df: pd.DataFrame, weekly_span: int = 20,
                   sma_days: int = 200, slope_weeks: int = 3,
                   mode: str = "combined") -> pd.Series:
    """Kombinations-Gate für nachhaltigen Bärenmarkt.

    mode:
        "structure" — nur Lower-High/Lower-Low auf Weekly (Variante A)
        "slope"     — nur Weekly-EMA fällt seit N Wochen + unter 200d (Variante B)
        "combined"  — beide zusammen (strengstes Gate, Variante C)

    Immer vorausgesetzt: close < Weekly-EMA UND close < 200d-SMA (Makro-Bär).
    """
    close = df["close"]
    wema = mtf_ema(df, "W", weekly_span)
    daily_close = close.resample("D").last()
    sma = daily_close.rolling(sma_days).mean().shift(1)
    sma = sma.reindex(df.index, method="ffill")

    macro_bear = (close < wema) & (close < sma)

    if mode == "structure":
        struct = weekly_lower_structure(df)
        return macro_bear & struct
    elif mode == "slope":
        slope = weekly_ema_slope(df, weekly_span, slope_weeks)
        return macro_bear & slope
    elif mode == "combined":
        struct = weekly_lower_structure(df)
        slope = weekly_ema_slope(df, weekly_span, slope_weeks)
        return macro_bear & struct & slope
    else:
        raise ValueError(f"Unknown bear_confirmed mode: {mode}")


# ---------------------------------------------------------------------------
# Smart-Money-Concepts (SMC) — strukturelle Zonen-Erkennung
# ---------------------------------------------------------------------------

def detect_order_blocks(df: pd.DataFrame, swing_lb: int = 20,
                        max_age: int = 60) -> tuple:
    """Erkennt Order-Block-Zonen (letzte Gegenkerze vor einem Struktur-Bruch).

    Bullischer OB: letzte Down-Kerze vor einem Bruch über das Swing-High
    → institutionelle Kauforders lagen dort. Wenn der Kurs in diese Zone
    zurückkehrt, ist das ein Long-Entry.

    Rückgabe: (long_entry, short_entry, sl_long, sl_short)
    - long_entry/short_entry: boolean Series, True wenn der Kurs in einen
      gültigen OB zurückkehrt
    - sl_long/sl_short: Stop-Level (Preis) am Entry-Bar, knapp hinter dem OB
    """
    high, low, close = df["high"].values, df["low"].values, df["close"].values
    op = df["open"].values
    n = len(df)
    long_e = np.zeros(n, bool)
    short_e = np.zeros(n, bool)
    sl_l = np.full(n, np.nan)
    sl_s = np.full(n, np.nan)
    prior_high = pd.Series(high).rolling(swing_lb).max().shift(1).values
    prior_low = pd.Series(low).rolling(swing_lb).min().shift(1).values

    bull_ob = None   # (lo, hi, created_i)
    bear_ob = None

    for i in range(1, n):
        # Struktur-Bruch nach oben → letzte Down-Kerze = bullischer OB
        if not np.isnan(prior_high[i]) and close[i] > prior_high[i]:
            for k in range(i - 1, max(-1, i - 10), -1):
                if close[k] < op[k]:  # Down-Kerze
                    bull_ob = (low[k], high[k], i)
                    break
        # Struktur-Bruch nach unten → letzte Up-Kerze = bärischer OB
        if not np.isnan(prior_low[i]) and close[i] < prior_low[i]:
            for k in range(i - 1, max(-1, i - 10), -1):
                if close[k] > op[k]:  # Up-Kerze
                    bear_ob = (low[k], high[k], i)
                    break

        # Rückkehr in bullischen OB → Long
        if bull_ob is not None:
            lo, hi, ci = bull_ob
            if i > ci and i - ci <= max_age and low[i] <= hi and close[i] >= lo:
                long_e[i] = True
                sl_l[i] = lo * 0.999
                bull_ob = None
            elif i - ci > max_age or close[i] < lo:
                bull_ob = None

        # Rückkehr in bärischen OB → Short
        if bear_ob is not None:
            lo, hi, ci = bear_ob
            if i > ci and i - ci <= max_age and high[i] >= lo and close[i] <= hi:
                short_e[i] = True
                sl_s[i] = hi * 1.001
                bear_ob = None
            elif i - ci > max_age or close[i] > hi:
                bear_ob = None

    idx = df.index
    return (pd.Series(long_e, idx), pd.Series(short_e, idx),
            pd.Series(sl_l, idx), pd.Series(sl_s, idx))


def detect_fvg(df: pd.DataFrame, max_age: int = 60) -> tuple:
    """Erkennt Fair Value Gaps (3-Kerzen-Imbalance) und Rückkehr-Entries.

    Bullische FVG: low[i] > high[i-2] → Lücke zwischen Kerze i-2 und i.
    Wenn der Kurs in diese Lücke zurückkehrt, ist das ein Long-Entry
    (der Markt "füllt" die Lücke).

    Rückgabe: (long_entry, short_entry, sl_long, sl_short)
    """
    high, low, close = df["high"].values, df["low"].values, df["close"].values
    n = len(df)
    long_e = np.zeros(n, bool)
    short_e = np.zeros(n, bool)
    sl_l = np.full(n, np.nan)
    sl_s = np.full(n, np.nan)

    bull = None   # (bot, top, created_i)
    bear = None

    for i in range(2, n):
        # Bullische FVG: Lücke [high[i-2], low[i]]
        if low[i] > high[i - 2]:
            bull = (high[i - 2], low[i], i)
        # Bärische FVG: Lücke [high[i], low[i-2]]
        if high[i] < low[i - 2]:
            bear = (high[i], low[i - 2], i)

        # Rückkehr in bullische FVG
        if bull is not None:
            bot, top, ci = bull
            if i > ci and i - ci <= max_age and low[i] <= top and close[i] >= bot:
                long_e[i] = True
                sl_l[i] = bot * 0.999
                bull = None
            elif i - ci > max_age or close[i] < bot:
                bull = None

        # Rückkehr in bärische FVG
        if bear is not None:
            bot, top, ci = bear
            if i > ci and i - ci <= max_age and high[i] >= bot and close[i] <= top:
                short_e[i] = True
                sl_s[i] = top * 1.001
                bear = None
            elif i - ci > max_age or close[i] > top:
                bear = None

    idx = df.index
    return (pd.Series(long_e, idx), pd.Series(short_e, idx),
            pd.Series(sl_l, idx), pd.Series(sl_s, idx))


def detect_sweep(df: pd.DataFrame, lookback: int = 20,
                 min_wick_atr: float = 0.5,
                 atr_window: int = 14) -> tuple:
    """Erkennt Liquidity Sweeps — Fake-Breakouts an Vor-Extremen.

    Sell-Side-Sweep (Long): Kurs nimmt ein Vor-Tief (Stop-Liquidität),
    schließt aber ÜBER dem Tief zurück → Reversal-Signal.

    Qualitäts-Filter: Der Docht muss mindestens `min_wick_atr` × ATR
    über das Extrem ragen (echter Sweep, nicht Noise).

    Rückgabe: (long_entry, short_entry, sl_long, sl_short)
    """
    low_s, high_s, close_s = df["low"], df["high"], df["close"]
    prior_low = low_s.rolling(lookback).min().shift(1)
    prior_high = high_s.rolling(lookback).max().shift(1)
    a = atr(df, atr_window)

    # Sell-Side gesweept + Reclaim (Long)
    swept_low = low_s < prior_low
    reclaimed_low = close_s > prior_low
    wick_quality_long = (prior_low - low_s) >= (min_wick_atr * a)
    long_entry = swept_low & reclaimed_low & wick_quality_long

    # Buy-Side gesweept + Reclaim (Short)
    swept_high = high_s > prior_high
    reclaimed_high = close_s < prior_high
    wick_quality_short = (high_s - prior_high) >= (min_wick_atr * a)
    short_entry = swept_high & reclaimed_high & wick_quality_short

    # Stops: knapp jenseits des Sweep-Dochts (SEHR eng)
    sl_long = low_s * 0.999      # knapp unter dem Sweep-Tief
    sl_short = high_s * 1.001    # knapp über dem Sweep-Hoch

    return (long_entry.fillna(False), short_entry.fillna(False),
            sl_long, sl_short)
