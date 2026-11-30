"""Verify public person IDs and fragment links against the editorial XLSX (requires openpyxl)."""
import argparse
import json
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook


def verify(workbook_path, catalog_path):
    script = catalog_path.read_text(encoding="utf-8").strip()
    data = json.loads(script.removeprefix("window.RAMA_DB = ").removesuffix(";"))
    profiles = {p["id"]: p["name"] for p in data["people"]}
    ids = {name: pid for pid, name in profiles.items()}
    if len(profiles) != len(data["people"]) or len(profiles) != len(ids):
        raise ValueError("Duplicate profile ID or published name")
    links = {(ids[k], item["id"]) for item in data["items"]
             for k in item["keywords"] if k in ids}
    book = load_workbook(workbook_path, read_only=True)
    try:
        directory = list(book["Личности"].values)[1:]
        source = [(r[0],r[3]) for r in list(book["Личности — материалы"].values)[1:]
                  if r[0] in profiles]
        counts = Counter(pid for pid, _ in source)
        if len(source) != len(set(source)) or links != set(source):
            raise ValueError("Excel and public fragment memberships differ")
        found = {pid for pid,name,n,*_ in directory
                 if pid in profiles and name == profiles[pid] and n == counts[pid] and n > 0}
        if found != set(profiles):
            raise ValueError("Missing profile, inconsistent name or count")
    finally:
        book.close()
    return len(profiles), len(links)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xlsx", type=Path)
    args = parser.parse_args()
    people, links = verify(args.xlsx, Path(__file__).resolve().parents[1]/"assets/catalog.js")
    print(f"{people} public profiles, {links} unique fragment links")
