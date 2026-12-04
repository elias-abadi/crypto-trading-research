"""Sprachmodell-Anbindung — mit einer harten Grenze.

## Wer darf, und wer nicht

    research    ja    Hypothesen formulieren, Literatur einordnen
    analytics   ja    Befunde in Worte fassen, Muster benennen
    data        NEIN  Datenqualitaet ist eine Messung, keine Meinung
    execution   NEIN  siehe unten
    evaluation  NEIN  Regeln entscheiden, nicht Beredsamkeit

`ask()` wirft bei jeder anderen Rolle. Das ist kein Stilhinweis, sondern die
Bedingung dafuer, dass der Live-Test etwas wert ist: die Ausfuehrungsinstanz
muss deterministisch, reproduzierbar und im Divergenz-Check nachrechenbar
bleiben. Ein Sprachmodell im Handelsloop zerstoert alle drei Eigenschaften auf
einmal — und zwar unbemerkt, weil das Ergebnis weiterhin plausibel aussieht.

Bei der Evalinstanz ist die Begruendung eine andere: sie entscheidet ueber
Kapital. Diese Entscheidungen stehen als Regeln in `contracts.py`, damit sie
vorab feststehen und nicht im Nachhinein begruendet werden koennen. Ein Modell,
das ueber Befoerderungen redet, wuerde genau diese Vorab-Bindung aufweichen.

## Ausfall ist ein Normalzustand, kein Fehler

Kein Anbieter, kein Schluessel, kein Netz, kaputtes JSON — in allen Faellen
gibt `ask()` `None` zurueck und der Aufrufer nimmt seinen deterministischen
Weg. Das Desk laeuft vollstaendig ohne LLM; das Modell ist eine Verbesserung
der Vorschlagsqualitaet, keine Voraussetzung fuer den Betrieb.

## Konfiguration

    DESK_LLM_PROVIDER   none (Vorgabe) | deepseek | anthropic
    DESK_LLM_MODEL      Modellname, sonst Provider-Vorgabe
    DEEPSEEK_API_KEY    fuer deepseek
    ANTHROPIC_API_KEY   fuer anthropic
    DESK_LLM_BUDGET_USD Monatsdeckel, Vorgabe 5.00

Der Monatsdeckel wird VOR jedem Aufruf gegen `llm_calls` geprueft. Ein
Agentensystem, das jahrelang laeuft, braucht eine Ausgabengrenze, die nicht
davon abhaengt, dass jemand hinschaut.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from typing import Any

ALLOWED_ROLES = {"research", "analytics"}

# Preise in USD je 1 Mio. Tokens (Eingabe, Ausgabe). Naeherungswerte fuer die
# Ausgabenschaetzung — bei Tarifaenderung hier anpassen.
PRICING: dict[str, tuple[float, float]] = {
    "deepseek-chat": (0.27, 1.10),
    "deepseek-reasoner": (0.55, 2.19),
    "claude-haiku-4-5-20251001": (1.00, 5.00),
    "claude-sonnet-5": (3.00, 15.00),
}

DEFAULT_MODEL = {"deepseek": "deepseek-chat",
                 "anthropic": "claude-haiku-4-5-20251001"}


class RoleNotAllowed(PermissionError):
    """Eine Instanz hat ein Sprachmodell angefragt, die keines benutzen darf."""


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    in_tokens: int = 0
    out_tokens: int = 0
    cost_usd: float = 0.0
    raw: dict = field(default_factory=dict)

    def json(self) -> Any | None:
        """Erstes JSON-Objekt oder -Array aus der Antwort.

        Modelle rahmen JSON gern in Prosa oder Codefences. Statt das per Prompt
        zu verbieten (was nicht zuverlaessig wirkt), wird hier geschnitten.
        """
        text = self.text.strip()
        fence = re.search(r"```(?:json)?\s*(.+?)```", text, re.S)
        if fence:
            text = fence.group(1).strip()
        for opener, closer in (("{", "}"), ("[", "]")):
            start = text.find(opener)
            end = text.rfind(closer)
            if start != -1 and end > start:
                try:
                    return json.loads(text[start:end + 1])
                except json.JSONDecodeError:
                    continue
        return None


def _cost(model: str, in_tok: int, out_tok: int) -> float:
    cin, cout = PRICING.get(model, (0.0, 0.0))
    return round(in_tok / 1e6 * cin + out_tok / 1e6 * cout, 6)


# --------------------------------------------------------------------------
# Anbieter
# --------------------------------------------------------------------------

def _post(url: str, headers: dict, payload: dict, timeout: int = 90) -> dict | None:
    import requests                       # lokal: das Desk laeuft auch ohne
    try:
        r = requests.post(url, headers=headers, json=payload, timeout=timeout)
    except Exception:                                        # noqa: BLE001
        return None
    if r.status_code != 200:
        return {"_error": f"HTTP {r.status_code}: {r.text[:300]}"}
    try:
        return r.json()
    except ValueError:
        return {"_error": "Antwort war kein JSON"}


def _deepseek(system: str, user: str, model: str, max_tokens: int,
              temperature: float) -> LLMResponse | dict:
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not key:
        return {"_error": "DEEPSEEK_API_KEY nicht gesetzt"}
    data = _post(
        "https://api.deepseek.com/chat/completions",
        {"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        {"model": model,
         "messages": [{"role": "system", "content": system},
                      {"role": "user", "content": user}],
         "max_tokens": max_tokens, "temperature": temperature, "stream": False})
    if data is None:
        return {"_error": "keine Verbindung"}
    if "_error" in data:
        return data
    try:
        text = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})
        it = int(usage.get("prompt_tokens", 0))
        ot = int(usage.get("completion_tokens", 0))
    except (KeyError, IndexError, TypeError):
        return {"_error": "unerwartetes Antwortformat"}
    return LLMResponse(text, "deepseek", model, it, ot, _cost(model, it, ot))


def _anthropic(system: str, user: str, model: str, max_tokens: int,
               temperature: float) -> LLMResponse | dict:
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        return {"_error": "ANTHROPIC_API_KEY nicht gesetzt"}
    data = _post(
        "https://api.anthropic.com/v1/messages",
        {"x-api-key": key, "anthropic-version": "2023-06-01",
         "Content-Type": "application/json"},
        {"model": model, "system": system, "max_tokens": max_tokens,
         "temperature": temperature,
         "messages": [{"role": "user", "content": user}]})
    if data is None:
        return {"_error": "keine Verbindung"}
    if "_error" in data:
        return data
    try:
        text = "".join(b.get("text", "") for b in data["content"]
                       if b.get("type") == "text")
        usage = data.get("usage", {})
        it = int(usage.get("input_tokens", 0))
        ot = int(usage.get("output_tokens", 0))
    except (KeyError, TypeError):
        return {"_error": "unerwartetes Antwortformat"}
    return LLMResponse(text, "anthropic", model, it, ot, _cost(model, it, ot))


PROVIDERS = {"deepseek": _deepseek, "anthropic": _anthropic}


# --------------------------------------------------------------------------
# Zugang
# --------------------------------------------------------------------------

def configured() -> dict:
    provider = os.environ.get("DESK_LLM_PROVIDER", "none").strip().lower()
    model = os.environ.get("DESK_LLM_MODEL", "").strip() or DEFAULT_MODEL.get(
        provider, "")
    key_env = {"deepseek": "DEEPSEEK_API_KEY",
               "anthropic": "ANTHROPIC_API_KEY"}.get(provider, "")
    return {
        "provider": provider,
        "model": model,
        "key_vorhanden": bool(os.environ.get(key_env, "").strip()) if key_env
                         else False,
        "budget_usd": float(os.environ.get("DESK_LLM_BUDGET_USD", "5.0") or 5.0),
        "aktiv": provider in PROVIDERS and bool(
            os.environ.get(key_env, "").strip()),
    }


def budget_left(conn) -> float:
    """Rest des Monatsdeckels. Ohne Verbindung: voller Deckel."""
    cfg = configured()
    if conn is None:
        return cfg["budget_usd"]
    from src.desk.store import llm_spend
    return round(cfg["budget_usd"] - llm_spend(conn, days=30)["kosten_usd"], 6)


def ask(role: str, purpose: str, system: str, user: str, conn=None,
        max_tokens: int = 1500, temperature: float = 0.7) -> LLMResponse | None:
    """Ein Aufruf. Gibt `None` zurueck, wenn irgendetwas nicht stimmt.

    Wirft ausschliesslich bei unerlaubter Rolle — das ist ein Programmierfehler
    und soll laut scheitern, waehrend ein fehlender Schluessel oder ein Netzausfall
    einfach in den deterministischen Weg fuehrt.
    """
    if role not in ALLOWED_ROLES:
        raise RoleNotAllowed(
            f"Instanz '{role}' darf kein Sprachmodell aufrufen. Erlaubt sind "
            f"{sorted(ALLOWED_ROLES)}. Ausfuehrung und Bewertung bleiben "
            "deterministisch — siehe Modul-Doku.")

    cfg = configured()
    prompt_hash = hashlib.sha256((system + "\x00" + user).encode()).hexdigest()[:32]

    def _log(ok: bool, err: str = "", resp: LLMResponse | None = None) -> None:
        if conn is None:
            return
        from src.desk.store import log_llm
        log_llm(conn, cfg["provider"], cfg["model"], role, purpose, prompt_hash,
                resp.in_tokens if resp else 0, resp.out_tokens if resp else 0,
                resp.cost_usd if resp else 0.0, ok, err)

    if not cfg["aktiv"]:
        return None                        # kein Anbieter: still, kein Logeintrag

    if budget_left(conn) <= 0:
        _log(False, "Monatsbudget erschoepft")
        return None

    fn = PROVIDERS[cfg["provider"]]
    out = fn(system, user, cfg["model"], max_tokens, temperature)
    if isinstance(out, dict):
        _log(False, str(out.get("_error", "unbekannt"))[:300])
        return None
    _log(True, "", out)
    return out


def ask_json(role: str, purpose: str, system: str, user: str, conn=None,
             max_tokens: int = 1500, temperature: float = 0.4,
             tries: int = 2) -> Any | None:
    """Wie `ask()`, gibt aber geparste Struktur zurueck — oder `None`.

    Niedrigere Temperatur als `ask()`: bei strukturierter Ausgabe ist Streuung
    kein Vorteil.
    """
    for attempt in range(tries):
        resp = ask(role, purpose, system, user, conn, max_tokens,
                   temperature if attempt == 0 else 0.1)
        if resp is None:
            return None
        parsed = resp.json()
        if parsed is not None:
            return parsed
    return None
