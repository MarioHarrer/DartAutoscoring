# Alle Einstellungen der Kamera-Auswertung (Kameras, Homographie, Grenzwerte der einzelnen Verfahren)
import os

import numpy as np

# 1. KONFIGURATION
# Homographie
SIZE = 800  # Größe der entzerrten Dartscheibe
CENTER = (400, 400)  # Mittelpunkt
CAM_IDS = [0, 1, 2]  # Die 3 Kameras

# --SAM 2 Pfade--
# os sodass es betriebsunabhängig ist ich damit kommunizieren kann
# Liest von innen nach außen holt sich filenamen und danach automatisch den absoluten pfad und danach schneide ich die datei vom ordner ab
# das mache ich, das ich danahc zum beispiel das sam2 modell anfügen
# das file holen also kamera_test.py damit ich einen Ankerpunkt habe sodas ich dazu den pfad finden kann und python keine bessere lösung hat
# (Nach der Aufteilung ist der Ankerpunkt diese Datei config.py - sie liegt im selben Ordner camera, der Pfad bleibt also gleich)
# Beispiel: "C:\Users\Mario\OneDrive - HTL Saalfelden\Schule\DartAu...\camera\kamera_test.py"
# Nach der Zeile: "C:\Users\Mario\OneDrive - HTL Saalfelden\Schule\DartAu...\camera"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Diese Zeile fügt deinen ermittelten Hauptordner, den Unterordner sam_checkpoints und den Dateinamen sam2.1_hiera_large.pt automatisch zu einem vollständigen Dateipfad zusammen
# damit das Programm exakt weiß, wo es die KI-Datei auf deiner Festplatte findet.
# "C:\Users\Mario\OneDrive - HTL Saalfelden\Schule\DartAu...\camera\sam_checkpoints\sam2.1_hiera_large.pt"
CHECKPOINT = os.path.join(BASE_DIR, "sam_checkpoints", "sam2.1_hiera_large.pt")

# Das hier ist die config datei sodass es ein bauplan gibt um das model zu laden
# wird später genutzt welche modelgrße später geladen werden soll
# Large datei damit wir gut die pfeilspitzen erkenn können.
# config datein ist in der datei die heruntergeladen wurde
MODEL_CFG = "configs/sam2.1/sam2.1_hiera_l.yaml"
# durch den 3 zeilen habe ich den pfad sodass ich dann später das sam2 Model laden kann

# Hinweis: SAM2_MODELS, ANALYSIS_MODES und DEFAULT_ANALYSIS_MODE stehen in analysis_modes.py

# Schnellmodus: Ist der Differenz-Fleck eindeutig länglich (= Pfeil), wird die Achse direkt
# aus dem Differenzbild berechnet und SAM2 übersprungen (Millisekunden statt Sekunden).
# Nur bei unklaren Bildern (Hand, großer Schatten, mehrere Flecken) wird SAM2 als Rückfallebene genutzt.
USE_FAST_MODE = True
FAST_MIN_ELONGATION = 15.0  # Wie länglich der Fleck mindestens sein muss (Pfeil: sehr länglich, Hand/Schatten: rundlich)
FAST_MIN_AREA = 150  # Mindestgröße des Flecks in Pixeln (kleiner = nur Rauschen)
FAST_MIN_SHARE = 0.6  # Anteil des größten Flecks an allen Differenz-Pixeln (darunter = unklares Bild)

