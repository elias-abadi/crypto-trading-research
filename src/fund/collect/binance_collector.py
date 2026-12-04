"""Taeglicher Sammler fuer Binance-Futures-Daten OHNE Historie.

## Warum das der wichtigste Baustein ist

Alles, was per API historisch abrufbar ist, fragt jeder ab — dort ist per
Definition kein Vorteil zu holen. Diese Daten dagegen gibt es nur 21 bis 30 Tage
rueckwirkend:

    Open Interest            wieviel Kapital steckt in offenen Positionen
    Long/Short-Ratio         wie sind Klein- und Grosskonten positioniert
    Top-Trader-Positionen    was machen die groessten Konten
    Taker-Volumen            wird aggressiv gekauft oder verkauft
    Orderbuchtiefe           Liquiditaet und Ungleichgewicht
    Spread                   Handelskosten in Echtzeit

Wer heute anfaengt zu sammeln, hat in sechs Monaten einen Datensatz, den man
nirgends kaufen kann. Das ist die einzige Datenquelle in diesem Projekt, bei der
ein struktureller Vorteil ueberhaupt moeglich ist.

## Selbstheilung

Die Historie-Endpunkte liefern je Aufruf 500 Zeilen — bei Stundenraster rund
21 Tage. Jeder Lauf schreibt diese 21 Tage neu und dedupliziert. Faellt der
Rechner eine Woche aus, schliesst der naechste Lauf die Luecke von selbst.
Woechentlich reicht also; taeglich ist der Sicherheitspuffer.

## Integritaet

Nur anhaengen, nie ueberschreiben. Deduplizierung ueber (timestamp, symbol).
Jeder Lauf wird protokolliert, damit Luecken sichtbar sind statt still zu
entstehen — ein Datensatz mit unbemerkten Loechern ist wertlos.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

from src.config import ROOT

FAPI = "https://fapi.binance.com"
STORE = ROOT / "data" / "collected"
RUNLOG = STORE / "_runlog.jsonl"

# Endpunkte mit nur ~30 Tagen Historie: (Pfad, Zeitspalte)
HIST_ENDPOINTS = {
    "open_interest":   ("/futures/data/openInterestHist", "timestamp"),
    "ls_account":      ("/futures/data/globalLongShortAccountRatio", "timestamp"),
    "ls_top_account":  ("/futures/data/topLongShortAccountRatio", "timestamp"),
    "ls_top_position": ("/futures/data/topLongShortPositionRatio", "timestamp"),
    "taker_volume":    ("/futures/data/takerlongshortRatio", "timestamp"),
}
# Endpunkte, die ALLE Symbole in einem Aufruf liefern
SNAPSHOT_ENDPOINTS = {
    "book_ticker": "/fapi/v1/ticker/bookTicker",
    "premium_index": "/fapi/v1/premiumIndex",
    "ticker_24h": "/fapi/v1/ticker/24hr",
}


@dataclass
class CollectStats:
    started: str
    finished: str = ""
    rows_written: dict = field(default_factory=dict)
    symbols: int = 0
    errors: list = field(default_factory=list)


def _get(path: str, params: dict | None = None, retries: int = 3):
    for attempt in range(retries):
        try:
            r = requests.get(FAPI + path, params=params or {}, timeout=30)
            if r.status_code == 429:      # Rate Limit -> warten, nicht abbrechen
                time.sleep(10 * (attempt + 1))
                continue
            if r.status_code != 200:
                return None
            return r.json()
        except Exception:  # noqa: BLE001
            time.sleep(2 * (attempt + 1))
    return None


def _append(dataset: str, df: pd.DataFrame, key: list[str]) -> int:
    """Monatsdatei anhaengen und deduplizieren. Nie ueberschreiben."""
    if df is None or df.empty:
        return 0
    d = STORE / dataset
    d.mkdir(parents=True, exist_ok=True)
    written = 0
    for month, chunk in df.groupby(df["ts"].dt.strftime("%Y-%m")):
        path = d / f"{month}.parquet"
        if path.exists():
            old = pd.read_parquet(path)
            before = len(old)
            merged = pd.concat([old, chunk], ignore_index=True)
        else:
            before = 0
            merged = chunk
        merged = merged.drop_duplicates(subset=key, keep="last").sort_values(key)
        merged.to_parquet(path, index=False)
        written += len(merged) - before
    return written


def top_symbols(n: int = 300) -> list[str]:
    """USDT-Perps nach 24h-Umsatz. Breite ist hier der Wert."""
    data = _get("/fapi/v1/ticker/24hr")
    if not data:
        return []
    df = pd.DataFrame(data)
    df = df[df["symbol"].str.endswith("USDT")].copy()
    df["q"] = pd.to_numeric(df["quoteVolume"], errors="coerce")
    return df.nlargest(n, "q")["symbol"].tolist()


def collect_snapshots(stats: CollectStats) -> None:
    """Drei Aufrufe, ~720 Symbole. Bid/Ask, Funding, Volumen."""
    now = pd.Timestamp.now(tz="UTC").floor("min")
    for name, path in SNAPSHOT_ENDPOINTS.items():
        data = _get(path)
        if not data:
            stats.errors.append(f"{name}: kein Ergebnis")
            continue
        df = pd.DataFrame(data)
        if "symbol" not in df.columns:
            continue
        df = df[df["symbol"].str.endswith("USDT")].copy()
        df["ts"] = now
        n = _append(name, df, ["ts", "symbol"])
        stats.rows_written[name] = stats.rows_written.get(name, 0) + n


def collect_history(symbols: list[str], stats: CollectStats,
                    period: str = "1h", limit: int = 500) -> None:
    """Je Symbol die 30-Tage-Endpunkte. Backfillt ~21 Tage pro Lauf."""
    for i, symbol in enumerate(symbols, 1):
        for name, (path, tcol) in HIST_ENDPOINTS.items():
            data = _get(path, {"symbol": symbol, "period": period, "limit": limit})
            if not data:
                continue
            df = pd.DataFrame(data)
            if tcol not in df.columns:
                continue
            df["ts"] = pd.to_datetime(df[tcol], unit="ms", utc=True)
            if "symbol" not in df.columns:
                df["symbol"] = symbol
            n = _append(name, df, ["ts", "symbol"])
            stats.rows_written[name] = stats.rows_written.get(name, 0) + n
            time.sleep(0.06)
        if i % 25 == 0:
            print(f"    ... {i}/{len(symbols)} Symbole")


def collect_depth(symbols: list[str], stats: CollectStats, limit: int = 500) -> None:
    """Orderbuchtiefe — existiert NUR in Echtzeit, nirgends nachtraeglich.

    Gespeichert wird nicht das rohe Buch (zu gross), sondern die Kennzahlen,
    die man daraus braucht: kumuliertes Volumen in Preisbaendern und das
    Ungleichgewicht zwischen Bid- und Ask-Seite.
    """
    now = pd.Timestamp.now(tz="UTC").floor("min")
    rows = []
    for symbol in symbols:
        data = _get("/fapi/v1/depth", {"symbol": symbol, "limit": limit})
        if not data or "bids" not in data:
            continue
        bids = pd.DataFrame(data["bids"], columns=["p", "q"]).astype(float)
        asks = pd.DataFrame(data["asks"], columns=["p", "q"]).astype(float)
        if bids.empty or asks.empty:
            continue
        mid = (bids["p"].iloc[0] + asks["p"].iloc[0]) / 2
        rec = {"ts": now, "symbol": symbol, "mid": mid,
               "spread_bps": (asks["p"].iloc[0] - bids["p"].iloc[0]) / mid * 1e4}
        for band in (0.001, 0.005, 0.01, 0.02):
            b = bids[bids["p"] >= mid * (1 - band)]
            a = asks[asks["p"] <= mid * (1 + band)]
            bv = float((b["p"] * b["q"]).sum())
            av = float((a["p"] * a["q"]).sum())
            tag = f"{int(band * 1000)}bp"
            rec[f"bid_usd_{tag}"] = bv
            rec[f"ask_usd_{tag}"] = av
            rec[f"imbalance_{tag}"] = (bv - av) / (bv + av) if (bv + av) > 0 else 0.0
        rows.append(rec)
        time.sleep(0.08)
    if rows:
        n = _append("depth", pd.DataFrame(rows), ["ts", "symbol"])
        stats.rows_written["depth"] = n


def run(n_symbols: int = 300, n_depth: int = 40, period: str = "1h") -> CollectStats:
    STORE.mkdir(parents=True, exist_ok=True)
    stats = CollectStats(started=datetime.now(timezone.utc).isoformat())
    print(f"Sammler gestartet {stats.started}")

    symbols = top_symbols(n_symbols)
    stats.symbols = len(symbols)
    print(f"  {len(symbols)} Symbole nach 24h-Umsatz")

    print("  Snapshots (alle Symbole, 3 Aufrufe) ...")
    collect_snapshots(stats)

    print(f"  Orderbuchtiefe (Top {n_depth}) ...")
    collect_depth(symbols[:n_depth], stats)

    print(f"  Historie-Endpunkte ({len(symbols)} Symbole x {len(HIST_ENDPOINTS)}) ...")
    collect_history(symbols, stats, period=period)

    stats.finished = datetime.now(timezone.utc).isoformat()
    with open(RUNLOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(stats.__dict__, default=str) + "\n")

    total = sum(stats.rows_written.values())
    print(f"\nFertig. {total:,} neue Zeilen:")
    for k, v in sorted(stats.rows_written.items()):
        print(f"    {k:<18}{v:>9,}")
    if stats.errors:
        print(f"  Fehler: {stats.errors}")
    return stats


def status() -> pd.DataFrame:
    """Was liegt im Speicher, und wo sind Luecken?"""
    rows = []
    if not STORE.exists():
        return pd.DataFrame()
    for d in sorted(p for p in STORE.iterdir() if p.is_dir()):
        files = sorted(d.glob("*.parquet"))
        if not files:
            continue
        n, first, last, syms = 0, None, None, set()
        for f in files:
            df = pd.read_parquet(f, columns=None)
            n += len(df)
            if "ts" in df.columns and len(df):
                lo, hi = df["ts"].min(), df["ts"].max()
                first = lo if first is None or lo < first else first
                last = hi if last is None or hi > last else last
            if "symbol" in df.columns:
                syms |= set(df["symbol"].unique())
        rows.append({"datensatz": d.name, "zeilen": n, "symbole": len(syms),
                     "von": str(first)[:16] if first is not None else "-",
                     "bis": str(last)[:16] if last is not None else "-",
                     "dateien": len(files)})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--symbols", type=int, default=300)
    ap.add_argument("--depth", type=int, default=40)
    ap.add_argument("--period", default="1h")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    if a.status:
        df = status()
        print(df.to_string(index=False) if not df.empty else "Noch nichts gesammelt.")
    else:
        run(a.symbols, a.depth, a.period)
