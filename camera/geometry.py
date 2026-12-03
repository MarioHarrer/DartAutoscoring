# Mathematik & Geometrie: Score aus Pixelkoordinaten, Homographie-Punkt, Schnittpunkt, Ausreißerfilter.
# Reine Rechenfunktionen ohne Kamera und ohne SAM2 -> einzeln testbar.
import numpy as np

from config import (
    CENTER, SEGMENTS, SIZE, OUTLIER_MAX_DIST,
    BOARD_BULL_MM, BOARD_SINGLE_BULL_MM, BOARD_TRIPLE_MM, BOARD_DOUBLE_MM, PX_PER_MM,
)


# 3. MATHEMATIK & GEOMETRIE
def get_score(x, y):  # Pixel Koordinaten
    dx = x - CENTER[
        0]  # Berechnet die Distanz auf der X-Achse: Wie viele Pixel liegt der Treffer links oder rechts vom absoluten Zentrum
    dy = y - CENTER[
        1]  # Berechnet die Distanz auf der Y-Achse: Wie viele Pixel liegt der Treffer über oder unter dem Zentrum
    r = np.sqrt(
        dx ** 2 + dy ** 2)  # Das ist der klassische Satz des Pythagoras. Es berechnet die direkte Luftlinie in Pixeln vom Bullseye bis zum Dartpfeil.

    # Ringe aus den Normmaßen (config.py) in Pixel umrechnen, passend zum Klickpunkt in der Mitte des Double-Rings:
    # Das innere, rote Bullseye geht bis ca. 12 Pixel. Das äußere, grüne Single Bull geht bis ca. 31 Pixel.
    # Triple ca. 191-206 Pixel, Double ca. 312-328 Pixel, danach ist man außerhalb der Scheibe.
    R_BULL, R_SINGLE_BULL = BOARD_BULL_MM * PX_PER_MM, BOARD_SINGLE_BULL_MM * PX_PER_MM
    R_TRIPLE_START, R_TRIPLE_END = (m * PX_PER_MM for m in BOARD_TRIPLE_MM)
    R_DOUBLE_START, R_DOUBLE_END = (m * PX_PER_MM for m in BOARD_DOUBLE_MM)

    # bis hier auf der homographie

    if r <= R_BULL:
        return "BULLSEYE", 50, 50, 50, True, False
    elif r <= R_SINGLE_BULL:
        return "SINGLE BULL", 25, 25, 25, False, False
    elif r > R_DOUBLE_END:
        return "AUSSERHALB", 0, 0, 0, False, False

    # Beispiel-Ablauf für einen Treffer auf der Double 20 (X=400, Y=80):
    # 1. dx = 400 - 400 = 0   | dy = 80 - 400 = -320
    # 2. np.arctan2(-320, 0)  -> -1.5708 Radian
    # 3. np.degrees(-1.5708)  -> angle = -90.0° (exakt oben auf 12 Uhr)
    # WINKEL-BERECHNUNG (-180° bis +180°):
    # WICHTIG: Auf Computerbildschirmen liegt der Nullpunkt (0,0) OBEN links!
    # - Ein Pfeil OBEN (z. B. Feld 20) hat einen KLEINEREN Y-Wert als die Mitte. Die Distanz 'dy' wird negativ.
    # - Ein Pfeil UNTEN (z. B. Feld 3) hat einen GRÖSSEREN Y-Wert als die Mitte. Die Distanz 'dy' wird positiv.
    # Da die Mathe-Funktion arctan2 diesen Bildschirm-Dreher nicht kennt,
    # gibt sie für 12 Uhr (Feld 20) fälschlicherweise -90° (unten) und für 6 Uhr (Feld 3) +90° (oben) aus.
    angle = np.degrees(np.arctan2(dy, dx))

    # Beispiel-Ablauf für Feld 5 (links neben der 20, angle = -100.0°):
    # 1. -100.0 + 90 -> -10.0 (Liegt 10° links von der 12-Uhr-Linie)
    # 2.   -10.0 +  9 ->  -1.0 (Verschiebung um 9° zur Zentrierung)
    # 3.    -1.0 % 360 -> 359.0 (Modulo dreht -1° zum Kreisende bei 359°)
    # -> Ergebnis: adjusted_angle = 359.0
    # -> Test für später: 359 // 18 = 19 -> Index 19 in SEGMENTS -> 5 Punkte

    # WARUM DAS "+ 9" EXTREM WICHTIG IST (Feld-Zentrierung):
    # Das 20er-Feld ist 18° breit und liegt mittig auf 12 Uhr (-9° bis +9°).
    # Ohne "+ 9" würde die linke Hälfte der 20 (-9° bis 0°) fälschlicherweise als 5 gewertet!
    # OHNE "+ 9":
    # - Pfeil A (in der 20 bei -5°):  -5° % 360 = 355° -> 355 // 18 = Index 19 (5 Punkte -> FALSCH!)
    # - Pfeil B (in der  5 bei -10°): -10° % 360 = 350° -> 350 // 18 = Index 19 (5 Punkte -> Richtig)
    # MIT "+ 9" (Verschiebt das 20er-Feld auf saubere 0° bis 18°):
    # - Pfeil A (in der 20 bei -5°):   -5° + 9 = +4° ->   4 // 18 = Index 0  (20 Punkte -> KORREKT!)
    # - Pfeil B (in der  5 bei -10°): -10° + 9 = -1° -> -1° % 360 = 359° -> 359 // 18 = Index 19 (5 Punkte -> KORREKT!)
    adjusted_angle = (angle + 90 + 9) % 360

    if adjusted_angle < 0: adjusted_angle += 360  # falls neigativer winkel entsteht

    # Hier werden von den 360 Grad jewils die ganzen Punkte den Grad zugeordnet (Index) jedes Feld hat 18 Grad
    # es wird die gradzahl dividiert durch 18, sodass wir die index stelle haben und dannach
    # wird mit dem max kontrolliert, sodass der index nicht unter 0 fällt
    # und bei min das der inex nicht über 19 geht
    segment_index = min(max(0, int(adjusted_angle // 18)), 19)
    # hier übergebe ich meiner Liste den Index und hole mir die echte Punktezahl
    base_points = SEGMENTS[segment_index]

    if R_TRIPLE_START <= r <= R_TRIPLE_END:
        return f"TRIPLE {base_points}", 3, base_points * 3, base_points, False, True
    elif R_DOUBLE_START <= r <= R_DOUBLE_END:
        return f"DOUBLE {base_points}", 2, base_points * 2, base_points, True, False
    else:
        return f"SINGLE {base_points}", 1, base_points, base_points, False, False


# PROJEKTION / ENTZEHRUNG:
# Wandelt einen Punkt aus dem schrägen 2D-Kamerabild mithilfe der Kalibrierungsmatrix H
# in die flache Draufsicht auf dem normierten 800x800 Dartboard um.
# Wofür benötigt?
# 1. Entzerrung schräger Kamerawinkel (Perspektivkorrektur).
# 2. Vereinheitlichung aller Kamerakoordinaten für Schnittpunkt-Berechnungen (get_intersection).
# 3. Hohe Performance: Rechnet nur 1 Punkt um, statt das ganze Videobild zu verzerren.
def transform_point(pt, H):
    # Erweitert (x,y) um eine 1 zu homogenen Koordinaten [x, y, 1],
    # damit Matrizen-Multiplikation mit der 3x3 Homographie-Matrix H möglich ist.
    p = np.array([pt[0], pt[1], 1.0])
    p_trans = H.dot(p)
    if p_trans[2] == 0: return (0, 0)
    # ERGÄNZUNG: Perspektiven-Division (Re-Normalisierung).
    # Teilt X und Y durch die homogene Skalierung Z (p_trans[2]),
    # um wieder echte 2D-Pixelkoordinaten zu erhalten.
    return (int(p_trans[0] / p_trans[2]), int(p_trans[1] / p_trans[2]))


# MULTI-KAMERA SCHNITTPUNKT-BERECHNUNG (Least Squares):
# Wandelt die Sichtlinien mehrerer Kameras in das Format Ax + By = C um und berechnet
# den optimalen Schnittpunkt (x, y) auf dem Board.

# WARUM 'lstsq' (Least Squares)?
# In der Realität schneiden sich 3 (oder mehr) Kameralinien wegen winziger Messfehler
# oder Kamerarauschen fast nie exakt in einem einzigen Pixel (sie bilden eher ein kleines Dreieck).
# 'lstsq' berechnet den fairsten Kompromiss: Es findet den einen Punkt auf dem Board,
# dessen Gesamtabstand zu ALLEN 3 Linien gleichzeitig so gering wie möglich ist.

# Wofür benötigt?
# 1. Messfehler-Toleranz: Findet bei 3+ Kameras den besten mathematischen Mittelpunkt.
# 2. Kombiniert alle Kamerasignale zu einer einzigen, präzisen Pfeilspitzen-Koordinate.

# Beispiel mit 2 Linien: (0,50)->(100,50) und (50,0)->(50,100) -> Schnittpunkt: (50, 50)
def get_intersection(
        lines):  # es wird für ein Schnittpunkt immer midenstens zwei linien benötigt. lines sind die Linien(Achsen) der Kameras
    if len(lines) < 2: return None  # len steht für length
    A, b = [], []
    # wir gehen hier alle linien durch und jede linie hat einen sart und enpunkt und dazu holen wir uns jeweils den x und y wert zum rechnen
    for p1, p2 in lines:
        x1, y1 = p1
        x2, y2 = p2
        # da es mit der normalen linien formel ein problem gibt also y = k * x + d (durch die homographie
        # Linien-Gleichung: Ax + By = C
        A_coef = y2 - y1
        B_coef = x1 - x2
        C_coef = A_coef * x1 + B_coef * y1
        A.append([A_coef, B_coef])
        b.append(C_coef)

    try:
        ans, _, _, _ = np.linalg.lstsq(A, b, rcond=None)
        return (int(ans[0]), int(ans[1]))
    except:
        return None


# RECHTWINKLIGER ABSTAND PUNKT-ZU-LINIE (Lotabstand in Pixeln):
# Berechnet den kürzesten Abstand eines Punktes P(px, py) zu einer Geraden durch P1(x1, y1) und P2(x2, y2).
# DREI HAUPT-ANWENDUNGEN IM DART-SYSTEM:
# 1. GUI-Interaktion: Ermittelt bei einem Maus-Klick, welche Kamera-Linie der Nutzer anklicken wollte.
# 2. Kamera-Filterung: Identifiziert Ausreißer-Kameras, deren Sichtlinie zu weit vom Schnittpunkt abweicht.
# 3. Draht-Kollision: Prüft, ob eine Pfeilspitze direkt auf dem Metalldraht (Spider) sitzt.
# Beispiel: Punkt P(10, 10) und waagerechte Linie von (0,0) bis (10,0) -> Ergebnis: 10.0 Pixel
def point_line_distance(px, py, x1, y1, x2, y2):
    den = np.hypot(y2 - y1, x2 - x1)
    if den == 0: return float('inf')
    return abs((y2 - y1) * px - (x2 - x1) * py + x2 * y1 - y2 * x1) / den


# ABSTAND PUNKT-ZU-STRECKE (nicht unendliche Gerade, sondern nur das Stück zwischen P1 und P2).
# Die Pfeilspitze liegt bei einer richtig erkannten Kamera am Ende ihrer Strecke. Ein Schnittpunkt, der weit
# außerhalb der Strecken liegt, ist daher unplausibel. Beispiel: P(15, 0), Strecke (0,0)-(10,0) -> 5.0 Pixel
def point_segment_distance(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    len_sq = dx * dx + dy * dy
    if len_sq == 0: return float(np.hypot(px - x1, py - y1))
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / len_sq))
    return float(np.hypot(px - (x1 + t * dx), py - (y1 + t * dy)))


# AUSREISSER-LINIE FINDEN (ab 3 Kameras)
# 1. Schnittpunkt aller Linien berechnen. Liegen alle Linien nahe daran (<= OUTLIER_MAX_DIST) -> alles in Ordnung.
# 2. Sonst wird jede Linie einmal weggelassen und der Schnittpunkt der restlichen berechnet. Gewählt wird die
#    Variante, bei der der Schnittpunkt am besten zu den restlichen Strecken passt (Spitze am Streckenende)
#    und auf der Scheibe liegt. Die weggelassene Linie ist der Ausreißer.
# Rückgabe: Index der Ausreißer-Linie oder None
def find_outlier_line(lines):
    if len(lines) < 3: return None
    pt = get_intersection(lines)
    if pt is None: return None
    dists = [point_line_distance(pt[0], pt[1], a[0], a[1], b[0], b[1]) for a, b in lines]
    if max(dists) <= OUTLIER_MAX_DIST: return None

    best = None
    for k in range(len(lines)):
        rest = lines[:k] + lines[k + 1:]
        p = get_intersection(rest)
        if p is None: continue
        # Bei 4+ Kameras müssen die restlichen Linien untereinander zusammenpassen
        rest_dists = [point_line_distance(p[0], p[1], a[0], a[1], b[0], b[1]) for a, b in rest]
        if max(rest_dists) > OUTLIER_MAX_DIST: continue
        seg = sum(point_segment_distance(p[0], p[1], a[0], a[1], b[0], b[1]) for a, b in rest)
        off_board = np.hypot(p[0] - CENTER[0], p[1] - CENTER[1]) > SIZE / 2  # Schnittpunkt außerhalb der Scheibe
        score = seg + (10000 if off_board else 0)
        if best is None or score < best[0]:
            best = (score, k)
    return best[1] if best else None
