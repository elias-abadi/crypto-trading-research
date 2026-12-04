"""Verwaiste Artefakt-Ordner entfernen (nicht mehr in der DB) + PASS-Run finden."""
import shutil
import sqlite3

from src.config import ARTIFACT_DIR, DB_PATH

conn = sqlite3.connect(DB_PATH)
ids = {r[0] for r in conn.execute("SELECT run_id FROM runs")}
removed = 0
for d in ARTIFACT_DIR.iterdir():
    if d.is_dir() and d.name.split("_")[-1] not in ids:
        shutil.rmtree(d)
        removed += 1
print("verwaiste Ordner entfernt:", removed)

for run_id, ts in conn.execute(
        "SELECT run_id, timestamp FROM runs WHERE status='passed_validation'"):
    print("PASS-Artefakt:", f"runs/artifacts/{ts[:10]}_{run_id}/report.md")
conn.close()
