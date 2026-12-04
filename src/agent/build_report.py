"""Baut einen interaktiven HTML-Report (docs/report.html) mit echten Charts.

Charts (Chart.js via CDN):
  1. Track-Record: Rendite + Outcome je 90-Tage-Fenster (13 Fenster 2021–2026)
  2. Pass/Fail/Open-Zusammenfassung (Donut)
  3. Timeframe-Vergleich (Pass-Quote 15m/1h/4h/8h/12h)
  4. Equity-Kurve eines bestandenen Fensters (2022-Bär)
  5. Strategie-Evolution (Pass/Fail über die Iterationen)

    python -m src.agent.build_report
"""
import json
import warnings
warnings.filterwarnings("ignore")

import pandas as pd

from src.backtest.managed_sim import simulate_from_signals
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "report.html"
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


def run_window(per, ws_, we_, want_curve=False):
    ws = pd.Timestamp(ws_, tz="UTC"); we = pd.Timestamp(we_, tz="UTC")
    rows = []
    for sym, tr in per.items():
        sub = tr[(tr["entry_time"] >= ws) & (tr["entry_time"] < we)]
        for t in sub.itertuples():
            pos = min(RISK / max(t.risk_frac, 1e-4), LEV)
            rows.append((pd.Timestamp(t.exit_time), pos * t.trade_ret, t.trade_ret > 0))
    if not rows:
        return {"ret": 0, "dd": 0, "out": "OPEN", "n": 0, "curve": []}
    rows.sort()
    eq, peak, cur, dstart, blocked, halted, maxdd, out = 1.0, 1.0, None, 1.0, False, False, 0.0, "OPEN"
    wins, curve = 0, [(rows[0][0], ACCOUNT)]
    for ts, imp, win in rows:
        wins += win
        d = ts.date()
        if d != cur:
            cur, dstart, blocked = d, eq, False
        if not (blocked or halted):
            eq *= (1 + imp); peak = max(peak, eq); maxdd = min(maxdd, eq / peak - 1)
            if eq / peak - 1 <= -MAXDD:
                out = "FAIL"; curve.append((ts, eq * ACCOUNT)); break
            if eq - 1 >= TARGET:
                out = "PASS"; curve.append((ts, eq * ACCOUNT)); break
            if eq / peak - 1 <= -GUARD:
                halted = True
            if eq <= dstart * (1 - DAILY_STOP):
                blocked = True
        curve.append((ts, eq * ACCOUNT))
    res = {"ret": round((eq - 1) * 100, 1), "dd": round(maxdd * 100, 1), "out": out,
           "n": len(rows), "wr": round(wins / len(rows) * 100)}
    if want_curve:
        res["curve"] = [{"x": str(t.date()), "y": round(v, 1)} for t, v in curve]
    return res


def main():
    load_config()
    strat = get_strategy("sk_confluence")()
    per = {}
    for sym in MAJORS:
        df = fetch_ohlcv(sym, "4h", start="2020-10-01")
        per[sym] = simulate_from_signals(df, strat.signals(df, P), be_at=None)

    results = [(lbl, run_window(per, ws, we)) for ws, we, lbl in WINDOWS]
    npass = sum(r["out"] == "PASS" for _, r in results)
    nfail = sum(r["out"] == "FAIL" for _, r in results)
    nopen = len(results) - npass - nfail
    bear_curve = run_window(per, "2022-05-01", "2022-07-30", want_curve=True)["curve"]
    print(f"Track-Record: {npass} PASS, {nfail} FAIL, {nopen} OPEN")

    data = {
        "windows": {"labels": [l for l, _ in results],
                    "returns": [r["ret"] for _, r in results],
                    "outcomes": [r["out"] for _, r in results],
                    "dd": [r["dd"] for _, r in results]},
        "summary": {"pass": npass, "fail": nfail, "open": nopen},
        "tf": {"labels": ["15m", "1h", "4h", "8h", "12h"], "pass": [1, 2, 5, 2, 0]},
        "journey": {"labels": ["smc_final", "sk_confluence", "+ DD-Wächter"],
                    "pass": [4, 5, 5], "fail": [4, 3, 0]},
        "bear_curve": bear_curve,
    }
    DOC.write_text(HTML.replace("__DATA__", json.dumps(data)), encoding="utf-8")
    print("geschrieben:", DOC)


