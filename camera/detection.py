# Pfeilerkennung: Differenzbild, Schnellmodus, SAM2-Segmentierung, Achse + Gedächtnis für alte Pfeile.
# Kennt keine Auswertungsmodi - bekommt nur predictor, use_fast und use_sam2 übergeben (siehe analysis_modes.py).
import cv2
import numpy as np

import state
import steps_view
from config import (
    USE_FAST_MODE, FAST_MIN_ELONGATION, FAST_MIN_AREA, FAST_MIN_SHARE,
    USE_OLD_DART_MEMORY, OLD_DART_MAX, OLD_DART_MATCH_DIFF, OLD_DART_WEIGHT, OLD_DART_MARGIN,
    DART_PART_MIN_AREA, DART_PART_MAX_DIST, DART_PART_MAX_ALONG, POINT_COVER_WEIGHT,
    USE_SHAFT_LINE, FLIGHT_MIN_HALF_WIDTH, SHAFT_HOUGH_THRESHOLD, SHAFT_MIN_LENGTH, SHAFT_MAX_GAP,
    SHAFT_INLIER_DIST, SHAFT_MIN_INLIERS, SHAFT_MAX_FLIGHT_DIST,
    SHAFT_MAX_LEN_FACTOR, USE_DIFF_HYSTERESIS, DIFF_LOW_THRESHOLD,
)
from geometry import transform_point


# GEDÄCHTNIS FÜR ALTE PFEILE
# Liefert die Masken der gemerkten Pfeile dieser Kamera, die im Hintergrundbild noch stecken.
# Ein Pfeil gilt als "steckt noch", wenn die Grauwerte an seiner Stelle fast gleich geblieben sind.
# Gezogene Pfeile (dort ist jetzt wieder die Scheibe zu sehen) werden vergessen.
def get_present_old_darts(cid, img_ref):
    entries = state.old_dart_memory.get(cid, [])
    if not entries:
        return []
    gray_ref = cv2.cvtColor(img_ref, cv2.COLOR_BGR2GRAY).astype(np.int16)
    present = []
    for e in entries:
        if e['mask'].shape != gray_ref.shape:
            continue
        diff = float(np.abs(gray_ref[e['mask']] - e['gray']).mean())
        if diff <= OLD_DART_MATCH_DIFF:
            present.append(e)
    state.old_dart_memory[cid] = present  # nicht mehr vorhandene Pfeile vergessen
    return [e['mask'] for e in present]


# Merkt sich die Maske des gerade ausgewerteten Pfeils (+ Grauwerte zur späteren Kontrolle)
def remember_dart(cid, mask, img_new):
    if not USE_OLD_DART_MEMORY or mask is None or np.count_nonzero(mask) == 0:
        return
    gray = cv2.cvtColor(img_new, cv2.COLOR_BGR2GRAY).astype(np.int16)
    entries = state.old_dart_memory.setdefault(cid, [])
    entries.append({'mask': mask.copy(), 'gray': gray[mask]})
    if len(entries) > OLD_DART_MAX:
        del entries[0]


# Zwei negative Klickpunkte pro altem Pfeil (bei 30 % und 70 % entlang seiner Achse),
# aber nur dort, wo sich nichts verändert hat (also nicht auf dem neuen Pfeil)
def old_dart_negative_points(old_masks, thresh):
    points = []
    for om in old_masks:
        c = np.argwhere(om)
        if len(c) < 20:
            continue
        cen = c - c.mean(axis=0)
        _, vecs = np.linalg.eigh(np.cov(cen.T))
        proj = cen @ vecs[:, -1]
        for p in (30, 70):
            idx = np.argmin(np.abs(proj - np.percentile(proj, p)))
            y, x = c[idx]
            if thresh[y, x] == 0:
                points.append([int(x), int(y)])
    return points


