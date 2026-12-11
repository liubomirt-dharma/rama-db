"""Сверка каталога с независимо одобренной версией. Только стандартная библиотека Python."""
import argparse
from collections import Counter
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, urlsplit


FIELDS = {
    "sections": {"id", "name", "category"},
    "categories": {"id", "name", "section", "parent", "active"},
    "videos": {"id", "number", "title", "date", "expected", "descriptions", "references"},
    "items": {"id", "video", "type", "seconds", "title", "cats", "keywords"},
    "people": {"id", "name", "aliases"},
}
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
WRAPPER = re.compile(r"\s*window\.RAMA_DB\s*=\s*(\{.*\})\s*;\s*", re.S)
ID = re.compile(r"[A-Za-z0-9_-]+")
# Одноразовое исключение только для сверенной пары файлов. Вносится отдельной
# правкой владельца до обновления данных. Обе суммы включают весь файл.
REVIEWED_CHANGES = set()
SHORTENERS = {"tinyurl.com", "bit.ly", "t.co", "goo.gl", "ow.ly", "is.gd"}


class IntegrityError(ValueError):
    """Диагностика, которую можно безопасно вывести в Actions."""


def require(ok, message):
    if not ok:
        raise IntegrityError(message)


def unique_keys(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "повтор ключа JSON")
    return obj


def load(path):
    require(path.stat().st_size < 20_000_000, "проверьте необычный размер каталога")
    match = WRAPPER.fullmatch(path.read_text(encoding="utf-8"))
    require(match, "неизвестный формат файла")
    data = json.loads(match[1], object_pairs_hook=unique_keys)
    require(data.get("preview") is False, "база в режиме предварительного просмотра")
    require(set(data) == set(FIELDS) | {"preview"}, "неизвестная структура каталога")
    tables = {}
    for name in FIELDS:
        rows = data[name]
        require(isinstance(rows, list) and rows, "проверьте таблицу " + name)
        indexed = {}
        for row in rows:
            require(row.keys() <= FIELDS[name], "неизвестные поля в " + name)
            key = row["id"]
            require(isinstance(key, str) and ID.fullmatch(key) and key not in indexed,
                    "неверный или повторный ID в " + name)
            require(is_text(row["title" if name in ("videos", "items") else "name"]),
                    "отсутствует название в " + name)
            indexed[key] = row
        tables[name] = indexed
    return tables


def is_text(value):
    return isinstance(value, str) and bool(value.strip())


def strings(values, label):
    require(isinstance(values, list) and all(is_text(s) for s in values), label)


def links(tables):
    return {(v["id"], r["url"]) for v in tables["videos"].values() for r in v["references"]}


def validate(tables):
    cats, videos = tables["categories"], tables["videos"]
    active = {key for key, cat in cats.items() if cat["active"]}
    for section in tables["sections"].values():
        if "category" in section:
            members = {key for key in active if cats[key]["section"] == section["id"]}
            require(members == {section["category"]}, "неверная категория отдельного раздела")
    for cat in cats.values():
        require(cat["section"] in tables["sections"] and type(cat["active"]) is bool,
                "неверный раздел или статус категории")
        parent, seen = cat["parent"], {cat["id"]}
        while parent != "":
            require(parent in cats and parent not in seen and cats[parent]["section"] == cat["section"],
                    "повреждена иерархия категорий")
            seen.add(parent)
            parent = cats[parent]["parent"]
    numbers = set()
    for key, video in videos.items():
        require(VIDEO_ID.fullmatch(key), "неверный YouTube ID")
        number = video["number"]
        require(type(number) is int and number > 0 and number not in numbers, "неверный номер выпуска")
        numbers.add(number)

    counts = Counter()
    assigned = set()
    represented = set()
    keywords = set()
    for row in tables["items"].values():
        vid, seconds, kind = row["video"], row["seconds"], row["type"]
        require(vid in videos, "глава ссылается на отсутствующее видео")
        strings(row["cats"], "повреждён список категорий")
        strings(row["keywords"], "повреждён список меток")
        represented.add(vid)
        keywords.update(row["keywords"])
        if kind != "service":
            assigned.update(row["cats"])
        require(set(row["cats"]) <= active and len(set(row["cats"])) == len(row["cats"]),
                "неверная или повторяющаяся категория")
        if kind in ("video", "overview"):
            suffix = "full"
            require(seconds is None, "неожиданное время у записи без главы")
        else:
            require(kind in ("service", "fragment") and type(seconds) is int and seconds >= 0,
                    "неверный тип или время главы")
            suffix = f"t{seconds:06}"
            counts[vid] += 1
        # Уникальный ID включает и номер выпуска, и время начала главы.
        expected_id = f"v{videos[vid]['number']:03}-{suffix}"
        require(row["id"] == expected_id, "ID записи не соответствует выпуску или времени: " + row["id"])

    require(represented == videos.keys(), "есть выпуски без записей")
    require(active == assigned, "есть активные категории без материалов")
    for person in tables["people"].values():
        strings(person.get("aliases", []), "повреждены варианты имени")
        require(person["name"] in keywords, "нет материалов для личности: " + person["id"])
    for key, row in videos.items():
        require(date.fromisoformat(row["date"]).isoformat() == row["date"], "неверная дата выпуска")
        require(type(row["expected"]) is int and counts[key] == row["expected"], "расхождение количества глав")
        strings(row["descriptions"], "повреждён список описаний")
        require(isinstance(row["references"], list), "повреждён список источников")
        urls = set()
        for ref in row["references"]:
            require(set(ref) == {"text", "url"}, "неверная структура источника")
            url = ref["url"]
            require(is_text(ref["text"]) and is_text(url) and not any(c.isspace() for c in url)
                    and chr(92) not in url and all(ord(c) >= 32 for c in url), "неверное оформление источника")
            parts = urlsplit(url)
            require(parts.scheme in ("http", "https") and parts.hostname and parts.username is None
                    and parts.password is None and parts.port in (None, 80, 443), "небезопасный адрес источника")
            if parts.hostname == "youtu.be":
                require(VIDEO_ID.fullmatch(parts.path[1:]), "неверная ссылка youtu.be")
            if parts.hostname in {"youtube.com", "www.youtube.com"}:
                query = parse_qs(parts.query)
                if parts.path == "/watch":
                    ids = query.get("v", [])
                    require(len(ids) == 1 and VIDEO_ID.fullmatch(ids[0]), "неверная ссылка на видео")
                if parts.path == "/playlist":
                    require(query.get("list"), "отсутствует ID плейлиста")
            require(url not in urls, "дубликат источника в одном выпуске")
            urls.add(url)


