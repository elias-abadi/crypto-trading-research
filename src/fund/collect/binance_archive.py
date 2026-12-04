"""Backfill aus dem Binance-Archiv (data.binance.vision).

## Korrektur einer frueheren Annahme

Ich bin davon ausgegangen, dass Open Interest, Positionierung und
Orderbuchtiefe nur 30 Tage rueckwirkend verfuegbar sind — das gilt fuer die
REST-Endpunkte, aber Binance veroeffentlicht Tagesarchive:

    metrics    ab 2020-09, 5-Minuten-Raster, 823 USDT-Perps
               Open Interest, Top-Trader-Long/Short, Taker-Volumen-Ratio
    bookDepth  ab 2023-01, ~3-Sekunden-Raster, 10 Preisbaender
               kumuliertes Volumen je Band, Bid- und Ask-Seite getrennt

Das sind knapp sechs Jahre Mikrostrukturdaten mit voller Breite — sofort
testbar statt in sechs Monaten.

## Rohdaten werden nicht behalten

200 Symbole x 6 Jahre bookDepth waeren ~90 GB. Deshalb wird beim Herunterladen
sofort auf Tagesmerkmale verdichtet und das Rohmaterial verworfen. Was bleibt,
sind wenige MB — und die Verdichtung ist reproduzierbar, weil das Archiv nicht
verschwindet.

Was aggregiert wird, ist bewusst nicht nur der Mittelwert: die Streuung
INNERHALB des Tages ist eigenstaendige Information. Ein Tag mit stabilem
Open Interest und einer mit heftigem Auf und Ab sind nicht dasselbe, auch wenn
der Tagesschluss gleich ist.

## Wiederaufnahme

Jede (Symbol, Datum)-Kombination wird nach Erfolg vermerkt. Ein abgebrochener
Lauf setzt fort, statt von vorn zu beginnen. Fehlende Tage (Symbol existierte
noch nicht) werden als "leer" markiert und nicht erneut versucht.
"""
from __future__ import annotations

import io
import json
import re
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

from src.config import ROOT

BASE = "https://data.binance.vision/"
S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
STORE = ROOT / "data" / "archive"
LEGACY_LEDGER = STORE / "_ledger.json"


def ledger_path(dataset: str):
    """Ein Ledger JE Datensatz.

    Frueher teilten sich alle Datensaetze eine Datei — mit zwei parallel
    laufenden Backfills ueberschrieben sie gegenseitig ihren Fortschritt: jeder
    Prozess laedt beim Start eine Kopie und schreibt sie beim Flush komplett
    zurueck, inklusive des veralteten Eintrags des anderen. Die Daten selbst
    blieben heil (getrennte Parquet-Dateien), aber die Wiederaufnahme-
    Information ging verloren.
    """
    return STORE / f"_ledger_{dataset}.json"

DATASETS = {
    "metrics": {"prefix": "data/futures/um/daily/metrics",
                "start": date(2020, 9, 1), "tcol": "create_time"},
    "bookDepth": {"prefix": "data/futures/um/daily/bookDepth",
                  "start": date(2023, 1, 1), "tcol": "timestamp"},
}


def _ledger(dataset: str) -> set[str]:
    path = ledger_path(dataset)
    if path.exists():
        return set(json.loads(path.read_text(encoding="utf-8")))
    # Uebernahme aus der alten gemeinsamen Datei, falls vorhanden
    if LEGACY_LEDGER.exists():
        old = json.loads(LEGACY_LEDGER.read_text(encoding="utf-8"))
        return set(old.get(dataset, []))
    return set()


def _save_ledger(dataset: str, done: set[str]) -> None:
    STORE.mkdir(parents=True, exist_ok=True)
    tmp = ledger_path(dataset).with_suffix(".tmp")
    tmp.write_text(json.dumps(sorted(done)), encoding="utf-8")
    tmp.replace(ledger_path(dataset))      # atomar, kein halb geschriebenes Ledger


