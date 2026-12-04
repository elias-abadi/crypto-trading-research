"""Live-Instanz: das Agententeam, das ein Buch tatsaechlich fuehrt.

Zwei Schleifen, die sich nicht anfassen duerfen:

    Handelsschleife   deterministisch, taeglich, kein LLM. Sie verbessert sich
                      nicht — sie laeuft. Pods sind eingefroren.
    Lernschleife      woechentlich, LLM. Sie schreibt Erkenntnisse und schlaegt
                      vor. Sie darf keinen Live-Parameter aendern.

Dazwischen `gate.py` mit festem Aufnahmeprotokoll. Ohne diese Trennung
optimiert man in Woche 3 auf vierzig Renditepunkte Rauschen.

Zielfunktion ist NICHT Sharpe, sondern P(Pass) - lambda * P(Bust) gegen ein
Prop-Regelwerk (`passrate.py`). Begruendung: Sharpe ist eine Verteilungs-
statistik und braucht Jahre; die Pass-Rate ist eine Pfadstatistik und laesst
sich aus derselben kurzen Historie per Block-Bootstrap schaetzen.
"""