# AUTOMATIK-MODUS (Ruhe -> Bewegung -> Ruhe)
# Ablauf: Solange die Scheibe ruhig ist, wird laufend der Hintergrund übernommen.
# Wird eine Bewegung erkannt, wartet das System, bis wieder Ruhe ist, und vergleicht dann mit dem Hintergrund:
#   kleine Veränderung + kurze Bewegung = Pfeil -> automatisch auswerten
#   große Veränderung oder lange Bewegung = Hand / Pfeile ziehen -> kein Wurf, nur neuer Hintergrund
# Alle Werte beziehen sich auf ein verkleinertes Graubild (AUTO_ANALYSIS_SIZE) und werden als Anteil der Pixel angegeben.
AUTO_ANALYSIS_SIZE = (320, 240)  # Auf diese Größe wird für die Bewegungserkennung verkleinert (schneller)
AUTO_MOTION_PIXEL_THRESHOLD = 25  # Grauwert-Unterschied zwischen zwei Frames, ab dem ein Pixel als "bewegt" zählt
AUTO_MOTION_MIN_RATIO = 0.002  # Anteil bewegter Pixel (0.2 %), ab dem es als Bewegung gilt
AUTO_STABLE_TIME = 0.7  # Sekunden ohne Bewegung = Bild ist ruhig (Pfeil zittert nicht mehr)
AUTO_CHANGE_PIXEL_THRESHOLD = 35  # Grauwert-Unterschied zum Hintergrund, ab dem ein Pixel als "verändert" zählt
AUTO_CHANGE_MIN_RATIO = 0.0015  # Mindest-Veränderung zum Hintergrund für einen Pfeil (darunter = nichts passiert)
AUTO_CHANGE_MAX_RATIO = 0.08  # Mehr Veränderung als 8 % = Hand / Person / Pfeile entfernt -> kein Wurf
AUTO_MAX_THROW_MOTION = 1.5  # Bewegung länger als 1,5 s = jemand an der Scheibe (z.B. Pfeile ziehen) -> kein Wurf
AUTO_BG_REFRESH_TIME = 2.0  # Alle 2 s Ruhe wird geprüft und der Hintergrund aufgefrischt (z.B. Lichtänderung)
AUTO_SETTLE_TIME = 2.0  # Nach einer großen Veränderung (Pfeile ziehen) erst nach 2 s völliger Ruhe wieder Würfe werten

# AUSREISSER-FILTER (gilt in beiden Auswertungsmodi)
# Passt bei 3 Kameras eine Linie überhaupt nicht zu den anderen beiden (z.B. weil SAM2 zwei Pfeile als ein
# Objekt erwischt hat), wird sie für diesen Wurf ignoriert. Solange alle Linien zusammenpassen, ändert sich nichts.
USE_OUTLIER_FILTER = True
OUTLIER_MAX_DIST = 30  # Pixel auf der 800x800-Scheibe, ab der eine Linie als Ausreißer gilt (Triple-Ring ca. 25 px)

# NUR DEN NEUEN PFEIL SEGMENTIEREN (Gedächtnis für alte Pfeile)
# SAM2 segmentiert das KAMERABILD, nicht das Differenzbild - das Differenzbild liefert nur die Klickpunkte.
# Stecken schon Pfeile direkt daneben, hält SAM2 die gleich aussehenden Pfeile oft für EIN Objekt.
# Lösung: Pro Kamera werden die Masken der bereits geworfenen Pfeile gemerkt. Beim nächsten Wurf
#   1. bekommen die alten Pfeile negative Klickpunkte ("das hier NICHT"),
#   2. werden SAM2-Masken bestraft, die alte Pfeile enthalten,
#   3. wird die Fläche der alten Pfeile aus der fertigen Maske entfernt.
# Ob ein alter Pfeil noch steckt, wird jedes Mal am Hintergrundbild geprüft -> nach dem Pfeile-Ziehen fällt er weg.
USE_OLD_DART_MEMORY = True
OLD_DART_MAX = 4  # So viele alte Pfeile pro Kamera werden höchstens gemerkt
OLD_DART_MATCH_DIFF = 30  # Mittlerer Grauwert-Unterschied, bis zu dem ein alter Pfeil als "steckt noch" gilt
OLD_DART_WEIGHT = 1.0  # Wie stark Masken bestraft werden, die alte Pfeile enthalten
OLD_DART_MARGIN = 4  # Alte Pfeil-Masken um so viele Pixel aufdicken (Kanten, leichtes Zittern)

# GANZEN PFEIL ERFASSEN (nicht nur den Flight)
# Im Differenzbild ist der breite Flight oft der größte Fleck, der dünne Schaft mit der Spitze zerfällt in
# eigene kleine Flecken. Bisher wurde nur der größte Fleck genutzt -> Klickpunkte nur auf dem Flight ->
# SAM2 segmentierte nur den Flight und die Spitze fehlte.
# Jetzt werden alle Flecken, die auf der Verlängerung des Flights liegen, zum neuen Pfeil gezählt.
DART_PART_MIN_AREA = 8  # Kleinere Flecken sind Rauschen und werden ignoriert
DART_PART_MAX_DIST = 25  # Max. seitlicher Abstand (Pixel) eines Flecks zur Pfeil-Achse
DART_PART_MAX_ALONG = 4.0  # Wie weit (x Länge des Flights) ein Fleck entlang der Achse entfernt sein darf
POINT_COVER_WEIGHT = 0.5  # Wie stark Masken bevorzugt werden, die ALLE Klickpunkte (bis zur Spitze) enthalten

