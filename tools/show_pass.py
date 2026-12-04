"""Schnelle Kandidaten-Übersicht: was hat die Validation bestanden?"""
import sqlite3

from src.config import DB_PATH

conn = sqlite3.connect(DB_PATH)
rows = list(conn.execute(
    "SELECT strategy_name, symbol, timeframe, "
    "round(total_return,3), round(sharpe,2), round(deflated_sharpe,3), "
    "wins, losses, round(rr,2), round(profit_factor,2), status "
    "FROM runs ORDER BY total_return DESC LIMIT 8"))
print("Top 8 nach Rendite (Strategie, Markt, Rendite, Sharpe, DSR, W/L, CRV, PF, Status):")
for r in rows:
    print(r)
n_pass = conn.execute(
    "SELECT COUNT(*) FROM runs WHERE status='passed_validation'").fetchone()[0]
n_total = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
n_trials = conn.execute("SELECT COUNT(*) FROM trials").fetchone()[0]
print(f"\nPASS: {n_pass} / {n_total} Runs | Trials gesamt (DSR-Basis): {n_trials}")
conn.close()