def top_by_volume(n: int = 150) -> list[str]:
    """USDT-Perps nach aktuellem 24h-Umsatz.

    Wichtig statt alphabetischer Sortierung: die ersten Symbole im Alphabet sind
    Neulistings wie 1000000BOBUSDT, die es historisch gar nicht gab. Ein Backfill
    darauf laedt tausende 404er.
    """
    r = requests.get("https://fapi.binance.com/fapi/v1/ticker/24hr", timeout=40)
    r.raise_for_status()
    df = pd.DataFrame(r.json())
    df = df[df["symbol"].str.endswith("USDT")].copy()
    df["q"] = pd.to_numeric(df["quoteVolume"], errors="coerce")
    return df.nlargest(n, "q")["symbol"].tolist()


def archive_symbols(dataset: str = "metrics") -> list[str]:
    """USDT-Perps mit Archiv."""
    prefix = DATASETS[dataset]["prefix"] + "/"
    out, token = [], None
    while True:
        params = {"delimiter": "/", "prefix": prefix}
        if token:
            params["marker"] = token
        r = requests.get(S3, params=params, timeout=60)
        pre = re.findall(r"<Prefix>(.*?)</Prefix>", r.text)
        syms = [p.rstrip("/").split("/")[-1] for p in pre if p.endswith("/")]
        out += [s for s in syms if s.endswith("USDT")]
        if "<IsTruncated>true</IsTruncated>" in r.text and syms:
            token = prefix + syms[-1] + "/"
        else:
            break
    return sorted(set(out))


def _agg_metrics(df: pd.DataFrame) -> dict:
    """5-Minuten-Raster -> Tagesmerkmale."""
    oi = pd.to_numeric(df["sum_open_interest_value"], errors="coerce").dropna()
    if oi.empty:
        return {}
    tt = pd.to_numeric(df.get("sum_toptrader_long_short_ratio"), errors="coerce")
    tc = pd.to_numeric(df.get("count_toptrader_long_short_ratio"), errors="coerce")
    ac = pd.to_numeric(df.get("count_long_short_ratio"), errors="coerce")
    tk = pd.to_numeric(df.get("sum_taker_long_short_vol_ratio"), errors="coerce")
    return {
        "oi_usd_close": float(oi.iloc[-1]), "oi_usd_mean": float(oi.mean()),
        # Intraday-Schwankung des Open Interest: misst Positionsumschlag,
        # den der Tagesschluss allein nicht zeigt.
        "oi_intraday_range": float((oi.max() - oi.min()) / oi.mean())
        if oi.mean() else 0.0,
        "oi_change_intraday": float(oi.iloc[-1] / oi.iloc[0] - 1)
        if oi.iloc[0] else 0.0,
        "tt_pos_ratio_mean": float(tt.mean()) if tt is not None else None,
        "tt_acc_ratio_mean": float(tc.mean()) if tc is not None else None,
        "acc_ratio_mean": float(ac.mean()) if ac is not None else None,
        "taker_ratio_mean": float(tk.mean()) if tk is not None else None,
        "taker_ratio_std": float(tk.std()) if tk is not None else None,
        "n_obs": int(len(df)),
    }


def _agg_depth(df: pd.DataFrame) -> dict:
    """~3-Sekunden-Raster -> Tagesmerkmale je Preisband.

    percentage < 0 = Bid-Seite, > 0 = Ask-Seite.
    """
    df = df.copy()
    df["notional"] = pd.to_numeric(df["notional"], errors="coerce")
    df["percentage"] = pd.to_numeric(df["percentage"], errors="coerce")
    out: dict = {"n_obs": int(len(df))}
    for band in (1, 2, 3, 5):
        bid = df.loc[df["percentage"] == -band, "notional"]
        ask = df.loc[df["percentage"] == band, "notional"]
        if bid.empty or ask.empty:
            continue
        b, a = float(bid.mean()), float(ask.mean())
        out[f"bid_usd_{band}pct"] = b
        out[f"ask_usd_{band}pct"] = a
        out[f"imbalance_{band}pct"] = (b - a) / (b + a) if (b + a) else 0.0
        # Schwankung der Tiefe ueber den Tag: Liquiditaet, die kommt und geht,
        # ist etwas anderes als dauerhaft duenne Buecher.
        out[f"depth_vol_{band}pct"] = (float(bid.std() + ask.std()) / (b + a)
                                       if (b + a) else 0.0)
    return out


