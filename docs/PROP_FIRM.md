# Prop-Firm-Realitäts-Check — Breakout 5k (Step 1)

_Regelwerk: Profit-Target **5%**, Max-Drawdown **6%**, Daily-Loss **4%** · Konto 5,000 USD · Markt BTCUSDT 8h · Train-Segment (Walk-Forward-OOS)._

## Der zentrale Konflikt

Der Backtest hat ~20–33 % Drawdown. Ein Prop-Konto erlaubt nur **6 %**. Die Strategie muss über die Positionsgröße `f` **heruntergefahren** werden, bis historischer Drawdown UND schlimmster Tagesverlust ins Limit passen — das drückt zwangsläufig die absolute Rendite. Das ist die ehrliche Rechnung.

## Die drei validierten Versionen im Prop-Rahmen

| Version | Voll-Rendite | Voll-DD | schlimmster Tag | f (Skalierung) | skal. Rendite | Step-1-Challenge (exakter Pfad) |
|---|---|---|---|---|---|---|
| Basis (long) | +93% | 22% | 7.8% | 0.22 | Max-Drawdown | +20.4% | PASS (Profit-Target 5% erreicht) |
| + Regime-Gate | +85% | 20% | 7.8% | 0.25 | Max-Drawdown | +20.8% | PASS (Profit-Target 5% erreicht) |
| + Regime + Shorts | +200% | 21% | 8.1% | 0.23 | Max-Drawdown | +45.9% | PASS (Profit-Target 5% erreicht) |

_`f` skaliert linear auf ~4,8 % Ziel-DD (80 % des 6 %-Limits). Niedrigerer Voll-DD erlaubt höheres `f` = mehr nutzbare Rendite im Korsett._

## Ehrliche Einordnung

- **Niedriger DD schlägt hohe Rohrendite im Prop-Kontext.** Die Regime-Version hat weniger Rohrendite, aber niedrigeren Drawdown → sie darf größer gehandelt werden. Genau deshalb ist DD-Kontrolle fürs Funded-Konto wichtiger als die höchste Backtest-Zahl.
- **Aus zweistelligen/dreistelligen Backtests werden ein- bis niedrig zweistellige Prozent im 6 %-Korsett** — das reicht fürs 5 %-Target, ist aber die realistische Größenordnung, keine Traumrendite.
- **Daily-Loss 4 % ist bei Swing-Trades selten bindend** — der Max-Drawdown greift zuerst.
- **Rationaler Schluss:** Die Basis-Version generalisiert out-of-sample am besten (siehe CANDIDATE_EVAL.md), die Regime-Version ist im Prop-Rahmen wegen des niedrigeren DD attraktiv. Shorts bringen im Prop-Kontext nichts (verlieren OOS). Der finale Beweis bleibt der gesperrte Holdout.

_Reproduzierbar: `python -m src.agent.prop_eval`._