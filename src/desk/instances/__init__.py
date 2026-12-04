"""Die fuenf Instanzen des Desks.

Jede hat eine `run(conn, **kwargs) -> InstanceReport`-Funktion und ein
Mandat, das sie nicht ueberschreiten darf. Die Schreibrechte sind die
eigentliche Architektur:

    Instanz      darf schreiben                       darf NICHT
    ---------------------------------------------------------------------
    data         findings, predictions                Strategien, Kapital
    analytics    findings, beliefs, predictions       Strategien, Kapital
    research     hypotheses, strategies(proposed)     Kapital, Live-Parameter
    execution    signals, marks, orders               Strategien, beliefs
    evaluation   lifecycle, capital, predictions      Signale, Marktdaten

Der wichtigste Eintrag ist die letzte Spalte der Research-Zeile: die Instanz,
die neue Ideen erzeugt, darf keinen laufenden Parameter aendern. Ohne diese
Trennung wird aus einem Agententeam eine Ueberanpassungsmaschine, die ihre
eigenen Ergebnisse nachtraeglich verbessert.
"""