# ALLE TEILE DES NEUEN PFEILS IM DIFFERENZBILD SAMMELN
# Ausgangspunkt ist der größte Fleck (meist der Flight). Jeder weitere Fleck, der nahe an dessen Achse liegt
# (seitlich <= DART_PART_MAX_DIST, entlang der Achse nicht zu weit weg), gehört zum selben Pfeil (Schaft, Spitze).
# Flecken auf alten Pfeilen werden nicht mitgezählt.
# Rückgabe: bool-Maske mit allen Differenz-Pixeln des neuen Pfeils
def collect_dart_diff(labels, stats, num_labels, largest_label, old_mask=None):
    main = labels == largest_label
    c = np.argwhere(main)
    mean_yx = c.mean(axis=0)
    _, vecs = np.linalg.eigh(np.cov((c - mean_yx).T))
    axis, normal = vecs[:, -1], vecs[:, 0]
    proj = (c - mean_yx) @ axis
    main_len = max(float(proj.max() - proj.min()), 30.0)

    dart = main.copy()
    for lab in range(1, num_labels):
        if lab == largest_label or stats[lab, cv2.CC_STAT_AREA] < DART_PART_MIN_AREA:
            continue
        part = np.argwhere(labels == lab)
        rel = part.mean(axis=0) - mean_yx
        if abs(rel @ normal) <= DART_PART_MAX_DIST and abs(rel @ axis) <= DART_PART_MAX_ALONG * main_len:
            dart |= labels == lab

    if old_mask is not None:
        dart_clean = dart & ~old_mask
        if np.count_nonzero(dart_clean) >= 0.5 * np.count_nonzero(dart):
            dart = dart_clean
    return dart


# HYSTERESE FÜR DAS DIFFERENZBILD (nur Modus "Nur Schnell")
# Stark veränderte Pixel (thresh) sind sicher Pfeil. Schwach veränderte Pixel (ab DIFF_LOW_THRESHOLD) zählen nur,
# wenn sie mit einem stark veränderten Pixel zusammenhängen. So schließen sich Lücken im dünnen Schaft.
def hysteresis_mask(gray_diff, thresh):
    weak = (gray_diff >= DIFF_LOW_THRESHOLD).astype(np.uint8)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    weak = cv2.morphologyEx(weak, cv2.MORPH_OPEN, kernel)
    n, lab = cv2.connectedComponents(weak | (thresh > 0).astype(np.uint8), connectivity=8)
    strong_labels = np.unique(lab[thresh > 0])
    strong_labels = strong_labels[strong_labels > 0]
    return np.isin(lab, strong_labels)


