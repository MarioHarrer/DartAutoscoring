# Flask-Web-Dashboard (Port 5000): Routen für Start/Stop, Modi, Kamera-Umschalten und die Video-Streams.
# Dazu update_result_board_global(), das das Resultat-Board zeichnet und den Score ans Backend schickt.
import cv2
import numpy as np
from flask import Flask, jsonify, Response, render_template, request

import analysis_modes
import state
from backend_client import send_score_to_backend
from config import SIZE, CENTER, USE_OUTLIER_FILTER, DASHBOARD_PORT
from geometry import get_score, get_intersection, find_outlier_line
from testdata import save_last_throw

# FLASK WEBSERVER & STATE FÜR BACKEND-KOMMUNIKATION
app = Flask(__name__)


@app.route('/api/camera/start', methods=['POST'])
def start_cameras():
    state.system_active = True
    print("\n🟢 START-BEFEHL EMPFANGEN: Kameras werden initialisiert.")
    return jsonify({"status": "Kameras werden gestartet"})


@app.route('/api/camera/stop', methods=['POST'])
def stop_cameras():
    state.system_active = False
    print("\n🔴 STOP-BEFEHL EMPFANGEN: Kameras gehen in den Ruhezustand.")
    return jsonify({"status": "Kameras werden gestoppt"})


# Ermöglicht das Umschalten einer Kamera direkt über das Web-Dashboard
@app.route('/api/camera/toggle/<int:cid>', methods=['POST'])
def toggle_camera_web(cid):
    # Gesperrt: Kein Kamerawurf vorhanden (z.B. nach manuellem Klick im Browser oder neuem Hintergrund)
    if len(state.global_app_state['lines_data']) == 0:
        print(f"Kamera {cid} kann nicht umgeschaltet werden: Kameras gesperrt bis zum nächsten Wurf.")
        return jsonify({"status": "locked", "cid": cid, "found": False})

    found = False
    for line in state.global_app_state['lines_data']:
        if line['cid'] == cid:
            line['active'] = not line['active']
            status = "DEAKTIVIERT" if not line['active'] else "AKTIVIERT"
            print(f"Kamera {cid} per Web-Klick {status}")
            found = True
            break

    # Nur neu berechnen, wenn sich wirklich etwas geändert hat (Kamera ohne erkannte Linie -> keine Korrektur)
    if found:
        update_result_board_global(is_correction=True)
    return jsonify({"status": "success", "cid": cid, "found": found})


# Liefert dem Web-Dashboard den aktuellen Zustand der Kamera-Buttons
@app.route('/api/camera/states')
def camera_states():
    # has_throw = False -> Buttons gesperrt (kein Kamerawurf oder manueller Eingriff)
    # cams: {"0": True/False, ...} -> nur Kameras, die beim letzten Wurf eine Linie erkannt haben
    cams = {}
    for line in state.global_app_state['lines_data']:
        cams[str(line['cid'])] = line['active']
    return jsonify({
        "has_throw": len(state.global_app_state['lines_data']) > 0,
        "cams": cams
    })


# Liefert dem Dashboard den Auswertungsmodus und welche Modelle geladen sind
@app.route('/api/analysis')
def get_analysis_mode():
    return jsonify(analysis_modes.get_analysis_info())


# Schaltet zwischen Schnell (SAM2 small) und Genau (SAM2 large) um - gilt ab dem nächsten Wurf
@app.route('/api/analysis/<mode>', methods=['POST'])
def set_analysis_mode(mode):
    mode_cfg = analysis_modes.set_analysis_mode(mode)
    if mode_cfg is None:
        return jsonify({"status": "unbekannter Auswertungsmodus"}), 400
    return jsonify({"mode": mode, "label": mode_cfg["label"]})


# Liefert dem Dashboard den aktuellen Modus und Status
@app.route('/api/mode')
def get_mode():
    status = state.auto_status if state.system_active else "Kameras nicht gestartet"
    return jsonify({"mode": "auto" if state.auto_mode else "manual", "status": status})


# Schaltet zwischen Manuell und Automatisch um
@app.route('/api/mode/<mode>', methods=['POST'])
def set_mode(mode):
    if mode not in ("auto", "manual"):
        return jsonify({"status": "unbekannter Modus"}), 400
    state.auto_mode = (mode == "auto")
    state.set_auto_status("Warte auf ruhiges Bild ..." if state.auto_mode else "Manueller Modus")
    print(f"\n⚙️ MODUS: {'AUTOMATISCH' if state.auto_mode else 'MANUELL'}")
    return jsonify({"mode": mode})


@app.route('/api/action/background')
def web_background():
    # Im Automatik-Modus wird der Hintergrund automatisch gesetzt
    if state.auto_mode:
        return jsonify({"status": "Automatik aktiv - Button ignoriert"})
    state.trigger_background = True
    return jsonify({"status": "Background angefordert"})


@app.route('/api/action/throw')
def web_throw():
    # Im Automatik-Modus wird der Wurf automatisch ausgewertet
    if state.auto_mode:
        return jsonify({"status": "Automatik aktiv - Button ignoriert"})
    state.trigger_throw = True
    return jsonify({"status": "Wurfauswertung gestartet"})


