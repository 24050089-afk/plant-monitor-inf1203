"""Prepare a small camera adaptation set for the healthy support model."""
import random
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT.parent / 'smart-garden-tester/data/images'
OUT = ROOT / 'datasets/healthy_camera_v1'
# Visible green leaves in the 640x480 reference frame. Approximate outlines.
POLYGONS = [
    [(30,92),(52,104),(79,123),(101,148),(117,178),(121,198),(101,187),(76,164),(53,136),(39,113)],
    [(67,45),(86,53),(104,71),(117,94),(119,109),(102,100),(83,82),(72,63)],
    [(401,99),(409,60),(424,26),(447,0),(468,0),(463,32),(447,61),(428,82)],
    [(559,282),(579,278),(602,280),(626,291),(633,306),(613,320),(586,326),(568,317)],
    [(0,452),(24,427),(56,411),(88,403),(104,404),(87,423),(61,447),(28,466),(0,473)],
    [(438,171),(455,169),(474,175),(488,188),(485,200),(464,198),(448,187)],
]

def main():
    if OUT.exists():
        raise FileExistsError(OUT)
    base = ROOT / 'datasets/ot_seg_v2'
    images = sorted((base / 'train/images').glob('*.jpg'))
    chosen = random.Random(42).sample(images, min(800, len(images)))
    paths = [p.as_posix() for p in chosen]
    for split, name in [('train', '20261217T065355Z-9718eeb9'),
                        ('holdout', '20261217T065525Z-0bf0bba0')]:
        image = OUT / split / 'images' / (name + '.jpg')
        label = OUT / split / 'labels' / (name + '.txt')
        image.parent.mkdir(parents=True)
        label.parent.mkdir(parents=True)
        shutil.copyfile(SOURCE / image.name, image)
        label.write_text(''.join('0 ' + ' '.join(f'{x/640:.6f} {y/480:.6f}' for x,y in poly) + '\n'
                                 for poly in POLYGONS), encoding='utf-8')
        if split == 'train':
            paths.extend([image.as_posix()] * 80)
    for split in ['valid', 'test']:
        (OUT / (split + '.txt')).write_text('\n'.join(p.as_posix() for p in sorted((base / split / 'images').glob('*.jpg'))) + '\n', encoding='utf-8')
    (OUT / 'train.txt').write_text('\n'.join(paths) + '\n', encoding='utf-8')
    (OUT / 'data.yaml').write_text(f'path: {OUT.as_posix()}\ntrain: train.txt\nval: valid.txt\ntest: test.txt\nnc: 5\nnames:\n  0: healthy\n  1: chili_unripe\n  2: chili_turning\n  3: chili_ripe\n  4: chili_flower\n', encoding='utf-8')

if __name__ == '__main__':
    main()
