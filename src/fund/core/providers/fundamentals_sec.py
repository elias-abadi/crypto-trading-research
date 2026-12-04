"""Provider: Fundamentaldaten aus SEC EDGAR (XBRL companyfacts).

## Warum diese Quelle

Jeder Datenpunkt traegt sein `filed`-Datum — den Tag, an dem der Wert oeffentlich
wurde (Lag typisch ~34 Tage nach Quartalsende). Damit ist echtes Point-in-Time
moeglich, ohne Lags zu schaetzen. Das ist der Grund, warum der ganze Fund auf
US-Aktien aufsetzt: fuer andere Maerkte gibt es kein kostenloses Aequivalent.

## Zwei Arten von Fakten

XBRL unterscheidet:

  * **instant** (nur `end`)          — Bilanzposten: Assets, Equity, Schulden
  * **duration** (`start` + `end`)   — Stromgroessen: Umsatz, Gewinn

Stromgroessen werden zu TTM summiert (letzte vier Quartale), sonst vergleicht man
ein Quartal mit einem Geschaeftsjahr. Quartalswerte erkennt man an der Dauer
(60–120 Tage), Jahreswerte an 300–400 Tagen.

## Tag-Heterogenitaet

Firmen melden dieselbe Groesse unter verschiedenen Tags und wechseln ueber die
Zeit — AAPL nutzt `Revenues` bis 2018, danach
`RevenueFromContractWithCustomerExcludingAssessedTax`. Deshalb je Kennzahl eine
Prioritaetsliste; der erste Tag mit Daten gewinnt, bei Luecken wird ergaenzt.

## Survivorship Bias

`company_tickers.json` listet nur HEUTE gelistete Firmen. Ein Backtest darauf
testet nur Ueberlebende. Das ist die groesste bekannte Schwaeche dieses Providers
und wird nicht versteckt: `build_universe()` markiert die Quelle der Liste, und
die Auswertung weist den Bias getrennt aus. Die ETF-Ebene ist davon nicht
betroffen und bleibt das primaere Ergebnis.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pandas as pd
import requests

from src.config import ROOT
from src.fund.core.panel import Asset
from src.fund.core.provider import (Provider, ProviderError, ProviderSpec,
                                    register_provider)

SEC_TICKERS = "https://www.sec.gov/files/company_tickers.json"
SEC_FACTS = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
HEADERS = {"User-Agent": os.environ.get("SEC_USER_AGENT", "TradingStrategyResearch research@example.com")}
RAW_DIR = ROOT / "data" / "sec"
RATE_SLEEP = 0.12          # SEC erlaubt 10 req/s

# Kennzahl -> Tags in absteigender Prioritaet.
TAGS: dict[str, list[str]] = {
    "revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax",
                "Revenues", "SalesRevenueNet",
                "RevenueFromContractWithCustomerIncludingAssessedTax"],
    "net_income": ["NetIncomeLoss", "ProfitLoss"],
    "gross_profit": ["GrossProfit"],
    "operating_income": ["OperatingIncomeLoss"],
    "assets": ["Assets"],
    "liabilities": ["Liabilities"],
    "equity": ["StockholdersEquity",
               "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue",
             "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "lt_debt": ["LongTermDebtNoncurrent", "LongTermDebt"],
}
FLOW = {"revenue", "net_income", "gross_profit", "operating_income"}
SHARE_TAGS = ["CommonStockSharesOutstanding",
              "WeightedAverageNumberOfDilutedSharesOutstanding",
              "WeightedAverageNumberOfSharesOutstandingBasic"]


def _utc(x) -> pd.Timestamp:
    return pd.Timestamp(x, tz="UTC")


def download_facts(cik: int, force: bool = False) -> dict | None:
    """companyfacts holen und roh cachen (JSON, ~1-5 MB je Firma)."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path = RAW_DIR / f"CIK{cik:010d}.json"
    if path.exists() and not force:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - kaputter Cache -> neu laden
            pass
    try:
        r = requests.get(SEC_FACTS.format(cik=cik), headers=HEADERS, timeout=30)
        if r.status_code != 200:
            return None
        data = r.json()
        path.write_text(json.dumps(data), encoding="utf-8")
        time.sleep(RATE_SLEEP)
        return data
    except Exception:  # noqa: BLE001
        return None


def _facts_for(facts: dict, tags: list[str], unit_hint: str = "USD") -> list[dict]:
    """Erster Tag mit Daten gewinnt; weitere ergaenzen nur fehlende Perioden."""
    gaap = facts.get("facts", {}).get("us-gaap", {})
    rows: list[dict] = []
    seen: set[tuple] = set()
    for tag in tags:
        node = gaap.get(tag)
        if not node:
            continue
        units = node.get("units", {})
        unit = unit_hint if unit_hint in units else next(iter(units), None)
        if unit is None:
            continue
        for entry in units[unit]:
            key = (entry.get("start"), entry.get("end"))
            if key in seen:
                continue
            seen.add(key)
            rows.append(entry)
    return rows


