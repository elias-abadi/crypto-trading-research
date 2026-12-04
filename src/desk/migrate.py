"""Einmalige Uebernahme des Bestands in das Desk-Gedaechtnis.

Idempotent — mehrfaches Ausfuehren aendert nichts. Was hier passiert:

1. Die im Code vorhandenen Pods werden registriert.
2. `crypto_tsmom` bekommt eine Uebergangsstufe (Begruendung unten).
3. Die dokumentierten Erkenntnisse aus `docs/LIVE.md` und `docs/FUND.md`
   werden zu Ueberzeugungen mit Verfallsdatum.
4. Die sechs widerlegten eigenen Hypothesen werden als solche eingetragen.

## Warum Punkt 3 und 4 der eigentliche Wert dieses Skripts sind

Ein Agententeam, das bei null anfaengt, testet in den ersten Monaten wieder,
was das Projekt schon weiss — und schlimmer, es testet wieder, was das Projekt
schon widerlegt hat. Der Trial-Zaehler bestraft das, ohne es zu verhindern.
Das Startgedaechtnis ist die Verhinderung.

## Punkt 2 ist eine bewusste Ausnahme, und sie wird protokolliert

Nach den Regeln in `contracts.py` startet jede Strategie in `proposed` und
braucht 60 Tage `shadow`, bevor sie Kapital sieht. `crypto_tsmom` hat aber
bereits ein bestandenes Aufnahmeprotokoll (dokumentiert: Krypto-Holdout
Sharpe 0,85; einziger Pod mit positivem Netto-Sharpe nach Haltekosten) und
laeuft seit dem 27.07.2026 im Paper-Betrieb.

Ihn zurueck auf `proposed` zu setzen hiesse, das Buch zwei Monate stillzulegen,
um eine Historie neu zu erzeugen, die bereits existiert. Er startet deshalb in
`probation` (15 % Kapital) mit `decided_by='migration'` im Lebenslauf — die
Ausnahme steht damit dauerhaft sichtbar in seiner Akte und nicht in einer
Fussnote.

Was NICHT angerechnet wird, ist die Live-Reproduzierbarkeit: der
Divergenz-Check laeuft ab dem ersten Tag mit und stuft bei einem einzigen
Befund sofort zurueck. Genau der Teil, der sich nicht backtesten laesst, wird
also nicht geschenkt.

`funding_carry` und `xs_momentum` bleiben in `proposed`. Sie sind an Huerde 4
des Aufnahmeprotokolls gescheitert (Netto ueber Kosten: -0,25 und -0,40 nach
Haltekosten) und haben im Buch nichts verloren, solange die Swap-Frage nicht
geklaert ist.
"""
from __future__ import annotations

from src.desk import store
from src.desk.instances.execution import sync_registry

# --------------------------------------------------------------------------
# Was das Projekt bereits weiss
# --------------------------------------------------------------------------
# ttl_days=None heisst strukturell: aendert sich nur mit der Plattform oder der
# Methodik, nicht mit dem Markt. Alles Marktabhaengige bekommt ein Verfallsdatum.

