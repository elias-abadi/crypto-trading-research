"""Batch-Runner: definierte Liste von Runs am Stück, plus teilbare Summary.

Ein Batch = ein zusammengehöriger Satz Hypothesen (z.B. "Baseline über alle
Familien"). Jeder Run bleibt eine abgeschlossene Einheit; der Batch bündelt sie
nur für die Dokumentation.

    python -m src.agent.batch --batch 1
"""
import argparse
from datetime import datetime, timezone

from src.agent.run import execute_run
from src.agent.summary import write_results_doc

# Batch 1 — Baseline über alle Strategiefamilien auf dem Primary-Symbol (BTC).
# Erst wenn hier etwas überlebt, lohnt der Cross-Asset-Test (Batch 2).
BATCHES = {
    1: [
        ("Trendfolge trägt auf dem Tages-Chart (weniger Noise als intraday).", "trend", "1d", "BTCUSDT"),
        ("Trendfolge auf 4h: mehr Trades — überlebt der Edge die höhere Frequenz?", "trend", "4h", "BTCUSDT"),
        ("Mean-Reversion funktioniert intraday (1h), wo kurzfristige Übertreibungen zurücklaufen.", "meanrev", "1h", "BTCUSDT"),
        ("Donchian-Breakouts fangen die Impuls-/Trendstartphasen von Krypto.", "breakout", "4h", "BTCUSDT"),
        ("Vola-Kompression vor dem Ausbruch ist handelbar (Squeeze → Expansion).", "volatility", "4h", "BTCUSDT"),
        ("Regime-Switch (eigene Strategie) glättet Drawdown ggü. den Einzelfamilien.", "composite", "4h", "BTCUSDT"),
    ],
    # Batch 2 — Price-Action nach Elias' Edge: Golden Pocket, D/W-EMAs, Confluence.
    2: [
        ("Golden Pocket (0.5–0.667) + D/W-EMA-Trend auf 4h: Fibonacci-Retracements "
         "und Multi-TF-EMAs schlagen die reinen Indikator-Baselines.", "priceaction", "4h", "BTCUSDT"),
        ("Dieselbe Price-Action-Logik auf dem Tageschart — sauberere Swing-Struktur, "
         "weniger Noise.", "priceaction", "1d", "BTCUSDT"),
        ("Gegencheck: Donchian-Breakout (einzige Baseline-Spur) auf dem Tageschart.",
         "breakout", "1d", "BTCUSDT"),
    ],
    # Batch 3 — TF-Leiter für Price-Action + Multi-Scale-Golden-Pocket (robuster
    # Sensitivitäts-Fix). Testet, ob der Daily-Edge die Leiter runter überlebt.
    3: [
        ("Überlebt der Golden-Pocket-Edge auf 1h (mehr Trades, mehr Noise)?",
         "priceaction", "1h", "BTCUSDT"),
        ("Golden Pocket auf 8h — Kompromiss aus Struktur-Sauberkeit und Trade-Zahl.",
         "priceaction", "8h", "BTCUSDT"),
        ("Golden Pocket auf 12h — nahe am starken Daily-Signal, aber doppelt so viele Bars.",
         "priceaction", "12h", "BTCUSDT"),
    ],
    # Batch 4 — Cross-Asset-Robustheit des besten Edges (D/W-EMA-Trend + TrendPocket
    # mit Risikomanagement). Überlebt der Edge auf anderen Coins = echter Kandidat.
    4: [
        ("Überlebt der D/W-EMA-Trend-/TrendPocket-Edge auf ETH (8h)?",
         "priceaction", "8h", "ETHUSDT"),
        ("... und auf SOL (8h) — anderer Coin, andere Marktphase?",
         "priceaction", "8h", "SOLUSDT"),
    ],
    # Batch 5 — Konfirmation der optimierten Kandidaten (Regime-Gate long-only +
    # Long/Short) mit warmup-korrekter Validation.
    5: [
        ("Regime-gefilterte TrendPocket (long) und Long/Short-Version validieren.",
         "candidate", "8h", "BTCUSDT"),
    ],
    # Batch 6 — Bear-Hardening: drei Bear-Confirmation-Gate-Varianten + Multi-Asset
    # Signal-Frequenz. Nur pa_tp_bear_slope besteht formal (BTC 8h + SOL 8h).
    6: [
        ("Gehärtete Short-Logik (3 Bear-Gate-Varianten) auf BTC 8h",
         "candidate", "8h", "BTCUSDT"),
        ("Bear-Slope TrendPocket auf BTC 4h — höhere Frequenz",
         "candidate", "4h", "BTCUSDT"),
        ("Bear-Slope cross-asset ETH 8h",
         "candidate", "8h", "ETHUSDT"),
        ("Bear-Slope cross-asset SOL 8h",
         "candidate", "8h", "SOLUSDT"),
    ],
}


def run_batch(batch_id: int) -> None:
    runs = BATCHES[batch_id]
    started = datetime.now(timezone.utc).isoformat()
    print(f"=== Batch {batch_id}: {len(runs)} Runs, Start {started} ===\n")
    all_summaries = []
    for i, (hyp, family, tf, symbol) in enumerate(runs, 1):
        print(f"--- Run {i}/{len(runs)}: {family} {symbol} {tf} ---")
        summaries = execute_run(hyp, family, tf, symbol,
                                notes=f"Batch {batch_id}, Run {i}")
        all_summaries.extend(summaries)
        print()
    write_results_doc()
    print(f"=== Batch {batch_id} fertig. Ergebnis-Doku: docs/RESULTS.md ===")


def main():
    p = argparse.ArgumentParser(description="Batch von Research-Runs ausführen")
    p.add_argument("--batch", type=int, required=True, choices=sorted(BATCHES))
    args = p.parse_args()
    run_batch(args.batch)


if __name__ == "__main__":
    main()
