# Verbindung zum Quarkus-Backend: schickt den erkannten Score
import threading

import requests

from config import BACKEND_SCORE_URL


# Sendet den Wurf asynchron per HTTP POST an das Quarkus-Backend
def send_score_to_backend(base_score, is_double, is_triple, is_correction=False):
    url = BACKEND_SCORE_URL

    payload = {
        "score": base_score,
        "isDouble": is_double,
        "isTriple": is_triple,
        "isCorrection": is_correction
    }

    def post_request():
        try:
            response = requests.post(url, json=payload, timeout=2)
            print(f"🌐 Score an Backend gesendet! Status: {response.status_code}")
        except requests.exceptions.RequestException as e:
            print(f"⚠️ Verbindung zum Backend fehlgeschlagen: {e}")

    threading.Thread(target=post_request).start()
