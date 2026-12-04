"""Desks. Import = Registrierung.

Neues Desk: Datei anlegen mit @register_desk, hier importieren, fertig —
Faktor-Bewertung, Committee, Logging und Scoring ziehen es automatisch mit.

Die alten Charttechnik-Desks liegen unter src/fund/legacy/ und sind bewusst
NICHT registriert (Validation-Ergebnis: -3.0% gegen BTC +67%).
"""
from src.fund.desks.base import (DESKS, Desk, DeskContext, View,  # noqa: F401
                                 get_desk, register_desk)
from src.fund.desks import (carry, defensive, liquidity, macro_momentum,  # noqa: F401
                            macro_regime, momentum, quality, tsmom, value)

__all__ = ["DESKS", "Desk", "DeskContext", "View", "get_desk", "register_desk"]
