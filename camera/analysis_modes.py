# Alle Auswertungsmodi (Nur Schnell / Schnell / Genau) und das Laden der SAM2-Modelle.
#
# Einen neuen Modus hinzufügen = nur eine Zeile in ANALYSIS_MODES ergänzen.
# Die Erkennung selbst (detection.py) kennt keine Modi, sie bekommt nur predictor, use_fast und use_sam2.
import os

import torch
from sam2.build_sam import build_sam2
from sam2.sam2_image_predictor import SAM2ImagePredictor

import state
from config import BASE_DIR

# GESCHWINDIGKEIT
# Verfügbare SAM2-Modelle. Kleinere Modelle sind auf der CPU deutlich schneller:
# "large" (am genauesten, am langsamsten) | "base_plus" | "small" | "tiny" (am schnellsten)
# Die passende .pt-Datei muss im Ordner sam_checkpoints liegen.
SAM2_MODELS = {
    "large": ("sam2.1_hiera_large.pt", "configs/sam2.1/sam2.1_hiera_l.yaml"),
    "base_plus": ("sam2.1_hiera_base_plus.pt", "configs/sam2.1/sam2.1_hiera_b+.yaml"),
    "small": ("sam2.1_hiera_small.pt", "configs/sam2.1/sam2.1_hiera_s.yaml"),
    "tiny": ("sam2.1_hiera_tiny.pt", "configs/sam2.1/sam2.1_hiera_t.yaml"),
}

# AUSWERTUNGSMODUS (im Dashboard umschaltbar)
# "fast"    = Schnell: SAM2 small + Schnellmodus ohne SAM2, wenn das Differenzbild eindeutig ist (ca. 2 s pro Kamera)
# "precise" = Genau:   SAM2 large, IMMER volle Segmentierung, kein Schnellmodus (ca. 7-8 s pro Kamera)
# Beim Start werden beide Modelle geladen, damit der Wechsel sofort wirkt (braucht mehr Arbeitsspeicher).
# "diff" = Nur Schnell: NIE SAM2, die Achse kommt immer direkt aus dem Differenzbild (Millisekunden pro Kamera).
#              Auch bei unklarem Differenzbild wird nicht auf SAM2 ausgewichen.
ANALYSIS_MODES = {
    "diff": {"label": "Nur Schnell", "model": None, "fast_mode": True},
    "fast": {"label": "Schnell", "model": "small", "fast_mode": True},
    "precise": {"label": "Genau", "model": "large", "fast_mode": False},
}
DEFAULT_ANALYSIS_MODE = "precise"  # Mit diesem Modus startet das Programm

# Geladene SAM2-Modelle: {"small": Predictor, "large": Predictor}
predictors = {}


# 2. KI MODELL LADEN
# Lädt alle SAM2-Modelle, die von den Auswertungsmodi gebraucht werden, und setzt den Startmodus
def load_models():
    state.analysis_mode = DEFAULT_ANALYSIS_MODE

    print("Lade SAM 2 Modell...")
    # Schaut ob eine Grafikkarte cuba verfügbar is ansonsten wird gpu Prozessor verwendet
    device = "cuda" if torch.cuda.is_available() else "cpu"
    # Das Ki modell wird in die Hardware auf cuda oder gpu geladen
    # Verpackt das nackte KI-Modell in ein Werkzeug (Predictor).
    # Er übersetzt unsere Kamerabilder für die KI, speichert Berechnungen
    # und erlaubt mit simplen X/Y-Pixeln nach Darts zu suchen.
    # Es werden alle Modelle geladen, die die Auswertungsmodi brauchen (small für "Schnell", large für "Genau").
    for _size in sorted({m["model"] for m in ANALYSIS_MODES.values() if m["model"] is not None}):  # "Nur Schnell" braucht kein Modell
        _name, _cfg = SAM2_MODELS[_size]
        _path = os.path.join(BASE_DIR, "sam_checkpoints", _name)
        if os.path.exists(_path):
            predictors[_size] = SAM2ImagePredictor(build_sam2(_cfg, _path, device=device))
            print(f"SAM 2 {_size} geladen auf {device.upper()}")
        else:
            print(f"⚠️ {_name} nicht gefunden – Modell {_size} ist nicht verfügbar")
    if not predictors:
        # Ohne SAM2-Checkpoint läuft das Programm trotzdem - dann nur im Modus "Nur Schnell"
        print("⚠️ Kein SAM2-Checkpoint im Ordner sam_checkpoints gefunden – es ist nur 'Nur Schnell' möglich")
        state.analysis_mode = "diff"


# Liefert (Predictor, Modellgröße) für einen Auswertungsmodus. Fehlt das Modell, wird ein anderes genommen.
def get_predictor(mode):
    size = ANALYSIS_MODES[mode]["model"]
    # "Nur Schnell" (oder gar kein Modell geladen) -> kein SAM2, nur Differenzbild
    if size is None or not predictors:
        return None, None
    if size in predictors:
        return predictors[size], size
    fallback = next(iter(predictors))
    print(f"⚠️ SAM2 {size} nicht geladen – verwende {fallback}")
    return predictors[fallback], fallback


# Alles, was die Erkennung für einen Wurf braucht, in einem Aufruf.
# Rückgabe: dict mit predictor, model_size, use_fast, use_sam2, label
def get_mode_settings(mode):
    predictor, model_size = get_predictor(mode)
    return {
        "predictor": predictor,
        "model_size": model_size,
        "use_fast": ANALYSIS_MODES[mode]["fast_mode"],
        "use_sam2": predictor is not None,  # False im Modus "Nur Schnell"
        "label": ANALYSIS_MODES[mode]["label"],
    }


# Liefert dem Dashboard den Auswertungsmodus und welche Modelle geladen sind
def get_analysis_info():
    mode_cfg = ANALYSIS_MODES[state.analysis_mode]
    return {
        "mode": state.analysis_mode,
        "label": mode_cfg["label"],
        "model": mode_cfg["model"],
        "available_models": list(predictors.keys())
    }


# Schaltet zwischen Nur Schnell, Schnell (SAM2 small) und Genau (SAM2 large) um - gilt ab dem nächsten Wurf.
# Rückgabe: Konfiguration des Modus oder None, wenn es den Modus nicht gibt
def set_analysis_mode(mode):
    if mode not in ANALYSIS_MODES:
        return None
    state.analysis_mode = mode
    mode_cfg = ANALYSIS_MODES[mode]
    # Modus "Nur Schnell" hat kein SAM2-Modell
    if mode_cfg['model'] is None:
        print(f"\n🔬 AUSWERTUNG: {mode_cfg['label'].upper()} (ohne SAM2, nur Differenzbild)")
    else:
        print(f"\n🔬 AUSWERTUNG: {mode_cfg['label'].upper()} (SAM2 {mode_cfg['model']}, "
              f"Schnellmodus {'an' if mode_cfg['fast_mode'] else 'aus'})")
    return mode_cfg
