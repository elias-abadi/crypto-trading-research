"""Pods — die Bausteine der Instanz.

Ein Pod ist eine eigenstaendige Strategie mit eigener Datenquelle, eigener
Renditequelle und eigener Schattenkurve. Er kennt weder die anderen Pods noch
das Risikobudget, das er bekommt: er liefert immer ein Buch mit Brutto 1.0, die
Groesse macht der Allocator und danach der Guard.

Nach der Aufnahme durchs Gate ist ein Pod **eingefroren**. Der Hash seiner
Quelldatei liegt in `db/live.db`; aendert er sich, ist die Schattenkurve ab
diesem Punkt kein Track Record mehr.
"""
from src.live.pods.base import POD_REGISTRY, Pod, PodContext, register_pod

__all__ = ["Pod", "PodContext", "register_pod", "POD_REGISTRY"]