# Diese Route wird aufgerufen, wenn im Browser manuell korrigiert wird
@app.route('/api/action/clear_lines', methods=['POST'])
def clear_lines():
    state.global_app_state['lines_data'] = []
    update_result_board_global(is_correction=False)
    print("🔒 Manueller Eingriff im Web: Kameras gesperrt bis zum nächsten Wurf.")
    return jsonify({"status": "gesperrt"})


# Zeichnet das Board global neu, wenn Kameras über das Web-Dashboard umgeschaltet werden
# Speichert den letzten Wurf mit dem echten Ergebnis als Testaufnahme
@app.route('/api/testdata/save', methods=['POST'])
def save_testdata():
    truth = (request.get_json(silent=True) or {}).get("truth", "").strip()
    if not truth:
        return jsonify({"status": "Bitte echtes Ergebnis eingeben"}), 400
    folder = save_last_throw(truth)
    if folder is None:
        return jsonify({"status": "Noch kein Wurf ausgewertet"}), 400
    return jsonify({"status": f"Gespeichert ({truth.upper()})"})


def update_result_board_global(is_correction=False):
    board = np.zeros((SIZE, SIZE, 3), dtype=np.uint8)
    cv2.circle(board, CENTER, 345, (50, 50, 50), -1)
    cv2.circle(board, CENTER, 14, (0, 0, 255), -1)

    active_lines = []
    active_cids = []  # welche Kamera zu welcher Linie gehört (für die Ausreißer-Meldung)
    for line in state.global_app_state['lines_data']:
        p1, p2 = line['p1'], line['p2']
        if line['active']:
            active_lines.append((p1, p2))
            active_cids.append(line['cid'])
            cv2.line(board, p1, p2, line['color'], 2)
        else:
            cv2.line(board, p1, p2, (80, 80, 80), 1)

    # AUSREISSER-KAMERA HERAUSFILTERN
    # Passt eine Linie nicht zu den anderen (z.B. weil SAM2 zwei Pfeile erwischt hat), wird sie für
    # diesen Wurf ignoriert und im Resultat-Bild rot gezeichnet. Der Ein/Aus-Zustand der Kamera bleibt unverändert.
    if USE_OUTLIER_FILTER and len(active_lines) >= 3:
        drop_idx = find_outlier_line(active_lines)
        if drop_idx is not None:
            p1, p2 = active_lines[drop_idx]
            cv2.line(board, p1, p2, (0, 0, 255), 2)
            print(f"⚠️ Kamera {active_cids[drop_idx]} passt nicht zu den anderen Kameras -> fuer diesen Wurf ignoriert")
            active_lines = active_lines[:drop_idx] + active_lines[drop_idx + 1:]
            active_cids = active_cids[:drop_idx] + active_cids[drop_idx + 1:]

    if len(active_lines) >= 2:
        intersection = get_intersection(active_lines)
        if intersection:
            label, mult, total, backend_score, is_dbl, is_tpl = get_score(intersection[0], intersection[1])
            print(f"🎯 NEUER SCORE BERECHNET: {label} | Punkte: {total} | Korrektur: {is_correction}")

            send_score_to_backend(backend_score, is_dbl, is_tpl, is_correction)

            cv2.circle(board, intersection, 6, (0, 255, 255), -1)
            cv2.putText(board, f"{label} ({total})", (intersection[0] + 15, intersection[1]),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    else:
        # Kein Print bei 0 Linien (um Spam zu vermeiden, wenn gesperrt ist)
        if len(state.global_app_state['lines_data']) > 0:
            print("INFO: Zu wenige Kameras aktiv (<2) um einen Schnittpunkt zu berechnen.")

    state.global_app_state['board_img'] = board
    state.dashboard_frames["result"] = board


def generate_web_stream(frame_key):
    while True:
        frame = state.dashboard_frames.get(frame_key)
        if frame is None:
            # Sende ein schwarzes Platzhalter-Bild, falls noch kein Frame da ist
            frame = np.zeros((300, 400, 3), dtype=np.uint8)

        ret, buffer = cv2.imencode('.jpg', frame)
        if not ret: continue

        frame_bytes = buffer.tobytes()
        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')


@app.route('/stream/<frame_key>')
def video_feed(frame_key):
    return Response(generate_web_stream(frame_key), mimetype='multipart/x-mixed-replace; boundary=frame')


# Zwischenschritte als einzelnes Bild statt als Stream, damit keine Browser-Verbindung dauerhaft belegt ist
@app.route('/steps/<int:cid>')
def steps_image(cid):
    frame = state.dashboard_frames.get(f"steps_{cid}")
    if frame is None:
        frame = np.zeros((300, 400, 3), dtype=np.uint8)
        cv2.putText(frame, "Noch kein Wurf ausgewertet", (20, 150), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    ret, buffer = cv2.imencode('.jpg', frame)
    return Response(buffer.tobytes(), mimetype='image/jpeg')


@app.route('/')
def index():
    # Übergibt dem HTML, ob gerade ein Kamerawurf aktiv ist und welche Kamera an/aus ist
    has_throw = len(state.global_app_state['lines_data']) > 0
    cam_states = {}
    for line in state.global_app_state['lines_data']:
        cam_states[line['cid']] = line['active']

    return render_template('index.html', has_throw=has_throw, cam_states=cam_states)


def start_flask_server():
    import logging
    log = logging.getLogger('werkzeug')
    log.setLevel(logging.ERROR)  # Verhindert Spam in der Konsole
    app.run(port=DASHBOARD_PORT, debug=False, use_reloader=False)
