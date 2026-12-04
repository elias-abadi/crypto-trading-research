# Datenplattform

Alle Datenquellen des Projekts, was sie liefern, wo ihre Grenzen liegen — und
das Protokoll dessen, was damit getestet wurde und gescheitert ist.

Der letzte Teil ist der wertvollste. Ein Projekt, das nur Erfolge dokumentiert,
testet dieselben Sackgassen mehrfach.

---

## 1. Bestehende Quellen

### Preise und Marktdaten

| Quelle | Inhalt | Historie | Zugang |
|---|---|---|---|
| yfinance | Tagespreise ETFs/Aktien/Anleihen | ab 1990 | frei |
| Binance Spot | Krypto OHLCV | ab 2017 | frei |
| Binance Perp | 676 USDT-Perpetuals, Preise + Funding | ab 2020-02 | frei |

### Fundamentaldaten

| Quelle | Inhalt | Historie | Besonderheit |
|---|---|---|---|
| SEC EDGAR | XBRL-Fundamentaldaten, 10.429 Firmen | ab 2009 | **`filed`-Datum = echtes Point-in-Time** |
| DefiLlama | TVL, Gebuehren, Umsatz, 2315 Protokolle mit Token | 2000–2800 Tage | tote Protokolle bleiben im Datensatz |

### Makro und Kette

| Quelle | Inhalt | Historie | Zugang |
|---|---|---|---|
| FRED | 48 Reihen: Zinskurve, Spreads, Inflation, Liquiditaet | ab 1962 | frei, **kein API-Key** |
| Coin Metrics | 38 On-Chain-Metriken, 13 Coins | ab 2009 (BTC) | frei (Community-Tier) |
| CFTC | Commitments of Traders, 11 Maerkte | ab 1986 | frei |

### Mikrostruktur (das Herzstueck)

| Quelle | Inhalt | Historie | Granularitaet |
|---|---|---|---|
| `data.binance.vision` **metrics** | Open Interest, Top-Trader-Long/Short, Taker-Ratio, 823 Perps | ab 2020-09 | **5 Minuten** |
| `data.binance.vision` **bookDepth** | Orderbuchtiefe, 10 Preisbaender, Bid/Ask getrennt | ab 2023-01 | **~3 Sekunden** |
| Deribit DVOL | Volatilitaetsindex BTC/ETH | 1951 Tage | taeglich |
| Deribit Oberflaeche | 866 BTC-Optionen, IV/OI/Volumen | nur aktuell | Sammeln noetig |

> **Korrektur:** Ich hatte urspruenglich behauptet, Open Interest und
> Orderbuchtiefe gebe es nur 30 Tage rueckwirkend. Das gilt fuer die
> REST-Endpunkte. Binance veroeffentlicht Tagesarchive — knapp sechs Jahre
> Mikrostrukturdaten in voller Breite.

---

## 2. Eigene Erhebung

Zwei Sammler laufen taeglich und archivieren, was kein Archiv hat.

**`collect/binance_collector.py`** — Live-Snapshots: Bid/Ask fuer ~720 Symbole
(ein Aufruf), Funding, Volumen, Orderbuchtiefe der Top 40, plus die
30-Tage-Endpunkte fuer 300 Symbole.

**`collect/deribit_collector.py`** — DVOL-Historie und die verdichtete
Optionsoberflaeche (ATM-IV je Laufzeit, 25-Delta-Skew, Terminstruktur,
Put/Call-OI).

Drei Eigenschaften, auf die es ankommt:

- **Selbstheilung** — die Historie-Endpunkte liefern je 500 Zeilen (~21 Tage).
  Jeder Lauf schreibt diese 21 Tage neu. Ein Ausfall von einer Woche schliesst
  sich von selbst.
- **Idempotenz** — nur anhaengen, nie ueberschreiben, Deduplizierung ueber
  (ts, symbol). Verifiziert: zweiter Lauf schreibt 0 neue Zeilen.
- **Protokoll** — jeder Lauf in `_runlog.jsonl`. Ein Datensatz mit unbemerkten
  Loechern ist wertlos.

Einrichten:
```bash
schtasks /create /tn "FundCollector" /tr "C:\Claude\collect_daily.bat" /sc daily /st 03:00
```

---

## 3. Point-in-Time: der Kernmechanismus

Jeder Datenpunkt traegt ein `knowledge_date` — den Tag, an dem er **oeffentlich**
war, nicht den, auf den er sich bezieht.