BELIEFS: list[dict] = [
    # --- Plattform ---------------------------------------------------------
    dict(domain="plattform", confidence=0.90, ttl_days=None,
         source="docs/LIVE.md",
         claim="Breakout berechnet neben der Kommission (0,04 % je Seite) einen "
               "Overnight-Swap von 0,033 % pro Tag auf offene Positionen — rund "
               "12 % p.a. auf das Bruttoexposure.",
         evidence={"offene_frage": "Wird der Swap auf BRUTTO oder auf NETTO "
                                   "berechnet? Bei Netting waere ein "
                                   "marktneutrales Buch fast gebuehrenfrei und "
                                   "die gesamte Pod-Bewertung hinfaellig.",
                   "status": "beim Support angefragt, unbeantwortet"}),
    dict(domain="plattform", confidence=0.85, ttl_days=None,
         source="docs/LIVE.md",
         claim="Eine Gebuehr auf das Bruttoexposure bestraft marktneutrale "
               "Konstruktionen doppelt: sie brauchen Brutto 2,0 fuer Netto 0 "
               "und zahlen damit zweimal Finanzierung fuer dieselbe Position. "
               "Querschnittspraemien in Krypto (5-15 % brutto) liegen unter "
               "dieser Huerde.",
         evidence={"funding_carry_netto_pa": -0.040,
                   "xs_momentum_netto_pa": -0.079}),
    dict(domain="plattform", confidence=0.90, ttl_days=None,
         source="docs/LIVE.md",
         claim="Bei einem 5k-Konto sind hoechstens rund 30 Positionen handelbar. "
               "Ein Buch mit 145 Positionen ergibt Positionsgroessen von 1-20 "
               "USD — im Backtest ein Buch, das es nie gab.",
         evidence={"fix": "GuardConfig.max_positions = 30"}),

    # --- Kosten ------------------------------------------------------------
    dict(domain="kosten", confidence=0.70, ttl_days=180,
         source="runs/live/wochenbericht",
         claim="Das Kostenmodell von 6 bp je Seite trifft die gemessene "
               "Realitaet: Kommission 4 bp plus umschlaggewichteter Halbspread "
               "~2 bp ergibt einen Faktor um 1,0.",
         evidence={"messpunkte": 30, "median_halbspread_bps": 1.4,
                   "faktor": 1.02}),
    dict(domain="daten", confidence=0.80, ttl_days=None,
         source="docs/LIVE.md",
         claim="Die Spread-Messung nutzt Binance als Naeherung fuer die "
               "Kraken-Infrastruktur, auf der Breakout laeuft. Fuer die "
               "Groessenordnung reicht das; fuer eine genaue Aussage braucht es "
               "ein echtes Konto.",
         evidence={"art": "bekannte Einschraenkung, nicht behebbar ohne Konto"}),

    # --- Strategie ---------------------------------------------------------
    dict(domain="strategie", confidence=0.70, ttl_days=365,
         source="docs/LIVE.md",
         claim="crypto_tsmom ist der einzige Pod mit positivem Netto-Sharpe "
               "nach Haltekosten (0,74-0,76). Der niedrige Umschlag (6,7 %/Tag "
               "gegen 11,8 %) ist die halbe Erklaerung.",
         evidence={"brutto": 0.82, "netto_6bp": 0.80, "netto_15bp": 0.76}),
    dict(domain="strategie", confidence=0.80, ttl_days=None,
         source="docs/LIVE.md",
         claim="Die Vollstichproben-Korrelation zwischen Pods ist als "
               "Diversifikationsmass wertlos. Sie lag bei 0,03-0,08, waehrend "
               "sie im gemeinsamen Verlustjahr auf 0,36 stieg. Massgeblich ist "
               "die Korrelation im Stress.",
         evidence={"voll": 0.08, "im_verlustjahr": 0.36}),
    dict(domain="strategie", confidence=0.75, ttl_days=365,
         source="docs/LIVE.md",
         claim="Alle drei bisherigen Pods verlieren 2023 gemeinsam. Die "
               "Regime-Luecke ist nicht geschlossen — auch crypto_tsmom "
               "schliesst sie nicht.",
         evidence={"2023": {"crypto_tsmom": -0.47, "funding_carry": -0.91,
                            "xs_momentum": -0.77}}),
    dict(domain="strategie", confidence=0.70, ttl_days=365,
         source="docs/LIVE.md",
         claim="Risk Parity schlaegt bei wenigen Pods die naive "
               "Gleichgewichtung nicht (-0,74 gegen -0,03). Die Allocator-"
               "Schicht bleibt statisch, bis mehr Pods vorhanden sind.",
         evidence={"vorab_festgelegtes_kriterium": True}),

    # --- Daten -------------------------------------------------------------
    dict(domain="daten", confidence=0.90, ttl_days=None,
         source="src/live/perpdata.py",
         claim="Das Perp-Universum enthaelt nur heute handelbare Symbole. Die "
               "Verlierer-Seite fehlt, wodurch ein Short-Bein im Querschnitt "
               "besser aussieht als es war.",
         evidence={"art": "Survivorship, nicht behebbar mit freien Daten"}),
    dict(domain="daten", confidence=0.90, ttl_days=None,
         source="docs/LIVE.md",
         claim="Gepeggte Produkte muessen ueber die realisierte Vola "
               "gefiltert werden, nicht ueber Namenslisten. USDCUSDT hat 0,8 % "
               "Jahresvola und bekam durch 1/Vola-Gewichtung das Hundertfache "
               "an Gewicht.",
         evidence={"gefunden_durch": "Live-Orderliste, nicht durch den Backtest",
                   "riegel": ["perpdata.load(min_annual_vol)", "Pod-Untergrenze"]}),

    # --- Methodik ----------------------------------------------------------
    dict(domain="methodik", confidence=0.95, ttl_days=None,
         source="src/live/postmortem.py",
         claim="Bei acht Wochen Historie liegt der Standardfehler auf dem "
               "gemessenen Sharpe bei etwa +-2,5. In diesem Fenster ist keine "
               "Aussage ueber Alpha moeglich — lernbar sind nur "
               "Ausfuehrungskosten, Divergenz, Datenintegritaet und Umschlag.",
         evidence={"folge": "Kalibrierung statt PnL als Lernsignal"}),
    dict(domain="methodik", confidence=0.85, ttl_days=None,
         source="docs/LIVE.md",
         claim="Ein Drawdown-Schwellwert muss in Einheiten der eigenen Vola "
               "formuliert sein, nicht als absoluter Prozentwert. 15 % "
               "Drawdown auf einer Kurve mit 20 % Jahresvola ist ein normales "
               "Quartal.",
         evidence={"urspruenglicher_fehler": "dd_kill als fester Prozentwert"}),
]