# SCHAFT-LINIE (nur Modus "Nur Schnell")
# Die Richtung des Pfeils wird aus dem dünnen Schaft berechnet (Hough + fitLine), nicht mehr aus dem Flight.
# Der Flight wird nur noch gebraucht, um zu wissen, auf welcher Seite die Spitze ist.
# Wird kein sicherer Schaft gefunden, liefert die Kamera lieber keine Linie als eine falsche.
USE_SHAFT_LINE = True  # False = alte Berechnung über die Hauptachse des Flights (zum Vergleichen)
FLIGHT_MIN_HALF_WIDTH = 4  # Pixel, die weiter als das vom Rand weg sind, gehören zum dicken Flight
SHAFT_HOUGH_THRESHOLD = 15  # Mindestanzahl Stimmen für eine Hough-Linie
SHAFT_MIN_LENGTH = 15  # Mindestlänge eines Linienstücks in Pixel
SHAFT_MAX_GAP = 30  # So große Lücken im Schaft werden überbrückt (Pixel)
SHAFT_INLIER_DIST = 4  # Pixel, die so nah an der Linie liegen, gehören zum Schaft
SHAFT_MIN_INLIERS = 40  # Weniger Schaftpixel auf der Linie = kein sicherer Schaft
SHAFT_MAX_FLIGHT_DIST = 25  # So nah muss die Schaftlinie am Flight-Mittelpunkt vorbeigehen (Pixel)
SHAFT_MAX_LEN_FACTOR = 3.0  # Schaft + Spitze sind höchstens so viel mal so lang wie der Flight groß ist
# Hysterese: schwach veränderte Pixel zählen nur, wenn sie an einem stark veränderten Pixel hängen
# (füllt Lücken im dünnen Schaft, ohne Rauschen dazuzunehmen)
USE_DIFF_HYSTERESIS = True
DIFF_LOW_THRESHOLD = 15  # Grauwert-Unterschied für "schwach verändert" (stark = 35)

# Ziel-Koordinaten für die Homographie (Double-Ring)
# ZIEL-SCHABLONE FÜR DIE ENTZERRUNG:
# Diese 4 perfekten Koordinaten geben der Mathematik das Ziel vor.
# Sie zwingen die 4 schiefen Kamera-Klicks auf ein perfektes Kreuz
# (genau 320 Pixel Radius), damit die Scheibe wieder kreisrund wird.
DST_PTS = np.array([
    [400, 80],  # Double 20
    [720, 400],  # Double 6
    [400, 720],  # Double 3
    [80, 400]  # Double 11
], dtype="float32")

# SCHEIBEN-MASSE (Steeldart-Norm, Radius vom Mittelpunkt in mm)
# Die Ringe werden aus den echten Maßen berechnet statt aus fest eingetragenen Pixelwerten.
BOARD_BULL_MM = 6.35  # Bull (rot)
BOARD_SINGLE_BULL_MM = 15.9  # Single Bull (grün)
BOARD_TRIPLE_MM = (99, 107)  # Triple-Ring innen / außen
BOARD_DOUBLE_MM = (162, 170)  # Double-Ring innen / außen
# Wo beim Kalibrieren geklickt wird: Mitte des Double-Rings. Dieser Punkt liegt in der Draufsicht bei 320 Pixel.
CALIB_RADIUS_MM = 166
PX_PER_MM = 320 / CALIB_RADIUS_MM

# Reihenfolge der Dart-Felder im Uhrzeigersinn
# Wird genutzt, um die berechnung des Pfeils in Punkte umzuwandeln.
SEGMENTS = [20, 1, 18, 4, 13, 6, 10, 15, 2, 17, 3, 19, 7, 16, 8, 11, 14, 9, 12, 5]

# ADRESSEN
BACKEND_SCORE_URL = "http://localhost:8080/api/dart/score"  # Quarkus-Backend, an das der Score geschickt wird
DASHBOARD_PORT = 5000  # Port des Flask-Dashboards

# TESTAUFNAHMEN
# Ordner, in dem gespeicherte Würfe (Hintergrund, Wurfbild, Homographie + echtes Ergebnis) landen
TESTDATA_DIR = os.path.join(BASE_DIR, "testdata")
