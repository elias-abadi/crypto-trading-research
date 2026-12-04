"""Aufnahmeprotokoll fuer neue Pods — das Ventil gegen die eigene Suche.

Ein Vorschlag wird nicht danach beurteilt, wie gut er aussieht, sondern ob er
ein festes Protokoll besteht. Und **jeder gepruefte Vorschlag erhoeht den
Trial-Zaehler** — auch der abgelehnte, auch der nie gehandelte. Damit steigt
die Latte fuer alle folgenden Pods automatisch. Das System bestraft sein
eigenes Suchen.

Die Zaehlung liegt in `db/runs.db` (Tabelle `trials`), also dort, wo sie schon
fuer die Deflated-Sharpe-Rechnung des Forschungsteils gefuehrt wird. Zwei
getrennte Zaehler waeren zwei getrennte Luegen.

## Die sieben Huerden

1. **A priori.** Literaturquelle oder oekonomische Begruendung VOR dem ersten
   Lauf. Ein Pod, dessen Begruendung nach dem Ergebnis geschrieben wurde, ist
   kein Kandidat.
2. **Eigene Renditequelle.** Nicht dieselbe Praemie wie ein bestehender Pod in
   anderer Verpackung.
3. **Breite.** Genug Instrumente, dass ein IC ueberhaupt nachweisbar waere.
4. **Netto ueber Kosten.** Mit vollem Kostenmodell inklusive Haltekosten —
   genau hier sind `funding_carry` und `xs_momentum` gestorben.
5. **Periodenstabilitaet.** Kein Vorzeichenwechsel in mehr als einem Viertel
   der Teilperioden. Daran ist `imbalance_3pct` gescheitert.
6. **Korrelation im Stress.** Nicht die Vollstichproben-Korrelation, sondern
   die im schlechtesten Jahr der bestehenden Pods. Die Vollstichprobe hat bei
   uns 0,03 gezeigt, wo im Verlustjahr 0,36 stand.
7. **Buch-Beitrag.** Der Satz MIT dem Pod muss den Satz OHNE ihn schlagen —
   an der Fitness, nicht am Einzel-Sharpe.

Huerde 7 ist die, an der zwei von drei bestehenden Pods heute scheitern
wuerden. Sie steht bewusst am Ende: ein Pod kann alles andere bestehen und
trotzdem nichts beitragen.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone

from src.config import DB_PATH


@dataclass
class Huerde:
    name: str
    frage: str
    bestanden: bool | None = None
    beleg: str = ""

    def zeile(self) -> str:
        mark = {True: "JA  ", False: "NEIN", None: "?   "}[self.bestanden]
        return f"  [{mark}] {self.name:<26}{self.beleg}"


@dataclass
class Antrag:
    pod: str
    begruendung: str
    referenz: str
    huerden: list[Huerde] = field(default_factory=list)

    @property
    def bestanden(self) -> bool:
        return bool(self.huerden) and all(h.bestanden for h in self.huerden)

    def offen(self) -> list[str]:
        return [h.name for h in self.huerden if h.bestanden is None]


def neuer_antrag(pod: str, begruendung: str, referenz: str) -> Antrag:
    return Antrag(pod=pod, begruendung=begruendung, referenz=referenz, huerden=[
        Huerde("a_priori", "Begruendung VOR dem ersten Lauf dokumentiert?"),
        Huerde("eigene_quelle", "Andere Renditequelle als jeder bestehende Pod?"),
        Huerde("breite", "Genug Instrumente fuer einen nachweisbaren IC?"),
        Huerde("netto_ueber_kosten", "Sharpe > 0 MIT Halte- und Umschlagkosten?"),
        Huerde("periodenstabil", "Vorzeichen in >= 3/4 der Teilperioden gleich?"),
        Huerde("stress_korrelation", "Korrelation im schlechtesten Jahr < 0,5?"),
        Huerde("buch_beitrag", "Fitness MIT Pod > Fitness OHNE Pod?"),
    ])


def zaehle_trial(beschreibung: str, ergebnis: str, db=None) -> int:
    """Trial protokollieren und den aktuellen Stand zurueckgeben.

    Wird bei JEDER Pruefung aufgerufen, auch bei Ablehnung. Genau das ist der
    Sinn: die Zahl der Versuche ist die Basis der Deflated-Sharpe-Latte, und
    verschwiegene Versuche machen sie wertlos.
    """
    conn = sqlite3.connect(db or DB_PATH)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS pod_trials ("
        " trial_id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " ts TEXT NOT NULL, beschreibung TEXT NOT NULL, ergebnis TEXT NOT NULL)")
    conn.execute(
        "INSERT INTO pod_trials (ts, beschreibung, ergebnis) VALUES (?,?,?)",
        (datetime.now(timezone.utc).isoformat(), beschreibung, ergebnis))
    conn.commit()
    n = conn.execute("SELECT COUNT(*) FROM pod_trials").fetchone()[0]
    conn.close()
    return int(n)


def pruefe(antrag: Antrag, db=None) -> dict:
    ergebnis = ("BESTANDEN" if antrag.bestanden
                else "OFFEN" if antrag.offen() else "ABGELEHNT")
    n = zaehle_trial(f"Pod {antrag.pod}: {antrag.begruendung[:120]}", ergebnis, db)
    return {"pod": antrag.pod, "ergebnis": ergebnis, "trial_nr": n,
            "offen": antrag.offen(),
            "huerden": {h.name: h.bestanden for h in antrag.huerden}}


def render(antrag: Antrag, res: dict) -> str:
    L = "-" * 88
    lines = [L, f"GATE   Pod '{antrag.pod}'", L,
             f"  Begruendung: {antrag.begruendung}",
             f"  Referenz:    {antrag.referenz}", ""]
    lines += [h.zeile() for h in antrag.huerden]
    lines += ["", f"  ERGEBNIS: {res['ergebnis']}   (Trial Nr. {res['trial_nr']})"]
    if res["offen"]:
        lines.append(f"  Offen: {', '.join(res['offen'])}")
    lines.append("")
    lines.append(f"  Jede Pruefung erhoeht den Trial-Zaehler auf {res['trial_nr']} —")
    lines.append("  auch diese. Die Latte fuer den naechsten Pod steigt dadurch.")
    lines.append(L)
    return "\n".join(lines)


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pod", required=True)
    ap.add_argument("--begruendung", required=True)
    ap.add_argument("--referenz", default="")
    ap.add_argument("--bestanden", nargs="*", default=[],
                    help="Namen der bestandenen Huerden")
    ap.add_argument("--gescheitert", nargs="*", default=[])
    a = ap.parse_args()

    antrag = neuer_antrag(a.pod, a.begruendung, a.referenz)
    for h in antrag.huerden:
        if h.name in a.bestanden:
            h.bestanden = True
        elif h.name in a.gescheitert:
            h.bestanden = False
    res = pruefe(antrag)
    print(render(antrag, res))
    print(json.dumps(res, indent=1))
