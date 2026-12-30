from disease_v6 import *
from paste_fruit_v4 import mask
import zipfile
from collections import defaultdict

splits = {
    "train": [
        5,
        39,
        66,
        101,
        129,
        153,
        180,
        206,
        242,
        267,
        302,
        328,
        360,
        390,
        428,
        473,
        510,
        544,
        583,
        1055,
        1210,
        1550,
        1830,
        2230,
        2650,
    ],
    "valid": [674, 725, 780, 839, 890, 940, 997],
    "test": [2802, 2818, 2835, 2854, 2870, 2889, 2900, 2911],
}


def prepare():
    files = {
        r["source"]: int(r["id"][3:])
        for r in csv.DictReader((cc / "audit.csv").open(encoding="utf-8-sig"))
    }
    data = defaultdict(list)
    with zipfile.ZipFile(next(Path("../Docx").glob("cc-Folder*.coco.zip"))) as z:
        for s in ["train", "valid", "test"]:
            d = json.loads(z.read(s + "/_annotations.coco.json"))
            ids = {i["id"]: files[s + "/" + i["file_name"]] for i in d["images"]}
            for a in d["annotations"]:
                if a["category_id"] == 3:
                    data[ids[a["image_id"]]].append(a)
    print(sum(map(len, data.values())))
    polys = {}
    for s, nums in splits.items():
        pics = []
        for i in nums:
            im = image(cc / "raw/images" / f"cc_{i:04}.jpg")
            polys[i] = []
            for j, a in enumerate(sorted(data[i], key=lambda a: a["bbox"][0])):
                m = mask(a["segmentation"])
                cnt = max(
                    c.findContours(m, c.RETR_EXTERNAL, c.CHAIN_APPROX_SIMPLE)[0],
                    key=c.contourArea,
                )
                p = c.approxPolyDP(cnt, 1.5, True).reshape(-1, 2)
                polys[i].append(dict(id=a["id"], xy=(p / [1920, 1080]).tolist()))
                x, y, w, h = c.boundingRect(p)
                l = max(w, h) + 10
                q = im.copy()
                c.polylines(q, [p], True, (0, 180, 255), 2)
                q = q[max(0, y - 5) : y + h + 5, max(0, x - 5) : x + w + 5]
                b = np.zeros((123, 124, 3), np.uint8)
                q = c.resize(
                    q,
                    (int(q.shape[1] * 123 / l), int(q.shape[0] * 123 / l)),
                    interpolation=c.INTER_AREA,
                )
                b[-len(q) :, : q.shape[1]] = q
                c.putText(b, f"{i}.{j}", (0, 13), 0, 0.45, (0, 0, 0), 3)
                c.putText(b, f"{i}.{j}", (0, 13), 0, 0.45, (255, 255, 255), 1)
                pics.append(b)
        sheet(pics, s, 10)
    (root / "polys.json").write_text(json.dumps(polys))


if __name__ == "__main__":
    prepare()
