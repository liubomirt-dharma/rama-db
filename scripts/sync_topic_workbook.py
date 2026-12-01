"""Import only reviewed category IDs from the editorial workbook into the public catalog."""
import argparse
import json
from pathlib import Path

from openpyxl import load_workbook


def sync(workbook, path):
    prefix = "window.RAMA_DB = "
    data = json.loads(path.read_text(encoding="utf-8").strip().removeprefix(prefix).removesuffix(";"))
    items = {i["id"]: i for i in data["items"] if i["type"] != "service"}
    categories = {c["id"] for c in data["categories"] if c["active"]}
    book = load_workbook(workbook, read_only=True)
    seen = set()
    pairs = set()
    try:
        for row in list(book["Каталог"].values)[1:]:
            key, title, video, sec = row[0], row[3], row[11], row[12]
            item = items.get(key)
            if key in seen or not item or (video, sec, title) != (item["video"], item["seconds"], item["title"]):
                raise ValueError(f"Catalog identity mismatch at {key}")
            seen.add(key)
            cats = ([row[13]] if row[13] else []) + [c.strip() for c in (row[14] or "").split(";") if c.strip()]
            if len(cats) != len(set(cats)) or set(cats) - categories or (not cats and item["cats"]):
                raise ValueError(f"Invalid or unexpectedly empty membership at {key}")
            item["cats"] = cats
            pairs.update((key, cat, "Основная" if n == 0 else "Дополнительная") for n, cat in enumerate(cats))
        relations = [(r[9], r[8], r[13]) for r in list(book["По категориям"].values)[1:]]
        if seen != items.keys() or pairs != set(relations) or len(pairs) != len(relations):
            raise ValueError("The two workbook representations disagree or the catalog is incomplete")
    finally:
        book.close()
    path.write_text(prefix + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xlsx", type=Path)
    args = parser.parse_args()
    sync(args.xlsx, Path(__file__).resolve().parents[1] / "assets/catalog.js")