def _series_from_facts(rows: list[dict], is_flow: bool) -> pd.Series:
    """Fakten -> Zeitreihe, indiziert nach `filed` (= knowledge_date)."""
    if not rows:
        return pd.Series(dtype=float)

    if not is_flow:
        # Bilanzposten: letzter gemeldeter Stand je Einreichung.
        recs = [(_utc(r["filed"]), float(r["val"])) for r in rows
                if r.get("val") is not None and "start" not in r]
        if not recs:
            return pd.Series(dtype=float)
        s = pd.Series(dict(sorted(recs)))
        return s[~s.index.duplicated(keep="last")].sort_index()

    # Stromgroessen: nur Quartale behalten und zu TTM aufsummieren.
    quarters: dict[pd.Timestamp, tuple[pd.Timestamp, float]] = {}
    for r in rows:
        if r.get("val") is None or "start" not in r:
            continue
        start, end = _utc(r["start"]), _utc(r["end"])
        days = (end - start).days
        if not (60 <= days <= 120):        # nur echte Quartale
            continue
        prev = quarters.get(end)
        filed = _utc(r["filed"])
        # Frueheste Einreichung gewinnt: sie war zuerst bekannt.
        if prev is None or filed < prev[0]:
            quarters[end] = (filed, float(r["val"]))

    if len(quarters) < 4:
        return pd.Series(dtype=float)

    ends = sorted(quarters)
    out: dict[pd.Timestamp, float] = {}
    for i in range(3, len(ends)):
        window = ends[i - 3:i + 1]
        # TTM ist erst bekannt, wenn das LETZTE der vier Quartale eingereicht ist.
        known_at = max(quarters[e][0] for e in window)
        out[known_at] = sum(quarters[e][1] for e in window)
    s = pd.Series(out).sort_index()
    return s[~s.index.duplicated(keep="last")]


def _shares_series(facts: dict) -> pd.Series:
    gaap = facts.get("facts", {}).get("us-gaap", {})
    dei = facts.get("facts", {}).get("dei", {})
    rows: list[tuple[pd.Timestamp, float]] = []
    for tag in SHARE_TAGS:
        node = gaap.get(tag)
        if not node:
            continue
        for unit, entries in node.get("units", {}).items():
            if "shares" not in unit.lower():
                continue
            rows += [(_utc(e["filed"]), float(e["val"])) for e in entries
                     if e.get("val")]
    node = dei.get("EntityCommonStockSharesOutstanding")
    if node:
        for entries in node.get("units", {}).values():
            rows += [(_utc(e["filed"]), float(e["val"])) for e in entries
                     if e.get("val")]
    if not rows:
        return pd.Series(dtype=float)
    s = pd.Series(dict(sorted(rows)))
    return s[~s.index.duplicated(keep="last")].sort_index()


def load_sec_tickers() -> pd.DataFrame:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path = RAW_DIR / "company_tickers.json"
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
    else:
        r = requests.get(SEC_TICKERS, headers=HEADERS, timeout=30)
        r.raise_for_status()
        data = r.json()
        path.write_text(json.dumps(data), encoding="utf-8")
    df = pd.DataFrame(data.values())
    return df.rename(columns={"cik_str": "cik", "title": "name"})


def build_equity_universe(max_names: int = 1000) -> list[Asset]:
    """Aktien-Universum aus der SEC-Tickerliste.

    ACHTUNG Survivorship: die Liste enthaelt nur heute gelistete Firmen. Die
    Reihenfolge der Datei entspricht grob der Marktkapitalisierung, deshalb ist
    `head(max_names)` eine brauchbare Naeherung fuer 'grosse Namen'.
    """
    df = load_sec_tickers().head(max_names)
    return [Asset(asset_id=f"EQ:{r.ticker}", ticker=r.ticker, asset_class="equity",
                  name=r.name, cik=str(r.cik)) for r in df.itertuples()]


@register_provider
class SecFundamentalsProvider(Provider):
    spec = ProviderSpec(
        name="fundamentals",
        provides=("revenue", "net_income", "gross_profit", "operating_income",
                  "assets_bs", "liabilities", "equity_bs", "cash", "lt_debt",
                  "shares"),
        description="SEC EDGAR XBRL, Point-in-Time ueber das filed-Datum",
        requires_network=True,
    )

    def fetch(self, universe: list[Asset], start: str,
              built: dict[str, pd.DataFrame] | None = None) -> dict[str, pd.DataFrame]:
        stocks = [a for a in universe if a.asset_class == "equity" and a.cik]
        if not stocks:
            raise ProviderError("keine Einzelaktien mit CIK im Universum")

        rename = {"assets": "assets_bs", "equity": "equity_bs"}
        cached = {f: self.load_cache(f, max_age_days=30) for f in self.spec.provides}
        if all(v is not None for v in cached.values()):
            known = set(cached["revenue"].columns)
            if all(a.asset_id in known for a in stocks):
                return cached

        cols: dict[str, dict[str, pd.Series]] = {f: {} for f in self.spec.provides}
        misses = 0
        for i, asset in enumerate(stocks, 1):
            facts = download_facts(int(asset.cik))
            if not facts:
                misses += 1
                continue
            for metric, tags in TAGS.items():
                s = _series_from_facts(_facts_for(facts, tags), metric in FLOW)
                if len(s):
                    cols[rename.get(metric, metric)][asset.asset_id] = s
            sh = _shares_series(facts)
            if len(sh):
                cols["shares"][asset.asset_id] = sh
            if i % 50 == 0:
                print(f"    ... {i}/{len(stocks)} Firmen ({misses} ohne Daten)")

        out: dict[str, pd.DataFrame] = {}
        for feature, series_map in cols.items():
            out[feature] = (pd.DataFrame(series_map).sort_index()
                            if series_map else pd.DataFrame())
        if out["revenue"].empty and out["assets_bs"].empty:
            raise ProviderError("SEC lieferte fuer kein Symbol verwertbare Daten")

        for feature, df in out.items():
            self.save_cache(feature, df)
        return out