# --------------------------------------------------------------------------
# Was das Projekt bereits widerlegt hat
# --------------------------------------------------------------------------
# Ein Protokoll, das nur Erfolge kennt, testet dieselben Sackgassen mehrfach.

REFUTED: list[dict] = [
    dict(question="Ist Multi-Asset-TSMOM gegen ein 5-%-Profit-Target "
                  "chancenlos?",
         rationale="CAGR 5,4 % gegen ein Target von 5 % sieht nach zu wenig "
                   "Luft aus.",
         testable="Pass-Rate unter 20 % waere die Bestaetigung.",
         note="WIDERLEGT: bei nur 6,3 % Jahresvola ist 2,3-facher Hebel "
              "moeglich, Pass-Rate 46,8 %. Fuer ein Prop-Konto zaehlt Sharpe "
              "bei wenig Vola, nicht die Rendite."),
    dict(question="Senkt partielle Anpassung den Umschlag ohne Signalverlust?",
         rationale="Gaerleanu/Pedersen: bei Transaktionskosten ist langsames "
                   "Nachziehen optimal.",
         testable="Brutto-Sharpe muss beim Verlangsamen stabil bleiben.",
         note="WIDERLEGT: der Brutto-Sharpe faellt mit der Verlangsamung "
              "(0,31 -> -0,63). Die Signale sind kurzlebig, nicht langsam "
              "zerfallend."),
    dict(question="Taugt ein absoluter Prozentwert als Drawdown-Kill-Schwelle?",
         rationale="Einfach, verstaendlich, ueblich.",
         testable="Die Schwelle muesste ueber verschiedene Pods hinweg "
                  "vergleichbar greifen.",
         note="WIDERLEGT: Spezifikationsfehler. 15 % Drawdown auf einer Kurve "
              "mit 20 % Jahresvola ist ein normales Quartal. Schwelle gehoert "
              "in Vola-Einheiten."),
    dict(question="Kostet die taegliche Guard-Neuskalierung 0,2 Sharpe?",
         rationale="Haeufiges Nachskalieren erzeugt Umschlag.",
         testable="Abschalten muesste den Sharpe um diesen Betrag heben.",
         note="WIDERLEGT: falsch zugerechnet. Die Verbesserung kam daher, dass "
              "die Variante den Guard insgesamt grosszuegiger stellte "
              "(sigma_day 2,5 -> 0,5). Zwei Aenderungen als eine gelesen."),
    dict(question="Ist Order-Flow-Imbalance der naechste Pod-Kandidat?",
         rationale="Mikrostruktur-Signal mit hoher Frequenz und Breite.",
         testable="Periodenstabilitaet ueber mindestens 3/4 der Halbjahre.",
         note="WIDERLEGT: imbalance_3pct ist in Commit a4cda39 bereits an der "
              "Periodenstabilitaet gescheitert (2 von 6 Halbjahren drehen das "
              "Vorzeichen, darunter das juengste)."),
    dict(question="Schliesst crypto_tsmom die Regime-Luecke von 2023?",
         rationale="Gerichtete Trendfolge hat eine andere Auszahlungsform als "
                   "die marktneutralen Pods.",
         testable="crypto_tsmom muesste 2023 positiv sein.",
         note="WIDERLEGT: 2023 ebenfalls negativ (-0,47). Das Buch wurde "
              "besser, weil ein STARKER Pod dazukam, nicht wegen "
              "Gegenlaeufigkeit."),
    dict(question="Traegt eine Zielfunktion, die den Ruin als Strafterm "
                  "'- lambda * P(Schaden)' fuehrt?",
         rationale="Einfacher als eine Nebenbedingung und stetig "
                   "differenzierbar.",
         testable="Die Fitness muesste ein inneres Optimum in der "
                  "Positionsgroesse haben.",
         note="WIDERLEGT beim Bau von src/desk/objective.py: bei moderater "
              "Vola wird die Toleranz nie erreicht, die Strafe ist null, und "
              "das Median-Wachstum steigt monoton bis zur Gittergrenze. Der "
              "Ruin gehoert als harte Nebenbedingung formuliert."),
]

