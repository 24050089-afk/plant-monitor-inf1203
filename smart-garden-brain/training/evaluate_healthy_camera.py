"""Compare healthy masks on the held out camera frame at the live threshold."""
import json
from pathlib import Path
import cv2
import numpy as np
from ultralytics import YOLO

ROOT = Path(__file__).resolve().parents[1]

def evaluate(weights):
    folder = ROOT / 'datasets/healthy_camera_v1/holdout'
    image = next((folder / 'images').glob('*.jpg'))
    frame = cv2.imread(str(image))
    h, w = frame.shape[:2]
    truth = []
    for line in next((folder / 'labels').glob('*.txt')).read_text().splitlines():
        xy = np.array(list(map(float, line.split()[1:]))).reshape(-1, 2)
        mask = np.zeros((h, w), np.uint8)
        cv2.fillPoly(mask, [np.rint(xy * [w, h]).astype(np.int32)], 1)
        truth.append(mask.astype(bool))
    result = YOLO(str(weights)).predict(frame, imgsz=512, conf=.3, retina_masks=True, verbose=False)[0]
    predictions = []
    if result.masks is not None:
        for box, mask in zip(result.boxes, result.masks.data.cpu().numpy()):
            if result.names[int(box.cls.item())] == 'healthy':
                predictions.append((float(box.conf.item()), cv2.resize(mask, (w,h)).astype(bool)))
    used, matches = set(), []
    for score, mask in sorted(predictions, key=lambda p: -p[0]):
        candidates = [(np.logical_and(mask, t).sum() / max(1, np.logical_or(mask, t).sum()), i)
                      for i,t in enumerate(truth) if i not in used]
        if candidates:
            iou, i = max(candidates)
            if iou >= .3:
                used.add(i)
                matches.append({'score': round(score, 3), 'iou': round(float(iou), 3)})
    return {'weights': str(weights), 'reference_leaves': len(truth), 'predictions': len(predictions),
            'matched_iou_0_3': len(matches), 'unmatched': len(predictions)-len(matches), 'matches': matches}

if __name__ == '__main__':
    import sys
    print(json.dumps([evaluate(p) for p in sys.argv[1:]], indent=2))
