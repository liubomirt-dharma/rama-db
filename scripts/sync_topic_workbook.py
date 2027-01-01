"""Import reviewed public taxonomy and person memberships from the editorial workbook into the public catalog."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import load_workbook


def sync_directory(book, data, items):
    directory = iter(book["Личности"].values)
    if "Публиковать на сайте" not in next(directory):
        return
    previous = {p["id"]: p for p in data["people"]}
    profiles = {}
    names = set()
    expected_counts = {}
    for pid, name, count, note, publish in directory:
        if publish != "Да":
            continue
        if pid in profiles or name in names:
            raise ValueError(f"Duplicate person: {pid}")
        profiles[pid] = {**previous.get(pid, {}), "id": pid, "name": name}
        names.add(name)
        expected_counts[pid] = count
    links = defaultdict(list)
    counts = Counter()
    for pid, name, kind, item_id, title, time, url, date, video, seconds, *_ in list(book["Личности — материалы"].values)[1:]:
        if pid not in profiles:
            continue
        item = items.get(item_id)
        if not item or (item["video"], item["seconds"]) != (video, seconds) or profiles[pid]["name"] != name:
            raise ValueError(f"Invalid person membership: {pid}, {item_id}")
        if name in links[item_id]:
            raise ValueError(f"Duplicate person membership: {pid}, {item_id}")
        links[item_id].append(name)
        counts[pid] += 1
    if dict(counts) != expected_counts:
        raise ValueError("Public profile counts disagree with membership rows")
    managed = names | {p["name"] for p in previous.values()}
    for item in items.values():
        expected = links.get(item["id"], [])
        tags = [k for k in item["keywords"] if k not in managed or k in expected]
        item["keywords"] = tags + [k for k in expected if k not in tags]
    data["people"] = list(profiles.values())


def sync_sections(book, data):
    rows = iter(book["Разделы"].values)
    if "Самостоятельная category_id" not in next(rows):
        return
    categories = {c["id"]: c for c in data["categories"]}
    sections = []
    for sid, name, order, total, active, members, category in sorted(rows, key=lambda r: r[2]):
        section = {"id": sid, "name": name}
        if category:
            if category not in categories:
                raise ValueError(f"Invalid standalone category: {category}")
            section["category"] = category
        sections.append(section)
    ids = {s["id"] for s in sections}
    rows = iter(book["Категории"].values)
    headers = next(rows)
    parent_col = headers.index("parent_category_id") if "parent_category_id" in headers else None
    for row in rows:
        cid, sid = row[:2]
        if sid not in ids:
            raise ValueError(f"Unknown section for {cid}")
        categories[cid]["section"] = sid
        if parent_col is not None:
            categories[cid]["parent"] = row[parent_col] or ""
    for cid, category in categories.items():
        parent = category["parent"]
        seen = {cid}
        while parent:
            if parent in seen or parent not in categories or categories[parent]["section"] != category["section"]:
                raise ValueError(f"Invalid parent for {cid}: {parent}")
            seen.add(parent)
            parent = categories[parent]["parent"]
    for section in sections:
        if "category" in section:
            members = [c["id"] for c in categories.values() if c["section"] == section["id"]]
            if members != [section["category"]] or categories[section["category"]]["parent"]:
                raise ValueError(f"Standalone section must have exactly its declared category: {section['id']}")
    data["sections"] = sections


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
        sync_directory(book, data, {item["id"]: item for item in data["items"]})
        sync_sections(book, data)
    finally:
        book.close()
    path.write_text(prefix + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xlsx", type=Path)
    args = parser.parse_args()
    sync(args.xlsx, Path(__file__).resolve().parents[1] / "assets/catalog.js")
