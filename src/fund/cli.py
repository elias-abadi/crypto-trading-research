"""Fund-CLI (Panel-Welt). Kommandos:

    providers                 Registrierte Datenquellen
    desks                     Desks, Mandat, Literaturquelle
    panel --as-of DATUM       Panel bauen und inspizieren
    factors --segment train   Faktor-Einzeltest VOR dem Committee
    universe                  Universum und Segmentgrenzen

Committee, Backtest und die interaktive Sitzung liegen bis zum Port auf die
Panel-Struktur unter src/fund/legacy/ (Stufe 3).
"""
from __future__ import annotations

import argparse

import pandas as pd

from src.fund.core import PROVIDERS
from src.fund.desks import DESKS
from src.fund.factors import evaluate_all
from src.fund.guard import holdout_start
from src.fund.session import PanelSession
from src.fund.universe import load_universe

LINE = "-" * 92
DEFAULT_PROVIDERS = ["prices", "macro", "derived"]


def _session(args, providers=None) -> PanelSession:
    cfg = load_universe()
    universe = list(cfg.assets)
    names = providers or list(args.providers or DEFAULT_PROVIDERS)

    if getattr(args, "equities", 0):
        from src.fund.core.providers.fundamentals_sec import build_equity_universe
        stocks = build_equity_universe(args.equities)
        universe += stocks
        if "fundamentals" not in names:
            names.append("fundamentals")
        print(f"Aktien-Universum: {len(stocks)} Namen (SEC-Tickerliste, "
              f"survivorship-behaftet)")

    s = PanelSession(providers=names, universe=universe, cfg=cfg,
                     allow_holdout=getattr(args, "allow_holdout", False))
    return s.build()


def cmd_providers(args) -> None:
    print(f"{'PROVIDER':<16}{'DEPS':<16}{'NETZ':<7}MERKMALE")
    for name in sorted(PROVIDERS):
        spec = PROVIDERS[name].spec
        deps = ",".join(spec.depends_on) or "-"
        net = "ja" if spec.requires_network else "nein"
        print(f"{name:<16}{deps:<16}{net:<7}{', '.join(spec.provides)}")
        print(f"{'':16}{spec.description}")


def cmd_desks(args) -> None:
    print(f"{'DESK':<16}{'ART':<13}{'HORIZ':<7}{'KLASSEN':<26}MERKMALE")
    for name, d in sorted(DESKS.items()):
        classes = ",".join(d.asset_classes) if d.asset_classes else "alle"
        print(f"{name:<16}{d.kind:<13}{d.horizon_days:<7}{classes:<26}"
              f"{', '.join(d.uses)}")
        print(f"{'':16}{d.mandate}")
        if d.reference:
            print(f"{'':16}Quelle: {d.reference}")


def cmd_universe(args) -> None:
    cfg = load_universe()
    print(f"{'SEGMENT':<14}{'VON':<14}{'BIS':<14}STATUS")
    for seg in ("train", "validation", "holdout"):
        start, end = cfg.splits[seg]
        end_s = str(end.date()) if end is not None else "heute"
        status = "GESPERRT" if seg == "holdout" else "offen"
        print(f"{seg:<14}{str(start.date()):<14}{end_s:<14}{status}")
    print()
    counts = {}
    for a in cfg.assets:
        counts[a.asset_class] = counts.get(a.asset_class, 0) + 1
    print(f"{'ASSETKLASSE':<18}{'N':>4}   KOSTEN")
    for klass, n in sorted(counts.items()):
        print(f"{klass:<18}{n:>4}   {cfg.cost(klass):.2%}")
    print(f"\nMakro-Reihen: {len(cfg.fred)} (FRED)")


def cmd_panel(args) -> None:
    s = _session(args)
    p = s.panel(args.as_of or str(holdout_start().date()))
    print()
    print(LINE)
    print(f"Panel as_of {p.as_of.date()} | {len(p.assets)} Assets | "
          f"Segment {load_universe().segment_of(p.as_of)}")
    if s.capped_calls:
        print(f"  ! as_of auf {p.as_of.date()} gedeckelt (Holdout gesperrt)")
    if p.degraded:
        print(f"  ! degradiert: {p.degraded}")
    print(LINE)
    print(p.stats().to_string(index=False))
    if args.stats:
        return
    print()
    cols = [c for c in ["close", "mom_12_1", "vol_60d", "beta_spy"]
            if c in p.feature_names]
    xs = p.cross_section(cols).dropna(how="all")
    print(xs.head(args.head).round(4).to_string())


def cmd_factors(args) -> None:
    s = _session(args)
    names = args.desks or [n for n, d in DESKS.items() if d.kind == "directional"]
    desks = [DESKS[n] for n in names if n in DESKS]
    print(f"\nFaktor-Einzeltest, Segment '{args.segment}', Schritt {args.step}\n")
    df = evaluate_all(s, desks, segment=args.segment, step=args.step)
    print()
    print(LINE)
    print(df.to_string(index=False))
    print(LINE)
    print("IC = Rangkorrelation Signal vs. Folgerendite im Querschnitt.")
    print("Faustregel |t(IC)| > 2. Ueberlappende Horizonte machen t optimistisch.")
    print("breadth = Assets je Termin. IR ~ IC * sqrt(breadth): ohne Breite ist")
    print("ein kleiner IC grundsaetzlich nicht nachweisbar.")
    if args.out:
        df.to_csv(args.out, index=False)
        print(f"\nGeschrieben: {args.out}")


def main() -> None:
    ap = argparse.ArgumentParser(prog="fund", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--providers", nargs="*", default=None)
    ap.add_argument("--equities", type=int, default=0,
                    help="N Einzelaktien aus der SEC-Liste dazunehmen")
    ap.add_argument("--allow-holdout", action="store_true",
                    help="Betriebsregel #2 bewusst oeffnen; Zugriff wird geloggt")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("providers").set_defaults(func=cmd_providers)
    sub.add_parser("desks").set_defaults(func=cmd_desks)
    sub.add_parser("universe").set_defaults(func=cmd_universe)

    s = sub.add_parser("panel")
    s.add_argument("--as-of", default=None)
    s.add_argument("--stats", action="store_true")
    s.add_argument("--head", type=int, default=15)
    s.set_defaults(func=cmd_panel)

    s = sub.add_parser("factors")
    s.add_argument("--segment", default="train",
                   choices=["train", "validation", "holdout"])
    s.add_argument("--step", default="1ME")
    s.add_argument("--desks", nargs="*", default=None)
    s.add_argument("--out", default=None)
    s.set_defaults(func=cmd_factors)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
