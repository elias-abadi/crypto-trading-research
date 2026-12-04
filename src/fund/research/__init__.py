"""Research-Schicht: Datenanalyse und Hypothesenpruefung.

screen  systematisches Screening aller Panel-Merkmale gegen Folgerenditen,
        mit Korrektur fuer Mehrfachvergleiche
"""
from src.fund.research.screen import ScreenHit, report, screen  # noqa: F401

__all__ = ["screen", "report", "ScreenHit"]
from src.fund.research.analyze import (lead_lag, redundancy,  # noqa: F401,E402
                                       report_redundancy)
from src.fund.research.regimes import quadrant_returns, summarize  # noqa: F401,E402
from src.fund.research.analyze import neutralized_ic  # noqa: F401,E402
from src.fund.research.analyze import clip_to_segment  # noqa: F401,E402
