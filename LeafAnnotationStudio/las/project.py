import hashlib
import json
import shutil
from uuid import uuid4
from pathlib import Path
from datetime import datetime
import cv2
import numpy as np
from . import CLASSES

EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}


def image_paths(root):
    root = Path(root).resolve()
    return sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in EXTENSIONS)


def parent_class(path, root):
    parts = Path(path).relative_to(root).parts[:-1]
    matches = [CLASSES.index(part.lower()) for part in parts if part.lower() in CLASSES]
    return matches[-1] if matches else None


class Project:
    @classmethod
    def open_default(cls, project_dir):
        project_dir = Path(project_dir).resolve()
        images = project_dir / "images"
        images.mkdir(parents=True, exist_ok=True)
        return cls(images, project_dir)

    def __init__(self, root, workspace):
        self.root = Path(root).resolve()
        self.workspace = Path(workspace).resolve()
        self.internal_images = self.root == self.workspace / "images"
        if self.workspace == self.root or self.root in self.workspace.parents:
            raise ValueError("Thư mục dự án phải nằm ngoài thư mục ảnh gốc.")
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.path = self.workspace / "annotations.json"
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            stored_root = data["root"]
            legacy_default = (self.internal_images and Path(stored_root).name.lower() == "images"
                              and Path(stored_root).parent.name.lower() == "project")
            if stored_root not in (str(self.root), "images") and not legacy_default:
                raise ValueError("Dự án này thuộc thư mục ảnh khác.")
            if stored_root == "images" and not self.internal_images:
                raise ValueError("Dự án này thuộc thư mục ảnh khác.")
            self.records = data["records"]
        else:
            self.records = {}
        for path in image_paths(self.root):
            key = str(path.relative_to(self.root))
            if key not in self.records:
                self.records[key] = {"class": parent_class(path, self.root), "masks": [], "processed": False}
        for folder in ("captures", "processing"):
            for path in image_paths(self.workspace / folder):
                self.records.setdefault(f"@{folder}/{path.name}", {"class": None, "masks": [], "processed": False})
        self.save()

    def image_path(self, key):
        if key.startswith(("@captures/", "@processing/")):
            folder, name = key[1:].split("/", 1)
            if Path(name).name != name:
                raise ValueError("Tên ảnh không hợp lệ")
            return self.workspace / folder / name
        return self.root / key

    def add_capture(self, frame):
        self.root.mkdir(parents=True, exist_ok=True)
        name = datetime.now().strftime("leaf_%Y%m%d_%H%M%S_%f_") + uuid4().hex[:6] + ".png"
        path = self.root / name
        ok, encoded = cv2.imencode(".png", frame)
        if not ok:
            raise ValueError("Không mã hóa được ảnh chụp")
        encoded.tofile(str(path))
        key = name
        self.records[key] = {"class": None, "masks": [], "processed": False, "origin": "camera"}
        self.save()
        return key

    def save(self):
        temp = self.path.with_suffix(".tmp")
        root_reference = "images" if self.internal_images else str(self.root)
        temp.write_text(json.dumps({"root": root_reference, "records": self.records}, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(self.path)

    def export(self, output_root=None):
        destination = Path(output_root).resolve() if output_root else self.workspace.parent / "source"
        images_dir, labels_dir = destination / "images", destination / "labels"
        images_dir.mkdir(parents=True, exist_ok=True)
        labels_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = destination / ".leaf_export_manifest.json"
        previous = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
        old_files = previous.get("files", {})
        folders = {"image": images_dir, "label": labels_dir}
        used = set()
        for field, folder in folders.items():
            managed = {v.get(field) for v in old_files.values()}
            used.update(p.stem.casefold() for p in folder.iterdir() if p.is_file() and p.name not in managed)
        current = {}
        for key, record in sorted(self.records.items()):
            masks = [m for m in record["masks"] if m.get("status") == "approved"
                     and len(m.get("points", [])) >= 3 and m.get("class") in range(len(CLASSES))]
            if not masks:
                continue
            src = self.image_path(key)
            if not src.is_file():
                raise FileNotFoundError(f"Mask đã lưu tham chiếu ảnh không còn tồn tại: {key}")
            image = cv2.imdecode(np.fromfile(str(src), dtype=np.uint8), cv2.IMREAD_COLOR)
            if image is None:
                raise ValueError(f"Không đọc được ảnh: {key}")
            h, w = image.shape[:2]
            old = old_files.get(key, {})
            old_image = old.get("image", "")
            stem = Path(old_image).stem if old_image and Path(old_image).name == old_image else src.stem
            if stem.casefold() in used:
                stem = prefix = f"{src.stem}_{hashlib.sha256(key.encode('utf-8')).hexdigest()[:8]}"
                suffix = 2
                while stem.casefold() in used:
                    stem = f"{prefix}_{suffix}"
                    suffix += 1
            used.add(stem.casefold())
            image_name, label_name = stem + src.suffix.lower(), stem + ".txt"
            lines = []
            for mask in masks:
                coords = " ".join(f"{min(1,max(0,x/w)):.6f} {min(1,max(0,y/h)):.6f}" for x,y in mask["points"])
                lines.append(f'{mask["class"]} {coords}')
            image_tmp = images_dir / (image_name + ".tmp")
            label_tmp = labels_dir / (label_name + ".tmp")
            shutil.copy2(src, image_tmp)
            label_tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
            image_tmp.replace(images_dir / image_name)
            label_tmp.replace(labels_dir / label_name)
            current[key] = {"image": image_name, "label": label_name}
        for field, folder in folders.items():
            keep = {v[field] for v in current.values()}
            for old in old_files.values():
                name = old.get(field)
                if name and Path(name).name == name and name not in keep:
                    (folder / name).unlink(missing_ok=True)
        (destination / "data.yaml").write_text('names:\n' + ''.join(f'  {i}: {name}\n' for i,name in enumerate(CLASSES)), encoding="utf-8")
        manifest_tmp = destination / ".leaf_export_manifest.tmp"
        manifest_tmp.write_text(json.dumps({"files": current}, ensure_ascii=False, indent=2), encoding="utf-8")
        manifest_tmp.replace(manifest_path)
        return destination
