import pandas as pd
import numpy as np

# Konstanten
RISK = 0.0025  # 0,25% Risiko/Trade
LEV = 1.0  # Hebel
COST = 0.001  # Transaktionskosten
ACCOUNT = 100000.0  # Kontostand
P = {
    'lookback_1m': 21,  # ~1 Monat
    'lookback_3m': 63,  # ~3 Monate
    'lookback_6m': 126,  # ~6 Monate
    'weight_1m': 1.0,
    'weight_3m': 1.0,
    'weight_6m': 1.0,
    'rebalance_frequency': 'weekly'
}
WATCHLIST = ["BTCUSDT", "ETHUSDT"]

def signals(df, P):
    # Berechne Momentum-Scores
    momentum_scores = {}
    for symbol in WATCHLIST:
        closes = df['close']
        current_price = closes.iloc[-1]
        
        # 1-Monats-Rendite
        if len(closes) >= P['lookback_1m']:
            past_price = closes.iloc[-P['lookback_1m']]
            returns_1m = (current_price - past_price) / past_price
        else:
            returns_1m = 0
        
        # 3-Monats-Rendite
        if len(closes) >= P['lookback_3m']:
            past_price = closes.iloc[-P['lookback_3m']]
            returns_3m = (current_price - past_price) / past_price
        else:
            returns_3m = 0
        
        # 6-Monats-Rendite
        if len(closes) >= P['lookback_6m']:
            past_price = closes.iloc[-P['lookback_6m']]
            returns_6m = (current_price - past_price) / past_price
        else:
            returns_6m = 0
        
        # Gewichteter Momentum-Score
        momentum_score = (
            returns_1m * P['weight_1m'] +
            returns_3m * P['weight_3m'] +
            returns_6m * P['weight_6m']
        )
        
        momentum_scores[symbol] = momentum_score
    
    # Finde den Symbol mit dem höchsten Momentum-Score
    best_symbol = max(momentum_scores, key=momentum_scores.get)
    best_score = momentum_scores[best_symbol]
    
    # Erstelle Signale
    long_e = pd.Series(False, index=df.index)
    short_e = pd.Series(False, index=df.index)
    slst = pd.Series(np.nan, index=df.index)
    tpst = pd.Series(np.nan, index=df.index)
    ewma = pd.Series(np.nan, index=df.index)
    
    # Setze Signale für den besten Symbol
    long_e.iloc[-1] = True
    slst.iloc[-1] = 0.02  # 2% Stop-Loss
    tpst.iloc[-1] = 0.05  # 5% Take-Profit
    
    return long_e, short_e, slst, tpst, ewma