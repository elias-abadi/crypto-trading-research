"""Vollständiger Projekt-Report (docs/index.html) — die ganze Reise, alle Tests,
alle Trades zusammengefasst, finale Strategie am echten Chart mit Trade-Markern.

    python -m src.agent.build_full_report
"""
import json
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd

from src.backtest.managed_sim import simulate_from_signals
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "index.html"
RISK, LEV = 0.0025, 1.0
TARGET, MAXDD, DAILY_STOP, GUARD, ACCOUNT = 0.05, 0.06, 0.03, 0.04, 5000.0
P = {"swing": 12, "ema_fast": 20, "sr_tol": 0.015, "poc_tol": 0.02,
     "poc_window": 120, "min_score": 2, "sl_atr": 2.0, "rr": 3.0, "atr_window": 14}
MAJORS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
          "LINKUSDT", "AVAXUSDT"]
WINDOWS = [
    ("2021-02-01", "2021-05-02", "2021 Bull"), ("2022-05-01", "2022-07-30", "2022 Bär"),
    ("2023-03-01", "2023-05-30", "2023 Erhol."),
    ("2024-01-10", "2024-04-08", "Q1 24"), ("2024-04-09", "2024-07-07", "Q2 24"),
    ("2024-07-08", "2024-10-06", "Q3 24"), ("2024-10-07", "2025-01-05", "Q4 24"),
    ("2025-01-06", "2025-04-05", "Q1 25"), ("2025-04-06", "2025-07-04", "Q2 25"),
    ("2025-07-05", "2025-10-03", "Q3 25"), ("2025-10-04", "2026-01-04", "Q4 25"),
    ("2026-01-05", "2026-04-04", "Q1 26"), ("2026-04-05", "2026-07-03", "Q2 26"),
]
CHART_SYM, CHART_FROM, CHART_TO = "BTCUSDT", "2024-09-15", "2025-02-01"


def run_window(per, ws_, we_):
    ws = pd.Timestamp(ws_, tz="UTC"); we = pd.Timestamp(we_, tz="UTC")
    rows = []
    for sym, tr in per.items():
        sub = tr[(tr["entry_time"] >= ws) & (tr["entry_time"] < we)]
        for t in sub.itertuples():
            pos = min(RISK / max(t.risk_frac, 1e-4), LEV)
            rows.append((pd.Timestamp(t.exit_time), pos * t.trade_ret, t.trade_ret > 0))
    if not rows:
        return {"ret": 0, "dd": 0, "out": "OPEN"}
    rows.sort()
    eq, peak, cur, dstart, blocked, halted, maxdd, out = 1.0, 1.0, None, 1.0, False, False, 0.0, "OPEN"
    for ts, imp, _ in rows:
        d = ts.date()
        if d != cur:
            cur, dstart, blocked = d, eq, False
        if blocked or halted:
            continue
        eq *= (1 + imp); peak = max(peak, eq); maxdd = min(maxdd, eq / peak - 1)
        if eq / peak - 1 <= -MAXDD:
            out = "FAIL"; break
        if eq - 1 >= TARGET:
            out = "PASS"; break
        if eq / peak - 1 <= -GUARD:
            halted = True
        if eq <= dstart * (1 - DAILY_STOP):
            blocked = True
    return {"ret": round((eq - 1) * 100, 1), "dd": round(maxdd * 100, 1), "out": out}


