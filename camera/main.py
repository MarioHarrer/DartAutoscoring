# Startpunkt der Kamera-Auswertung: lädt die Modelle, startet das Dashboard und enthält die Hauptschleife
# (Kameras öffnen, kalibrieren, Automatik-Modus, Tastatur/Web-Buttons, Wurfauswertung).
import threading
import time

import cv2
import numpy as np

import state
import steps_view
from analysis_modes import load_models, get_mode_settings
from auto_mode import auto_small_gray, auto_changed_ratio
from calibration import calibrate_camera
from config import (
    SIZE, CAM_IDS,
    AUTO_MOTION_PIXEL_THRESHOLD, AUTO_MOTION_MIN_RATIO, AUTO_STABLE_TIME,
    AUTO_CHANGE_PIXEL_THRESHOLD, AUTO_CHANGE_MIN_RATIO, AUTO_CHANGE_MAX_RATIO,
    AUTO_MAX_THROW_MOTION, AUTO_BG_REFRESH_TIME, AUTO_SETTLE_TIME,
)
from dashboard import start_flask_server, update_result_board_global
from detection import process_camera_dart


# 6. MAIN LOOP
def main():
    # SAM2-Modelle laden (vorher passierte das beim Import der Datei)
    load_models()

    # 1. Starte den Flask-Server im Hintergrund
    threading.Thread(target=start_flask_server, daemon=True).start()
    print("=========================================")
    print("PYTHON BEREIT. Warte auf Start-Signal aus dem Browser...")
    print("Port 5000 ist offen.")
    print("=========================================")

    # DIE GROSSE ENDLOSSCHLEIFE
    while True:
        # Im Ruhezustand (Kameras aus) wartet Python hier ressourcenschonend
        if not state.system_active:
            cv2.waitKey(200)
            continue

        print("\n=== SYSTEM WIRD GESTARTET ===")
        caps = []
        for cid in CAM_IDS:
            cap = cv2.VideoCapture(cid)
            if cap.isOpened():
                caps.append((cid, cap))
            else:
                print(f"Warnung: Kamera {cid} konnte nicht geöffnet werden.")
                cap.release()

        if not caps:
            print("Keine Kameras gefunden! Gehe zurück in Ruhezustand.")
            state.system_active = False
            continue

        matrices = {}
        for cid, cap in caps:
            H = calibrate_camera(cap, cid)
            if H is not None: matrices[cid] = H

        print("\n=== SYSTEM BEREIT ===")
        print("'b' druecken = Leeres Board speichern (Background)")
        print("'t' druecken = Auswertung starten (Throw) nach einem Wurf")
        print("Kameras im Web-Dashboard ein-/ausschalten")
        print("'q' druecken = Beenden und in Ruhezustand wechseln")

        state.global_app_state['lines_data'] = []
        state.global_app_state['board_img'] = np.zeros((SIZE, SIZE, 3), dtype=np.uint8)
        state.old_dart_memory.clear()  # Nach neuer Kalibrierung passen alte Pfeil-Masken nicht mehr

        backgrounds = {}
        base_colors = [(255, 0, 0), (0, 255, 0), (255, 255, 0)]
        update_result_board_global()

        # Aktive Kamera-Schleife, läuft solange system_active = True ist
        debug_frames = []  # Einmalig vor der Schleife leeren
        diff_frames = []  # Differenzbilder der Kameras (was als Pfeil erkannt wurde)

        # Zustand für den Automatik-Modus
        auto_bg = None  # Hintergrund vor dem nächsten Wurf (pro Kamera)
        auto_prev_gray = {}  # Letztes Graubild pro Kamera (für die Bewegungserkennung)
        auto_motion_active = False  # Läuft gerade eine Bewegung?
        auto_motion_start = 0.0  # Wann hat die Bewegung begonnen?
        auto_last_motion = time.time()  # Wann war zuletzt Bewegung?
        auto_last_check = time.time()  # Wann wurde zuletzt mit dem Hintergrund verglichen?
        auto_was_active = False  # War der Automatik-Modus im letzten Durchlauf schon aktiv?
        auto_settling = False  # Nach großer Veränderung: warten, bis die Scheibe wieder frei und ruhig ist
        if state.auto_mode:
            state.set_auto_status("Warte auf ruhiges Bild ...")

        while state.system_active:
            frames = {}
            display_frames = []
            warped_frames = []

            for cid, cap in caps:
                ret, frame = cap.read()
                if ret:
                    frames[cid] = frame
                    display_frames.append(cv2.resize(frame, (400, 300)))

                    if cid in matrices:
                        warped = cv2.warpPerspective(frame, matrices[cid], (SIZE, SIZE))
                        # Optional: Text ins Bild malen
                        cv2.putText(warped, f"Kam {cid} Homografie", (20, 40),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
                        warped_frames.append(cv2.resize(warped, (400, 400)))

            # BILDER AN DAS WEB-DASHBOARD SENDEN
            if display_frames:
                state.dashboard_frames["live"] = np.hstack(display_frames)
                state.dashboard_frames["result"] = state.global_app_state['board_img']

            if warped_frames:
                state.dashboard_frames["homography"] = np.hstack(warped_frames)

            if debug_frames:
                state.dashboard_frames["debug"] = np.hstack(debug_frames)

            if diff_frames:
                state.dashboard_frames["diff"] = np.hstack(diff_frames)

            # AUTOMATIK-MODUS (Ruhe -> Bewegung -> Ruhe)
            if state.auto_mode and frames:
                now = time.time()

                # Gerade auf Automatisch umgeschaltet -> Zustand neu beginnen
                if not auto_was_active:
                    auto_bg = None
                    auto_prev_gray = {}
                    auto_motion_active = False
                    auto_last_motion = now
                    auto_last_check = now
                    auto_settling = False
                    auto_was_active = True
                    state.set_auto_status("Warte auf ruhiges Bild ...")

                # 1. Bewegung erkennen: aktuelles Bild mit dem vorherigen Bild jeder Kamera vergleichen
                gray_now = {cid: auto_small_gray(f) for cid, f in frames.items()}
                motion_ratio = 0.0
                for cid, g in gray_now.items():
                    if cid in auto_prev_gray:
                        motion_ratio = max(motion_ratio,
                                           auto_changed_ratio(auto_prev_gray[cid], g, AUTO_MOTION_PIXEL_THRESHOLD))
                auto_prev_gray = gray_now

                if motion_ratio >= AUTO_MOTION_MIN_RATIO:
                    auto_last_motion = now
                    if not auto_motion_active:
                        auto_motion_active = True
                        auto_motion_start = now
                        state.set_auto_status("🟡 Bewegung erkannt ...")

                # 2. Ist das Bild wieder ruhig?
                stable = (now - auto_last_motion) >= AUTO_STABLE_TIME

                if stable and auto_bg is None:
                    # Erster ruhiger Moment -> Starthintergrund übernehmen
                    auto_bg = frames.copy()
                    auto_motion_active = False
                    auto_last_check = now
                    print("AUTO: Hintergrund gespeichert. Bereit fuer Wuerfe.")
                    state.set_auto_status("🟢 Bereit – warte auf Wurf")

                elif stable and auto_settling:
                    # Nach großer Veränderung: nur den Hintergrund nachführen (kein Wurf),
                    # bis die Scheibe lange genug völlig ruhig ist (Person ist wieder weg)
                    auto_bg = frames.copy()
                    auto_motion_active = False
                    if now - auto_last_motion >= AUTO_SETTLE_TIME:
                        auto_settling = False
                        auto_last_check = now
                        print("AUTO: Scheibe wieder ruhig. Bereit fuer Wuerfe.")
                        state.set_auto_status("🟢 Bereit – warte auf Wurf")

                elif stable and auto_bg is not None and (
                        auto_motion_active or now - auto_last_check >= AUTO_BG_REFRESH_TIME):
                    # 3. Ruhiges Bild mit dem Hintergrund vergleichen und entscheiden, was passiert ist
                    motion_duration = (auto_last_motion - auto_motion_start) if auto_motion_active else 0.0
                    change_ratio = 0.0
                    for cid, g in gray_now.items():
                        if cid in auto_bg:
                            change_ratio = max(change_ratio,
                                               auto_changed_ratio(auto_small_gray(auto_bg[cid]), g,
                                                                  AUTO_CHANGE_PIXEL_THRESHOLD))

                    if change_ratio < AUTO_CHANGE_MIN_RATIO:
                        # Nichts Relevantes verändert (z.B. Schatten, leichte Lichtänderung) -> Hintergrund auffrischen
                        if auto_motion_active:
                            print(f"AUTO: Bewegung ohne Veraenderung (Aenderung {change_ratio:.2%}) -> kein Wurf")
                        auto_bg = frames.copy()
                        state.set_auto_status("🟢 Bereit – warte auf Wurf")

                    elif change_ratio > AUTO_CHANGE_MAX_RATIO or motion_duration > AUTO_MAX_THROW_MOTION:
                        # Große Veränderung oder lange Bewegung -> Hand / Person / Pfeile entfernt -> kein Wurf
                        print(f"AUTO: Grosse Veraenderung (Aenderung {change_ratio:.2%}, "
                              f"Bewegung {motion_duration:.1f} s) -> kein Wurf, neuer Hintergrund")
                        auto_bg = frames.copy()
                        # Alte Kameralinien verwerfen (wie beim manuellen Hintergrund speichern)
                        state.global_app_state['lines_data'] = []
                        update_result_board_global(is_correction=False)
                        auto_settling = True  # Erst wieder werten, wenn die Scheibe frei und ruhig ist
                        state.set_auto_status("⚪ Große Veränderung (z.B. Pfeile entfernt) – warte bis Scheibe frei ist")

                    else:
                        # Kleine Veränderung nach kurzer Bewegung -> Pfeil -> automatisch auswerten
                        print(f"AUTO: Wurf erkannt (Aenderung {change_ratio:.2%}, "
                              f"Bewegung {motion_duration:.1f} s) -> Auswertung")
                        backgrounds = auto_bg  # Hintergrund VOR dem Wurf für die Auswertung
                        auto_bg = frames.copy()  # Bild MIT Pfeil = Hintergrund für den nächsten Pfeil
                        state.trigger_throw = True  # Löst unten die normale Wurfauswertung aus
                        state.set_auto_status("🔵 Werte Wurf aus ...")

                    auto_motion_active = False
                    auto_last_check = now

            elif not state.auto_mode and auto_was_active:
                # Zurück auf Manuell -> beim nächsten Einschalten frisch beginnen
                auto_was_active = False

            # TASTATUR & WEB-BUTTON ABFRAGE
            key = cv2.waitKey(1) & 0xFF

            if key == ord('q'):
                state.system_active = False
                break

            elif key == ord('b') or state.trigger_background:
                backgrounds = frames.copy()
                print("Backgrounds gespeichert! Bereit fuer Wuerfe.")
                state.trigger_background = False  # Sofort zurücksetzen

                # Neuer Hintergrund = vorheriger Wurf ist abgeschlossen.
                # Alte Kameralinien verwerfen, damit kein alter Wurf mehr korrigiert werden kann
                # und beim nächsten Wurf alle Kameras wieder aktiv starten.
                state.global_app_state['lines_data'] = []
                update_result_board_global(is_correction=False)

            elif key == ord('t') or state.trigger_throw:
                state.trigger_throw = False  # Sofort zurücksetzen

                if not backgrounds:
                    print("FEHLER: Zuerst ein leeres Board speichern!")
                    continue

                print("\nAnalysiere Wurf...")
                state.global_app_state['lines_data'] = []
                debug_frames = []
                diff_frames = []
                c_idx = 0
                t_total = time.perf_counter()  # Zeitmessung für den ganzen Wurf

                # Auswertungsmodus für diesen Wurf festhalten (Umschalten wirkt ab dem nächsten Wurf)
                mode_now = state.analysis_mode
                ms = get_mode_settings(mode_now)
                predictor, model_size = ms["predictor"], ms["model_size"]
                use_fast = ms["use_fast"]
                use_sam2 = ms["use_sam2"]  # False im Modus "Nur Schnell"
                print(f"Auswertung: {ms['label']} "
                      f"({'SAM2 ' + model_size if use_sam2 else 'ohne SAM2'})")

                for cid in frames:
                    if cid in matrices and cid in backgrounds:
                        t_cam = time.perf_counter()  # Zeitmessung pro Kamera
                        line_pts, debug_img, diff_img = process_camera_dart(
                            backgrounds[cid], frames[cid], matrices[cid], predictor, cid=cid, use_fast=use_fast,
                            use_sam2=use_sam2
                        )
                        print(f"⏱️ Kamera {cid}: {time.perf_counter() - t_cam:.2f} s")
                        if line_pts:
                            print(f"Kamera {cid}: Achse gefunden.")
                            state.global_app_state['lines_data'].append({
                                'cid': cid,
                                'p1': line_pts[0],
                                'p2': line_pts[1],
                                'active': True,
                                'color': base_colors[c_idx % len(base_colors)]
                            })
                        else:
                            print(f"Kamera {cid}: Kein Pfeil erkannt.")

                        debug_frames.append(cv2.resize(debug_img, (400, 300)))
                        diff_frames.append(cv2.resize(diff_img, (400, 300)))
                        state.dashboard_frames[f"steps_{cid}"] = steps_view.compose(cid, debug_img)
                    c_idx += 1

                # Letzten Wurf merken, damit er im Dashboard als Testaufnahme gespeichert werden kann
                state.last_throw = {"backgrounds": dict(backgrounds), "frames": dict(frames),
                                    "matrices": dict(matrices)}

                print(f"⏱️ Auswertung gesamt: {time.perf_counter() - t_total:.2f} s "
                      f"(Modus: {ms['label']}, SAM2-Modell: {model_size or 'keins'})")

                # Das ist ein echter Wurf -> Kein Korrektur-Flag
                update_result_board_global(is_correction=False)

                # Im Automatik-Modus wieder auf den nächsten Pfeil warten
                if state.auto_mode:
                    state.set_auto_status("🟢 Bereit – warte auf Wurf")

            elif key in [ord('1'), ord('2'), ord('3')]:
                cam_idx = key - ord('1')
                if cam_idx < len(caps):
                    target_cid = caps[cam_idx][0]
                    for line in state.global_app_state['lines_data']:
                        if line['cid'] == target_cid:
                            line['active'] = not line['active']
                            status = "DEAKTIVIERT" if not line['active'] else "AKTIVIERT"
                            print(f"Kamera {target_cid} per Tastatur {status}")

                            update_result_board_global(is_correction=True)
                            break

        # Cleanup Kameras (wird ausgeführt, wenn 'q' gedrückt oder das Stop-Signal empfangen wurde)
        for _, cap in caps: cap.release()
        cv2.destroyAllWindows()
        print("\n=== Kameras gestoppt. Python wartet wieder auf Start-Signal ===")


if __name__ == "__main__":
    main()
