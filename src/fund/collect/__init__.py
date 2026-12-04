"""Eigene Datenerhebung fuer Daten ohne abrufbare Historie.

binance_collector  Open Interest, Long/Short-Ratios, Taker-Volumen,
                   Orderbuchtiefe und Spreads — alles nur 21-30 Tage
                   rueckwirkend verfuegbar, ab jetzt dauerhaft archiviert.
"""
from src.fund.collect.binance_collector import run, status  # noqa: F401

__all__ = ["run", "status"]