# SCHAFT-LINIE AUS DEM DIFFERENZBILD (nur Modus "Nur Schnell")
# 1. Distanztransformation: dicke Pixel = Flight, der Rest = Schaft und Spitze
# 2. Hough schlägt auf dem Schaft mögliche Richtungen vor, auch über Lücken hinweg
# 3. Für jede Richtung wird der Schaft vom Flight aus verfolgt (trace_shaft);
#    beste Richtung = längster zusammenhängender Schaft, der direkt am Flight anfängt
# 4. fitLine legt die Gerade genau durch diese Schaftpixel
# 5. Die Spitze ist das Ende, das vom Flight weg zeigt
# Rückgabe: (Spitze, Punkt beim Flight, Pfeil-Maske, Schaft-Maske) oder None, wenn kein sicherer Schaft gefunden wurde
def fit_shaft_line(mask):
    dist = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, 3)

    # Flight = größter dicker Bereich, wieder auf seine volle Breite aufgedickt
    thick = (dist > FLIGHT_MIN_HALF_WIDTH).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(thick, 8)
    if n < 2:
        return None
    flight_core = lab == 1 + np.argmax(st[1:, cv2.CC_STAT_AREA])
    r = 2 * FLIGHT_MIN_HALF_WIDTH + 1
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    flight = (cv2.dilate(flight_core.astype(np.uint8), k) > 0) & mask
    flight_pts = np.argwhere(flight)[:, ::-1].astype(np.float32)
    flight_center = flight_pts.mean(axis=0)
    # Größe des Flights (Durchmesser eines Kreises mit gleicher Fläche) -> daraus die maximale Schaftlänge
    flight_size = 2 * np.sqrt(len(flight_pts) / np.pi)
    max_len = SHAFT_MAX_LEN_FACTOR * flight_size

    # Schaft = alles Dünne außerhalb des Flights, als (x, y)-Punkte
    shaft = mask & ~flight
    shaft_pts = np.argwhere(shaft)[:, ::-1].astype(np.float32)
    if len(shaft_pts) < SHAFT_MIN_INLIERS:
        return None

    segs = cv2.HoughLinesP(shaft.astype(np.uint8) * 255, 1, np.pi / 180, SHAFT_HOUGH_THRESHOLD,
                           minLineLength=SHAFT_MIN_LENGTH, maxLineGap=SHAFT_MAX_GAP)
    if segs is None:
        return None

    # Jede Hough-Richtung prüfen: Schaft vom Flight aus verfolgen
    best = None
    for x1, y1, x2, y2 in segs[:, 0]:
        start = np.array([x1, y1], dtype=np.float32)
        d = np.array([x2 - x1, y2 - y1], dtype=np.float32)
        length = np.hypot(d[0], d[1])
        if length == 0:
            continue
        d /= length
        normal = np.array([-d[1], d[0]])
        # Die Linie muss durch den Flight gehen
        if abs((flight_center - start) @ normal) > SHAFT_MAX_FLIGHT_DIST:
            continue
        # Richtung vom Flight zur Spitze: dorthin, wo das Hough-Stück liegt
        if ((start + d * length / 2) - flight_center) @ d < 0:
            d = -d
        chain = trace_shaft(shaft_pts, flight_pts, flight_center, d, start, normal, max_len)
        if chain is not None and (best is None or len(chain) > len(best)):
            best = chain
    if best is None or len(best) < SHAFT_MIN_INLIERS:
        return None

    # Gerade genau durch die verfolgten Schaftpixel legen und einmal nachverfolgen (Richtung ist jetzt genauer)
    pts = shaft_pts[best]
    vx, vy, x0, y0 = cv2.fitLine(pts, cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
    d = np.array([vx, vy], dtype=np.float32)
    origin = np.array([x0, y0], dtype=np.float32)
    if ((pts.mean(axis=0) - flight_center) @ d) < 0:
        d = -d
    chain = trace_shaft(shaft_pts, flight_pts, flight_center, d, origin, np.array([-d[1], d[0]]), max_len)
    if chain is not None and len(chain) >= SHAFT_MIN_INLIERS:
        pts = shaft_pts[chain]
        vx, vy, x0, y0 = cv2.fitLine(pts, cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        d = np.array([vx, vy], dtype=np.float32)
        origin = np.array([x0, y0], dtype=np.float32)

    # Entlang der Linie: Punkt beim Flight und Spitze (Schaftpixel am weitesten vom Flight entfernt)
    t_flight = (flight_center - origin) @ d
    t_shaft = (pts - origin) @ d
    t_tip = t_shaft[np.argmax(np.abs(t_shaft - t_flight))]
    tip = origin + d * t_tip
    back = origin + d * t_flight

    dart_mask = flight.copy()
    shaft_mask = np.zeros_like(mask)
    shaft_mask[pts[:, 1].astype(int), pts[:, 0].astype(int)] = True
    dart_mask |= shaft_mask
    return (int(round(tip[0])), int(round(tip[1]))), (int(round(back[0])), int(round(back[1]))), dart_mask, shaft_mask


# SCHAFT VOM FLIGHT AUS VERFOLGEN
# Geht vom Rand des Flights entlang der Richtung d und sammelt Schaftpixel ein, die nah an der Linie liegen.
# Kleine Lücken (bis SHAFT_MAX_GAP) werden übersprungen, bei einer größeren Lücke ist der Schaft zu Ende.
# Nach max_len (abhängig von der Flight-Größe) wird abgeschnitten -> Schatten oder Nachbarpfeile weiter weg fallen raus.
# Rückgabe: Indizes der Schaftpixel oder None, wenn der Schaft nicht direkt am Flight anfängt
def trace_shaft(shaft_pts, flight_pts, flight_center, d, line_pt, normal, max_len):
    off = np.abs((shaft_pts - line_pt) @ normal)
    t = (shaft_pts - flight_center) @ d
    t_edge = float(((flight_pts - flight_center) @ d).max())  # Rand des Flights in Richtung Spitze
    cand = np.nonzero((off <= SHAFT_INLIER_DIST) & (t > t_edge - SHAFT_INLIER_DIST))[0]
    if len(cand) == 0:
        return None
    order = cand[np.argsort(t[cand])]
    ts = t[order]
    # Der Schaft muss direkt am Flight anfangen
    if ts[0] - t_edge > SHAFT_MAX_GAP:
        return None
    gaps = np.diff(ts)
    stop = np.nonzero(gaps > SHAFT_MAX_GAP)[0]
    end = stop[0] + 1 if len(stop) else len(ts)
    keep = order[:end]
    keep = keep[t[keep] <= t_edge + max_len]
    return keep


# 4. BILDVERARBEITUNG & SAM2
# use_sam2=False (Modus "Nur Schnell") -> die Achse kommt IMMER aus dem Differenzbild, SAM2 wird nie benutzt
# Führt Differenz, SAM2 und Achsenberechnung aus und erzeugt ein Visualisierungsbild
# Rückgabe: (Linie oder None, SAM2-/Debug-Bild, Differenzbild)
def process_camera_dart(img_ref, img_new, H, predictor, cid=0, use_fast=True, use_sam2=True):
    debug_img = img_new.copy()

    img_ref_blur = cv2.GaussianBlur(img_ref, (5, 5), 0)
    img_new_blur = cv2.GaussianBlur(img_new, (5, 5), 0)
    diff = cv2.absdiff(img_ref_blur, img_new_blur)

    gray_diff = cv2.cvtColor(diff, cv2.COLOR_BGR2GRAY)
    _, thresh = cv2.threshold(gray_diff, 35, 255, cv2.THRESH_BINARY)
    thresh_raw = thresh.copy()  # für die Zwischenschritte im Dashboard

    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    thresh = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, kernel)
    thresh_open = thresh.copy()
    thresh = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel)

    # Reines Differenzbild (schwarz/weiß) fürs Dashboard: genau das Bild, aus dem der Pfeil herausgefiltert wird
    diff_img = cv2.cvtColor(thresh, cv2.COLOR_GRAY2BGR)

    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(thresh, 8)
    if num_labels < 2:
        steps_view.remember(cid, img_ref, img_new, diff, gray_diff, thresh_raw, thresh_open, thresh)
        cv2.putText(debug_img, f"Kam {cid}: Keine Differenz", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
        return None, debug_img, diff_img

    largest_label = 1 + np.argmax(stats[1:, cv2.CC_STAT_AREA])
    coords_diff = np.argwhere(labels == largest_label)

    # ALTE PFEILE DIESER KAMERA, DIE NOCH IN DER SCHEIBE STECKEN
    old_masks = get_present_old_darts(cid, img_ref) if USE_OLD_DART_MEMORY else []
    old_mask = None
    if old_masks:
        old_mask = np.zeros(img_new.shape[:2], dtype=bool)
        for om in old_masks:
            old_mask |= om
        if OLD_DART_MARGIN > 0:
            k_old = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * OLD_DART_MARGIN + 1, 2 * OLD_DART_MARGIN + 1))
            old_mask = cv2.dilate(old_mask.astype(np.uint8), k_old) > 0
        print(f"Kamera {cid}: {len(old_masks)} alte(r) Pfeil(e) in der Scheibe -> werden ausgeschlossen")

    # Hysterese nur im Modus "Nur Schnell", wird auch für die Zwischenschritte gebraucht
    use_shaft = not use_sam2 and USE_SHAFT_LINE
    hyst = hysteresis_mask(gray_diff, thresh) if use_shaft and USE_DIFF_HYSTERESIS else None
    steps_view.remember(cid, img_ref, img_new, diff, gray_diff, thresh_raw, thresh_open, thresh,
                        labels, largest_label, old_mask, hyst)

    # NUR SCHNELL MIT SCHAFT-LINIE: Richtung aus dem Schaft statt aus dem Flight
    if use_shaft:
        mask = hyst.copy() if hyst is not None else thresh > 0
        if old_mask is not None:
            mask &= ~old_mask
        shaft_line = fit_shaft_line(mask)
        if shaft_line is not None:
            (tx, ty), (bx, by), dart_mask, shaft_mask = shaft_line
            # Pfeil türkis einfärben, verwendete Schaftpixel grün, Linie gelb, Spitze rot
            overlay = debug_img.copy()
            overlay[dart_mask] = (255, 255, 0)
            overlay[shaft_mask] = (0, 255, 0)
            debug_img = cv2.addWeighted(overlay, 0.5, debug_img, 0.5, 0)
            cv2.line(debug_img, (tx, ty), (bx, by), (0, 255, 255), 2)
            cv2.circle(debug_img, (tx, ty), 6, (0, 0, 255), -1)
            cv2.putText(debug_img, f"Kam {cid}: Schaft-Linie", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                        (255, 255, 0), 2)
            print(f"Kamera {cid}: Schaft-Linie gefunden")
            remember_dart(cid, dart_mask, img_new)  # diesen Pfeil für die nächsten Würfe merken
            return (transform_point((tx, ty), H), transform_point((bx, by), H)), debug_img, diff_img
        print(f"Kamera {cid}: kein klarer Schaft im Differenzbild")

    # GANZER NEUER PFEIL AUS DEM DIFFERENZBILD (Flight + Schaft + Spitze, ohne alte Pfeile)
    dart_diff = collect_dart_diff(labels, stats, num_labels, largest_label, old_mask)
    if np.count_nonzero(dart_diff) >= 10:
        n_parts = len(np.unique(labels[dart_diff]))
        if n_parts > 1:
            print(f"Kamera {cid}: Pfeil im Differenzbild aus {n_parts} Teilen zusammengesetzt (Flight + Schaft/Spitze)")
        coords_diff = np.argwhere(dart_diff)
    else:
        dart_diff = labels == largest_label

    mean_yx = coords_diff.mean(axis=0)
    centered = coords_diff - mean_yx
    cov = np.cov(centered.T)
    _, eigvecs = np.linalg.eigh(cov)
    principal_axis = eigvecs[:, -1]
    projections = centered @ principal_axis

    # SCHNELLMODUS (ohne SAM2)
    # Wenn der größte Differenz-Fleck klar länglich ist, ist das mit hoher Sicherheit der Pfeil.
    # Dann reicht die Hauptachse aus dem Differenzbild -> SAM2 (mehrere Sekunden) wird übersprungen.
    # Nur im Auswertungsmodus "Schnell" (use_fast=True). Im Modus "Genau" segmentiert SAM2 large immer.
    if (USE_FAST_MODE and use_fast) or not use_sam2:
        diff_area = len(coords_diff)
        total_diff = int(np.count_nonzero(thresh))
        ev_diff = np.linalg.eigvalsh(cov)
        elongation = ev_diff[-1] / max(ev_diff[0], 1e-3)
        share = diff_area / max(total_diff, 1)
        # Liegt ein großer Teil des Flecks auf einem alten Pfeil (z.B. weil er beim Einschlag gewackelt hat),
        # ist der Fleck nicht eindeutig -> SAM2 entscheidet
        old_share = 0.0
        if old_mask is not None:
            old_share = np.count_nonzero(old_mask[coords_diff[:, 0], coords_diff[:, 1]]) / max(diff_area, 1)

        clear_diff = diff_area >= FAST_MIN_AREA and elongation >= FAST_MIN_ELONGATION and share >= FAST_MIN_SHARE \
                and old_share <= 0.2

        # Im Modus "Nur Schnell" wird auch ein unklarer Fleck ausgewertet (kein Rückfall auf SAM2)
        # Mit Schaft-Linie nicht mehr: dann lieber keine Linie als eine quer über den Flight
        if clear_diff or (not use_sam2 and not USE_SHAFT_LINE):
            idx_min, idx_max = np.argmin(projections), np.argmax(projections)
            # Endpunkte AUF der Hauptachse statt Randpixel (am breiten Flight wäre das eine Ecke -> schiefe Linie)
            p_min = mean_yx + principal_axis * projections[idx_min]
            p_max = mean_yx + principal_axis * projections[idx_max]
            y1, x1 = p_min
            y2, x2 = p_max
            x1, y1, x2, y2 = int(round(x1)), int(round(y1)), int(round(x2)), int(round(y2))

            # Differenz-Fleck türkis einfärben, Achse und Endpunkte einzeichnen
            overlay = debug_img.copy()
            overlay[dart_diff] = (255, 255, 0)
            debug_img = cv2.addWeighted(overlay, 0.4, debug_img, 0.6, 0)
            cv2.line(debug_img, (x1, y1), (x2, y2), (0, 255, 255), 2)
            cv2.circle(debug_img, (x1, y1), 5, (255, 0, 255), -1)
            cv2.circle(debug_img, (x2, y2), 5, (255, 0, 255), -1)
            # Unklarer Fleck im Modus "Nur Schnell" wird orange als "unsicher" markiert
            if clear_diff:
                cv2.putText(debug_img, f"Kam {cid}: Schnellmodus", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                            (255, 255, 0), 2)
                print(f"Kamera {cid}: Schnellmodus (Laenglichkeit {elongation:.0f}, Anteil {share:.0%})")
            else:
                cv2.putText(debug_img, f"Kam {cid}: Nur Schnell (unsicher)", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                            (0, 165, 255), 2)
                print(f"Kamera {cid}: Nur Schnell - Differenz unklar (Laenglichkeit {elongation:.1f}, "
                      f"Anteil {share:.0%}), Achse trotzdem aus dem Differenzbild")
            remember_dart(cid, dart_diff, img_new)  # diesen Pfeil für die nächsten Würfe merken
            pt1_warp = transform_point((x1, y1), H)
            pt2_warp = transform_point((x2, y2), H)
            return (pt1_warp, pt2_warp), debug_img, diff_img

        if not use_sam2:
            cv2.putText(debug_img, f"Kam {cid}: kein sicherer Pfeil", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                        (0, 0, 255), 2)
            print(f"Kamera {cid}: kein sicherer Pfeil -> keine Linie (Laenglichkeit {elongation:.1f})")
            return None, debug_img, diff_img

        print(f"Kamera {cid}: Differenz unklar (Laenglichkeit {elongation:.1f}, Anteil {share:.0%}) -> SAM2")

    # Positive Klickpunkte nur auf Differenz-Pixeln setzen, die NICHT auf einem alten Pfeil liegen
    coords_pos, projections_pos = coords_diff, projections
    if old_mask is not None:
        keep = ~old_mask[coords_diff[:, 0], coords_diff[:, 1]]
        if np.count_nonzero(keep) >= 10:
            coords_pos, projections_pos = coords_diff[keep], projections[keep]

    # 4 Klickpunkte über den GANZEN Pfeil verteilt (von der Spitze bis zum Flight),
    # damit SAM2 nicht nur den Flight segmentiert
    positive_points = []
    for p in (8, 35, 65, 92):
        target = np.percentile(projections_pos, p)
        idx = np.argmin(np.abs(projections_pos - target))
        y, x = coords_pos[idx]
        positive_points.append([int(x), int(y)])

    h, w = img_new.shape[:2]
    negative_points = [
        [w // 8, h // 8],
        [7 * w // 8, h // 8],
        [w // 8, 7 * h // 8],
        [7 * w // 8, 7 * h // 8]
    ]
    input_point = np.array(positive_points + negative_points)
    input_label = np.array([1] * len(positive_points) + [0] * len(negative_points))

    # Negative Klickpunkte auf die alten Pfeile -> SAM2 soll sie NICHT mit in die Maske nehmen
    old_neg_points = old_dart_negative_points(old_masks, thresh) if old_masks else []
    if old_neg_points:
        input_point = np.vstack([input_point, np.array(old_neg_points)])
        input_label = np.concatenate([input_label, np.zeros(len(old_neg_points), dtype=int)])

    predictor.set_image(cv2.cvtColor(img_new, cv2.COLOR_BGR2RGB))
    masks, scores, _ = predictor.predict(point_coords=input_point, point_labels=input_label, multimask_output=True)

    best_idx, best_val = -1, -1.0
    for i, (m, s) in enumerate(zip(masks, scores)):
        mm = m if m.ndim == 2 else m[0]
        c = np.argwhere(mm.astype(bool))
        if len(c) < 50: continue
        ev = np.linalg.eigvalsh(np.cov((c - c.mean(0)).T))
        elong = ev[-1] / max(ev[0], 1e-3)
        val = float(s) + 0.05 * np.log1p(elong)
        # Masken bestrafen, die einen alten Pfeil enthalten (Anteil der Maske, der auf alten Pfeilen liegt)
        if old_mask is not None:
            val -= OLD_DART_WEIGHT * (np.count_nonzero(mm.astype(bool) & old_mask) / len(c))
        # Masken bevorzugen, die alle Klickpunkte enthalten (eine reine Flight-Maske verfehlt Schaft und Spitze)
        covered = sum(1 for px, py in positive_points if mm[py, px]) / len(positive_points)
        val += POINT_COVER_WEIGHT * covered

        if val > best_val:
            best_val, best_idx = val, i

    if best_idx == -1:
        cv2.putText(debug_img, f"Kam {cid}: SAM2 Maske ungueltig", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255),
                    2)
        return None, debug_img, diff_img

    mask = masks[best_idx].astype(bool)
    if mask.ndim == 3: mask = mask[0]

    # FLÄCHE DER ALTEN PFEILE AUS DER MASKE ENTFERNEN
    # Nur die Pixel alter Pfeile werden entfernt - der neue Pfeil bleibt komplett (auch Schaft und Spitze).
    # Übrig gebliebene kleine Splitter (< 20 % des größten Stücks) werden verworfen.
    if old_mask is not None:
        mask_new = mask & ~old_mask
        n_cc, labels_cc, stats_cc, _ = cv2.connectedComponentsWithStats(mask_new.astype(np.uint8), 8)
        if n_cc >= 2:
            areas = stats_cc[1:, cv2.CC_STAT_AREA]
            keep_labels = [1 + j for j, a in enumerate(areas) if a >= 0.2 * areas.max()]
            mask_new = np.isin(labels_cc, keep_labels)
        removed = np.count_nonzero(mask) - np.count_nonzero(mask_new)
        if np.count_nonzero(mask_new) >= max(50, 0.3 * np.count_nonzero(mask)):
            if removed > 0:
                print(f"Kamera {cid}: {removed} Pixel von alten Pfeilen aus der Maske entfernt")
            mask = mask_new
        else:
            print(f"Kamera {cid}: Maske liegt fast nur auf alten Pfeilen -> unveraenderte SAM2-Maske wird verwendet")

    # SCHAFT UND SPITZE AUS DEM DIFFERENZBILD ERGÄNZEN
    # Die veränderten Pixel des neuen Pfeils sind sicher echt. Fehlen sie in der SAM2-Maske (z.B. nur Flight
    # segmentiert), werden sie hinzugefügt -> die Achse reicht immer bis zur Spitze.
    added = np.count_nonzero(dart_diff & ~mask)
    if added > 0:
        if added > 0.05 * max(np.count_nonzero(mask), 1):
            print(f"Kamera {cid}: {added} Pixel aus dem Differenzbild ergaenzt (Schaft/Spitze fehlten in der SAM2-Maske)")
        mask = mask | dart_diff

    coords_mask = np.argwhere(mask)
    if len(coords_mask) == 0:
        return None, debug_img, diff_img

    # Alte Pfeile zur Kontrolle rot einfärben (werden ausgeschlossen)
    if old_mask is not None:
        overlay_old = debug_img.copy()
        overlay_old[old_mask] = (0, 0, 255)
        debug_img = cv2.addWeighted(overlay_old, 0.35, debug_img, 0.65, 0)

    # SAM2 MASKE VISUALISIEREN
    overlay = debug_img.copy()
    overlay[mask] = (0, 255, 0)  # Grünes transparentes Overlay
    debug_img = cv2.addWeighted(overlay, 0.4, debug_img, 0.6, 0)

    # Grüne Außenkontur
    mask_uint8 = (mask * 255).astype(np.uint8)
    contours, _ = cv2.findContours(mask_uint8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(debug_img, contours, -1, (0, 255, 0), 2)

    # PROMPT-PUNKTE VISUALISIEREN
    # Positiv-Punkte (Grüne Kreise)
    for p in positive_points:
        cv2.circle(debug_img, (p[0], p[1]), 6, (0, 255, 0), -1)
        cv2.circle(debug_img, (p[0], p[1]), 8, (255, 255, 255), 1)

    # Negativ-Punkte (Rotes X)
    for p in negative_points:
        cv2.circle(debug_img, (p[0], p[1]), 5, (0, 0, 255), -1)
        cv2.drawMarker(debug_img, (p[0], p[1]), (255, 255, 255), cv2.MARKER_CROSS, 8, 1)

    # ACHSE & ENDPUNKTE VISUALISIEREN
    mean_yx = coords_mask.mean(axis=0)
    centered = coords_mask - mean_yx
    cov = np.cov(centered.T)
    _, eigvecs = np.linalg.eigh(cov)
    axis = eigvecs[:, -1]

    projs = centered @ axis
    idx_min, idx_max = np.argmin(projs), np.argmax(projs)
    # Endpunkte AUF der Hauptachse statt Randpixel (am breiten Flight wäre das eine Ecke -> schiefe Linie)
    p_min = mean_yx + axis * projs[idx_min]
    p_max = mean_yx + axis * projs[idx_max]
    y1, x1 = int(round(p_min[0])), int(round(p_min[1]))
    y2, x2 = int(round(p_max[0])), int(round(p_max[1]))

    cv2.line(debug_img, (x1, y1), (x2, y2), (0, 255, 255), 2)
    cv2.circle(debug_img, (x1, y1), 5, (255, 0, 255), -1)
    cv2.circle(debug_img, (x2, y2), 5, (255, 0, 255), -1)

    cv2.putText(debug_img, f"Kam {cid}: Pfeil erkannt", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)

    remember_dart(cid, mask, img_new)  # diesen Pfeil für die nächsten Würfe merken

    pt1_warp = transform_point((x1, y1), H)
    pt2_warp = transform_point((x2, y2), H)

    return (pt1_warp, pt2_warp), debug_img, diff_img
