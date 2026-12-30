"""Multi-scale inference helpers for the same frozen detector."""

import numpy as np


def tiled(model, im, size=640, side=672, device=None):
    h, w = im.shape[:2]
    if w < 1200 or h < side:
        return []
    # Even overlap. Discard objects clipped by internal boundaries.
    xs = (
        np.linspace(0, w - side, 1 + int(np.ceil((w - side) / (0.74 * side))))
        .round()
        .astype(int)
    )
    ys = (
        np.linspace(0, h - side, 1 + int(np.ceil((h - side) / (0.74 * side))))
        .round()
        .astype(int)
    )
    coords = [(int(x), int(y)) for y in ys for x in xs]
    det = []
    for i in range(0, len(coords), 6):
        batch = coords[i : i + 6]
        tiles = [im[y : y + side, x : x + side] for x, y in batch]
        for (x, y), p in zip(
            batch,
            model.predict(tiles, conf=0.09, device=device, verbose=False, imgsz=size),
        ):
            for a, b, r, s, c, k in p.boxes.data.cpu().tolist():
                if (
                    (x and a < 4)
                    or (y and b < 4)
                    or (x + side < w and r > side - 4)
                    or (y + side < h and s > side - 4)
                ):
                    continue
                det.append(
                    [int(k), c, (x + a) / w, (y + b) / h, (x + r) / w, (y + s) / h]
                )
    return det


def combine(full, extra, threshold=0.3, green=0.35, red=0.35):
    kept = []
    items = [p for p in full if p[1] >= threshold] + [
        p for p in extra if p[1] >= (green if p[0] == 0 else red)
    ]
    for p in sorted(items, key=lambda p: -p[1]):
        k, c, x, y, r, s = p
        for _, _, a, b, u, v in kept:
            inter = max(0, min(r, u) - max(x, a)) * max(0, min(s, v) - max(y, b))
            A = (r - x) * (s - y)
            B = (u - a) * (v - b)
            if inter > 0.38 * (A + B - inter) or inter > 0.70 * min(A, B):
                break
        else:
            kept.append(p)
    return kept
