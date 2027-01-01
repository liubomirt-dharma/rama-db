"""Run with python -m unittest discover -s tests -v (Playwright + Chromium)."""
import hashlib
import json
import os
import re
import shutil
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PAYLOAD = re.compile(r"window\.RAMA_DB = (.*);\s*", re.S)


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class Catalog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handler = partial(QuietHandler, directory=ROOT)
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.addClassCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.shutdown)
        cls.url = os.environ.get("RAMA_TEST_URL", f"http://127.0.0.1:{server.server_port}/")
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = (pw.webkit.launch() if os.environ.get("RAMA_TEST_BROWSER") == "webkit"
                       else pw.chromium.launch(executable_path=shutil.which("chromium")))
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page(viewport={"width": 1280, "height": 800})
        self.addCleanup(self.page.context.close)
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        origin = urlsplit(self.url).netloc
        self.page.route("**/*", lambda r: r.continue_() if urlsplit(r.request.url).netloc == origin else r.abort())
        response = self.page.goto(self.url)
        self.assertTrue(response.ok)
        self.db = self.page.evaluate("window.RAMA_DB")
        self.items = self.db["items"]
        catalog_url = self.page.locator('script[src$="/catalog.js"]').evaluate("s => s.src")
        self.payload = PAYLOAD.fullmatch(self.page.request.get(catalog_url).text())[1]

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def header_item(self, page, selector):
        item = page.locator(selector)
        if not item.is_visible():
            page.locator("#indexMenu summary").click()
            if selector == "#theme":
                return page.locator("#indexMenu [data-theme]")
        return item

    def count(self):
        return int(re.sub(r"\D", "", self.page.locator("#count").inner_text().split("·")[0]))

    def test_catalog_entry_links_and_responsive_indexes(self):
        p = self.page
        for width in (320, 360, 390, 430, 480, 768, 1024, 1280, 1440, 1920, 2560):
            for light in (False, True):
                with self.subTest(width=width, light=light):
                    p.set_viewport_size({"width": width, "height": 850})
                    p.evaluate("value=>localStorage.setItem('rama-theme', value)", "light" if light else "dark")
                    p.reload()
                    self.assertEqual(p.locator("body").evaluate("b=>b.classList.contains('light')"), light)
                    self.assertEqual(p.evaluate("document.documentElement.scrollWidth"), width)
                    expect(p.locator("#stats a")).to_have_count(4)
                    expect(p.locator("#categories details[open]")).to_have_count(0)
                    self.assertEqual(p.locator("#categoryPanel").evaluate("p=>p.scrollTop"), 0)
                    expect(p.locator(".index-access, .toolbar details")).to_have_count(0)
                    expect(p.locator("footer #indexes a")).to_have_count(2)
                    if width < 1024:
                        p.locator("#mobileCategories").click()
                        links = p.locator(".drawer-indexes a:visible")
                        close = p.locator("#drawerClose")
                    else:
                        close = None
                        links = p.locator(".header-secondary .nav-item")
                    self.assertEqual(links.evaluate_all("as=>as.map(a=>a.getAttribute('href'))"),
                                     ["videos/", "topics/"])
                    if close: close.click()
                    for stat in p.locator("#stats a").all():
                        self.assertGreaterEqual(stat.bounding_box()["height"], 44)
        p.goto(self.url + "#cat=gita&sort=old")
        p.locator('#stats [href*="kind=fragment"]').click()
        expect(p.locator("#heading")).to_have_text("Все видеофрагменты")
        self.assertEqual(self.count(), sum(i["type"] == "fragment" for i in self.items))
        p.locator('#stats [href*="mode=videos"]').click()
        expect(p.locator("#heading")).to_have_text("Все видео")
        self.assertEqual(self.count(), len(self.db["videos"]))
        p.locator('#stats [href="topics/"]').click()
        self.assertTrue(p.url.endswith("/topics/"))
        p.go_back()
        p.locator('#stats [href*="directory"]').click()
        expect(p.locator("#peopleAlphabet")).to_be_visible()

    def test_collection_header_uses_full_width(self):
        p = self.page
        person = max(self.db["people"], key=lambda row: len(row["name"]))
        routes = ["cat=" + cat for cat in ("sahajiya", "law", "propaganda", "devotees-front", "guru", "gita")]
        for width in (320, 360, 390, 430, 480, 768, 1024, 1280, 1440, 1920, 2560):
            p.set_viewport_size({"width": width, "height": 900})
            for route in [*routes, "person=" + person["id"]]:
                with self.subTest(width=width, route=route):
                    p.goto(self.url + "#" + route)
                    self.assertEqual(p.evaluate("document.documentElement.scrollWidth"), width)
                    head = p.locator("#heading").bounding_box()
                    toolbar = p.locator(".toolbar").bounding_box()
                    self.assertAlmostEqual(head["width"], toolbar["width"], delta=1)
                    count = p.locator("#count").bounding_box()
                    first = p.locator("#filterToggle") if p.locator("#filterToggle").is_visible() else p.locator("#scope")
                    gap = first.bounding_box()["y"] - count["y"] - count["height"]
                    self.assertGreaterEqual(gap, -1)
                    self.assertLessEqual(gap, 14)
        p.goto(self.url + "#indexes")
        expect(p.locator("footer nav a").first).to_be_focused()

    def test_timestamp_back_context_and_taxonomy(self):
        p = self.page
        p.goto(self.url + "#cat=gita&sort=old")
        p.locator("#more").click()
        link = p.locator(".result a.stamp").last
        link.scroll_into_view_if_needed()
        origin = p.url
        href = link.get_attribute("href")
        title = link.locator("xpath=ancestor::article/h3/a")
        expect(title).to_have_attribute("href", href)
        selected = title.text_content()
        link.evaluate("""a => a.addEventListener('click', () => {
            sessionStorage.setItem('test-click-top', a.getBoundingClientRect().top)
        }, {once:true})""")
        link.click()
        expect(p.locator("[data-current-chapter]")).to_have_text(selected)
        expect(p.locator(".watch-player")).to_have_attribute("src", re.compile(r"\?start=" + href.split("=")[-1] + "$"))
        p.go_back()
        self.assertEqual(p.url, origin)
        expect(p.locator(".result a.stamp").last).to_have_attribute("href", href)
        expect(link).to_be_focused()
        offset = p.evaluate("Number(sessionStorage.getItem('test-click-top'))")
        self.assertAlmostEqual(link.bounding_box()["y"], offset, delta=4)
        p.locator("#reset").click()
        expect(p.locator("#categories details[open]")).to_have_count(0)
        self.assertEqual(p.locator("#categoryPanel").evaluate("p=>p.scrollTop"), 0)
        p.locator("#search").fill("ChatGPT")
        p.locator("#search").press("Enter")
        expect(p.locator('#results [data-open="v073-t001347"].primary')).to_be_visible()
        p.goto(self.url + "topics/science/")
        expect(p.locator('a[href*="t=1347"]').filter(has_text="Открытое письмо")).to_have_count(0)
        self.assertNotIn("Категории определены по разметке", p.locator("footer").inner_text())

    def test_topic_context(self):
        p = self.page
        panel = p.locator("#categoryPanel")
        def in_panel():
            return panel.evaluate("""el => {
              const row=el.querySelector('[aria-current=page]').getBoundingClientRect();
              const box=el.getBoundingClientRect();
              return row.top >= box.top-1 && row.bottom <= box.bottom+1 && row.height > 0;
            }""")
        for w,h in [(360,800),(390,844),(430,932),(768,1024),(1024,768),
                    (1280,800),(1440,900),(1920,1080)]:
            with self.subTest(width=w):
                p.set_viewport_size({"width":w,"height":h})
                p.goto(self.url)
                if w < 1024:
                    p.locator("#mobileCategories").click()
                for key in ("section:varna","cat:varnas"):
                    branch = panel.locator(f'details[data-branch="{key}"]')
                    if not branch.evaluate("d=>d.open"):
                        branch.locator(":scope > summary").click()
                panel.locator("[data-cat=kshatriyas]").click()
                for topic in ("vaishyas","shudras","kshatriyas"):
                    if w < 1024:
                        p.locator("#mobileCategories").click()
                    self.assertTrue(in_panel())
                    panel.locator(f"[data-cat={topic}]").click()
                    start = p.locator("#topicPath").bounding_box()["y"]
                    offset = p.evaluate("document.querySelector('header').offsetHeight")
                    self.assertAlmostEqual(start, offset+8, delta=2)
                    expect(p.locator("#topicPath > [aria-current]")).to_have_text(p.locator("#heading").inner_text())
                    if w < 1024:
                        expect(p.locator("#topicDrawer")).to_be_hidden()
                        expect(p.locator("#mobileCategories")).to_have_accessible_name("Темы · "+p.locator("#heading").inner_text())
                    else:
                        self.assertTrue(in_panel())
                        top = panel.evaluate("el=>el.scrollTop")
                        p.evaluate("scrollBy(0,80)")
                        self.assertEqual(top,panel.evaluate("el=>el.scrollTop"))
                p.go_back()
                expect(p.locator("#heading")).to_contain_text("Шудры")
                p.go_forward()
                expect(p.locator("#heading")).to_contain_text("Кшатрии")
                p.reload()
                expect(p.locator("#heading")).to_contain_text("Кшатрии")
                p.locator("#topicPath a").last.click()
                expect(p.locator("#heading")).to_have_text("Варны и подварны")
        p.goto(self.url+"#cat=vanaprastha&sort=old")
        p.set_viewport_size({"width":768,"height":1024})
        p.locator("#mobileCategories").click()
        self.assertTrue(in_panel())
        p.set_viewport_size({"width":1024,"height":768})
        expect(p.locator("#topicDrawer")).to_be_hidden()
        self.assertTrue(in_panel())
        expect(p.locator("#sort")).to_have_value("old")
        for other in ("#allVideos","#saved"):
            p.locator(other).click()
            p.go_back()
            expect(panel.locator("[data-cat=vanaprastha]")).to_have_attribute("aria-current","page")
            self.assertTrue(in_panel())

    def test_directory_return_and_player_favorites(self):
        p=self.page
        p.goto(self.url+"#cat=varnas&sort=old")
        trigger = p.locator("#peopleNav")
        trigger.scroll_into_view_if_needed()
        y=p.evaluate("scrollY")
        original=p.url
        for close in ("top","bottom","escape"):
            trigger.click()
            if close=="escape":
                p.keyboard.press("Escape")
            else:
                buttons=p.locator("[data-close-directory]")
                (buttons.first if close=="top" else buttons.last).click()
            expect(p.locator("#peopleDirectory")).to_be_hidden()
            self.assertEqual(p.url,original)
            self.assertAlmostEqual(p.evaluate("scrollY"),y,delta=2)
        p.goto(self.url+"#person=trivikrama-gaudiya")
        self.assertEqual(self.count(),1)
        p.locator(".result .primary").click()
        dialog=p.locator("#detail")
        frame=dialog.locator("iframe").element_handle()
        chapter=dialog.locator(".chapter .bookmark").first
        key=chapter.get_attribute("data-bookmark")
        chapter.click()
        expect(chapter).to_have_attribute("aria-pressed","true")
        dialog.locator("#detailTop").click()
        self.assertTrue(frame.evaluate("el=>el.isConnected && el===document.querySelector('#detail iframe')"))
        dialog.locator("#detailEndClose").click()
        expect(dialog).to_be_hidden()
        p.goto(self.url+"#saved=1")
        p.reload()
        p.locator(f'.bookmark[data-bookmark="{key}"]').click()
        expect(p.locator(".result")).to_have_count(0)
        p.goto(self.url+"#person=trivikrama-former-swami")
        self.assertEqual(self.count(),6)

    def test_alphabet_and_inventory(self):
        p = self.page
        p.set_viewport_size({"width":390, "height":844})
        stats = p.locator("#stats")
        fragments = {i["id"] for i in self.items if i["type"] == "fragment"}
        expect(stats.locator(".stat").filter(has_text="Видеофрагмент").locator("strong")).to_have_text(
            f"{len(fragments):,}".replace(",", " "))
        profiles = [x for x in self.db["people"] if any(x["name"] in i["keywords"] for i in self.items)]
        total = len(profiles)
        expect(stats.locator("a[href*=directory] strong")).to_have_text(str(total))
        expect(p.locator("#peopleTotal")).to_have_text(str(total))
        stats.locator("a[href*=directory]").click()
        buttons = p.locator("#peopleAlphabet button")
        links = p.locator("#peopleList a")
        expect(buttons.first).to_have_attribute("aria-pressed", "true")
        all_names = links.locator("span").all_text_contents()
        self.assertCountEqual(all_names, [x["name"] for x in profiles])
        self.assertTrue(p.evaluate("""names => names.every((n,i) => !i ||
            new Intl.Collator('ru',{sensitivity:'accent'}).compare(names[i-1],n)<=0)""", all_names))
        for button in buttons.all()[1:]:
            letter = button.inner_text()
            expected = [name for name in all_names if name.upper().startswith(letter)]
            if not expected:
                expect(button).to_be_disabled()
                continue
            button.click()
            self.assertEqual(links.locator("span").all_text_contents(), expected)
            expect(button).to_have_attribute("aria-pressed", "true")
            expect(p.locator("#letterCount")).to_contain_text(f"«{letter}»: {len(expected)} ")
            expect(p.locator("#directoryCount")).to_have_text(f"Всего: {total} личностей")
        buttons.first.click()
        expect(links).to_have_count(total)
        buttons.filter(has_text=re.compile("^В$")).click()
        link = links.filter(has_text="владимир путин")
        link.scroll_into_view_if_needed()
        y = p.evaluate("scrollY")
        link.click()
        self.assertTrue(p.url.endswith("#person=person-6434d6ff29d6"))
        expect(p.locator("#heading")).to_have_text("владимир путин")
        self.assertEqual(self.count(), sum(i["type"]=="fragment" and "владимир путин" in i["keywords"] for i in self.items))
        p.go_back()
        expect(p.locator('[data-letter="В"]')).to_have_attribute("aria-pressed","true")
        self.assertAlmostEqual(p.evaluate("scrollY"),y,delta=2)
        for term in ("Владимир Путин", "владимир путин"):
            p.goto(self.url+"#q="+term)
            self.assertGreaterEqual(self.count(), sum(i["type"]=="fragment" and "владимир путин" in i["keywords"] for i in self.items))

    def test_directory_with_new_initials(self):
        # A future import may contain initials beyond the Russian alphabet.
        db = self.db
        names = ["Ёлка", "Émile", "9-й"]
        for number, name in enumerate(names):
            db["people"].append({"id":f"fixture-{number}","name":name})
            db["items"][0]["keywords"].append(name)
        self.page.route("**/catalog.js", lambda route:route.fulfill(
            content_type="application/javascript",body="window.RAMA_DB = "+json.dumps(db)+";"))
        self.page.goto(self.url+"#directory=people")
        self.page.reload()
        for name in names:
            self.page.get_by_role("button",name=name[0],exact=True).click()
            expect(self.page.locator("#peopleList a span")).to_have_text([name])
        expect(self.page.locator("#directoryCount")).to_contain_text(str(len(db["people"])))

    def test_chapter_stars_across_views(self):
        p = self.page
        p.set_viewport_size({"width":390, "height":844})
        p.goto(self.url+"#mode=videos&sort=new")
        card = p.locator(".video-record").first
        card.locator(".record-info > summary").click()
        chapters = card.locator(".chapter [data-bookmark]")
        first, second = chapters.nth(0), chapters.nth(1)
        one, two = [b.get_attribute("data-bookmark") for b in (first,second)]
        first.scroll_into_view_if_needed()
        pos = p.evaluate("scrollY")
        first.click()
        self.assertAlmostEqual(pos,p.evaluate("scrollY"),delta=2)
        expect(second).to_have_attribute("aria-pressed","false")
        second.click()
        expect(card.locator(".record-info")).to_have_attribute("open","")
        expect(p.locator("#detail")).to_be_hidden()
        for btn in (first,second):
            expect(btn).to_have_attribute("aria-pressed","true")
            box = btn.bounding_box()
            self.assertGreaterEqual(min(box["width"],box["height"]),44)
        watch = card.locator("h3 a").get_attribute("href")
        p.goto(self.url+watch)
        star = p.locator(f'[data-bookmark="{one}"]')
        expect(star).to_have_attribute("aria-pressed","true")
        frame = p.locator("iframe").get_attribute("src")
        star.click()
        self.assertEqual(p.locator("iframe").get_attribute("src"),frame)
        p.goto(self.url+"#saved=1")
        p.reload()
        expect(p.locator(".result")).to_have_count(1)
        expect(p.locator(f'[data-bookmark="{two}"]')).to_have_attribute("aria-pressed","true")
        p.locator(f'[data-bookmark="{two}"]').click()
        expect(p.locator(".result")).to_have_count(0)

    def test_people_mobile_widths(self):
        p=self.page
        for w,h in [(360,800),(390,844),(430,932),(768,1024),(1024,768),
                    (1280,800),(1440,900),(1920,1080)]:
            p.set_viewport_size({"width":w,"height":h})
            p.goto(self.url+"#directory=people")
            if w in (390,1280):
                self.header_item(p,"#theme").click()
            self.assertLessEqual(p.evaluate("document.documentElement.scrollWidth"),w)
            letters = p.locator("#peopleAlphabet button").evaluate_all("els=>els.map(e=>[e.offsetWidth,e.offsetHeight])")
            self.assertTrue(all(min(width,height) >= 44 for width,height in letters))
            p.locator("[data-close-directory]").last.click()
            if w<1024:
                p.locator("#mobileCategories").click()
            panel=p.locator("#categoryPanel")
            self.assertTrue(panel.evaluate("e=>e.scrollWidth<=e.clientWidth"))
            if w<1024:
                p.keyboard.press("Escape")

    def test_people_directory(self):
        p = self.page
        entry = p.locator("aside #categoryPanel").get_by_role("link", name="Личности", exact=True)
        expect(p.locator("header").get_by_role("link",name="Личности",exact=True)).to_be_visible()
        entry.click()
        p.locator("#peopleDirectory").wait_for()
        p.go_back()
        p.set_viewport_size({"width": 320, "height": 720})
        expect(entry).to_be_hidden()
        p.locator("#mobileCategories").click()
        entry.click()
        p.locator("#peopleDirectory").wait_for()
        self.assertLessEqual(p.evaluate("document.documentElement.scrollWidth"), 320)
        links = p.locator("#peopleList a")
        names = links.locator("span").all_text_contents()
        self.assertEqual(len(set(names)), 185)
        self.assertNotIn("Киев", names)
        self.assertIn("Шрила Прабхупада", names)
        total = 0
        for name in names:
            with self.subTest(name=name):
                expected = {i["id"] for i in self.items if name in i["keywords"] and i["type"]=="fragment"}
                link = links.filter(has=p.get_by_text(name, exact=True))
                videos = {i["video"] for i in self.items if name in i["keywords"]}
                expect(link.locator("small")).to_have_attribute("aria-label",f"Видеофрагментов: {len(expected)}, видео: {len(videos)}")
                total += len(expected)
                if not expected:
                    expected = {"video:"+i["video"] for i in self.items if name in i["keywords"]}
                link.click()
                expect(p.locator("#heading")).to_have_text(name)
                self.assertEqual(self.count(), len(expected))
                while p.locator("#more").is_visible():
                    p.locator("#more").click()
                ids = p.locator(".primary[data-open]").evaluate_all("buttons => buttons.map(b => b.dataset.open)")
                self.assertCountEqual(ids, expected)
                p.go_back()
                p.locator("#peopleDirectory").wait_for()
        self.assertNotIn("Туласи Валлабха прабху", names)
        self.assertEqual(total, 577)
        links.filter(has_text="Шрила Прабхупада").click()
        expect(p.locator("#heading")).to_have_text("Шрила Прабхупада")
        p.locator("#videos").click()
        expected_videos = {i["video"] for i in self.items if "Шрила Прабхупада" in i["keywords"]}
        self.assertEqual(self.count(), len(expected_videos))
        p.reload()
        self.assertEqual(self.count(), len(expected_videos))
        p.locator(".primary[data-open]").first.click()
        self.assertTrue(p.locator("#detail iframe").is_visible())
        p.locator("#close").click()
        p.locator("#clearFilters").click()
        self.assertEqual(self.count(), 147)

    def test_catalog_views(self):
        p = self.page
        results = p.locator("#results")
        expect(results).to_have_attribute("data-layout", "list")
        p.goto(self.url + "#cat=mobilization&sort=old")
        while p.locator("#more").is_visible():
            p.locator("#more").click()
        def visible_ids():
            return p.locator(".result .primary").evaluate_all("bs => bs.map(b => b.dataset.open)")
        original = visible_ids()
        self.assertEqual(len(original), 49)
        expected = {i["id"]: i for i in self.items if i["id"] in original}
        video_ids = {i["video"] for i in expected.values()}
        p.locator("#groupBy").check()
        for layout in ("grid", "text", "list"):
            p.locator(f"#layouts [data-layout={layout}]").click()
            expect(p.locator("#groupBy")).to_be_checked()
            while p.locator("#more").is_visible():
                p.locator("#more").click()
            self.assertCountEqual(visible_ids(), original)
            self.assertIn(f"{len(video_ids)} видео", p.locator("#count").inner_text())
            self.assertEqual(results.locator("img").count(), 0 if layout == "text" else len(video_ids))
            for group in results.locator(".video-group").all():
                ids = group.locator(".primary").evaluate_all("bs => bs.map(b => b.dataset.open)")
                times = [expected[i]["seconds"] for i in ids if expected[i]["seconds"] is not None]
                self.assertEqual(times, sorted(times))
                self.assertEqual({expected[i]["video"] for i in ids}, {group.get_attribute("data-video")})
        p.locator("#collapseAll").click()
        self.assertEqual(results.locator(".video-group[open]").count(), 0)
        p.locator("#expandAll").click()
        self.assertGreater(results.locator(".video-group[open]").count(), 0)
        p.locator("#groupBy").uncheck()
        self.assertEqual(visible_ids(), original)
        self.assertEqual(p.locator("#sort").input_value(), "old")
        p.locator("#layouts [data-layout=text]").click()
        requests = []
        p.on("request", lambda req: requests.append(req.url))
        p.reload()
        expect(results).to_have_attribute("data-layout", "text")
        self.assertEqual(results.locator("img").count(), 0)
        self.assertFalse(any("i.ytimg.com" in u for u in requests))
        p.locator("#videos").click()
        expect(results).to_have_attribute("data-layout", "grid")
        p.locator(".result a[href^='#source=']").first.click()
        expect(p.locator("#fragments")).to_have_class("active")
        expect(results).to_have_attribute("data-layout", "text")
        p.locator("#groupBy").check()
        p.reload()
        expect(p.locator("#groupBy")).to_be_checked()
        p.locator("#search").fill("невозможныйзапрос")
        p.locator("#search").press("Enter")
        expect(p.locator(".empty")).to_be_visible()
        p.locator("button[data-remove=search]").click()
        expect(p.locator(".empty")).to_have_count(0)
        first = p.locator(".result:has(.stamp) .primary").first
        key = first.get_attribute("data-open")
        first.click()
        item = next(i for i in self.items if i["id"] == key)
        self.assertTrue(p.locator("#detail iframe").get_attribute("src").endswith(f'?start={item["seconds"]}'))

    def test_grouped_search(self):
        p = self.page
        p.locator("#layouts [data-layout=text]").click()
        p.locator("#search").fill("Карма")
        p.locator("#search").press("Enter")
        while p.locator("#more").is_visible():
            p.locator("#more").click()
        ids = p.locator(".result .primary").evaluate_all("buttons => buttons.map(b => b.dataset.open)")
        self.assertEqual(len(ids), 113)
        by_id = {i["id"]: i["video"] for i in self.items}
        video_order = list(dict.fromkeys(by_id[key] for key in ids))
        p.locator("#groupBy").check()
        while p.locator("#more").is_visible():
            p.locator("#more").click()
        grouped = p.locator(".result .primary").evaluate_all("buttons => buttons.map(b => b.dataset.open)")
        self.assertCountEqual(grouped, ids)
        self.assertEqual(list(dict.fromkeys(by_id[key] for key in grouped)), video_order)
        bookmark = p.locator(".result .bookmark").first
        bookmark.click()
        p.locator("#layouts [data-layout=list]").click()
        expect(p.locator(".result .bookmark").first).to_have_attribute("aria-pressed", "true")
        # Grouping and the material layout remain independent of the video tab.
        p.locator("#videos").click()
        expect(p.locator("#groupOption")).to_be_hidden()
        expect(p.locator("#results")).to_have_attribute("data-layout", "grid")

    def test_event_filters(self):
        p = self.page
        self.assertTrue(p.locator("#eventPanel").is_hidden())
        p.goto(self.url + "#cat=shelling")
        self.assertEqual(self.count(), 95)
        self.assertEqual(p.locator("#eventPeriod option").count(), 4)
        self.assertEqual(p.locator("#eventYear option").all_text_contents()[1:],
                         ["2026 (42)", "2025 (47)", "2024 (6)"])
        p.clock.set_system_time("2025-05-01T12:00:00Z")
        p.locator("#eventPeriod").select_option("current")
        self.assertEqual(self.count(), 47)
        p.locator("#eventPeriod").select_option("previous")
        self.assertEqual(self.count(), 6)
        p.locator("#eventPeriod").select_option("year")
        p.locator("#eventYear").select_option("2026")
        p.locator("#cityMenu summary").click()
        p.locator("#citySearch").fill("Odessa")
        expect(p.locator("#cityList label")).to_have_count(1)
        self.assertEqual(p.locator("#cityList small").inner_text(), "8")
        p.locator("#cityList input").check()
        self.assertEqual(self.count(), 8)
        p.locator("#citySearch").fill("Kyiv")
        self.assertEqual(p.locator("#cityList small").inner_text(), "16")
        p.locator("#cityList input").check()
        self.assertEqual(self.count(), 18)
        self.assertEqual(p.locator("#eventYear option").all_text_contents()[1:],
                         ["2026 (18)", "2025 (18)", "2024 (2)"])
        p.locator("#citySearch").fill("")
        labels = p.locator("#cityList label").all_text_contents()
        self.assertFalse(any("область" in label or "Донбасс" in label for label in labels))
        p.locator("#citySearch").press("Escape")
        expect(p.locator("#citySearch")).to_be_hidden()
        p.locator("#sort").select_option("event-old")
        p.reload()
        self.assertEqual(self.count(), 18)
        self.assertEqual(p.locator("#sort").input_value(), "event-old")
        p.locator("[data-remove='city:Одесса']").click()
        self.assertEqual(self.count(), 16)
        p.locator("#eventReset").click()
        self.assertEqual(self.count(), 95)
        p.locator("#search").fill("Одесса")
        p.locator("#search").press("Enter")
        p.locator("#results [data-event-place='Одесса']").first.click()
        self.assertEqual(p.locator("#search").input_value(), "Одесса")
        self.assertIn("cat=shelling", p.url)
        p.locator("#eventReset").click()
        self.assertEqual(p.locator("#search").input_value(), "Одесса")
        p.locator("#clear").click()
        p.locator("#eventPeriod").select_option("previous")
        p.locator("#categories [data-cat='mobilization']").click()
        self.assertEqual(self.count(), 49)
        expect(p.locator("#eventPanel")).to_be_hidden()
        self.assertEqual(p.locator("#sort option").count(), 3)
        p.go_back()
        expect(p.locator("#eventPanel")).to_be_visible()
        self.assertEqual(self.count(), 6)
        p.locator("#videos").click()
        expect(p.locator("#eventPanel")).to_be_visible()
        p.locator("#fragments").click()
        self.assertEqual(self.count(), 6)

    def test_event_dates_from_related_materials(self):
        p = self.page
        p.clock.set_system_time("2026-11-28T12:00:00Z")
        p.goto(self.url + "#cat=shelling&period=current")
        self.assertEqual(self.count(), 42)
        results = p.locator("#results .result")
        continuation = results.filter(has=p.locator('[data-bookmark="v001-t000882"]'))
        expect(continuation.locator(".event-date")).to_contain_text("ноября")
        continuation.get_by_role("button", name="Источник даты").click()
        self.assertIn("с 18 по 22 ноября 2026", p.locator("#detailTitle").text_content())
        p.locator("#close").click()
        p.locator("#more").click()
        january = results.filter(has=p.locator('[data-bookmark="v050-t000870"]'))
        expect(january.locator(".event-date")).to_have_text("2026 год · предположительный год по публикации видео")
        p.goto(self.url + "#cat=shelling&period=year&year=2025")
        expect(p.locator("#eventYear")).to_have_value("2025")
        while p.locator("#more").is_visible():
            p.locator("#more").click()
        cross_reference = p.locator(".result").filter(has=p.locator('[data-bookmark="v085-t000478"]'))
        cross_reference.get_by_role("button", name="Источник даты").click()
        expect(p.locator("#detail")).to_contain_text("17 и 20 июня 2025 года")

    def test_documented_date_precedes_publication_year(self):
        result = self.page.evaluate("""() => {
          const records = db.items.filter(i => ['v001-t000436','v050-t000870'].includes(i.id));
          const videoDates = new Map(records.map(i => [i.video,{date:'2024-01-01'}]));
          const index = createShellingIndex(records, videoDates).metadata;
          return records.map(i => [i.id,index.get(i.id).spec,index.get(i.id).inferred]);
        }""")
        self.assertCountEqual(result,[["v001-t000436","2026-11-18/2026-11-22",False],
                                      ["v050-t000870","2024",True]])

    def test_event_sort_and_groups(self):
        p = self.page
        p.goto(self.url + "#cat=shelling")
        for order in ("event-new","event-old"):
            p.locator("#sort").select_option(order)
            while p.locator("#more").is_visible():
                p.locator("#more").click()
            ids = p.locator(".result .primary").evaluate_all("bs => bs.map(b => b.dataset.open)")
            self.assertEqual(len(set(ids)), 95)
            # A 2026 dated news block and an older 2024 event retain their relative order.
            newer = ids.index("v001-t000436")
            older = ids.index("v127-t008494")
            self.assertEqual(newer < older, order == "event-new")
        p.locator("#sort").select_option("city-asc")
        self.assertIn("Белгород-Днестровский",p.locator(".result").first.text_content())
        p.locator("#sort").select_option("city-desc")
        self.assertIn("Херсон",p.locator(".result").first.text_content())
        for grouping in ("video","year","date","city"):
            p.locator("#eventGroup").select_option(grouping)
            for layout in ("grid","text","list"):
                p.locator(f"#layouts [data-layout={layout}]").click()
                self.assertGreater(p.locator(".video-group").count(), 0)
                if layout == "text":
                    self.assertEqual(p.locator("#results img").count(), 0)
            p.locator("#collapseAll").click()
            self.assertEqual(p.locator(".video-group[open]").count(), 0)
            p.locator("#expandAll").click()
            self.assertGreater(p.locator(".video-group[open]").count(), 0)
        while p.locator("#more").is_visible():
            p.locator("#more").click()
        key="v001-t000436"
        copies=p.locator(f'[data-bookmark="{key}"]')
        self.assertEqual(copies.count(),5)
        copies.first.click()
        self.assertEqual(p.locator(f'[data-bookmark="{key}"][aria-pressed=true]').count(),5)
        self.assertEqual(self.count(),95)
        p.locator("#results [data-event-place='Одесса']").first.click()
        self.assertEqual(p.locator(".video-group").count(),1)
        self.assertEqual(p.locator(".video-group summary strong").inner_text(),"Одесса")
        p.goto(self.url+"#cat=shelling&group=year")
        expect(p.locator("#eventGroup")).to_have_value("year")
        self.assertEqual(p.locator(".video-group summary strong").all_text_contents(), ["2026","2025","2024"])
        self.assertEqual(p.evaluate("eventInterval('2025-12/2026-01')"),
                         {"start":"2025-12-01","end":"2026-01-31"})
        self.assertEqual(p.evaluate("eventInterval('2024-02')")["end"],"2024-02-29")
        self.assertEqual(p.evaluate("[...yearsCovered([eventInterval('2025-12/2026-01')])]"),[2025,2026])
        self.assertEqual(p.evaluate("[...yearsCovered([eventInterval('2024'),eventInterval('2026')])]"),[2024,2026])
        self.assertIn("день не установлен",p.evaluate("eventLabel('2025-12')"))


    def test_full_video_people_and_search(self):
        p = self.page
        for pid, name, vid in (("priya-gauranga","Прия Гауранга дас","mJc1S_VayFE"),
                               ("dayananda-rama","Даянанда Рама дас","RE6mKhoOiRk")):
            p.goto(self.url+"#directory=people")
            p.locator(f'#peopleAlphabet [data-letter="{name[0]}"]').click()
            link = p.locator(f'#peopleList [href="#person={pid}"]')
            expect(link.locator("small")).to_have_text("1 видео")
            link.click()
            expect(p.locator("#fragments")).to_be_hidden()
            expect(p.locator("#count")).to_have_text("Найдено: 1 видео")
            card = p.locator(".video-record")
            expect(card.locator(".record-info")).to_have_attribute("data-record",vid)
            card.locator(".actions .bookmark").click()
            card.locator(".primary").first.click()
            expect(p.locator("#detail iframe")).to_have_attribute("src",re.compile(vid))
            expect(p.locator("#detail a.primary")).to_have_attribute("href",re.compile(vid))
            p.locator("#close").click()
            p.locator('#quick [href="#cat=gita"]').click()
            expect(p.locator("#fragments")).to_have_attribute("aria-pressed","true")
            p.goto(self.url)
            p.locator("#search").fill(name.rsplit(" ",1)[0])
            expect(p.locator(f'#results a[href="#person={pid}"]')).to_be_visible()
            p.locator("#search").fill(name)
            p.locator(f'#results a[href="#person={pid}"]').click()
            expect(p.locator("#heading")).to_have_text(name)

    def test_header_composition_and_people(self):
        p = self.page
        for width in (320,360,375,390,430,768,1024,1280,1440,1920,2560):
            with self.subTest(width=width):
                p.set_viewport_size({"width":width,"height":820})
                p.goto(self.url+"#cat=gita")
                brand=p.locator(".rama-brand").bounding_box()
                self.assertEqual(brand["x"],0)
                primary=[p.locator("#"+key).bounding_box() for key in ("home","allVideos","allFragments")]
                self.assertTrue(all(b["height"]>=44 for b in primary))
                self.assertEqual(len({b["y"] for b in primary}),1)
                if width < 1024:
                    toggle=p.locator("#globalMenuToggle")
                    box=toggle.bounding_box()
                    self.assertLessEqual(width-box["x"]-box["width"],8)
                    self.assertGreaterEqual(box["x"],brand["x"]+brand["width"])
                    if width<720:
                        self.assertGreaterEqual(primary[0]["y"],brand["y"]+brand["height"])
                    toggle.click()
                    p.locator("#globalMenuPanel [data-directory]").click()
                    expect(toggle).to_have_attribute("aria-expanded","false")
                else:
                    p.locator("#headerPeople").click()
                expect(p.locator("#directoryCount")).to_contain_text("185")
                p.locator("[data-close-directory]").first.click()
                expect(p.locator("#heading")).to_have_text("Бхагавад-гита")

    def test_sticky_navigation_seam(self):
        p = self.page
        for light in (False,True):
            p.evaluate("v=>document.body.classList.toggle('light',v)",light)
            for width in (320,360,375,390,430,768,1024,1280,1440,1920,2560):
                p.set_viewport_size({"width":width,"height":800})
                self.assertLessEqual(p.evaluate("document.documentElement.scrollWidth"),width)
                if width >= 1024:
                    continue
                # Fractional layout and viewport resizing exercise the original rounding error.
                p.locator(".headerinner").evaluate("el=>el.style.paddingTop='.625px'")
                for height, y in ((800,0),(800,130),(800,133),(800,875),(680,900),(800,600)):
                    p.set_viewport_size({"width":width,"height":height})
                    p.evaluate("y=>window.scrollTo({top:y,behavior:'instant'})",y)
                    self.assertEqual(p.evaluate("""() => {
                      const header=document.querySelector('header').getBoundingClientRect();
                      return document.querySelector('.sticky-navigation').getBoundingClientRect().bottom-header.bottom;
                    }"""),0)

    def test_inventory(self):
        self.assertEqual(hashlib.sha256(self.payload.encode()).hexdigest(),
                         "a3cfdfe97317f74ad08bc13c54a219f57fb2a85c070ad2641e8b2aa284673200")
        d = self.db
        for key in ("sections", "categories", "videos", "items"):
            self.assertEqual(len(d[key]), len({row["id"] for row in d[key]}))
        videos = {v["id"] for v in d["videos"]}
        cats = {c["id"] for c in d["categories"]}
        self.assertEqual(len(videos), 147)
        self.assertEqual(sum(i["seconds"] is not None for i in self.items), 2226)
        self.assertEqual(sum(len(i["cats"]) for i in self.items), 3779)
        self.assertEqual(sum(len(v["references"]) for v in d["videos"]), 83)
        self.assertEqual(sum(len(v["descriptions"]) for v in d["videos"]), 140)
        for i in self.items:
            self.assertIn(i["video"], videos)
            self.assertTrue(set(i["cats"]) <= cats)
            self.assertEqual(len(i["cats"]), len(set(i["cats"])))
            self.assertTrue(i["seconds"] is None or isinstance(i["seconds"], int) and i["seconds"] >= 0)

    def test_child_marriage_under_prabhupada(self):
        topic = next(c for c in self.db["categories"] if c["id"] == "child-marriage")
        self.assertEqual((topic["section"], topic["parent"]), ("prabhupada", ""))
        p = self.page
        p.goto(self.url + "#cat=child-marriage")
        button = '#categories [data-cat="child-marriage"]'
        expect(p.locator(button)).to_have_count(1)
        expect(p.locator('#categories [data-branch="section:prabhupada"] > [data-cat="child-marriage"]')).to_have_count(1)
        expect(p.locator("#topicPath a")).to_have_text(["Шрила Прабхупада"])
        expect(p.locator("#topicPath a")).to_have_attribute("href", "#section=prabhupada")
        expect(p.locator('#topicPath [aria-current="page"]')).to_have_text("Детские браки")
        self.assertEqual(self.count(), 10)
        p.locator("#videos").click()
        self.assertEqual(self.count(), 3)

    def test_2027_annual_review(self):
        vid = "ZlRQdeBzxp8"
        video = next(v for v in self.db["videos"] if v["id"] == vid)
        self.assertEqual(video["title"], "Обзор всех выпусков и главных тем за 2026 год")
        self.assertEqual((video["date"], video["number"], video["expected"]), ("2027-01-01", 147, 23))
        self.assertEqual(video["descriptions"], ["Продолжительность выпуска: 04:47:52"])
        self.assertEqual([r["url"] for r in video["references"]],
                         ["https://docs.google.com/document/d/1ASg81WZXEeD846xIFyKpcWN5j55WnM9s/"])
        offsets = [0, 143, 1086, 1516, 2427, 2925, 3905, 4330, 4686, 5503, 6842,
                   7452, 8265, 8838, 10062, 10987, 11912, 13162, 14213, 14849, 15577, 16091, 16790]
        rows = [i for i in self.items if i["video"] == vid]
        self.assertEqual([i["seconds"] for i in rows], offsets)
        self.assertEqual([i["id"] for i in rows], [f"v147-t{sec:06}" for sec in offsets])
        self.assertTrue(all(i["type"] == "fragment" and i["cats"] and "war-seminar" not in i["cats"] for i in rows))
        self.assertEqual(sum(len(i["cats"]) for i in rows), 63)
        self.assertTrue({"child-marriage", "grihastha", "ashramas"} <= set(rows[20]["cats"]))
        p = self.page
        p.clock.set_system_time("2027-01-02T12:00:00Z")
        def selected():
            return p.evaluate("v=>last.filter(i=>i.video===v).map(i=>i.seconds)", vid)
        p.goto(self.url + "#cat=shelling&period=current")
        self.assertEqual(selected(), [])
        p.goto(self.url + "#cat=shelling&period=previous")
        self.assertEqual(selected(), [1086])
        meta = p.evaluate("archive.meta('v147-t001086')")
        self.assertEqual((meta["spec"], meta["inferred"]), ("2026", False))
        cities = ["Киев", "Запорожье", "Камышеваха", "Харьков", "Новая Водолага", "Днепр",
                  "Кривой Рог", "Чернигов", "Прилуки", "Одесса", "Сумы", "Краматорск",
                  "Славянск", "Херсон", "Кропивницкий"]
        self.assertCountEqual(meta["cities"], cities)
        for city in cities + ["Киев&city=Днепр"]:
            p.goto(self.url + "#cat=shelling&period=year&year=2026&city=" + city)
            self.assertEqual(selected(), [1086])
        for person, seconds in {"oleg-torsunov": [14213], "yuriy-kulik": [2427],
                                "chaitanya-chandra": [15577], "chaitanya-chandra-charan": [7452],
                                "rantideva": [4330, 5503], "parikshit-maharaja": [3905, 4330, 5503, 8265, 10987]}.items():
            p.goto(self.url + "#person=" + person)
            self.assertCountEqual(selected(), seconds)
        p.goto(self.url + "video/" + vid + "/?t=16790")
        expect(p.locator("iframe")).to_have_attribute("src", re.compile("ZlRQdeBzxp8.*start=16790"))

    def test_december_28_release(self):
        vid = "S_AK0r4gpNo"
        video = next(v for v in self.db["videos"] if v["id"] == vid)
        self.assertEqual(video["title"], "Проповедь ложного отречения в храме ИСККОН")
        self.assertEqual((video["date"], video["number"], video["expected"]), ("2026-12-28", 146, 17))
        self.assertEqual(video["descriptions"], ["Продолжительность выпуска: 03:53:10"])
        self.assertEqual([ref["url"] for ref in video["references"]],
                         ["https://docs.google.com/document/d/1qnI4GaCnv3cnAoIo5UMI2Z3mIBT_ANfQIqu1vVN9ZFw/"])
        rows = [i for i in self.items if i["video"] == vid]
        offsets = [0, 632, 2045, 2416, 2858, 3157, 3830, 4440, 4755, 5405,
                   8282, 9055, 9669, 10674, 11128, 12644, 13683]
        self.assertEqual([i["seconds"] for i in rows], offsets)
        self.assertEqual([i["id"] for i in rows], [f"v146-t{sec:06}" for sec in offsets])
        self.assertTrue(all(i["type"] == "fragment" and "war-seminar" not in i["cats"] for i in rows))
        self.assertEqual([i["seconds"] for i in rows if "science" in i["cats"]], [5405])
        self.assertTrue({"varnas", "brahmanas", "kshatriyas", "vaishyas", "shudras"} <= set(rows[13]["cats"]))
        self.assertTrue({"child-marriage", "grihastha", "ashramas"} <= set(rows[9]["cats"]))
        self.assertEqual(sum(len(i["cats"]) for i in rows), 46)
        p = self.page
        for person, seconds in {
            "michael-nacke": [2045, 2416], "vitaly-portnikov": [2858], "mark-mims": [3157],
            "maia-sandu": [3830], "tudor-prokopchuk": [3830], "maha-balarama": [4440],
            "vaibhava-vilasa": [4755], "narayan": [5405], "bhairavatarjaka": [8282, 12644],
            "prahlada-maharaja": [9669], "prahladananda": [], "arjuna": [8282, 10674],
            "prabhupada": [4755, 5405, 8282, 9055, 9669, 10674, 11128, 12644],
            "person-6434d6ff29d6": [2416, 4755], "hari-shauri": [10674],
            "parikshit-maharaja": [11128], "prithu-maharaja": [11128],
        }.items():
            p.goto(self.url + "#person=" + person)
            self.assertCountEqual(p.evaluate("v=>last.filter(i=>i.video===v).map(i=>i.seconds)", vid), seconds)
        shelling = self.url + "#cat=shelling&period=year&year=2026"
        for city in ("Запорожье", "Киев", "Днепр", "Славянск", "Sloviansk", "Киев&city=Славянск"):
            p.goto(shelling + "&city=" + city)
            self.assertEqual(p.evaluate("v=>last.filter(i=>i.video===v).map(i=>i.seconds)", vid), [632])
        meta = p.evaluate("archive.meta('v146-t000632')")
        self.assertEqual((meta["start"], meta["end"], meta["inferred"]), ("2026-12-20", "2026-12-26", False))
        self.assertCountEqual(meta["cities"], ["Запорожье", "Киев", "Днепр", "Славянск"])
        p.goto(shelling + "&city=Одесса")
        self.assertFalse(p.evaluate("v=>last.some(i=>i.video===v)", vid))
        p.goto(self.url + "video/" + vid + "/?t=8282")
        expect(p.locator("iframe")).to_have_attribute("src", re.compile("S_AK0r4gpNo.*start=8282"))

    def test_december_20_release(self):
        vid = "epoVj8_R2Nc"
        rows = [i for i in self.items if i["video"] == vid]
        offsets = [0, 930, 2051, 2693, 3942, 5265, 6273, 8294, 8691, 9169,
                   9591, 9961, 10297, 11229, 12689]
        self.assertEqual([i["seconds"] for i in rows], offsets)
        self.assertEqual([i["id"] for i in rows], [f"v145-t{sec:06}" for sec in offsets])
        self.assertFalse(any("war-seminar" in i["cats"] for i in rows))
        self.assertEqual([i["seconds"] for i in rows if "child-marriage" in i["cats"]], offsets[7:])
        for i in rows[7:]:
            self.assertTrue({"grihastha", "ashramas"} <= set(i["cats"]))
        p = self.page
        for person, expected in {
            "olga-romanova": [2051], "chaitanya-chandra": [2693, 3942],
            "chaitanya-chandra-charan": [], "kardama-muni": [5265], "arjuna": [5265],
            "yayati": [5265], "person-05027dfb38e5": [9169], "prabhupada": [8294, 10297]
        }.items():
            p.goto(self.url + "#person=" + person)
            self.assertCountEqual(p.evaluate("id => last.filter(i=>i.video===id).map(i=>i.seconds)", vid), expected)
        p.goto(self.url + "#cat=shelling&period=year&year=2026")
        meta = p.evaluate("() => archive.meta('v145-t000930')")
        self.assertEqual((meta["start"], meta["end"], meta["cities"], meta["inferred"]),
                         ("2026-12-13", "2026-12-20", [], False))
        expect(p.locator('.result').filter(has=p.locator('[data-bookmark="v145-t000930"]'))
               .locator('.event-date')).to_have_text("13-20 декабря 2026")
        p.goto(self.url + "#cat=leadership")
        self.assertTrue({"cnt8iOXl4ak", "FsnKyGN8mCM", vid} <= set(p.evaluate("last.map(i=>i.video)")))
        p.goto(self.url)
        for query, second in (("Чайтанья Чандра дас", 3942), ("Господь Чайтанья", 9169),
                              ("Olga Romanova", 2051), ("деша кала патра", 9169), ("Кишинев", 6273)):
            p.locator("#search").fill(query)
            p.locator("#search").press("Enter")
            expect(p.locator(f'#results .primary[data-open="v145-t{second:06}"]')).to_have_count(1)
        p.locator("#search").fill("Чайтанья Чандра Чаран дас")
        p.locator("#search").press("Enter")
        self.assertTrue(p.evaluate("last.length>0 && !last.some(i=>i.video==='epoVj8_R2Nc')"))
        p.goto(self.url + "video/" + vid + "/?t=8294")
        expect(p.locator("iframe")).to_have_attribute("src", re.compile("epoVj8_R2Nc.*start=8294"))

    def test_december_14_release(self):
        episode = "FsnKyGN8mCM"
        rows = [i for i in self.items if i["video"] == episode]
        offsets = [0, 464, 1471, 3031, 3643, 4692, 5761, 7088, 8558, 8751,
                   8979, 9089, 9398, 10088, 11119, 11734, 12415, 12961]
        self.assertEqual([i["seconds"] for i in rows], offsets)
        self.assertTrue(all(i["id"] == f"v144-t{i['seconds']:06}" for i in rows))
        self.assertFalse(any("war-seminar" in i["cats"] for i in rows))
        self.assertEqual([i["seconds"] for i in rows if "liberals-conservatives" in i["cats"]],
                         [8558, 8751, 8979, 9089, 9398, 12961])
        p = self.page
        for name in ("Adirasa Dasa", "Adirasa Das", "Мадана-Мохан", "Madana Mohan Das"):
            p.locator("#search").fill(name)
            p.locator("#search").press("Enter")
            expect(p.locator('#results .primary[data-open="v144-t004692"]')).to_have_count(1)
        for person, second in (("madana-mohan-das", 4692), ("adirasa-das", 4692),
                               ("vladimir-drevs", 7088), ("prabhupada", 9089)):
            p.goto(self.url + "#person=" + person)
            expect(p.locator(f'#results .primary[data-open="v144-t{second:06}"]')).to_have_count(1)
        p.goto(self.url + "#cat=shelling&period=year&year=2026&city=Запорожье")
        for query in ("декабрь 2026", "11.12.2026"):
            p.locator("#search").fill(query)
            p.locator("#search").press("Enter")
            result = p.locator(".result").filter(has=p.locator('[data-bookmark="v144-t000464"]'))
            expect(result.locator(".event-date")).to_have_text("11 декабря")
            self.assertEqual(p.evaluate("archive.meta('v144-t000464').spec"), "2026-12-11")
        p.goto(self.url + "video/" + episode + "/?t=8558")
        expect(p.locator("h1")).to_contain_text("Либералы и консерваторы в ИСККОН")
        expect(p.locator("iframe")).to_have_attribute("src", re.compile("FsnKyGN8mCM.*start=8558"))

    def test_december_6_release(self):
        episode="cnt8iOXl4ak"
        chapters=[i for i in self.items if i["video"]==episode]
        self.assertEqual(len(chapters),25)
        offsets=[i["seconds"] for i in chapters]
        self.assertEqual(offsets,sorted(set(offsets)))
        self.assertEqual((offsets[0],offsets[-1]),(0,15822))
        self.assertTrue(all(i["id"]==f"v143-t{i['seconds']:06}" for i in chapters))
        self.assertEqual([i["seconds"] for i in chapters if "shelling" in i["cats"]],[1161,3133])
        p=self.page
        p.goto(self.url+"#source="+episode)
        self.assertEqual(self.count(),25)
        p.goto(self.url+"video/"+episode+"/?t=9165")
        expect(p.locator("h1")).to_contain_text("Ответственность гуру")
        expect(p.locator('link[rel=canonical]')).to_have_attribute("href",re.compile(episode+"/$"))

    def test_reviewed_topic_memberships(self):
        # Fingerprint of the v6 public export, excluding only the reviewed memberships.
        base = json.loads(self.payload)
        base.pop("people")
        base["sections"] = [s for s in base["sections"] if s["id"] != "war-seminar"]
        next(c for c in base["categories"] if c["id"] == "war-seminar")["section"] = "war"
        for key, name in (("v033-full","Прия Гауранга дас"),("v028-full","Даянанда Рама дас")):
            next(i for i in base["items"] if i["id"] == key)["keywords"].remove(name)
        base["videos"] = [v for v in base["videos"] if v["id"] not in {"Mu3WB5fEOSk","cnt8iOXl4ak","FsnKyGN8mCM","epoVj8_R2Nc","S_AK0r4gpNo","ZlRQdeBzxp8"}]
        base["items"] = [i for i in base["items"] if i["video"] not in {"Mu3WB5fEOSk","cnt8iOXl4ak","FsnKyGN8mCM","epoVj8_R2Nc","S_AK0r4gpNo","ZlRQdeBzxp8"}]
        base["categories"] = [c for c in base["categories"] if c["id"] not in {"about-library","varna-economy","liberals-conservatives","child-marriage"}]
        for item in base["items"]:
            del item["cats"]
            # Compare the historical topic review using the person's spelling at that release.
            item["keywords"] = ["Владимир Путин" if k == "владимир путин" else k for k in item["keywords"]]
        raw = json.dumps(base, ensure_ascii=False, separators=(",", ":")).encode()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         "3f497945cfe16feb9488cecf1ad0d4839218c483e6bfcbe87964ac13ea9fbdd6")
        p = self.page
        expected_topics = {
            "v001-t010221": "abuse",       # Показания учеников гурукулы
            "v001-t005565": "sannyasa",    # Возвращение в санньясу
            "v002-t006140": "governance",  # План GBC
            "v005-t007759": "propaganda",  # Тезисы Тарун Кришна даса
        }
        p.goto(self.url + "#cat=science")
        while p.locator("#more").is_visible():
            p.locator("#more").click()
        science = set(p.locator("#results .primary").evaluate_all("bs=>bs.map(b=>b.dataset.open)"))
        self.assertEqual(len(science), 39)
        self.assertTrue(science.isdisjoint(expected_topics))
        self.assertTrue({"v025-t000198","v001-t002763","v025-t000274"} <= science)
        by_id = {i["id"]: i for i in self.items}
        news = {i["id"] for i in self.items if i["type"] != "service" and not i["cats"]}
        self.assertEqual(news, {"v106-t000788", "v108-t001537", "v143-t000000", "v143-t015822", "v144-t000000", "v145-t000000", "v146-t000000"})
        for key in news:
            p.goto(self.url)
            p.locator("#search").fill(by_id[key]["title"])
            p.locator("#search").press("Enter")
            expect(p.locator(f'#results .primary[data-open="{key}"]')).to_be_visible()
        for key, topic in expected_topics.items():
            self.assertIn(topic, by_id[key]["cats"])
        self.assertEqual(by_id["v076-t000259"]["cats"], ["astrology"])
        self.assertNotIn("military", by_id["v008-t002957"]["cats"])
        self.assertNotIn("interfaith", by_id["v133-t004255"]["cats"])

    def test_switching_topics_from_full_videos(self):
        p = self.page
        panel = p.locator("#categoryPanel")
        for width, light in ((390, False), (768, True), (1440, False), (1440, True)):
            with self.subTest(width=width, light=light):
                p.set_viewport_size({"width":width, "height":900})
                p.evaluate("v=>localStorage.setItem('rama-theme',v)", "light" if light else "dark")
                p.goto(self.url)
                p.reload()
                self.header_item(p,"#allVideos").click()
                p.locator("#layouts [data-layout=text]").click()
                for key in ("guru", "kshatriyas"):
                    if width < 1024:
                        p.locator("#mobileCategories").click()
                    button = panel.locator(f"[data-cat={key}]")
                    for ancestor in button.locator("xpath=ancestor::details").all():
                        if not ancestor.evaluate("d=>d.open"):
                            ancestor.locator(":scope > summary").click()
                    button.click()
                    expect(p.locator("#topicDrawer")).to_be_hidden()
                    expect(p.locator("#fragments")).to_have_attribute("aria-pressed","true")
                    expect(p.locator("#results")).to_have_attribute("data-layout",p.evaluate("localStorage.getItem('rama-layout-items') || 'list'"))
                    expect(p.locator("#sort")).to_have_value("new")
                    expect(p.locator("#topicPath")).to_be_in_viewport()
                    self.assertEqual(self.count(), sum(i["type"]=="fragment" and key in i["cats"] for i in self.items))
                    if width < 1024:
                        p.locator("#mobileCategories").click()
                    self.assertTrue(button.evaluate("""b=>{
                      const r=b.getBoundingClientRect(), p=b.closest('#categoryPanel').getBoundingClientRect();
                      return r.top>=p.top-1 && r.bottom<=p.bottom+1;
                    }"""))
                    if width < 1024:
                        p.locator("#drawerClose").click()
                p.reload()
                expect(p.locator("#fragments")).to_have_attribute("aria-pressed","true")
                p.locator("#videos").click()
                expect(p.locator("#heading")).to_have_text("Кшатрии и подварны кшатриев")
                self.assertEqual(self.count(), len({i["video"] for i in self.items if "kshatriyas" in i["cats"]}))
                p.go_back()
                expect(p.locator("#fragments")).to_have_attribute("aria-pressed","true")
                p.go_back()
                expect(p.locator("#fragments")).to_have_attribute("aria-pressed","true")
                self.assertIn("cat=guru",p.url)
                p.go_forward()
                expect(p.locator("#fragments")).to_have_attribute("aria-pressed","true")
                self.assertIn("cat=kshatriyas",p.url)
                p.go_forward()
                p.locator("#topicPath a").last.click()
                expect(p.locator("#fragments")).to_have_attribute("aria-pressed","true")
                self.assertIn("cat=varnas",p.url)

    def test_links_to_filtered_collections(self):
        p = self.page
        p.goto(self.url+"topics/guru/")
        p.get_by_role("link",name="Открыть тему в каталоге").click()
        expect(p.locator("#fragments")).to_have_attribute("aria-pressed","true")
        p.goto(self.url+"#cat=guru&kind=video&sort=old")
        expect(p.locator("#videos")).to_have_attribute("aria-pressed","true")
        p.reload()
        expect(p.locator("#sort")).to_have_value("old")
        p.locator(".record-info summary").first.click()
        p.locator(".record-content [data-query]").first.click()
        expect(p.locator("#fragments")).to_have_attribute("aria-pressed","true")
        self.assertNotIn("mode=videos",p.url)
        self.assertTrue(p.locator("#search").input_value())
        expect(p.locator("#sort")).to_have_value("old")
        p.goto(self.url+"#cat=guru&mode=videos&q=гуру&scope=context&sort=old")
        p.locator('#quick [href="#cat=gita"]').click()
        expect(p.locator("#fragments")).to_have_attribute("aria-pressed","true")
        expect(p.locator("#scope")).to_have_value("context")
        expect(p.locator("#search")).to_have_value("гуру")
        p.go_back()
        expect(p.locator("#videos")).to_have_attribute("aria-pressed","true")
        self.assertIn("cat=guru",p.url)

    def test_all_topics(self):
        cats = self.db["categories"]
        active = [c for c in cats if c["active"]]
        sections = self.db["sections"]
        self.assertEqual((len(active), len(sections)), (51, 9))
        page = self.page
        page.locator("#allVideos").click()

        def displayed_ids():
            while page.locator("#more").is_visible():
                page.locator("#more").click()
            return page.locator("#results .primary").evaluate_all("bs => bs.map(b=>b.dataset.open)")

        for video_mode in (True, False):
            for row in sections + active:
                with self.subTest(row=row["id"], videos=video_mode):
                    category = "section" in row
                    keys = {row["id"]} if category else {c["id"] for c in cats if c["section"] == row["id"]}
                    items = [i for i in self.items if keys.intersection(i["cats"])]
                    fragments = {i["id"] for i in items if i["type"] == "fragment"}
                    videos = {"video:" + i["video"] for i in items}
                    expect_video = video_mode or (not fragments and bool(videos))
                    expected = videos if expect_video else fragments
                    attr = "data-cat" if category or row.get("category") else "data-section-select"
                    button = page.locator(f'#categories [{attr}="{row["id"]}"]')
                    for details in button.locator("xpath=ancestor::details").all():
                        if not details.evaluate("d => d.open"):
                            details.locator(":scope > summary").click()
                    button.click()
                    if fragments:
                        expect(page.locator("#fragments")).to_have_attribute("aria-pressed","true")
                    else:
                        expect(page.locator("#fragments")).to_be_hidden()
                    if video_mode:
                        page.locator("#videos").click()
                    self.assertEqual(int(button.locator("small").inner_text().split()[0]), len(expected))
                    expect(page.locator("#videos" if expect_video else "#fragments")).to_have_attribute("aria-pressed","true")
                    expect(page.locator("#heading")).to_have_text(row["name"])
                    self.assertEqual(self.count(), len(expected))
                    self.assertCountEqual(displayed_ids(), expected)

    def test_untimed_collections_and_mixed_navigation(self):
        p=self.page
        for w,h in ((390,844),(844,390),(1440,900)):
            p.set_viewport_size({"width":w,"height":h})
            p.goto(self.url)
            if w<1024:
                p.locator("#mobileCategories").click()
            branch=p.locator('[data-branch="section:war"]')
            branch.locator(":scope > summary").click()
            expect(branch.locator('[data-cat="war-seminar"]')).to_have_count(0)
            seminar=p.locator('#categories > [data-branch="section:war"] + [data-cat="war-seminar"]:has(+ [data-branch="section:varna"])')
            expect(seminar.locator("small")).to_have_text("23 видео")
            seminar.click()
            for cat in ("war-seminar","chisinau-marches","ukraine-kirtans"):
                with self.subTest(width=w,cat=cat):
                    p.goto(self.url+"#cat="+cat+"&kind=fragment")
                    expect(p.locator("#videos")).to_have_attribute("aria-pressed","true")
                    expect(p).to_have_url(self.url+"#cat="+cat+"&mode=videos")
                    p.reload()
                    for key in ("fragments","scope","kind","groupOption"):
                        expect(p.locator("#"+key)).to_be_hidden()
                    ids={i["video"] for i in self.items if cat in i["cats"]}
                    expect(p.locator("#count")).to_have_text(f"Найдено: {len(ids)} видео")
                    self.assertCountEqual(p.locator(".record-info").evaluate_all("ds=>ds.map(d=>d.dataset.record)"),ids)
                    card=p.locator(".video-record").first
                    card.get_by_text("О выпуске",exact=True).click()
                    expect(card.locator(".chapter, .record-content .bookmark")).to_have_count(0)
                    expect(card.get_by_text("Записи выпуска")).to_have_count(0)
                    expect(card.locator(".collapse-record")).to_be_visible()
                    star=card.locator(".actions .bookmark")
                    star.click()
                    expect(star).to_have_attribute("aria-pressed","true")
                    star.click()
            p.locator('#quick [href="#cat=gita"]').click()
            expect(p.locator("#fragments")).to_have_attribute("aria-pressed","true")
            expect(p.locator("#untimedNumber")).to_have_text("3 видео без тайм-кодов.")
            p.locator("#showCollectionVideos").click()
            expect(p.locator("#videos")).to_have_attribute("aria-pressed","true")
            p.reload()
            expect(p.locator("#videos")).to_have_attribute("aria-pressed","true")
            p.go_back()
            expect(p.locator("#untimedNotice")).to_be_visible()
            p.go_forward()
            expect(p.locator("#videos")).to_have_attribute("aria-pressed","true")
            p.goto(self.url+"#cat=misc")
            expect(p.locator("#results .result")).to_have_count(0)
            expect(p.locator("#untimedNotice")).to_be_hidden()

    def test_chapter_title_fits_beside_favorite(self):
        p=self.page
        for width in (320,390,768,1440):
            p.set_viewport_size({"width":width,"height":850})
            p.goto(self.url+"#cat=guru&mode=videos")
            p.reload()
            p.locator(".record-info summary").first.click()
            rows=p.locator(".record-content .chapter")
            expect(rows.first).to_be_visible()
            self.assertTrue(rows.evaluate_all("""rows=>rows.every(row=>{
                const label=row.querySelector('.chapter-name'), star=row.querySelector('.bookmark');
                const text=document.createRange(); text.selectNodeContents(label);
                const rect=star.getBoundingClientRect();
                return text.getBoundingClientRect().right <= rect.left+1 &&
                  rect.right <= row.getBoundingClientRect().right+1 && rect.width>=44 && rect.height>=44;
            })"""))

    def test_first_real_chapter_unlocks_collection(self):
        p=self.page
        video=next(row for row in self.items if "war-seminar" in row["cats"])
        original=next(row for row in self.items if row["type"]=="fragment")
        self.db["items"].append(dict(original,id="regression-zero",video=video["video"],
                                      cats=["war-seminar"],seconds=0))
        p.route("**/assets/catalog.js",lambda r:r.fulfill(content_type="application/javascript",
                body="window.RAMA_DB = "+json.dumps(self.db)+";"))
        p.goto(self.url+"#cat=war-seminar")
        p.reload()
        expect(p.locator("#fragments")).to_have_attribute("aria-pressed","true")
        expect(p.locator('#results [data-open="regression-zero"].primary')).to_be_visible()
        expect(p.locator("#untimedNumber")).to_have_text("22 видео без тайм-кодов.")

    def test_responsive_header_indexes(self):
        p=self.page
        for w,h in ((320,640),(360,800),(390,844),(430,932),(768,1024),(844,390),
                    (1024,768),(1280,800),(1440,900),(1920,1080),(2560,1440)):
            for theme in ("dark","light"):
                with self.subTest(width=w,theme=theme):
                    p.set_viewport_size({"width":w,"height":h})
                    p.evaluate("v=>localStorage.setItem('rama-theme',v)",theme)
                    p.goto(self.url+"#cat=war-seminar")
                    p.reload()
                    menu=p.locator("#indexMenu")
                    summary=menu.locator("summary")
                    if w<1024: summary.click()
                    else: expect(menu).to_be_hidden()
                    for href in ("videos/","topics/"):
                        link=(menu if w<1024 else p.locator(".header-secondary")).locator(f'a[href="{href}"]')
                        expect(link).to_be_in_viewport()
                        self.assertGreaterEqual(link.bounding_box()["height"],44)
                    self.assertEqual(p.evaluate("document.documentElement.scrollWidth"),w)
                    if w>=1024: continue
                    p.keyboard.press("Escape")
                    expect(summary).to_be_focused()
                    summary.click()
                    p.locator("#heading").evaluate("el=>el.click()")
                    self.assertFalse(menu.evaluate("el=>el.open"))
        p.set_viewport_size({"width":390,"height":844})
        for path in ("videos/","topics/"):
            p.locator("#indexMenu summary").click()
            p.locator(f'#indexMenu a[href="{path}"]').click()
            expect(p).to_have_url(self.url+path)
            p.go_back()
            self.assertFalse(p.locator("#indexMenu").evaluate("el=>el.open"))

    def test_episode_topics_in_record_and_player(self):
        p=self.page
        p.goto(self.url+"#mode=videos&sort=new")
        card=p.locator(".video-record").first
        record=card.locator(".record-info")
        record.locator(":scope > summary").click()
        topics=record.locator(".watch-topics")
        expect(topics.locator("nav")).to_be_hidden()
        topics.locator("summary").click()
        names=topics.locator("a").all_text_contents()
        self.assertGreater(len(names),0)
        play=card.locator(".actions .primary")
        play.click()
        dialog=p.locator("#detail")
        player=dialog.locator("iframe").element_handle()
        expect(dialog.locator(".topic-chips")).to_be_hidden()
        dialog.locator(".watch-topics summary").click()
        self.assertEqual(dialog.locator(".topic-chips a").all_text_contents(),names)
        dialog.locator(".watch-topics summary").click()
        self.assertTrue(player.evaluate("el=>el.isConnected"))
        dialog.locator(".watch-topics summary").click()
        dialog.locator(".chapter-name").nth(1).click()
        expect(p.locator(".watch-topics .topic-chips")).to_be_visible()
        p.locator("[data-watch-close]").first.click()
        expect(dialog.locator(".watch-topics .topic-chips")).to_be_visible()
        dialog.locator("#detailEndClose").click()
        expect(play).to_be_focused()
        expect(topics.locator("nav")).to_be_visible()
        expect(dialog.locator("iframe")).to_have_count(0)

    def test_video_dialogs(self):
        page = self.page
        page.locator("#videos").click()
        while page.locator("#more").is_visible():
            page.locator("#more").click()
        self.assertEqual(page.locator(".result").count(), 147)
        for v in self.db["videos"]:
            page.locator(f'.primary[data-open="video:{v["id"]}"]').click()
            dialog = page.locator("#detail[open]")
            self.assertEqual(dialog.locator("h2").inner_text(), v["title"])
            self.assertEqual(dialog.locator("iframe").get_attribute("src"),
                             f'https://www.youtube-nocookie.com/embed/{v["id"]}')
            times = sorted(i["seconds"] for i in self.items if i["video"] == v["id"] and i["seconds"] is not None)
            hrefs = dialog.locator(".chapter .external").evaluate_all("links => links.map(a => a.href)")
            self.assertEqual(hrefs, [f'https://www.youtube.com/watch?v={v["id"]}&t={t}s' for t in times])
            self.assertEqual(dialog.locator(".detailslinks a").evaluate_all("links => links.map(a => a.getAttribute('href'))"),
                             page.evaluate("rs => rs.map(r => new URL(r.url).href)", v["references"]))
            for ref in v["references"]:
                self.assertIn(urlsplit(ref["url"]).scheme, ("http", "https"))
            for description in v["descriptions"]:
                self.assertIn(description.strip(), dialog.text_content())
            page.keyboard.press("Escape")
            page.locator("#detail iframe").wait_for(state="detached")

    def test_fragment_player(self):
        page = self.page
        page.goto(self.url+"#source=Mu3WB5fEOSk")
        button = page.locator('.primary[data-open="v142-t000568"]')
        item = next(i for i in self.items if i["id"] == button.get_attribute("data-open"))
        self.assertGreater(item["seconds"], 0)
        button.click()
        dialog = page.get_by_role("dialog", name=item["title"], exact=True)
        self.assertEqual(dialog.locator("iframe").get_attribute("src"),
                         f'https://www.youtube-nocookie.com/embed/{item["video"]}?start={item["seconds"]}')
        self.assertEqual(dialog.locator("a.primary").get_attribute("href"),
                         f'https://www.youtube.com/watch?v={item["video"]}&t={item["seconds"]}s')
        for link in dialog.locator('a[target="_blank"]').all():
            self.assertIn("noopener", link.get_attribute("rel").split())
        dialog.locator("#close").click()
        dialog.wait_for(state="hidden")

    def test_favorite_controls_and_undo(self):
        p = self.page
        ids = p.locator("[data-bookmark]").evaluate_all("bs=>bs.slice(0,3).map(b=>b.dataset.bookmark)")
        p.evaluate("ids=>localStorage.setItem('rama-favorites',JSON.stringify(ids))", ids)
        p.goto(self.url+"#saved=1")
        p.reload()
        for width in (390,768,1280):
            p.set_viewport_size({"width":width,"height":844})
            for layout in ("grid","text","list"):
                p.locator(f'[data-layout="{layout}"]:is(button)').click()
                button = p.locator(f'[data-bookmark="{ids[0]}"]')
                expect(button).to_have_attribute("aria-label","Убрать из избранного")
                self.assertGreaterEqual(button.bounding_box()["height"],44)
                self.assertTrue(button.evaluate("b=>b.scrollWidth<=b.clientWidth"))
                before = p.url
                button.click()
                expect(button).to_have_count(0)
                expect(p.locator("#savedCount")).to_have_text("(2)")
                expect(p.locator("#favoriteMessage")).to_have_text("Материал удалён из избранного")
                p.locator("#undoFavorite").click()
                expect(button).to_have_attribute("aria-label","Убрать из избранного")
                expect(p.locator("#savedCount")).to_have_text("(3)")
                self.assertEqual(p.url,before)
                self.assertEqual(set(ids),set(p.evaluate("JSON.parse(localStorage.getItem('rama-favorites'))")))
        p.goto(self.url+"#mode=videos")
        button = p.locator("[data-bookmark]").first
        button.click(click_count=2)
        expect(button).to_have_attribute("aria-label","Добавить в избранное")
        context = self.browser.new_context()
        self.addCleanup(context.close)
        first, other = context.new_page(), context.new_page()
        first.goto(p.url)
        other.goto(p.url)
        first.locator("[data-bookmark]").first.click()
        expect(other.locator("[data-bookmark]").first).to_have_attribute("aria-label","Убрать из избранного")
        other.close()

    def test_saved_list_scroll_on_removal(self):
        p = self.page
        ids = [item["id"] for item in self.items[:60]]
        p.evaluate("ids=>localStorage.setItem('rama-favorites',JSON.stringify(ids))",ids)
        p.goto(self.url+"#saved=1")
        p.reload()
        button = p.locator("[data-bookmark]").nth(10)
        button.evaluate("b=>b.scrollIntoView({block:'center'})")
        button.evaluate("b=>b.addEventListener('click',()=>window.beforeRemoval=scrollY,{once:true})")
        button.click()
        self.assertEqual(p.evaluate("scrollY"),p.evaluate("window.beforeRemoval"))

    def test_header_navigation_and_focus(self):
        p = self.page
        for theme in ("dark","light"):
            p.evaluate("v=>localStorage.setItem('rama-theme',v)",theme)
            for width in (320,360,390,430,768,1024,1280,1440,1920):
                with self.subTest(theme=theme,width=width):
                    p.set_viewport_size({"width":width,"height":900})
                    p.goto(self.url+"#cat=guru")
                    p.reload()
                    heading = p.locator("#heading")
                    expect(heading).to_be_focused()
                    offset = p.evaluate("document.querySelector('header').offsetHeight")
                    self.assertAlmostEqual(p.locator("#topicPath").bounding_box()["y"], offset+8, delta=2)
                    expect(heading).to_have_css("outline-style","none")
                    expect(p.locator("#topicPath")).to_be_in_viewport()
                    self.assertEqual(p.evaluate("document.documentElement.scrollWidth"),width)
                    p.keyboard.press("Tab")
                    expect(p.locator("#shareTopic")).to_be_focused()
                    self.assertNotEqual(p.locator(":focus").evaluate("el=>getComputedStyle(el).outlineStyle"),"none")
                    p.keyboard.press("Shift+Tab")
                    for link in (("#home" if width<1024 else "#allVideos"),"#allFragments"):
                        button = p.locator(link)
                        expect(button).to_be_in_viewport()
                        before = button.bounding_box()
                        self.assertGreaterEqual(min(before["height"],before["width"]),44)
                        button.hover()
                        expect(button).to_have_css("color","rgb(255, 207, 121)")
                        expect(button).to_have_css("background-color","rgba(0, 0, 0, 0)")
                        self.assertEqual(button.bounding_box(),before)
                    self.assertEqual(p.locator(".rama-brand").evaluate("a=>getComputedStyle(a,'::after').content"),"none")

    def test_mobile_fragment_navigation(self):
        p = self.browser.new_page(is_mobile=True,has_touch=True,device_scale_factor=3,viewport={"width":390,"height":844})
        self.addCleanup(p.context.close)
        origin = urlsplit(self.url).netloc
        p.route("**/*", lambda r:r.continue_() if urlsplit(r.request.url).netloc==origin else r.abort())
        for route in ("#cat=guru&mode=videos&sort=old","#person=radha-vrindavana","#section=war","#q=Кришна"):
            p.goto(self.url+route)
            p.reload()
            expect(p.locator("#heading")).to_have_css("outline-style","none")
            p.locator("#allFragments").tap()
            expect(p.locator("#allFragments")).to_have_attribute("aria-current","page")
            expect(p.locator("#fragments")).to_have_attribute("aria-pressed","true")
            self.assertEqual(p.url,self.url+"#kind=fragment")
            self.assertEqual(p.locator("#search").input_value(),"")
            self.assertEqual(p.locator("#activeFilters button").count(),0)
            self.assertEqual(p.locator("#stats a").nth(1).get_attribute("href"),"#kind=fragment")
            rows = [i for i in self.items if i["type"]=="fragment"]
            total = p.locator("#count").inner_text().replace("\xa0","")
            self.assertIn(str(len(rows)),total)
            self.assertIn(f"{len({i['video'] for i in rows})} видео",total)
            p.locator("#layouts [data-layout=text]").tap()
            self.header_item(p,"#allVideos").tap()
            expect(p.locator("#allVideos")).to_have_attribute("aria-current","page")
            p.go_back()
            expect(p.locator("#results")).to_have_attribute("data-layout","text")
            p.locator("#stats a").nth(1).tap()
            expect(p.locator("#heading")).to_be_in_viewport()
            p.locator("#mobileHome").tap()
            self.assertEqual(p.url,self.url)
            expect(p.locator("#allFragments")).not_to_have_attribute("aria-current","page")

        for width,height in ((844,390),(390,844)):
            p.set_viewport_size({"width":width,"height":height})
            p.locator("#indexMenu summary").tap()
            for href in ("videos/","topics/"):
                expect(p.locator(f'#indexMenu a[href="{href}"]')).to_be_in_viewport()
            self.assertEqual(p.evaluate("document.documentElement.scrollWidth"),width)
            p.locator("#indexMenu [data-theme]").tap()
            self.assertFalse(p.locator("#indexMenu").evaluate("menu=>menu.open"))

    def test_filters_and_storage(self):
        p = self.page
        p.locator('#quick a[href="#cat=war-seminar"]').click()
        p.go_back()
        self.assertEqual(self.count(), 2094)
        p.go_forward()
        self.assertLess(self.count(), 2094)
        p.locator("#clearFilters").click()
        self.assertEqual(self.count(), 2094)
        self.assertEqual(p.locator("#kind option").evaluate_all("opts => opts.map(o=>o.value)"), ["fragment","video"])
        p.locator("#kind").select_option("fragment")
        for order in ("old", "new"):
            p.locator("#sort").select_option(order)
            dates = p.locator(".result .meta").all_text_contents()
            dates = [re.search(r"\d{4}-\d{2}-\d{2}$", s)[0] for s in dates]
            self.assertEqual(dates, sorted(dates, reverse=order == "new"))
        p.locator("#search").fill("Карма")
        p.locator("#search").press("Enter")
        self.assertEqual(self.count(), 113)
        self.assertGreater(p.locator("mark").count(), 0)
        for query in ('"духовная жизнь"', 'карма дхарма', 'нетсовпаденийxyz'):
            p.locator("#search").fill(query)
            p.locator("#search").press("Enter")
            terms = query.strip('"').lower().split() if '"' not in query else [query.strip('"')]
            names = {c["id"]: c["name"] for c in self.db["categories"]}
            expected = 0
            for i in self.items:
                text = " ".join([i["title"], *(names[c] for c in i["cats"]), *i["keywords"]]).lower().replace("ё", "е")
                expected += i["type"] == "fragment" and all(term in text for term in terms)
            self.assertEqual(self.count(), expected)
        p.locator("#reset").click()
        p.locator("#search").fill("Карма")
        p.locator("#search").press("Enter")
        narrow = self.count()
        p.locator("#scope").select_option("context")
        self.assertGreater(self.count(), narrow)
        bookmark = p.locator("[data-bookmark]").first
        key = bookmark.get_attribute("data-bookmark")
        bookmark.click()
        self.header_item(p,"#theme").click()
        p.locator("#saved").click()
        p.reload()
        self.assertEqual(self.count(), 1)
        self.assertEqual(p.locator("[data-bookmark]").get_attribute("data-bookmark"), key)
        self.assertTrue(p.locator("body.light").count())
        p.locator("[data-bookmark]").click()
        self.assertEqual(self.count(), 0)
        p.evaluate("location.hash='mode=videos&sort=old'")
        p.wait_for_function("document.querySelector('#videos').classList.contains('active')")
        self.assertEqual(self.count(), 147)

    def test_layout_and_metadata(self):
        p = self.page
        self.assertEqual(p.locator("html").get_attribute("lang"), "ru")
        self.assertIn("Центр изучения варнашрамы «Рама»", p.title())
        self.assertTrue(p.locator("meta[name=description]").get_attribute("content"))
        self.assertEqual(p.locator("link[rel=canonical]").get_attribute("href"), "https://liubomirt-dharma.github.io/rama-db/")
        for width,height in ((320,568),(360,800),(375,812),(390,844),(412,915),(430,932),(768,1024),(820,1180),(1024,768),(1180,820),(1366,768),(1440,900),(1920,1080)):
            p.set_viewport_size({"width": width, "height": height})
            self.assertLessEqual(p.evaluate("document.documentElement.scrollWidth"), width)
            brand = p.get_by_role("link", name="Центр изучения варнашрамы «Рама» · Библиотека видео")
            expect(brand).to_be_visible()
            self.assertEqual(brand.get_attribute("href"), "./")
            self.assertEqual(brand.bounding_box()["x"], 0)
            title = brand.locator(".rama-title").bounding_box()
            self.assertLessEqual(title["y"] + title["height"], brand.bounding_box()["y"] + brand.bounding_box()["height"])
            if width <= 850:
                button = p.locator("#mobileCategories")
                button.click()
                war = p.locator('[data-branch="section:war"]')
                if not war.evaluate("d=>d.open"):
                    war.locator(":scope > summary").click()
                p.locator('#categories [data-section-select="war"]').click()
                self.assertEqual(button.get_attribute("aria-expanded"), "false")

    def test_complete_video_filter(self):
        p = self.page
        all_ids = {v["id"] for v in self.db["videos"]}

        def ids():
            while p.locator("#more").is_visible():
                p.locator("#more").click()
            rows = p.locator(".record-info").evaluate_all("ds=>ds.map(d=>d.dataset.record)")
            self.assertEqual(len(rows), len(set(rows)))
            self.assertEqual(len(rows), self.count())
            return set(rows)

        for old_type in ("overview", "service"):
            p.goto(self.url + "#kind=" + old_type)
            expect(p.locator("#kind")).to_have_value("fragment")
            expect(p).to_have_url(self.url)
        p.locator("#kind").select_option("video")
        self.assertEqual(ids(), all_ids)
        war = p.locator('[data-branch="section:war"]')
        if not war.evaluate("d=>d.open"):
            war.locator(":scope > summary").click()
        p.locator("#categories [data-cat=mobilization]").click()
        expect(p.locator("#fragments")).to_have_class("active")
        p.locator("#videos").click()
        expect(p.locator("#videos")).to_have_class("active")
        expected = {i["video"] for i in self.items if "mobilization" in i["cats"]}
        self.assertEqual(ids(), expected)
        p.goto(self.url + "#cat=shelling&period=year&year=2025&city=Одесса")
        while p.locator("#more").is_visible():
            p.locator("#more").click()
        keys = p.locator("#results .primary").evaluate_all("bs=>bs.map(b=>b.dataset.open)")
        p.locator("#kind").select_option("video")
        # One separately classified whole release also matches this place and year.
        matching = {i["video"] for i in self.items if i["id"] in keys or i["id"] == "v086-full"}
        self.assertEqual(ids(), matching)
        expect(p.locator("#eventYear option:checked")).to_have_text(f"2025 ({len(matching)})")
        p.locator("#search").fill("xyz123")
        p.locator("#search").press("Enter")
        self.assertEqual(self.count(), 0)
        self.header_item(p,"#allVideos").click()
        expect(p.locator("#heading")).to_have_text("Все видео")
        self.assertEqual(ids(), all_ids)
        self.assertEqual(p.locator("#sort").input_value(), "new")
        self.assertEqual(p.locator("#search").input_value(), "")
        self.assertEqual(p.locator("#activeFilters button").count(), 0)
        self.assertIn("Все видео", p.title())
        dates = p.locator(".video-record .meta").all_text_contents()
        self.assertEqual(dates, sorted(dates, key=lambda d:d[:10], reverse=True))
        p.locator("#search").fill("дхарма")
        p.locator("#search").press("Enter")
        self.assertGreater(self.count(), 0)
        self.assertLess(self.count(), len(all_ids))
        p.reload()
        self.assertEqual(p.locator("#search").input_value(), "дхарма")

    def test_compact_video_row_alignment(self):
        p = self.page
        p.goto(self.url+"#mode=videos&sort=new")
        p.locator("button[data-layout=grid]").click()
        cards = p.locator(".video-record")
        # Exercise a five-line title while allowing the other rows to size independently.
        cards.first.locator("h3 a").evaluate("a=>a.textContent+=' '+a.textContent")
        def geometry():
            return cards.evaluate_all("""cs => cs.slice(0,8).map(c=>{
              const rect=c.getBoundingClientRect();
              return {y:rect.y,h:rect.height,tracks:[...c.children].map(e=>e.getBoundingClientRect().top-rect.top)};
            })""")
        for width in (360,390,430,768,1024,1280,1440,1920):
            with self.subTest(width=width):
                p.set_viewport_size({"width":width,"height":900})
                if width in (768,1440):
                    self.header_item(p,"#theme").click()
                p.evaluate("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                first,*others=geometry()
                neighbors=[c for c in others if c["y"]==first["y"]]
                if width >= 1280:
                    self.assertTrue(neighbors)
                if width <= 430:
                    self.assertFalse(neighbors)
                if neighbors:
                    for c in neighbors:
                        self.assertAlmostEqual(first["h"],c["h"],delta=1)
                        for a,b in zip(first["tracks"],c["tracks"]):
                            self.assertAlmostEqual(a,b,delta=1)
                else:
                    self.assertFalse(cards.first.evaluate("c=>c.style.gridTemplateRows"))
                button=cards.first.locator(".bookmark")
                box=button.bounding_box()
                button.click()
                self.assertAlmostEqual(box["width"],button.bounding_box()["width"],delta=.1)
                self.assertEqual(box["height"],button.bounding_box()["height"])
                self.assertGreaterEqual(box["height"],44)
                self.assertEqual(p.evaluate("document.documentElement.scrollWidth"),width)
                cards.first.locator(".record-info > summary").click()
                expect(cards.first.locator(".record-content")).to_be_visible()
                if neighbors:
                    self.assertAlmostEqual(geometry()[1]["h"],neighbors[0]["h"],delta=1)
                cards.first.locator(".collapse-record").click()
                expect(cards.first.locator(".record-content")).to_have_count(0)
                self.assertAlmostEqual(geometry()[0]["h"],first["h"],delta=1)

    def test_collapse_chapters_at_card_end(self):
        p = self.page
        p.goto(self.url+"#mode=videos&sort=new")
        p.emulate_media(reduced_motion="reduce")
        ids = p.locator(".record-info").evaluate_all("ds=>ds.map(d=>d.dataset.record)")
        videos = {v["id"]:v for v in self.db["videos"]}
        counts = {key:sum(i["video"]==key for i in self.items) for key in ids}
        long_id = max((key for key in ids if videos[key]["references"]),key=counts.get)
        short_id = min((key for key in ids if not videos[key]["references"]),key=counts.get)
        for width,height,layout in [(390,844,"list"),(768,1024,"text"),(1440,900,"grid")]:
            p.set_viewport_size({"width":width,"height":height})
            p.locator(f'button[data-layout="{layout}"]').click()
            if width==768:
                self.header_item(p,"#theme").click()
            record = p.locator(f'.record-info[data-record="{long_id}"]')
            other = p.locator(f'.record-info[data-record="{short_id}"]')
            card = record.locator("..")
            other.locator("summary").click()
            neighbor = card.locator("xpath=following-sibling::article[1]")
            size = neighbor.bounding_box()["height"]
            record.locator("summary").click()
            button = record.get_by_role("button",name="Свернуть")
            expect(button).to_be_visible()
            self.assertTrue(button.evaluate("b=>b===b.parentElement.lastElementChild"))
            self.assertGreaterEqual(button.bounding_box()["height"],44)
            if width < 1024:
                self.assertAlmostEqual(button.bounding_box()["width"],record.locator(".record-content").bounding_box()["width"],delta=1)
            else:
                self.assertAlmostEqual(neighbor.bounding_box()["height"],size,delta=1)
            button.scroll_into_view_if_needed()
            rail = p.locator("#categoryPanel").evaluate("p=>p.scrollTop")
            button.click()
            expect(record.locator(".record-content")).to_have_count(0)
            expect(record.locator("summary")).to_be_focused()
            expect(other.locator(".record-content")).to_be_visible()
            self.assertGreaterEqual(card.bounding_box()["y"],p.locator("header").bounding_box()["height"]-1)
            self.assertLess(card.bounding_box()["y"],height)
            self.assertEqual(rail,p.locator("#categoryPanel").evaluate("p=>p.scrollTop"))
            other.locator(".collapse-record").click()
            expect(other.locator(".record-content")).to_have_count(0)
            self.assertIn("sort=new",p.url)

            # A visible card start must stay in place on collapse.
            other.locator("summary").click()
            other.locator("..").evaluate("c=>window.scrollBy(0,c.getBoundingClientRect().top-180)")
            before = p.evaluate("scrollY")
            other.locator(".collapse-record").evaluate("b=>b.click()")
            expect(other.locator(".record-content")).to_have_count(0)
            self.assertEqual(before,p.evaluate("scrollY"))

    def test_lazy_video_disclosures(self):
        p = self.page
        self.header_item(p,"#allVideos").click()
        cards = p.locator(".video-record")
        first, second = cards.nth(0), cards.nth(1)
        self.assertEqual(p.locator(".record-content,.record-info[open]").count(), 0)
        first.locator(".record-info > summary").click()
        second.locator(".record-info > summary").click()
        expect(p.locator(".record-content")).to_have_count(2)
        video = first.locator(".record-info").get_attribute("data-record")
        items = [i for i in self.items if i["video"] == video]
        self.assertEqual(first.locator(".record-content .chapter").count(), len(items))
        src = next(v for v in self.db["videos"] if v["id"] == video)
        for d in src["descriptions"]:
            self.assertIn(d.strip(), first.inner_text())
        self.assertEqual(len(src["references"]), first.locator(".record-content a[target=_blank]").count())
        chapter = first.locator(".chapter").first
        target = chapter.locator(".time-link").get_attribute("href")
        expect(chapter.locator(".chapter-name")).to_have_attribute("href", target)
        chapter.locator(".chapter-name").click()
        self.assertEqual(p.url, self.url + target)
        p.go_back()
        expect(first.locator(".record-content")).to_be_visible()
        first.locator(".record-info > summary").click()
        expect(second.locator(".record-content")).to_be_visible()
        p.locator("#expandAll").click()
        expect(p.locator(".record-content")).to_have_count(24)
        p.locator("#more").click()
        expect(p.locator(".record-content")).to_have_count(48)
        p.locator("#collapseAll").click()
        expect(p.locator(".record-content")).to_have_count(0)
        first.locator(".record-info > summary").click()
        self.header_item(p,"#allVideos").click()
        expect(p.locator(".record-info[open]")).to_have_count(0)

    def test_touch_navigation_and_shortcuts(self):
        p = self.page
        for link in p.locator("#quick a:visible").all():
            href = link.get_attribute("href")
            link.click()
            if "directory" in href:
                expect(p.locator("#peopleDirectory")).to_be_visible()
                p.go_back()
            else:
                if href == "#cat=war-seminar":
                    expect(p.locator("#videos")).to_have_attribute("aria-pressed","true")
                else:
                    self.assertGreater(self.count(), 0)
                expect(link).to_have_attribute("aria-current", "page")
                self.assertIn(href[1:], p.url)
        p.set_viewport_size({"width": 375, "height": 812})
        p.locator("#mobileCategories").click()
        expect(p.locator("#topicDrawer")).to_be_visible()
        p.keyboard.press("Escape")
        expect(p.locator("#mobileCategories")).to_be_focused()
        p.locator("#mobileSearch").click()
        expect(p.locator("#search")).to_be_focused()
        self.header_item(p,"#allVideos").click()
        p.locator("#filterToggle").click()
        p.locator("#sort").select_option("old")
        p.locator("#mobileSaved").click()
        expect(p.locator("#heading")).to_have_text("Избранное")
        p.locator("#mobileHome").click()
        expect(p.locator("#heading")).to_have_text("Все видеофрагменты")
        p.locator("#filterToggle").click()
        expect(p.locator("#filterFields")).to_be_hidden()
        p.locator("#quick a[href='#cat=shelling']").click()
        expect(p.locator("#filterToggle")).to_have_text("Фильтры · 1")
        expect(p.locator("#heading")).to_be_in_viewport()

    def test_large_text_phone(self):
        p = self.page
        p.set_viewport_size({"width":320, "height":568})
        p.evaluate("""() => {
          const elements = [...document.body.querySelectorAll('*:not(script):not(style)')];
          const sizes = elements.map(el=>parseFloat(getComputedStyle(el).fontSize)*2);
          elements.forEach((el,i)=>el.style.fontSize=sizes[i]+'px');
        }""")
        self.assertEqual(p.evaluate("document.documentElement.scrollWidth"), 320)
        expect(p.locator("#indexMenu summary")).to_be_in_viewport()
        p.locator("#mobileCategories").click()
        expect(p.locator("#drawerClose")).to_be_focused()
        self.assertTrue(p.locator("#topicDrawer").evaluate("d=>d.scrollWidth<=d.clientWidth"))

    def test_phone_landscape_touch(self):
        context = self.browser.new_context(viewport={"width":932,"height":430}, is_mobile=True, has_touch=True)
        self.addCleanup(context.close)
        p = context.new_page()
        origin = urlsplit(self.url).netloc
        p.route("**/*", lambda r:r.continue_() if urlsplit(r.request.url).netloc == origin else r.abort())
        p.goto(self.url)
        p.locator("#mobileCategories").tap()
        war = p.locator('[data-branch="section:war"]')
        if not war.evaluate("d=>d.open"):
            war.locator(":scope > summary").click()
        p.locator("#categories [data-cat=shelling]").tap()
        expect(p.locator("#heading")).to_have_text("Обстрелы Украины")
        expect(p.locator("#topicDrawer")).to_be_hidden()
        expect(p.locator("#categoryPanel")).to_be_hidden()
        self.header_item(p,"#allVideos").tap()
        expect(p.locator("#results")).to_have_attribute("data-layout","list")
        self.assertEqual(p.evaluate("document.documentElement.scrollWidth"), 932)
