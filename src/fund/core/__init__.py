"""Core: Panel-Fundament + Provider-Registry.

Der Import der Provider-Module IST die Registrierung (@register_provider).
Neue Quelle -> Datei in core/providers/ anlegen und dort importieren.
"""
from src.fund.core.panel import Asset, Panel  # noqa: F401
from src.fund.core.provider import (PROVIDERS, PanelBuilder,  # noqa: F401
                                    get_provider, register_provider)
from src.fund.core import providers  # noqa: F401 - Registrierung

__all__ = ["Asset", "Panel", "PanelBuilder", "PROVIDERS", "get_provider",
           "register_provider"]
