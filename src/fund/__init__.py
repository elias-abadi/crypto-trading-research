"""Multi-Asset Hedge Fund Layer.

Core (src/fund/core)   Panel-Fundament: (Datum x Asset) x Merkmale, Point-in-Time
                       ueber knowledge_dates. Provider bauen die Daten, sonst nichts.
Desks (src/fund/desks) unabhaengige Faktor-Agenten, ranken im Querschnitt
Factors                Einzeltest je Desk (IC, Long-Short-Spread) VOR dem Committee
Session                baut Merkmale einmal, gibt geschnittene Panels aus,
                       haelt den Holdout-Riegel
Universe               Assetliste, Segmentgrenzen, Kosten je Klasse

Der Charttechnik-Vorlaeufer (Validation -3,0 %) und das nie auf das Panel
portierte `learn.py` wurden am 27.07.2026 entfernt — beide waren nicht mehr
importierbar. In der Git-Historie stehen sie weiterhin.

Der laufende Betrieb liegt nicht mehr hier, sondern in src/desk/ (Agententeam)
und src/live/ (Handelstag). Dieser Layer liefert das Multi-Asset-Panel und die
Faktor-Desks.
"""
from src.fund.session import PanelSession
from src.fund.universe import load_universe

__all__ = ["PanelSession", "load_universe"]
