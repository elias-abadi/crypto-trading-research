"""Binance USDT-Perpetuals: Backfill und Laden fuer die Live-Instanz.

Warum Perps und nicht Spot: das ist, was auf einer Krypto-Prop-Firma handelbar
ist, es gibt sie fuer ~670 Coins statt fuer eine Handvoll, und das **Funding**
ist ein eigenes Signal, das nicht aus dem Preis kommt.

## Breite ist der ganze Punkt

    SR p.a. ~ IC * sqrt(Breite * Rebalances p.a.)

Mit 13 Coins (sqrt = 3,6) ist ein IC von 0,03 weder nachweisbar noch handelbar.
Mit 250 Coins (sqrt = 16) aendert sich das grundlegend. Deshalb hier das breite
Universum statt der ueblichen Handvoll Majors.

## Survivorship — die bekannte Grenze

`exchangeInfo` listet nur **heute** handelbare Perps. Delistete fehlen, und eine
freie Liste historischer Symbole gibt es nicht. Die Verzerrung wirkt bei
Querschnittsstrategien in eine bestimmte Richtung: die Verlierer-Seite ist
unterbesetzt, ein Short-Bein sieht damit besser aus als es war. Wird
dokumentiert, nicht wegdefiniert.

## Knowledge Date

Der Tagesschluss von Tag T ist erst am Folgetag handelbar. `load()` schiebt den
Index deshalb um einen Tag — derselbe Mechanismus wie im Panel, nur hier an der
Quelle.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from src.config import CACHE_DIR

FAPI = "https://fapi.binance.com"
PERP_CACHE = CACHE_DIR / "perp"
RUNLOG = PERP_CACHE / "_backfill.jsonl"


def _get(url: str, params: dict, tries: int = 4) -> list | dict | None:
    """Binance antwortet unter Last mit 418/429. Exponentiell zurueckziehen."""
    for attempt in range(tries):
        try:
            r = requests.get(url, params=params, timeout=45)
        except requests.RequestException:
            time.sleep(2 ** attempt)
            continue
        if r.status_code == 200:
            return r.json()
        if r.status_code in (418, 429):
            time.sleep(5 * (attempt + 1))
            continue
        return None
    return None


def universe(min_onboard: str = "2023-01-01") -> pd.DataFrame:
    """Aktive USDT-Perps mit Handelsbeginn vor `min_onboard`."""
    data = _get(f"{FAPI}/fapi/v1/exchangeInfo", {})
    if not data:
        raise RuntimeError("exchangeInfo nicht erreichbar")
    rows = [{"symbol": s["symbol"], "base": s["baseAsset"].upper(),
             "onboard": pd.to_datetime(s["onboardDate"], unit="ms", utc=True)}
            for s in data["symbols"]
            if s.get("quoteAsset") == "USDT" and s.get("status") == "TRADING"]
    df = pd.DataFrame(rows).sort_values("onboard").reset_index(drop=True)
    return df[df["onboard"] < pd.Timestamp(min_onboard, tz="UTC")].copy()


def _klines(symbol: str, start_ms: int) -> pd.DataFrame:
    rows, cursor = [], start_ms
    end_ms = int(pd.Timestamp.now(tz="UTC").timestamp() * 1000)
    while cursor < end_ms:
        batch = _get(f"{FAPI}/fapi/v1/klines",
                     {"symbol": symbol, "interval": "1d",
                      "startTime": cursor, "limit": 1500})
        if not batch:
            break
        rows.extend(batch)
        cursor = batch[-1][0] + 86_400_000
        if len(batch) < 1500:
            break
        time.sleep(0.12)
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows).iloc[:, :8]
    df.columns = ["open_time", "open", "high", "low", "close", "volume",
                  "close_time", "quote_volume"]
    df = df.drop(columns=["close_time"]).astype(float)
    df["open_time"] = pd.to_datetime(df["open_time"].astype("int64"), unit="ms", utc=True)
    return df.set_index("open_time").sort_index()


def _funding(symbol: str, start_ms: int) -> pd.Series:
    rows, cursor = [], start_ms
    end_ms = int(pd.Timestamp.now(tz="UTC").timestamp() * 1000)
    while cursor < end_ms:
        batch = _get(f"{FAPI}/fapi/v1/fundingRate",
                     {"symbol": symbol, "startTime": cursor, "limit": 1000})
        if not batch:
            break
        rows.extend(batch)
        cursor = int(batch[-1]["fundingTime"]) + 1
        if len(batch) < 1000:
            break
        time.sleep(0.12)
    if not rows:
        return pd.Series(dtype=float)
    df = pd.DataFrame(rows)
    ts = pd.to_datetime(df["fundingTime"].astype("int64"), unit="ms", utc=True)
    s = pd.Series(df["fundingRate"].astype(float).to_numpy(), index=ts).sort_index()
    return s.resample("1D").sum()          # drei Zahlungen taeglich -> Tagessumme


@dataclass
class BackfillResult:
    ok: list[str]
    skipped: list[str]
    failed: list[str]


def backfill(symbols: list[str], start: str = "2021-01-01",
             force: bool = False, verbose: bool = True) -> BackfillResult:
    """Je Symbol eine Parquet-Datei mit Preis, Volumen und Funding.

    Wiederaufnehmbar: vorhandene Dateien werden uebersprungen. Ein Abbruch
    mitten im Lauf kostet nichts.
    """
    PERP_CACHE.mkdir(parents=True, exist_ok=True)
    start_ms = int(pd.Timestamp(start, tz="UTC").timestamp() * 1000)
    res = BackfillResult([], [], [])

    for i, sym in enumerate(symbols, 1):
        path = PERP_CACHE / f"{sym}.parquet"
        if path.exists() and not force:
            res.skipped.append(sym)
            continue
        df = _klines(sym, start_ms)
        if df.empty or len(df) < 200:
            res.failed.append(sym)
        else:
            f = _funding(sym, start_ms)
            df["funding"] = (f.reindex(df.index).fillna(0.0) if not f.empty
                             else 0.0)
            df.to_parquet(path)
            res.ok.append(sym)
        if verbose and i % 20 == 0:
            print(f"    {i}/{len(symbols)}  neu {len(res.ok)}  "
                  f"vorhanden {len(res.skipped)}  ohne Daten {len(res.failed)}",
                  flush=True)

    with open(RUNLOG, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({
            "ts": pd.Timestamp.now(tz="UTC").isoformat(), "start": start,
            "requested": len(symbols), "new": len(res.ok),
            "cached": len(res.skipped), "failed": len(res.failed)}) + "\n")
    return res


def book_ticker() -> pd.DataFrame:
    """Aktuelle beste Bid/Ask fuer ALLE Perps in einem Aufruf.

    Der Grund, warum das hier steht: ein Paper-Ledger misst keine Slippage. Er
    rechnet mit dem eigenen Kostenmodell und bestaetigt es damit zwangslaeufig.
    Die einzige ehrliche Messung ohne echtes Geld ist der **tatsaechliche
    Spread zum Entscheidungszeitpunkt** — festgehalten, bevor bekannt ist, wie
    der Trade ausgegangen waere.

    Vorbehalt: Breakout laeuft auf Kraken-Infrastruktur, Binance-Spreads sind
    ein Naeherungswert. Fuer die Groessenordnung reicht das; wer es genau will,
    braucht ein echtes Konto.
    """
    data = _get(f"{FAPI}/fapi/v1/ticker/bookTicker", {})
    if not data:
        return pd.DataFrame()
    df = pd.DataFrame(data)
    for c in ("bidPrice", "askPrice", "bidQty", "askQty"):
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    mid = (df["bidPrice"] + df["askPrice"]) / 2
    df["mid"] = mid
    # Halber Spread in Basispunkten = einseitige Kosten bei Marktausfuehrung.
    df["half_spread_bps"] = (df["askPrice"] - df["bidPrice"]) / 2 / mid * 10_000
    return df.set_index("symbol")[["bidPrice", "askPrice", "bidQty", "askQty",
                                   "mid", "half_spread_bps"]]


def cached_symbols() -> list[str]:
    return sorted(p.stem for p in PERP_CACHE.glob("*.parquet"))


def update(symbols: list[str] | None = None, verbose: bool = True) -> dict:
    """Vorhandene Dateien bis heute fortschreiben.

    `backfill()` ueberspringt vorhandene Dateien — es ist fuer den einmaligen
    Erstaufbau da. Fuer den taeglichen Betrieb braucht es das hier: nur die
    fehlenden Bars nachladen, anhaengen, deduplizieren.

    Selbstheilend: geladen wird ab dem letzten vorhandenen Bar minus zwei Tage.
    Ein Ausfall von einer Woche schliesst sich beim naechsten Lauf von selbst,
    und der Ueberlappungsbereich deckt nachtraeglich korrigierte Bars ab.
    """
    syms = symbols or cached_symbols()
    stats = {"aktualisiert": 0, "unveraendert": 0, "fehlgeschlagen": 0,
             "neue_bars": 0}
    today = pd.Timestamp.now(tz="UTC").normalize()

    for i, sym in enumerate(syms, 1):
        path = PERP_CACHE / f"{sym}.parquet"
        if not path.exists():
            continue
        try:
            old = pd.read_parquet(path)
        except Exception:                                   # noqa: BLE001
            stats["fehlgeschlagen"] += 1
            continue
        if old.empty:
            stats["fehlgeschlagen"] += 1
            continue

        last = pd.Timestamp(old.index.max())
        if last >= today - pd.Timedelta(days=1):
            stats["unveraendert"] += 1
            continue

        start_ms = int((last - pd.Timedelta(days=2)).timestamp() * 1000)
        new = _klines(sym, start_ms)
        if new.empty:
            stats["fehlgeschlagen"] += 1
            continue
        f = _funding(sym, start_ms)
        new["funding"] = f.reindex(new.index).fillna(0.0) if not f.empty else 0.0

        # Anhaengen, dann Duplikate zugunsten der NEUEN Zeile aufloesen:
        # eine nachtraeglich korrigierte Bar soll gewinnen.
        merged = pd.concat([old, new])
        merged = merged[~merged.index.duplicated(keep="last")].sort_index()
        added = len(merged) - len(old)
        merged.to_parquet(path)
        stats["aktualisiert"] += 1
        stats["neue_bars"] += max(added, 0)

        if verbose and i % 50 == 0:
            print(f"    {i}/{len(syms)}  aktualisiert {stats['aktualisiert']}",
                  flush=True)

    with open(RUNLOG, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"ts": pd.Timestamp.now(tz="UTC").isoformat(),
                             "modus": "update", **stats}) + "\n")
    return stats


def health(max_stale_days: int = 3) -> dict:
    """Datenstand pruefen. Was der Data-Ops-Agent taeglich meldet."""
    today = pd.Timestamp.now(tz="UTC").normalize()
    stale, fresh, broken = [], 0, []
    for sym in cached_symbols():
        try:
            df = pd.read_parquet(PERP_CACHE / f"{sym}.parquet")
        except Exception:                                   # noqa: BLE001
            broken.append(sym)
            continue
        if df.empty:
            broken.append(sym)
            continue
        age = (today - pd.Timestamp(df.index.max())).days
        (stale.append((sym, age)) if age > max_stale_days else None)
        fresh += 1 if age <= max_stale_days else 0
    return {"symbole": len(cached_symbols()), "aktuell": fresh,
            "veraltet": sorted(stale, key=lambda x: -x[1])[:20],
            "n_veraltet": len(stale), "defekt": broken}


def load(symbols: list[str] | None = None, min_dollar_volume: float = 3e6,
         min_days: int = 500, shift_knowledge: bool = True,
         min_annual_vol: float = 0.20) -> dict[str, pd.DataFrame]:
    """Frames `close`, `quote_volume`, `funding`.

    `shift_knowledge=True` schiebt den Index um einen Tag: Zeile D enthaelt dann
    den Schluss von D-1, das Frame ist damit direkt PIT-lesbar. Fuer den Replay
    wird das ausgeschaltet — dort kommt der Versatz aus `effective_from` im
    Ledger, und zwei Mechanismen fuer dieselbe Verzoegerung waeren ein Bug.

    `min_dollar_volume` filtert auf handelbare Namen. Bei einem 5k-Konto ist
    das grosszuegig, aber Symbole mit 100k Tagesumsatz haben Spreads, die jedes
    Backtest-Kostenmodell zur Fiktion machen.

    `min_annual_vol` wirft gepeggte Produkte raus. USDCUSDT hat 0,81 %
    Jahresvola gegen ~80 % im Rest des Universums; jede Strategie, die mit
    1/Vola gewichtet, gibt ihm dadurch das Hundertfache an Gewicht und handelt
    am Ende ein Stablecoin-Paar. Der Filter laeuft ueber die realisierte Vola,
    nicht ueber eine Namensliste — Namen aendern sich, Peggings nicht.
    """
    syms = symbols or cached_symbols()
    close, qvol, fund = {}, {}, {}
    for sym in syms:
        path = PERP_CACHE / f"{sym}.parquet"
        if not path.exists():
            continue
        df = pd.read_parquet(path)
        if len(df) < min_days or "close" not in df:
            continue
        # Aeltere Dateien des Fund-Providers haben kein `quote_volume`.
        # `volume` ist Basis-Asset-Volumen, close * volume ist der Dollarumsatz
        # — fuer einen Liquiditaetsfilter genau genug.
        if "quote_volume" in df:
            qv = df["quote_volume"]
        elif "volume" in df:
            qv = df["close"] * df["volume"]
        else:
            continue
        if qv.tail(180).median() < min_dollar_volume:
            continue
        ann_vol = df["close"].pct_change(fill_method=None).std() * np.sqrt(365)
        if not np.isfinite(ann_vol) or ann_vol < min_annual_vol:
            continue
        close[sym] = df["close"]
        qvol[sym] = qv
        fund[sym] = df["funding"] if "funding" in df else pd.Series(0.0, index=df.index)

    out = {}
    for name, d in (("close", close), ("quote_volume", qvol), ("funding", fund)):
        if not d:
            continue
        frame = pd.DataFrame(d).sort_index()
        frame.index = frame.index.normalize()
        if shift_knowledge:
            frame.index = frame.index + pd.Timedelta(days=1)
        out[name] = frame
    return out


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--start", default="2021-01-01")
    ap.add_argument("--onboard-before", default="2023-01-01")
    ap.add_argument("--limit", type=int, default=0, help="0 = alle")
    a = ap.parse_args()

    uni = universe(a.onboard_before)
    syms = uni["symbol"].tolist()
    if a.limit:
        syms = syms[:a.limit]
    print(f"{len(syms)} Perps mit Handelsbeginn vor {a.onboard_before}", flush=True)
    r = backfill(syms, start=a.start)
    print(f"\nFertig: {len(r.ok)} neu, {len(r.skipped)} vorhanden, "
          f"{len(r.failed)} ohne Daten")
    frames = load()
    if frames:
        print(f"Nach Liquiditaetsfilter: {frames['close'].shape[1]} Symbole, "
              f"{frames['close'].shape[0]} Tage, "
              f"ab {frames['close'].index[0].date()}")
