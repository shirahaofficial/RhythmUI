from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent

sys.path.insert(0, str(ROOT / "deps"))
import cv2 as cv  # noqa: E402

import numpy as np

# 与旧版相同的手部色块提取，便携版无需旧版目录。
NORM = (400, 285)
H_LO, H_HI, S_MIN, V_MIN = 8, 38, 110, 140
MIN_AREA, TOP_K = 60, 8

def blobs_from_bgr(bgr):
    """一帧领舞区(BGR) -> [8,5] 色块表 (area, cx, cy, w, h)，坐标规范到 400x285"""
    crop = bgr
    if crop.shape[1] != NORM[0] or crop.shape[0] != NORM[1]:
        interp = cv.INTER_AREA if crop.shape[1] > NORM[0] else cv.INTER_LINEAR
        crop = cv.resize(crop, NORM, interpolation=interp)
    hsv = cv.cvtColor(crop, cv.COLOR_BGR2HSV)
    h, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    mask = ((h >= H_LO) & (h <= H_HI) & (s > S_MIN) & (v > V_MIN)).astype(np.uint8)
    mask = cv.morphologyEx(mask, cv.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, lab, stats, cent = cv.connectedComponentsWithStats(mask, 8)
    comps = []
    for k in range(1, n):
        a = int(stats[k, cv.CC_STAT_AREA])
        if a >= MIN_AREA:
            comps.append((a, float(cent[k][0]), float(cent[k][1]),
                          int(stats[k, cv.CC_STAT_WIDTH]), int(stats[k, cv.CC_STAT_HEIGHT])))
    comps.sort(reverse=True)
    row = np.zeros((TOP_K, 5), np.float32)
    for j, c in enumerate(comps[:TOP_K]):
        row[j] = c
    return row



def features(frame):
    # Input BGR, normalized client rectangle x=740..1200, y=240..720.
    def box(x, y, w, h):
        return frame[y - 240 : y - 240 + h, x - 740 : x - 740 + w]

    g = cv.cvtColor(box(836, 272, 230, 70), cv.COLOR_BGR2HSV)
    m = cv.cvtColor(box(766, 257, 390, 85), cv.COLOR_BGR2HSV)
    gold = cv.inRange(g, (10, 121, 151), (32, 255, 255)).mean() / 255
    white = cv.inRange(m, (0, 0, 201), (179, 59, 255)).mean() / 255
    dark = (cv.cvtColor(box(786, 247, 350, 85), cv.COLOR_BGR2GRAY) < 90).mean()
    return gold, white, dark, blobs_from_bgr(box(780, 430, 400, 285))


def roi(rect):
    x, y, w, h = rect
    return (
        x + round(w * 740 / 1920),
        y + round(h * 240 / 1080),
        x + round(w * 1200 / 1920),
        y + round(h * 720 / 1080),
    )


def normalize(frame):
    return features(
        cv.resize(frame[:, :, :3], (460, 480), interpolation=cv.INTER_LINEAR)
    )
