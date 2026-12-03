# Kalibrierung: 4 Klicks auf den Double-Ring pro Kamera -> Homographie-Matrix H
import cv2
import numpy as np

from config import DST_PTS

# Leere Liste für meine 4 Mausklicks zum zuordnen
pts_tmp = []


# 5. KALIBRIERUNG
def click_event_calibration(event, x, y, flags, param):
    global pts_tmp
    if event == cv2.EVENT_LBUTTONDOWN and len(pts_tmp) < 4:
        pts_tmp.append([float(x), float(y)])


def calibrate_camera(cap, cam_id):
    global pts_tmp
    pts_tmp = []
    window_name = f"Kalibrierung Kam {cam_id}"
    cv2.namedWindow(window_name)
    cv2.setMouseCallback(window_name, click_event_calibration)

    print(f"\n=== KAMERA {cam_id} KALIBRIEREN ===")
    print("Klicke: 1. Double-20 | 2. Double-6 | 3. Double-3 | 4. Double-11")
    print("Jeweils genau in die MITTE des Double-Rings klicken (passt zu den Ringgrößen in config.py)")

    H = None
    while True:
        ret, frame = cap.read()
        if not ret: break
        display_frame = frame.copy()

        for i, pt in enumerate(pts_tmp):
            cv2.circle(display_frame, (int(pt[0]), int(pt[1])), 5, (0, 0, 255), -1)
            cv2.putText(display_frame, str(i + 1), (int(pt[0]) + 10, int(pt[1]) - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                        (0, 0, 255), 2)

        if len(pts_tmp) >= 4:
            cv2.putText(display_frame, "ENTER: Bestaetigen | R: Reset", (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                        (0, 255, 255), 2)
            src_pts = np.array(pts_tmp, dtype="float32")
            H, _ = cv2.findHomography(src_pts, DST_PTS)

        cv2.imshow(window_name, display_frame)
        key = cv2.waitKey(1) & 0xFF
        if key == 13 and len(pts_tmp) == 4:
            break
        elif key == ord('r'):
            pts_tmp = []

    cv2.destroyWindow(window_name)
    return H
