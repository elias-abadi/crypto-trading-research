"""Konfiguration des Desks — einmal geladen, ueberall dieselbe.

Absichtlich duenn: ein Dictionary mit Zugriffshilfen, kein Framework. Die
einzige Logik hier ist die Uebersetzung der YAML-Werte in die Objekte, die
Zielfunktion und Guard erwarten.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml

from src.config import ROOT
from src.desk.objective import ObjectiveConfig
from src.prop.rules import BREAKOUT_5K_STEP1, PropRules

DESK_YAML = ROOT / "config" / "desk.yaml"
SECRETS = ROOT / "config" / "secrets.env"

RULEBOOKS: dict[str, PropRules] = {"breakout_5k_step1": BREAKOUT_5K_STEP1}


def load_secrets(path: Path | None = None) -> list[str]:
    """`config/secrets.env` in die Umgebung laden. Gibt die Namen zurueck.

    Die Datei ist in `.gitignore` und darf es nie verlassen. Bereits gesetzte
    Umgebungsvariablen gewinnen — so laesst sich ein Schluessel fuer einen
    einzelnen Lauf ueberschreiben, ohne die Datei anzufassen.

    Format, eine Zuweisung je Zeile, `#` ist ein Kommentar:

        DESK_LLM_PROVIDER=deepseek
        DEEPSEEK_API_KEY=sk-...

    Warum eine Datei und nicht der Windows-Task: ein Scheduler-Task fuehrt das
    Skript ohne die interaktive Benutzerumgebung aus. Ein per `setx` gesetzter
    Schluessel ist dort zwar sichtbar, aber der Zusammenhang zum Projekt geht
    verloren — und damit die Chance, ihn beim Aufraeumen wiederzufinden.
    """
    p = Path(path) if path else SECRETS
    if not p.exists():
        return []
    geladen = []
    # `utf-8-sig` statt `utf-8`: Windows-Editoren und PowerShells `Out-File`
    # schreiben eine Byte-Order-Mark an den Dateianfang. Mit `utf-8` gelesen
    # heisst die erste Variable dann "﻿DESK_LLM_PROVIDER" und wird still
    # ignoriert — der Schluessel ist scheinbar gesetzt und wirkt trotzdem nicht.
    for zeile in p.read_text(encoding="utf-8-sig").splitlines():
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#") or "=" not in zeile:
            continue
        name, _, wert = zeile.partition("=")
        name, wert = name.strip(), wert.strip().strip('"').strip("'")
        if name and wert and not os.environ.get(name):
            os.environ[name] = wert
            geladen.append(name)
    return geladen


@lru_cache(maxsize=1)
def load(path: str | None = None) -> dict:
    p = Path(path) if path else DESK_YAML
    if not p.exists():
        return {}
    with open(p, encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def section(name: str) -> dict:
    return dict(load().get(name, {}) or {})


def account_size() -> float:
    return float(section("konto").get("groesse_usd", 5000.0))


def is_live() -> bool:
    return str(section("konto").get("modus", "paper")).lower() == "live"


def rules() -> PropRules:
    key = str(section("konto").get("regelwerk", "breakout_5k_step1"))
    return RULEBOOKS.get(key, BREAKOUT_5K_STEP1)


def objective() -> ObjectiveConfig:
    z = section("ziel")
    return ObjectiveConfig(
        mode=str(z.get("modus", "compounding")),
        horizon_days=int(z.get("horizont_tage", 252)),
        n_paths=int(z.get("pfade", 5000)),
        dd_tolerance=float(z.get("dd_toleranz", 0.15)),
        p_max=float(z.get("p_max", 0.10)),
        rules=rules(),
    )
