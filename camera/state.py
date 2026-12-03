# Gemeinsamer Zustand, den Flask-Thread (Dashboard) und Hauptschleife gleichzeitig benutzen.
#
# WICHTIG: Immer über das Modul zugreifen (import state -> state.auto_mode = True),
# NICHT mit "from state import auto_mode" - sonst bekommt jede Datei nur eine Kopie
# und z.B. das Umschalten im Dashboard würde in der Hauptschleife nicht ankommen.
import numpy as np

from config import SIZE

# FLASK WEBSERVER & STATE FÜR BACKEND-KOMMUNIKATION
system_active = False  # Steuert den Ruhezustand der Kameras

# Speichert die jeweils aktuellsten Frames für das Web-Dashboard
dashboard_frames = {
    "live": None,
    "result": None,
    "debug": None,
    "diff": None,
    "homography": None
}

# Globale Referenz für das Linien-State, damit das Web-Dashboard Kameras direkt per Klick umschalten kann
global_app_state = {'lines_data': [], 'board_img': np.zeros((SIZE, SIZE, 3), dtype=np.uint8)}

# Gedächtnis der bereits geworfenen Pfeile pro Kamera: {cid: [{'mask': bool-Maske, 'gray': Grauwerte}, ...]}
old_dart_memory = {}

trigger_background = False
trigger_throw = False

# Automatik-Modus (False = Manuell mit Buttons, True = Automatisch per Bewegungserkennung)
auto_mode = False
auto_status = "Manueller Modus"  # Text für die Statusanzeige im Dashboard

# Aktueller Auswertungsmodus ("fast" oder "precise"), im Dashboard umschaltbar
# (zusätzlich "diff" = Nur Schnell)
# Wird beim Laden der Modelle in analysis_modes.py auf DEFAULT_ANALYSIS_MODE gesetzt
analysis_mode = None

# Letzter ausgewerteter Wurf (Hintergründe, Wurfbilder, Homographien), damit er als Testaufnahme gespeichert werden kann
last_throw = None


# Setzt den Statustext, den das Dashboard im Automatik-Modus anzeigt
def set_auto_status(text):
    global auto_status
    auto_status = text
