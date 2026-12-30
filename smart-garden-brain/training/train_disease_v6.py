from disease_v6 import *
from review_v6 import splits
from fruit_v4 import YAML, install_camera
import shutil, hashlib, torch
from ultralytics import YOLO

# Index within each row of review_v6, in left-to-right order. Absent frames excluded.
keep = {
    5: "01234",
    39: "012",
    129: "012345",
    153: "0123",
    180: "0123",
    242: "0123",
    267: "01234",
    302: "012345",
    328: "01",
    390: "012345",
    428: "0123",
    473: "012",
    510: "012345",
    544: "0123",
    583: "0123",
    1055: "01234",
    1210: "01234",
    1550: "01234",
    2650: "01234",
    674: "01234",
    725: "01234",
    780: "012345",
    839: "01234",
    890: "012",
    940: "0123",
    997: "0123",
    2802: "012346",
    2818: "012",
    2900: "012345678",
    2911: "0123456",
}


def build():
    data = json.loads((root / "polys.json").read_text())
    seen = {}
    vectors = []
    records = []
    for s in ["test", "valid", "train"]:
        dst = root / s
        for sub in ["labels", "images"]:
            (dst / sub).mkdir(parents=True, exist_ok=True)

        def add(f, labels=None, repeat=1):
            h = hashlib.sha256(f.read_bytes()).hexdigest()
            assert h not in seen, (f, seen.get(h))
            seen[h] = s
            if labels is None:
                labels = (
                    f.parent.parent / "labels" / f.with_suffix(".txt").name
                ).read_text()
            for k in range(repeat):
                stem = f"{k}_{f.stem}"
                shutil.copyfile(f, dst / "images" / (stem + f.suffix))
                (dst / "labels" / (stem + ".txt")).write_text(labels)
            records.append(
                [
                    s,
                    str(f),
                    h,
                    repeat,
                    sum(l.startswith("0 ") for l in labels.splitlines()),
                ]
            )

        for i in splits[s]:
            if i not in keep:
                continue
            f = cc / "raw/images" / f"cc_{i:04}.jpg"
            v = vec(image(f))
            sim = max([float(v @ u) for t, u in vectors if t != s] or [0])
            if sim > 0.90:
                print("drop", i, sim)
                continue
            vectors.append((s, v))
            lines = []
            for j in keep[i]:
                p = np.array(data[str(i)][int(j)]["xy"])
                assert len(p) >= 3 and p.min() >= 0 and p.max() <= 1
                lines.append("0 " + " ".join("%.7f" % x for x in p.flatten()))
            add(f, "\n".join(lines), 4 if s == "train" else 1)
        if s == "test":
            continue
        for src, num in [
            ("diseased", 105 if s == "train" else 44),
            ("v2", 65 if s == "train" else 40),
        ]:
            fs = [
                v3 / s / "images" / r["prepared_image"]
                for r in rows
                if r["split"] == s and r["source"] == src
            ]
            for idx in np.linspace(0, len(fs) - 1, num, dtype=int):
                add(fs[idx])
        if s == "train":
            for f in sorted((camera / "train/images").glob("*.jpg")):
                add(f, None, 3)
    with (root / "manifest.csv").open("w", newline="") as out:
        w = csv.writer(out)
        w.writerow(["split", "path", "sha256", "copies", "masks"])
        w.writerows(records)
    cfg = YAML.load(v3 / "data.yaml")
    cfg["path"] = root.resolve().as_posix()
    cfg.pop("test")
    YAML.save(root / "data.yaml", cfg)
    print(Counter((s, "cc" if "cc_2026" in f else "old") for s, f, *_ in records))


if __name__ == "__main__":
    run = Path("runs/disease_v6").resolve()
    assert not (run / "leaf").exists()
    build()
    torch.set_num_threads(3)
    c.setNumThreads(1)
    m = YOLO(json.loads(Path("config.json").read_text())["yolo_weights"])
    m.add_callback("on_train_start", install_camera)
    m.train(
        data=str(root / "data.yaml"),
        classes=[0],
        project=str(run),
        name="leaf",
        device=0,
        epochs=16,
        batch=4,
        imgsz=512,
        patience=7,
        freeze=10,
        workers=0,
        cache="ram",
        amp=False,
        optimizer="AdamW",
        lr0=0.00045,
        lrf=0.1,
        warmup_epochs=1,
        mosaic=0.18,
        close_mosaic=0,
        scale=0.27,
        degrees=9,
        hsv_h=0.008,
        hsv_s=0.3,
        hsv_v=0.3,
        plots=False,
        seed=46,
    )