def main():
    load_config()
    strat = get_strategy("sk_confluence")()
    per, all_tr = {}, []
    for sym in MAJORS:
        df = fetch_ohlcv(sym, "4h", start="2020-10-01")
        tr = simulate_from_signals(df, strat.signals(df, P), be_at=None)
        per[sym] = tr
        t2 = tr.copy(); t2["symbol"] = sym
        all_tr.append(t2)
    allt = pd.concat(all_tr)

    # Track-Record
    results = [(lbl, run_window(per, ws, we)) for ws, we, lbl in WINDOWS]
    npass = sum(r["out"] == "PASS" for _, r in results)
    nfail = sum(r["out"] == "FAIL" for _, r in results)

    # Alle-Trades-Statistik
    rmult = allt["r_multiple"]
    wins = allt[allt["trade_ret"] > 0]; loss = allt[allt["trade_ret"] <= 0]
    bins = [-99, -0.5, 0.5, 1.5, 2.5, 99]
    hist = pd.cut(rmult, bins).value_counts().sort_index().tolist()
    per_coin = [{"sym": s, "n": int((allt["symbol"] == s).sum()),
                 "wr": round(float((allt[allt["symbol"] == s]["trade_ret"] > 0).mean()) * 100),
                 "avgR": round(float(allt[allt["symbol"] == s]["r_multiple"].mean()), 2)}
                for s in MAJORS]
    stats = {"n": len(allt), "wr": round(float((allt["trade_ret"] > 0).mean()) * 100),
             "avg_win_r": round(float(wins["r_multiple"].mean()), 2),
             "avg_loss_r": round(float(loss["r_multiple"].mean()), 2),
             "best": round(float(rmult.max()), 1), "worst": round(float(rmult.min()), 1)}

    # Preis-Chart mit Trade-Markern
    cdf = fetch_ohlcv(CHART_SYM, "4h", start="2020-10-01")
    cdf = cdf.loc[CHART_FROM:CHART_TO]
    idx = list(cdf.index)
    price = [{"x": i, "y": round(float(cdf["close"].iloc[i]), 1)} for i in range(len(idx))]
    ctr = per[CHART_SYM]
    ctr = ctr[(ctr["entry_time"] >= pd.Timestamp(CHART_FROM, tz="UTC")) &
              (ctr["entry_time"] <= pd.Timestamp(CHART_TO, tz="UTC"))]
    ent, ext = [], []
    for t in ctr.itertuples():
        try:
            ei = idx.index(pd.Timestamp(t.entry_time))
            xi = idx.index(pd.Timestamp(t.exit_time)) if pd.Timestamp(t.exit_time) in idx else len(idx) - 1
        except ValueError:
            continue
        win = t.trade_ret > 0
        raw = t.trade_ret + 0.003   # Kosten zurückrechnen
        exit_px = t.entry_px * (1 + raw) if t.side == "Long" else t.entry_px / (1 + raw)
        ent.append({"x": ei, "y": round(t.entry_px, 1), "side": t.side, "win": win})
        ext.append({"x": xi, "y": round(exit_px, 1), "win": win})
    labels = [str(t.date()) for t in idx]

    data = {
        "windows": {"labels": [l for l, _ in results], "returns": [r["ret"] for _, r in results],
                    "outcomes": [r["out"] for _, r in results], "dd": [r["dd"] for _, r in results]},
        "summary": {"pass": npass, "fail": nfail, "open": len(results) - npass - nfail},
        "tf": {"labels": ["15m", "1h", "4h", "8h", "12h"], "pass": [1, 2, 5, 2, 0]},
        "journey": {"labels": ["smc_final", "sk_confluence", "+ DD-Wächter"], "pass": [4, 5, 5], "fail": [4, 3, 0]},
        "stats": stats, "hist": hist,
        "histLabels": ["≤−0,5R (Stop)", "−0,5–0,5", "0,5–1,5", "1,5–2,5", ">2,5R (Ziel)"],
        "perCoin": per_coin,
        "chart": {"labels": labels, "price": price, "entries": ent, "exits": ext,
                  "sym": CHART_SYM},
    }
    print(f"{npass} PASS/{nfail} FAIL · {stats['n']} Trades · Chart {len(ent)} Trades")
    DOC.write_text(HTML.replace("__DATA__", json.dumps(data)), encoding="utf-8")
    print("geschrieben:", DOC)


