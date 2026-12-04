"""Schneller Überblick über alle Runs: python -m src.agent.report"""
import pandas as pd

from src.logdb import runlog


def main():
    conn = runlog.connect()
    df = pd.read_sql("SELECT timestamp, strategy_name, symbol, timeframe, "
                     "sharpe, max_drawdown, n_trades, deflated_sharpe, "
                     "val_sharpe, status, rejection_reason FROM runs "
                     "ORDER BY timestamp DESC", conn)
    n_trials = runlog.total_trials(conn)
    conn.close()
    if df.empty:
        print("Noch keine Runs geloggt.")
        return
    pd.set_option("display.width", 200)
    print(df.to_string(index=False))
    print(f"\nRuns gesamt: {len(df)} | Trials gesamt (DSR-Basis): {n_trials} | "
          f"passed_validation: {(df['status'] == 'passed_validation').sum()}")


if __name__ == "__main__":
    main()