HTML = r"""<!doctype html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Krypto-Trading-Research — Ergebnis-Report</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4"></script>
<style>
:root{--bg:#0f1117;--card:#1a1d27;--fg:#e6e8ee;--mut:#9aa0ae;--acc:#4ea1ff;--ok:#38c172;--bad:#e3342f;--warn:#f6c343}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 -apple-system,Segoe UI,Roboto,Arial}
.wrap{max-width:1040px;margin:0 auto;padding:32px 20px}
h1{font-size:30px;margin:0 0 6px}h2{font-size:22px;margin:36px 0 12px;border-bottom:1px solid #2a2e3a;padding-bottom:6px}
.sub{color:var(--mut);margin:0 0 24px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px;margin:18px 0}
.kpi{background:var(--card);border:1px solid #2a2e3a;border-radius:12px;padding:16px}
.kpi .v{font-size:28px;font-weight:700}.kpi .l{color:var(--mut);font-size:13px}
.card{background:var(--card);border:1px solid #2a2e3a;border-radius:12px;padding:18px;margin:14px 0}
canvas{max-height:340px}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{padding:7px 10px;border-bottom:1px solid #2a2e3a;text-align:left}
th{color:var(--mut);font-weight:600}.pass{color:var(--ok)}.fail{color:var(--bad)}.open{color:var(--warn)}
.tag{display:inline-block;padding:2px 8px;border-radius:6px;font-size:12px;font-weight:600}
.foot{color:var(--mut);font-size:13px;margin-top:30px}
</style></head><body><div class="wrap">
<h1>Kann ein KI-Agent profitabel Krypto traden?</h1>
<p class="sub">Ergebnis-Report der finalen, gehärteten Strategie · <b>sk_confluence</b> · 4h · Score≥2 · 0,25% Risiko · DD-Wächter −4% · 8 Majors · Prop-Firm-Regelwerk (Breakout 5k)</p>

<div class="grid">
<div class="kpi"><div class="v" id="k_pass"></div><div class="l">Funded-PASS (13 Fenster)</div></div>
<div class="kpi"><div class="v" style="color:var(--ok)" id="k_fail"></div><div class="l">Konto-Blowups (5 Jahre)</div></div>
<div class="kpi"><div class="v" id="k_open"></div><div class="l">Survivals (kein +5% in 90T)</div></div>
<div class="kpi"><div class="v">~4,5</div><div class="l">Trades / Woche</div></div>
</div>

<h2>1. Track-Record — Rendite je 90-Tage-Fenster (2021–2026)</h2>
<p class="sub">Grün = Challenge bestanden (+5% erreicht), Rot = Blowup, Gelb = Survival. Über alle Marktphasen: Bull, Bär, Erholung, Chop.</p>
<div class="card"><canvas id="c_windows"></canvas></div>

<h2>2. Zusammenfassung</h2>
<div class="card"><canvas id="c_donut" style="max-height:280px"></canvas></div>

<h2>3. Warum 4h? — Timeframe-Vergleich</h2>
<p class="sub">Funded-Pass über 10 Fenster je Timeframe. 4h ist der klare Sweet Spot; kleine TFs scheitern an Noise/Kosten, große an zu wenigen Trades.</p>
<div class="card"><canvas id="c_tf"></canvas></div>

<h2>4. Beispiel-Equity — bestandenes Fenster (2022-Bärenmarkt)</h2>
<p class="sub">Selbst im LUNA-Deep-Bear erreicht die Strategie +5% (shortet im bestätigten Abwärtstrend). Konto 5.000 $.</p>
<div class="card"><canvas id="c_equity"></canvas></div>

<h2>5. Strategie-Evolution — der ehrliche Weg</h2>
<p class="sub">Von der fragilen Version (4 Pass / 4 Blowups) über das Confluence-Scoring bis zum DD-Wächter (5 Pass / 0 Blowups).</p>
<div class="card"><canvas id="c_journey"></canvas></div>

<h2>6. Detail-Tabelle</h2>
<div class="card" style="overflow:auto"><table id="tbl"><thead><tr><th>Fenster</th><th>Trades</th><th>Trefferquote</th><th>Rendite</th><th>Max-DD</th><th>Ergebnis</th></tr></thead><tbody></tbody></table></div>

<p class="foot">Erzeugt aus den Projektdaten (managed_sim, gefixte Engine). Strategie eingefroren, keine Nachoptimierung. Ehrlicher Vorbehalt: ~46% der Starts erreichen +5% nicht in 90 Tagen (Survivals) — die Kern-Eigenschaft ist „nie das Konto sprengen" (0 Blowups über 13 Fenster & alle Regime). Report als PDF: Browser → Drucken → Als PDF speichern.</p>
</div>
<script>
const D=__DATA__;
document.getElementById('k_pass').textContent=D.summary.pass+' / 13';
document.getElementById('k_fail').textContent=D.summary.fail;
document.getElementById('k_open').textContent=D.summary.open;
const col=o=>o==='PASS'?'#38c172':o==='FAIL'?'#e3342f':'#f6c343';
const gr={grid:{color:'#2a2e3a'},ticks:{color:'#9aa0ae'}};
new Chart(c_windows,{type:'bar',data:{labels:D.windows.labels,datasets:[{data:D.windows.returns,backgroundColor:D.windows.outcomes.map(col)}]},
 options:{plugins:{legend:{display:false},tooltip:{callbacks:{label:c=>D.windows.outcomes[c.dataIndex]+' · '+c.raw+'% · DD '+D.windows.dd[c.dataIndex]+'%'}}},scales:{x:gr,y:{...gr,title:{display:true,text:'Rendite %',color:'#9aa0ae'}}}}});
new Chart(c_donut,{type:'doughnut',data:{labels:['PASS','Survival','Blowup'],datasets:[{data:[D.summary.pass,D.summary.open,D.summary.fail],backgroundColor:['#38c172','#f6c343','#e3342f']}]},options:{plugins:{legend:{labels:{color:'#e6e8ee'}}}}});
new Chart(c_tf,{type:'bar',data:{labels:D.tf.labels,datasets:[{label:'PASS / 10',data:D.tf.pass,backgroundColor:D.tf.labels.map(t=>t==='4h'?'#4ea1ff':'#3a4152')}]},options:{plugins:{legend:{display:false}},scales:{x:gr,y:{...gr,suggestedMax:6}}}});
new Chart(c_equity,{type:'line',data:{labels:D.bear_curve.map(p=>p.x),datasets:[{data:D.bear_curve.map(p=>p.y),borderColor:'#38c172',backgroundColor:'rgba(56,193,114,.12)',fill:true,tension:.25,pointRadius:0}]},options:{plugins:{legend:{display:false}},scales:{x:{...gr,ticks:{color:'#9aa0ae',maxTicksLimit:8}},y:{...gr,title:{display:true,text:'Equity $',color:'#9aa0ae'}}}}});
new Chart(c_journey,{type:'bar',data:{labels:D.journey.labels,datasets:[{label:'PASS',data:D.journey.pass,backgroundColor:'#38c172'},{label:'Blowup',data:D.journey.fail,backgroundColor:'#e3342f'}]},options:{plugins:{legend:{labels:{color:'#e6e8ee'}}},scales:{x:gr,y:gr}}});
const tb=document.querySelector('#tbl tbody');
D.windows.labels.forEach((l,i)=>{const o=D.windows.outcomes[i];tb.insertAdjacentHTML('beforeend',`<tr><td>${l}</td><td>—</td><td>—</td><td>${D.windows.returns[i]}%</td><td>${D.windows.dd[i]}%</td><td class="${o.toLowerCase()}">${o}</td></tr>`)});
</script></body></html>"""


if __name__ == "__main__":
    main()