def _fetch_one(dataset: str, symbol: str, day: date) -> tuple[str, dict | None]:
    spec = DATASETS[dataset]
    key = f"{spec['prefix']}/{symbol}/{symbol}-{dataset}-{day}.zip"
    tag = f"{symbol}|{day}"
    try:
        r = requests.get(BASE + key, timeout=90)
        if r.status_code == 404:
            return tag, None
        if r.status_code != 200:
            return tag, None
        z = zipfile.ZipFile(io.BytesIO(r.content))
        df = pd.read_csv(z.open(z.namelist()[0]))
        if df.empty:
            return tag, None
        rec = _agg_metrics(df) if dataset == "metrics" else _agg_depth(df)
        if not rec:
            return tag, None
        rec.update({"symbol": symbol, "date": pd.Timestamp(day, tz="UTC")})
        return tag, rec
    except Exception:  # noqa: BLE001 - einzelner Tag darf den Lauf nicht kippen
        return tag, None


def backfill(dataset: str = "metrics", symbols: list[str] | None = None,
             start: date | None = None, end: date | None = None,
             workers: int = 10, flush_every: int = 2000) -> None:
    spec = DATASETS[dataset]
    start = start or spec["start"]
    end = end or (date.today() - timedelta(days=1))
    symbols = symbols or archive_symbols(dataset)[:200]

    done = _ledger(dataset)
    jobs = []
    for sym in symbols:
        d = start
        while d <= end:
            if f"{sym}|{d}" not in done:
                jobs.append((sym, d))
            d += timedelta(days=1)
    print(f"{dataset}: {len(symbols)} Symbole, {len(jobs):,} offene Tage "
          f"({len(done):,} bereits erledigt)")
    if not jobs:
        return

    out_dir = STORE / dataset
    out_dir.mkdir(parents=True, exist_ok=True)
    buffer, new_done, n_ok = [], [], 0

    def flush():
        nonlocal buffer
        if buffer:
            df = pd.DataFrame(buffer)
            for month, chunk in df.groupby(df["date"].dt.strftime("%Y-%m")):
                path = out_dir / f"{month}.parquet"
                if path.exists():
                    chunk = pd.concat([pd.read_parquet(path), chunk],
                                      ignore_index=True)
                chunk.drop_duplicates(subset=["symbol", "date"], keep="last") \
                     .sort_values(["date", "symbol"]).to_parquet(path, index=False)
            buffer = []
        _save_ledger(dataset, done | set(new_done))

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futures = {ex.submit(_fetch_one, dataset, s, d): (s, d) for s, d in jobs}
        for i, fut in enumerate(as_completed(futures), 1):
            tag, rec = fut.result()
            new_done.append(tag)
            if rec:
                buffer.append(rec)
                n_ok += 1
            if i % flush_every == 0:
                flush()
                print(f"    {i:,}/{len(jobs):,} geprueft, {n_ok:,} mit Daten")
    flush()
    print(f"  fertig: {n_ok:,} Tage mit Daten von {len(jobs):,} geprueften")


def status() -> pd.DataFrame:
    rows = []
    if not STORE.exists():
        return pd.DataFrame()
    for d in sorted(p for p in STORE.iterdir() if p.is_dir()):
        files = sorted(d.glob("*.parquet"))
        if not files:
            continue
        n, syms, lo, hi = 0, set(), None, None
        for f in files:
            df = pd.read_parquet(f)
            n += len(df)
            syms |= set(df["symbol"].unique())
            lo = df["date"].min() if lo is None else min(lo, df["date"].min())
            hi = df["date"].max() if hi is None else max(hi, df["date"].max())
        rows.append({"datensatz": d.name, "zeilen": n, "symbole": len(syms),
                     "von": str(lo)[:10], "bis": str(hi)[:10],
                     "MB": round(sum(f.stat().st_size for f in files) / 1e6, 1)})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dataset", default="metrics", choices=list(DATASETS))
    ap.add_argument("--symbols", type=int, default=150)
    ap.add_argument("--from", dest="start", default=None)
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    if a.status:
        df = status()
        print(df.to_string(index=False) if not df.empty else "Noch nichts geladen.")
    else:
        available = set(archive_symbols(a.dataset))
        syms = [s for s in top_by_volume(a.symbols * 2) if s in available][:a.symbols]
        st = pd.Timestamp(a.start).date() if a.start else None
        backfill(a.dataset, syms, start=st, workers=a.workers)
