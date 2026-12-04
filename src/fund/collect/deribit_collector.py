"""Sammler fuer Deribit-Optionsdaten.

## Was hier moeglich ist und was nicht

DVOL (Deribits Volatilitaetsindex, das Krypto-Pendant zum VIX) hat Historie:
~1000 Tage fuer BTC und ETH, per Paginierung mehr. Aber Breite 1-2 bei 2.7
Jahren — als Alpha-Signal nicht nachweisbar (Sharpe 1.2 ergaebe t=1.97).
Verwendbar ist es als RISIKO-OVERLAY: dafuer muss es nicht eigenstaendig
signifikant sein, es muss nur das Exposure in Stressphasen senken.

Die Optionsoberflaeche (866 BTC-Instrumente, 12 Laufzeiten) gibt es dagegen
NUR aktuell. Kein Archiv, nirgends. Wer sie will, muss sammeln — der Payoff
liegt Monate entfernt, aber er beginnt erst, wenn man anfaengt.

## Was aus der Oberflaeche verdichtet wird

Nicht 866 Zeilen taeglich, sondern die Kennzahlen, die Information tragen:

    atm_iv_{tenor}   implizite Vola am Geld je Laufzeit -> Terminstruktur
    skew_25d         Put-IV minus Call-IV bei ~25 Delta. Der klassische
                     Crash-Indikator: teure Puts heissen Absicherungsbedarf.
    term_slope       kurze gegen lange IV. Invertiert = akuter Stress.
    pc_oi_ratio      Put/Call im offenen Interesse -> Positionierung
    total_oi         Groesse des Optionsmarktes insgesamt
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import requests

from src.config import ROOT

API = "https://www.deribit.com/api/v2/public/"
STORE = ROOT / "data" / "collected"
CURRENCIES = ("BTC", "ETH")


def _get(endpoint: str, params: dict) -> dict | None:
    try:
        r = requests.get(API + endpoint, params=params, timeout=40)
        if r.status_code != 200:
            return None
        return r.json().get("result")
    except Exception:  # noqa: BLE001
        return None


def _append(dataset: str, df: pd.DataFrame, key: list[str]) -> int:
    if df is None or df.empty:
        return 0
    d = STORE / dataset
    d.mkdir(parents=True, exist_ok=True)
    written = 0
    for month, chunk in df.groupby(df["ts"].dt.strftime("%Y-%m")):
        path = d / f"{month}.parquet"
        before = 0
        if path.exists():
            old = pd.read_parquet(path)
            before = len(old)
            chunk = pd.concat([old, chunk], ignore_index=True)
        chunk.drop_duplicates(subset=key, keep="last").sort_values(key) \
             .to_parquet(path, index=False)
        written += len(chunk.drop_duplicates(subset=key)) - before
    return written


def fetch_dvol(currency: str, days: int = 2000) -> pd.DataFrame:
    """DVOL-Historie. Der Endpunkt deckelt bei ~1000 Zeilen, daher stueckweise."""
    end = int(time.time() * 1000)
    frames = []
    for _ in range(max(days // 900, 1) + 1):
        start = end - 900 * 86_400_000
        res = _get("get_volatility_index_data", {
            "currency": currency, "start_timestamp": start,
            "end_timestamp": end, "resolution": "1D"})
        if not res or not res.get("data"):
            break
        df = pd.DataFrame(res["data"], columns=["ms", "open", "high", "low", "close"])
        frames.append(df)
        oldest = int(df["ms"].min())
        if oldest >= end:
            break
        end = oldest - 86_400_000
        time.sleep(0.2)
    if not frames:
        return pd.DataFrame()
    out = pd.concat(frames, ignore_index=True).drop_duplicates("ms")
    out["ts"] = pd.to_datetime(out["ms"], unit="ms", utc=True).dt.normalize()
    out["currency"] = currency
    return out[["ts", "currency", "open", "high", "low", "close"]].sort_values("ts")


def surface_features(currency: str) -> dict | None:
    """Optionsoberflaeche -> wenige Kennzahlen."""
    res = _get("get_book_summary_by_currency", {"currency": currency, "kind": "option"})
    if not res:
        return None
    df = pd.DataFrame(res)
    parts = df["instrument_name"].str.split("-", expand=True)
    if parts.shape[1] < 4:
        return None
    df["expiry"] = pd.to_datetime(parts[1], format="%d%b%y", errors="coerce", utc=True)
    df["strike"] = pd.to_numeric(parts[2], errors="coerce")
    df["cp"] = parts[3]
    df["iv"] = pd.to_numeric(df.get("mark_iv"), errors="coerce")
    df["oi"] = pd.to_numeric(df.get("open_interest"), errors="coerce")
    df = df.dropna(subset=["expiry", "strike", "iv"])
    if df.empty:
        return None

    spot = _get("get_index_price", {"index_name": f"{currency.lower()}_usd"})
    spot = spot.get("index_price") if spot else None
    if not spot:
        return None

    now = pd.Timestamp.now(tz="UTC")
    df["dte"] = (df["expiry"] - now).dt.total_seconds() / 86400
    df = df[df["dte"] > 0]
    df["moneyness"] = df["strike"] / spot

    rec = {"ts": now.floor("min"), "currency": currency, "spot": float(spot),
           "total_oi": float(df["oi"].sum()),
           "pc_oi_ratio": float(df[df.cp == "P"]["oi"].sum()
                                / max(df[df.cp == "C"]["oi"].sum(), 1e-9)),
           "n_instruments": int(len(df))}

    for lo, hi, tag in ((0, 10, "7d"), (20, 40, "30d"), (75, 120, "90d")):
        w = df[(df["dte"] >= lo) & (df["dte"] <= hi)]
        if w.empty:
            continue
        atm = w[(w["moneyness"] > 0.95) & (w["moneyness"] < 1.05)]
        if not atm.empty:
            rec[f"atm_iv_{tag}"] = float(atm["iv"].mean())
        # 25-Delta-Skew naeherungsweise ueber Moneyness: Puts ~0.9, Calls ~1.1
        puts = w[(w.cp == "P") & (w["moneyness"] > 0.85) & (w["moneyness"] < 0.95)]
        calls = w[(w.cp == "C") & (w["moneyness"] > 1.05) & (w["moneyness"] < 1.15)]
        if not puts.empty and not calls.empty:
            rec[f"skew_25d_{tag}"] = float(puts["iv"].mean() - calls["iv"].mean())
    if "atm_iv_7d" in rec and "atm_iv_90d" in rec:
        rec["term_slope"] = rec["atm_iv_7d"] - rec["atm_iv_90d"]
    return rec


def run(dvol_days: int = 2000) -> dict:
    STORE.mkdir(parents=True, exist_ok=True)
    written: dict[str, int] = {}
    for cur in CURRENCIES:
        d = fetch_dvol(cur, dvol_days)
        if not d.empty:
            written[f"dvol_{cur}"] = _append("dvol", d, ["ts", "currency"])
        rec = surface_features(cur)
        if rec:
            written[f"surface_{cur}"] = _append(
                "option_surface", pd.DataFrame([rec]), ["ts", "currency"])
        time.sleep(0.3)
    print("Deribit gesammelt:")
    for k, v in sorted(written.items()):
        print(f"    {k:<18}{v:>8,} Zeilen")
    return written


if __name__ == "__main__":
    run()
