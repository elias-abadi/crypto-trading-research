"""Registry: Familie -> Strategien. Das IST der fixierte Search Space (Code-Seite)."""
from src.strategies.breakout import DonchianBreakout
from src.strategies.composite import RegimeSwitch
from src.strategies.meanrev import BollingerRevert, RsiRevert
from src.strategies.priceaction import (
    FibEmaConfluence, FibGoldenPocket, FibGoldenPocketMS, MtfEmaTrend,
    TrendPocket, TrendPocketLS, TrendPocketRegime,
    TrendPocketBearStructure, TrendPocketBearSlope, TrendPocketBearCombined,
    TrendPocketUnified)
from src.strategies.confluence import SkConfluence
from src.strategies.mtf import MtfPullback
from src.strategies.reversal import SweepReclaim
from src.strategies.sk import SKFastTarget, SKMtfConfluence, SKSequence
from src.strategies.smc import (
    SmcOrderBlockTrend, SmcFvgFill, SmcSweepReclaim, SmcConfluence,
    HybridSmcTrendPocket, HybridSmcFvgTrend, HybridSmcAll,
    SmcBestOf, SmcAdaptive, SmcElite, SmcFinal, SmcVpoc,
    SmcFinalTrail, SmcStruct, SmcEquilibrium, SmcCombo)
from src.strategies.trend import EmaCross, TrendPullback
from src.strategies.volatility import SqueezeBreakout

FAMILIES = {
    "trend": [EmaCross, TrendPullback],
    "meanrev": [BollingerRevert, RsiRevert],
    "breakout": [DonchianBreakout],
    "volatility": [SqueezeBreakout],
    "composite": [RegimeSwitch],
    "priceaction": [FibGoldenPocket, FibGoldenPocketMS, MtfEmaTrend,
                    FibEmaConfluence, TrendPocket],
    "candidate": [TrendPocketRegime, TrendPocketLS,
                  TrendPocketBearStructure, TrendPocketBearSlope,
                  TrendPocketBearCombined],
    "unified": [TrendPocketUnified],
    "mtf": [MtfPullback],
    "confluence": [SkConfluence],
    "sk": [SKSequence, SKFastTarget, SKMtfConfluence],
    "reversal": [SweepReclaim],
    "smc": [SmcOrderBlockTrend, SmcFvgFill, SmcSweepReclaim, SmcConfluence,
            HybridSmcTrendPocket, HybridSmcFvgTrend, HybridSmcAll,
            SmcBestOf, SmcAdaptive, SmcElite, SmcFinal, SmcVpoc,
            SmcFinalTrail, SmcStruct, SmcEquilibrium, SmcCombo],
}


def get_family(family: str) -> list:
    if family not in FAMILIES:
        raise KeyError(f"Unbekannte Familie '{family}'. Erlaubt: {list(FAMILIES)}")
    return FAMILIES[family]


def get_strategy(name: str):
    for strategies in FAMILIES.values():
        for s in strategies:
            if s.name == name:
                return s
    raise KeyError(f"Unbekannte Strategie '{name}'")
