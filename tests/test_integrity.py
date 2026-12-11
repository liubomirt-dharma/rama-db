"""Проверки на копиях каталога без обращения к внешним сервисам."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts import check_integrity as integrity


ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "assets/catalog.js"


class CatalogIntegrity(unittest.TestCase):
    def setUp(self):
        self.data = integrity.load(CATALOG)

    def test_current_release(self):
        integrity.check_files(ROOT)
        integrity.validate(self.data)

    def test_catalog_is_only_data(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "catalog.js"
            text = CATALOG.read_text(encoding="utf-8")
            for invalid in (text + "extra", text.replace("{", '{"preview":false,', 1)):
                path.write_text(invalid, encoding="utf-8")
                with self.assertRaises(integrity.IntegrityError):
                    integrity.load(path)

    def test_chapter_and_membership(self):
        row = next(i for i in self.data["items"].values() if i["type"] == "fragment")
        original = row.copy()
        for change in ({"seconds": -1}, {"seconds": True}, {"seconds": row["seconds"] + 1},
                       {"video": "missing"}, {"cats": ["missing"]}):
            with self.subTest(change=change):
                row.update(original)
                row.update(change)
                with self.assertRaises(integrity.IntegrityError):
                    integrity.validate(self.data)

    def test_category_cycle(self):
        cat = next(iter(self.data["categories"].values()))
        cat["parent"] = cat["id"]
        with self.assertRaises(integrity.IntegrityError):
            integrity.validate(self.data)

    def test_editorial_change_and_loss(self):
        old = integrity.load(CATALOG)
        video = next(iter(self.data["videos"].values()))
        video["title"] += " (ред.)"
        with redirect_stdout(StringIO()):
            integrity.compare(old, self.data, approved=False)
            self.data["people"].popitem()
            with self.assertRaises(integrity.IntegrityError):
                integrity.compare(old, self.data, approved=False)

    def test_new_sources(self):
        old = integrity.load(CATALOG)
        video = next(iter(self.data["videos"].values()))
        with redirect_stdout(StringIO()):
            for url in ("https://source.example/", "http://youtube.com/", "https://tinyurl.com/report"):
                video["references"] = [{"text": "Источник", "url": url}]
                with self.subTest(url=url), self.assertRaises(integrity.IntegrityError):
                    integrity.compare(old, self.data, approved=False)
