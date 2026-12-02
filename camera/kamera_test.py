# Starter für die Kamera-Auswertung (bleibt bestehen, damit alte Startbefehle weiter funktionieren).
#
# Der eigentliche Code ist aufgeteilt:
#     main.py            Start + Hauptschleife
#     config.py          allgemeine Einstellungen (Kameras, Größen, Grenzwerte)
#     state.py           gemeinsamer Zustand von Dashboard und Hauptschleife
#     analysis_modes.py  Auswertungsmodi (Nur Schnell / Schnell / Genau) + SAM2-Modelle laden
#     detection.py       Pfeilerkennung (Differenzbild, Schnellmodus, SAM2, alte Pfeile)
#     geometry.py        Score, Homographie-Punkt, Schnittpunkt, Ausreißerfilter
#     calibration.py     Kalibrierung (Homographie per 4 Klicks)
#     auto_mode.py       Hilfsfunktionen Automatik-Modus
#     backend_client.py  Score an das Quarkus-Backend senden
#     dashboard.py       Flask-Web-Dashboard
from main import main

if __name__ == "__main__":
    main()