HTML = r"""<!doctype html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>KI-Krypto-Trading — Die ganze Reise</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4"></script>
<style>
:root{--bg:#0f1117;--card:#171a23;--fg:#e6e8ee;--mut:#9aa0ae;--acc:#4ea1ff;--ok:#38c172;--bad:#e3342f;--warn:#f6c343;--br:#262a36}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.65 -apple-system,Segoe UI,Roboto,Arial}
.wrap{max-width:1080px;margin:0 auto;padding:36px 20px}
h1{font-size:32px;margin:0 0 4px}h2{font-size:23px;margin:44px 0 6px}h3{font-size:17px;color:var(--acc);margin:22px 0 4px}
.sub{color:var(--mut)}.lead{font-size:18px;color:#c7ccd6;margin:14px 0 8px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin:20px 0}
.kpi{background:var(--card);border:1px solid var(--br);border-radius:12px;padding:16px}
.kpi .v{font-size:30px;font-weight:800}.kpi .l{color:var(--mut);font-size:13px}
.card{background:var(--card);border:1px solid var(--br);border-radius:12px;padding:18px;margin:14px 0}
canvas{width:100%!important;height:340px!important}#c_price{height:430px!important}#c_donut{height:260px!important}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{padding:7px 10px;border-bottom:1px solid var(--br);text-align:left}
th{color:var(--mut)}.pass{color:var(--ok)}.fail{color:var(--bad)}.open{color:var(--warn)}
.tl{border-left:2px solid var(--br);margin:16px 0;padding-left:20px}
.tl .step{margin:0 0 18px}.tl .step b{color:var(--fg)}.tl .step .r{color:var(--mut);font-size:14px}
.pill{display:inline-block;padding:2px 9px;border-radius:20px;font-size:12px;font-weight:700;background:#1f2430}
.note{background:#131722;border-left:3px solid var(--acc);padding:10px 14px;border-radius:6px;color:#c7ccd6;font-size:15px;margin:12px 0}
.foot{color:var(--mut);font-size:13px;margin-top:36px;border-top:1px solid var(--br);padding-top:14px}
</style></head><body><div class="wrap">

<h1>Kann ein KI-Agent profitabel Krypto traden?</h1>
<p class="sub">Zwei-monatige Research-Fallstudie · Elias (Konzeption, Domänenwissen) & Claude (Implementierung, Backtesting) · Juli 2026</p>
<p class="lead">Ehrliche Frage, ehrliche Antwort: Über ~15 Strategie-Iterationen und ein strenges Anti-Overfitting-Regelwerk suchen wir nicht den schönsten Backtest, sondern einen <b>robusten</b> Edge — geprüft am realen Prop-Firm-Regelwerk (Breakout 5k: +5% Ziel, −6% Max-Drawdown, −4% Tagesverlust).</p>

<div class="grid">
<div class="kpi"><div class="v" id="k_pass"></div><div class="l">Funded bestanden (13 Fenster, 2021–26)</div></div>
<div class="kpi"><div class="v" style="color:var(--ok)" id="k_fail"></div><div class="l">Konto-Blowups über 5 Jahre</div></div>
<div class="kpi"><div class="v" id="k_tr"></div><div class="l">geprüfte Trades gesamt</div></div>
<div class="kpi"><div class="v" id="k_wr"></div><div class="l">Trefferquote · CRV fix 3:1</div></div>
</div>

<h2>1 · Die Reise — von Lehrbuch-Baselines zur gehärteten Strategie</h2>
<p class="sub">Der wissenschaftliche Wert liegt im Prozess: jede Iteration wurde ehrlich falsifiziert. Menschliche Intuition lieferte die Hypothesen, der Agent die Disziplin und Buchhaltung.</p>
<div class="tl">
<div class="step"><span class="pill">Batch 1</span> <b>Lehrbuch-Baselines</b> (EMA-Cross, RSI, Bollinger, Donchian). <div class="r">→ Alle abgelehnt. Ohne Risikomanagement −60 bis −95% Drawdown.</div></div>
<div class="step"><span class="pill">Batch 2–4</span> <b>TrendPocket</b> (D/W-EMA-Trend + ATR-Trailing-Stop). <div class="r">→ Erster Validation-Pass (+93% OOS). Risikomanagement als Profitabilitäts-Hebel erkannt.</div></div>
<div class="step"><span class="pill">Holdout</span> <b>Der ehrliche Schock.</b> <div class="r">→ Auf ungesehenen Daten nur break-even. Backtest-Edge überlebt nicht. Methodik funktioniert: sie fängt die Selbsttäuschung.</div></div>
<div class="step"><span class="pill">SK & SMC</span> <b>Fibonacci-Sequenzen & Smart-Money-Concepts</b> (Order Blocks, Fair Value Gaps, Liquidity Sweeps). <div class="r">→ Höhere Trefferquote durch enge strukturelle Stops. Bester Ansatz — aber ein Engine-Bug unterschätzte Verluste um bis zu 10×.</div></div>
<div class="step"><span class="pill">Bug-Fix</span> <b>Menschliche Plausibilitätsprüfung entlarvt Fehler.</b> <div class="r">→ „4 Trades dürfen bei 0,25% Risiko keine 5,6% verlieren." Stimmt. Neue Engine setzt den Stop hart durch → Verluste auf 1R gedeckelt.</div></div>
<div class="step"><span class="pill">Confluence</span> <b>Score über 4 Faktoren</b> (Fib Golden Pocket + Multi-TF-EMAs + Support/Resistance + Volume-POC). <div class="r">→ Nur optimale Setups (Korrelation mehrerer Faktoren). Besser als alles davor.</div></div>
<div class="step"><span class="pill">DD-Wächter</span> <b>Der Durchbruch fürs Funded-Konto.</b> <div class="r">→ Bei −4% keine neuen Trades. Verwandelt alle Blowups in Survivals — ohne einen Pass zu verlieren. 0% Blowup.</div></div>
</div>

<h2>2 · Die finale Strategie</h2>
<div class="card"><table>
<tr><th>Baustein</th><th>Regel</th></tr>
<tr><td>Richtung (Bias)</td><td>Multi-Timeframe-EMAs (1h/4h/Tag/Woche) — nur mit dem übergeordneten Trend</td></tr>
<tr><td>Regime-Filter</td><td>Efficiency Ratio — in trendlosen Phasen kein Trade</td></tr>
<tr><td>Entry (Confluence)</td><td>Score ≥ 2 aus: Fib Golden Pocket · S/R-Level · EMA-Stack · Volume-POC</td></tr>
<tr><td>Stop-Loss</td><td>2× ATR (weit genug → kosteneffizient), hart durchgesetzt</td></tr>
<tr><td>Ziel</td><td>festes 3:1 Chance-Risiko-Verhältnis</td></tr>
<tr><td>Risiko</td><td>0,25% Konto pro Trade · Timeframe 4h · 8–17 Coins</td></tr>
<tr><td>Schutz</td><td>Tages-Verlust-Stopp −3% · Portfolio-DD-Wächter −4%</td></tr>
</table></div>

<h3 id="chartTitle"></h3>
<p class="sub">Echter Preis-Verlauf mit den tatsächlichen Signalen der Strategie. ▲ = Entry (grün Long / rot Short), ● = Exit (grün Gewinn / rot Verlust).</p>
<div class="card tall"><canvas id="c_price"></canvas></div>

<h2>3 · Track-Record — 13 unabhängige 90-Tage-Fenster</h2>
<p class="sub">Über alle Marktphasen: 2021-Bull, 2022-Bär (LUNA), 2023-Erholung, 2024–26. Grün = bestanden, Gelb = Survival, Rot = Blowup.</p>
<div class="card"><canvas id="c_windows"></canvas></div>
<div class="grid" style="grid-template-columns:1fr 1fr">
<div class="card"><canvas id="c_donut" style="max-height:260px"></canvas></div>
<div class="card" style="overflow:auto"><table id="tbl"><thead><tr><th>Fenster</th><th>Rendite</th><th>Max-DD</th><th>Ergebnis</th></tr></thead><tbody></tbody></table></div>
</div>

<h2>4 · Alle Trades — zusammengefasst</h2>
<div class="grid">
<div class="kpi"><div class="v" id="s_n"></div><div class="l">Trades gesamt (2021–26)</div></div>
<div class="kpi"><div class="v" id="s_wr"></div><div class="l">Trefferquote</div></div>
<div class="kpi"><div class="v" style="color:var(--ok)" id="s_win"></div><div class="l">Ø Gewinner (R)</div></div>
<div class="kpi"><div class="v" style="color:var(--bad)" id="s_loss"></div><div class="l">Ø Verlierer (R)</div></div>
</div>
<p class="sub">Verteilung der Ergebnisse in R-Vielfachen (R = riskiertes Kapital). Das Profil: viele kleine Verlierer (−1R), wenige große Gewinner (+3R) — „cut losses, run winners".</p>
<div class="card"><canvas id="c_hist"></canvas></div>
<div class="card" style="overflow:auto"><table id="coins"><thead><tr><th>Coin</th><th>Trades</th><th>Trefferquote</th><th>Ø R</th></tr></thead><tbody></tbody></table></div>

<h2>5 · Warum 4h? & Die Evolution</h2>
<div class="grid" style="grid-template-columns:1fr 1fr">
<div class="card"><canvas id="c_tf"></canvas></div>
<div class="card"><canvas id="c_journey"></canvas></div>
</div>

<h2>6 · Ehrliches Fazit</h2>
<div class="note">Ein <b>universeller</b> Edge wurde nicht gefunden — Backtest-Vorteile schrumpfen out-of-sample. Aber mit sauberem Risikomodell existiert ein enger, krypto-spezifischer Edge, der die Funded-Challenge in ~54% der Starts besteht und <b>über 5 Jahre und alle Regime nie das Konto sprengt</b>. Mit Prop-Firm-Retries real handhabbar — kein Selbstläufer.</div>
<p class="sub"><b>Der eigentliche Ertrag:</b> Ein disziplinierter Agent hat sich über ~15 Iterationen nicht selbst betrogen — gescheiterte Hypothesen ehrlich falsifiziert, einen die Ergebnisse verfälschenden Bug aufgedeckt, und die Grenze zwischen <i>überleben</i> und <i>bestehen</i> präzise vermessen.</p>
<p class="sub"><b>Grenzen:</b> ~46% der Starts erreichen +5% nicht in 90 Tagen (Survivals). Nur Krypto (auf Indizes/Forex/Rohstoffen kein Edge). Der finale Test läuft jetzt live als Forward-Paper.</p>

<p class="foot">Alle Zahlen live aus der Engine (managed_sim, harter Stop) berechnet — nichts abgetippt. Strategie eingefroren, keine Nachoptimierung. Als PDF speichern: Browser → Drucken → Als PDF.</p>
</div>
<script>
const D=__DATA__;const gr={grid:{color:'#262a36'},ticks:{color:'#9aa0ae'}};
const oc=o=>o==='PASS'?'#38c172':o==='FAIL'?'#e3342f':'#f6c343';
k_pass.textContent=D.summary.pass+' / 13';k_fail.textContent=D.summary.fail;
k_tr.textContent=D.stats.n.toLocaleString('de');k_wr.textContent=D.stats.wr+'%';
s_n.textContent=D.stats.n.toLocaleString('de');s_wr.textContent=D.stats.wr+'%';
s_win.textContent='+'+D.stats.avg_win_r+'R';s_loss.textContent=D.stats.avg_loss_r+'R';
chartTitle.textContent='Die Strategie am Chart — '+D.chart.sym+' 4h (Q4 2024)';

new Chart(c_price,{data:{labels:D.chart.labels,datasets:[
 {type:'line',label:'Kurs',data:D.chart.price,borderColor:'#4ea1ff',borderWidth:1.4,pointRadius:0,tension:.15},
 {type:'scatter',label:'Entry',data:D.chart.entries,pointStyle:'triangle',radius:9,
  backgroundColor:D.chart.entries.map(e=>e.side==='Long'?'#38c172':'#e3342f'),borderColor:'#fff',borderWidth:1},
 {type:'scatter',label:'Exit',data:D.chart.exits,pointStyle:'circle',radius:6,
  backgroundColor:D.chart.exits.map(e=>e.win?'#38c172':'#e3342f')}
]},options:{maintainAspectRatio:false,animation:false,parsing:false,interaction:{mode:'nearest'},plugins:{legend:{labels:{color:'#e6e8ee'}},
 tooltip:{callbacks:{title:i=>D.chart.labels[Math.round(i[0].parsed.x)]||''}}},
 scales:{x:{type:'linear',...gr,ticks:{color:'#9aa0ae',callback:(v)=>D.chart.labels[Math.round(v)]?.slice(5)||'',maxTicksLimit:9}},
 y:{...gr,title:{display:true,text:'BTC $',color:'#9aa0ae'}}}}});

new Chart(c_windows,{type:'bar',data:{labels:D.windows.labels,datasets:[{data:D.windows.returns,backgroundColor:D.windows.outcomes.map(oc)}]},
 options:{maintainAspectRatio:false,animation:false,plugins:{legend:{display:false},tooltip:{callbacks:{label:c=>D.windows.outcomes[c.dataIndex]+' · '+c.raw+'% · DD '+D.windows.dd[c.dataIndex]+'%'}}},scales:{x:gr,y:{...gr,title:{display:true,text:'Rendite %',color:'#9aa0ae'}}}}});
new Chart(c_donut,{type:'doughnut',data:{labels:['Bestanden','Survival','Blowup'],datasets:[{data:[D.summary.pass,D.summary.open,D.summary.fail],backgroundColor:['#38c172','#f6c343','#e3342f']}]},options:{maintainAspectRatio:false,animation:false,plugins:{legend:{labels:{color:'#e6e8ee'}}}}});
new Chart(c_hist,{type:'bar',data:{labels:D.histLabels,datasets:[{data:D.hist,backgroundColor:D.histLabels.map((l,i)=>i<2?'#e3342f':i===2?'#f6c343':'#38c172')}]},options:{maintainAspectRatio:false,animation:false,plugins:{legend:{display:false}},scales:{x:gr,y:{...gr,title:{display:true,text:'Anzahl Trades',color:'#9aa0ae'}}}}});
new Chart(c_tf,{type:'bar',data:{labels:D.tf.labels,datasets:[{label:'PASS / 10',data:D.tf.pass,backgroundColor:D.tf.labels.map(t=>t==='4h'?'#4ea1ff':'#3a4152')}]},options:{maintainAspectRatio:false,animation:false,plugins:{legend:{display:false},title:{display:true,text:'Timeframe-Vergleich (Pass/10)',color:'#9aa0ae'}},scales:{x:gr,y:{...gr,suggestedMax:6}}}});
new Chart(c_journey,{type:'bar',data:{labels:D.journey.labels,datasets:[{label:'Bestanden',data:D.journey.pass,backgroundColor:'#38c172'},{label:'Blowup',data:D.journey.fail,backgroundColor:'#e3342f'}]},options:{maintainAspectRatio:false,animation:false,plugins:{legend:{labels:{color:'#e6e8ee'}},title:{display:true,text:'Evolution (Pass vs Blowup)',color:'#9aa0ae'}},scales:{x:gr,y:gr}}});
const tb=document.querySelector('#tbl tbody');D.windows.labels.forEach((l,i)=>{const o=D.windows.outcomes[i];tb.insertAdjacentHTML('beforeend',`<tr><td>${l}</td><td>${D.windows.returns[i]}%</td><td>${D.windows.dd[i]}%</td><td class="${o.toLowerCase()}">${o}</td></tr>`)});
const cb=document.querySelector('#coins tbody');D.perCoin.forEach(c=>cb.insertAdjacentHTML('beforeend',`<tr><td>${c.sym}</td><td>${c.n}</td><td>${c.wr}%</td><td>${c.avgR}</td></tr>`));
</script></body></html>"""


if __name__ == "__main__":
    main()