def totals(t):
    items, videos = t["items"].values(), t["videos"].values()
    return {
        "тайм-коды": sum(r["seconds"] is not None for r in items),
        "связи с темами": sum(len(r["cats"]) for r in items),
        "ключевые слова": sum(len(r["keywords"]) for r in items),
        "источники": len(links(t)),
        "описания": sum(len(r["descriptions"]) for r in videos),
        "активные категории": sum(r["active"] for r in t["categories"].values()),
    }


def compare(old, new, approved):
    issues = []
    before, after = links(old), links(new)
    known = {urlsplit(url).hostname for _, url in before}
    for _, url in after - before:
        p = urlsplit(url)
        if p.scheme != "https" or p.hostname not in known or p.hostname.removeprefix("www.") in SHORTENERS:
            issues.append("новая ссылка требует проверки домена, HTTPS или сокращателя")
    for name in FIELDS:
        a, b = old[name], new[name]
        lost = len(a.keys() - b.keys())
        added = len(b.keys() - a.keys())
        changed = sum(a[key] != b[key] for key in a.keys() & b.keys())
        print(f"{name}: {len(a)} → {len(b)}, добавлено {added}, удалено {lost}, изменено {changed}")
        if lost:
            issues.append("требуется проверка удаления: " + name)
        if added > max(10, math.ceil(len(a) * 0.15)) or changed > max(5, math.ceil(len(a) * 0.10)):
            issues.append("массовое изменение: " + name)
    for key in old["items"].keys() & new["items"].keys():
        if old["items"][key]["cats"] and not new["items"][key]["cats"]:
            issues.append("запись потеряла все темы")
            break
        if any(old["items"][key][f] != new["items"][key][f] for f in ("video", "seconds")):
            issues.append("изменена цель прямой ссылки главы")
            break
    before_totals, after_totals = totals(old), totals(new)
    for name, previous in before_totals.items():
        current = after_totals[name]
        print(f"{name}: {previous} → {current}")
        if previous - current >= min(10, max(1, math.ceil(previous * 0.05))):
            issues.append("существенное сокращение: " + name)
    if issues:
        details = " | ".join(sorted(set(issues)))
        require(approved, details)
        print("Ранее одобренный переход между двумя контрольными суммами:", details)


def check_files(root):
    required = (
        ".nojekyll", "index.html", "404.html", "robots.txt", "sitemap.xml",
        "videos/index.html", "topics/index.html", "scripts/build_seo.py",
        "scripts/check_integrity.py", "tests/test_seo_static.py",
        ".github/workflows/catalog-audit.yml",
        "assets/catalog.js", "assets/catalog-ui.js", "assets/global-navigation.js",
        "assets/index-filters.js", "assets/shelling-navigation.js", "assets/share.js",
        "assets/watch.js", "assets/favorites.js", "assets/library.css",
        "assets/masthead.css", "assets/seo.css", "assets/watch.css",
    )
    for name in required:
        path = root / name
        require(path.is_file() and not path.is_symlink() and root in path.resolve().parents,
                "отсутствует обязательный файл: " + name)
        require(name == ".nojekyll" or path.stat().st_size, "пустой файл: " + name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("root", type=Path, nargs="?", default=Path.cwd())
    args = parser.parse_args()
    try:
        root = args.root.resolve()
        check_files(root)
        candidate = root / "assets/catalog.js"
        old, new = load(args.baseline), load(candidate)
        validate(old)
        validate(new)
        pair = tuple(hashlib.sha256(path.read_bytes()).hexdigest()
                     for path in (args.baseline, candidate))
        compare(old, new, pair in REVIEWED_CHANGES)
    except IntegrityError as exc:
        print("Проверка остановлена:", exc, file=sys.stderr)
        return 1
    except (KeyError, TypeError, AttributeError, OSError, ValueError, RecursionError):
        print("Проверка остановлена: неверный формат, значение или недоступный файл", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
