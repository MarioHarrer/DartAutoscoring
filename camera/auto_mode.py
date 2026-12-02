# Hilfsfunktionen für den Automatik-Modus (Ruhe -> Bewegung -> Ruhe).
# Die Entscheidungslogik (Wurf / Hand / Pfeile ziehen) läuft in der Hauptschleife in main.py.
import cv2

from config import AUTO_ANALYSIS_SIZE


# AUTOMATIK-MODUS HILFSFUNKTIONEN
# Verkleinert ein Kamerabild und macht es grau + leicht unscharf (für schnelle Bewegungserkennung)
def auto_small_gray(frame):
    small = cv2.resize(frame, AUTO_ANALYSIS_SIZE)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    return cv2.GaussianBlur(gray, (5, 5), 0)


# Anteil der Pixel (0.0 - 1.0), die sich zwischen zwei Graubildern stärker als pixel_threshold unterscheiden
def auto_changed_ratio(gray_a, gray_b, pixel_threshold):
    diff = cv2.absdiff(gray_a, gray_b)
    _, th = cv2.threshold(diff, pixel_threshold, 255, cv2.THRESH_BINARY)
    return cv2.countNonZero(th) / th.size