MIGRATION_PODS: dict[str, tuple[str, str]] = {
    "crypto_tsmom": ("probation",
                     "Uebernahme: Aufnahmeprotokoll dokumentiert bestanden "
                     "(Krypto-Holdout Sharpe 0,85; einziger Pod mit positivem "
                     "Netto-Sharpe nach Haltekosten), laeuft seit 27.07.2026 "
                     "im Paper-Betrieb. Live-Reproduzierbarkeit wird NICHT "
                     "angerechnet — der Divergenz-Check laeuft mit."),
}


def run(conn=None, verbose: bool = True) -> dict:
    own = conn is None
    conn = conn or store.connect()
    out = {"pods": {}, "beliefs": 0, "hypothesen": 0, "stufen": []}

    try:
        # --- 1. Pods registrieren -------------------------------------------
        out["pods"] = sync_registry(conn)

        # --- 2. Uebergangsstufen --------------------------------------------
        for name, (stage, reason) in MIGRATION_PODS.items():
            row = store.get_strategy(conn, name)
            if row is None:
                continue
            if row["stage"] == "proposed":
                store.set_stage(conn, name, stage, reason,
                                {"art": "einmalige Uebernahme"},
                                decided_by="migration")
                out["stufen"].append(f"{name} -> {stage}")

        # --- 3. Ueberzeugungen ----------------------------------------------
        vorhanden = {b["claim"][:80] for b in store.beliefs(conn, status=None)}
        for b in BELIEFS:
            if b["claim"][:80] in vorhanden:
                continue
            store.add_belief(conn, b["domain"], b["claim"], b["confidence"],
                             b.get("evidence"), b.get("source", ""),
                             b.get("ttl_days", 365))
            out["beliefs"] += 1

        # --- 4. Widerlegte Hypothesen ----------------------------------------
        bekannt = store.known_questions(conn)
        for h in REFUTED:
            key = " ".join(h["question"].lower().split())
            if key in bekannt:
                continue
            hid = store.add_hypothesis(conn, h["question"], h["rationale"],
                                       h["testable"], origin="human")
            store.close_hypothesis(conn, hid, "refuted", h["note"])
            out["hypothesen"] += 1

        if verbose:
            print("-" * 84)
            print("UEBERNAHME IN DAS DESK-GEDAECHTNIS")
            print("-" * 84)
            p = out["pods"]
            print(f"  Pods       {len(p['neu'])} neu, {p['bekannt']} bekannt, "
                  f"{len(p['geaendert'])} mit geaendertem spec_hash")
            for s in out["stufen"]:
                print(f"             {s}")
            print(f"  Wissen     {out['beliefs']} Ueberzeugungen uebernommen")
            print(f"  Sackgassen {out['hypothesen']} widerlegte Hypothesen "
                  "eingetragen")
            print()
            print("  Die widerlegten Hypothesen sind der wertvollste Teil: sie")
            print("  verhindern, dass die Researchinstanz dieselben Sackgassen")
            print("  ein zweites Mal als neue Idee vorschlaegt.")
            print("-" * 84)
        return out
    finally:
        if own:
            conn.close()


if __name__ == "__main__":
    run()