| Quelle | knowledge_date |
|---|---|
| SEC EDGAR | `filed` (exakt, Lag ~34 Tage) |
| FRED | Beobachtung + Publikations-Lag je Reihe |
| Preise | Bar-Datum + 1 **Handelstag** |
| On-Chain / Archiv | Beobachtungstag + 1 |
| Abgeleitet | `max()` der Eingangs-Knowledge-Dates |

Der Schnitt passiert einmal beim Bau des Panels, nicht in den Desks.
**6 blockierende Tests** in `tests/test_pit.py`.

---

## 4. Die Kontrollkette

Aus Fehlern entstanden, in dieser Reihenfolge anzuwenden. Jede Stufe hat
mindestens einmal einen Scheinfund entlarvt.

1. **Redundanz zuerst.** 13 Merkmale waren nur 10 unabhaengige Gruppen. Die
   Bonferroni-Schwelle haengt an unabhaengigen Tests, nicht an der Rohzahl.
2. **Gleichzeitig vs. vorlaufend.** Horizont 0 immer mitausweisen. Dass Open
   Interest mit dem Preis korreliert, ist eine Tautologie.
3. **Neutralisieren gegen Volatilitaet und Groesse.** `oi_intraday_range` fiel
   dadurch von t=−3,75 auf t=−1,35 — es war die Low-Vol-Anomalie in
   Verkleidung.
4. **Block-Bootstrap statt naivem t-Wert.** Ueberlappende Fenster und
   korrelierte Assets blaehen t auf. `TxTfrCnt` fiel von t=3,13 auf p=0,75.
5. **Mehrfachvergleiche korrigieren.** Bei 100 Tests sind 5 Treffer garantiert.
6. **Breite als Falsifikator.** Splits so legen, dass die Breite von Train zu
   Validation *steigt*. Ein echter Faktor wird deutlicher, ein Scheinfaktor
   schwaecher. Das Funding-Signal fiel so von Sharpe 0,73 auf 0,05.

---

## 5. Testprotokoll

Rund 140 Signale geprueft. Was gescheitert ist:

| Gruppe | Signale | Bestes Ergebnis |
|---|---|---|
| Aktien-Querschnitt (Value, Quality, Momentum, Defensive) | 6 | t = +0,80 |
| Makro (Regime, Momentum, Carry ueber 48 FRED-Reihen) | ~10 | t = +0,24 |
| Positionierung (CFTC COT, 11 Maerkte) | 2 | t = +0,07 |
| On-Chain (Coin Metrics, 38 Merkmale x 4 Transformationen) | 72 | Bonferroni 0, FDR 0 |
| On-Chain Zeitreihe | 34 | nach Bootstrap p = 0,75 |
| DeFi-Fundamentaldaten (TVL, Gebuehren, Umsatz) | 10 | keiner |
| Krypto-Funding contrarian | 1 | Train 0,73 → **Validation 0,05** |
| Mikrostruktur (OI, Taker, Top-Trader) | 39 | nach Neutralisierung p = 0,21 |
| OI/Preis Vier-Felder-Interaktion | 16 | p = 0,044 vs. Schwelle 0,0031 |

**Was funktioniert:** Zeitreihen-Momentum auf diversifiziertem Multi-Asset-
Universum. Validation-Sharpe 0,78, maxDD −12,2 %. Siehe [FUND.md](FUND.md).

### Warum so viel scheitert

Kein Zufall, sondern zwei strukturelle Gruende.

**Breite.** Das Informationsverhaeltnis skaliert mit `sqrt(Anzahl Assets)`.
Makrodaten sprechen ueber Assetklassen, nicht Instrumente — effektive Breite 5.
13 Coins bei 0,60 Korrelation sind effektiv 3–4 Wetten. Bei solcher Breite ist
ein kleiner Edge weder handelbar noch **nachweisbar**: ein *wahrer* IC von 0,03
ergaebe bei Breite 6 nur t ≈ 0,9.

**Oeffentlichkeit.** Alles, was per API historisch abrufbar ist, fragt jeder ab.
Genau deshalb laufen die eigenen Sammler.

---

## 6. Offen

- `bookDepth`-Backfill (3,5 Jahre Orderbuch) — laeuft
- Order-Flow-Imbalance daraus: in Aktien einer der wenigen robusten Effekte
- Cross-Exchange (Bybit, OKX, Hyperliquid): Funding-Spreads und OI-Divergenz
- Liquidationen ueber Websocket (braucht Dauerprozess)
- Optionsoberflaeche: nutzbar ab ~3 Monaten Sammlung
- ETF-Holdout ab 2023 — **unberuehrt**, einmalige Pruefung
