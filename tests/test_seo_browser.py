"""Exercise public /rama-db/ links with JS enabled and disabled."""
import os
import re
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import threading
import unittest
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


class ProjectPages(SimpleHTTPRequestHandler):
    def translate_path(self, path):
        if path.startswith("/rama-db/"):
            path = path[len("/rama-db"):]
        return super().translate_path(path)

    def log_message(self, *args):
        pass


class SeoBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(ProjectPages,directory=ROOT))
        cls.addClassCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.shutdown)
        cls.base = f"http://127.0.0.1:{server.server_port}/rama-db/"
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        browser=os.environ.get("RAMA_TEST_BROWSER","chromium")
        cls.phone=pw.devices["iPhone 13" if browser=="webkit" else "Pixel 7"]
        if browser=="msedge":
            cls.chromium=pw.chromium.launch(channel="msedge")
        elif browser=="chromium":
            cls.chromium=pw.chromium.launch(executable_path=shutil.which("chromium"))
        else:
            cls.chromium=getattr(pw,browser).launch()
        cls.addClassCleanup(cls.chromium.close)

    def new_page(self, **kwargs):
        context = self.chromium.new_context(**kwargs)
        self.addCleanup(context.close)
        page = context.new_page()
        context.route("https://**",lambda r:r.abort())
        errors = []
        page.on("pageerror",lambda e:errors.append(f"{page.url} {e}: {e.stack}"))
        self.addCleanup(self.assertEqual,errors,[])
        return page

    def test_hero_layout_and_resource(self):
        sizes = [(360, 800), (390, 844), (430, 932), (768, 1024),
                 (1024, 768), (1280, 800), (1920, 1080), (800, 360),
                 (844, 390), (932, 430)]
        for theme in ("light", "dark"):
            for width, height in sizes:
                with self.subTest(theme=theme, width=width, height=height):
                    page = self.new_page(viewport={"width":width, "height":height},
                                         has_touch=width <= 1024, device_scale_factor=2)
                    page.add_init_script(f"localStorage.setItem('rama-theme', '{theme}')")
                    failures = []
                    page.on("response", lambda r: failures.append(r.url)
                            if r.url.startswith(self.base) and r.status >= 400 else None)
                    page.goto(self.base)
                    hero = page.locator(".hero-art img")
                    hero.evaluate("(img) => img.decode()")
                    rect = hero.bounding_box()
                    self.assertAlmostEqual(rect["width"] / rect["height"], 1672/941, places=2)
                    self.assertLessEqual(rect["x"] + rect["width"], width + 1)
                    self.assertEqual(hero.evaluate("img => getComputedStyle(img).objectFit"), "contain")
                    self.assertEqual(page.locator("body").evaluate("b => b.classList.contains('light')"),
                                     theme == "light")
                    files = page.evaluate("""performance.getEntriesByType('resource')
                        .map(r => r.name).filter(n => n.includes('ukrainian-devotees-') && n.endsWith('.webp'))""")
                    self.assertEqual(files, [hero.evaluate("img => img.currentSrc")])
                    self.assertFalse(failures)
                    page.close()

    def test_sharing_links_and_timecode(self):
        p = self.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True,
                          permissions=["clipboard-read","clipboard-write"])
        p.goto(self.base+"#cat=shelling")
        p.locator("#shareTopic").click()
        dialog = p.locator(".share-dialog")
        expect(dialog.locator("input")).to_have_value(self.base+"topics/shelling/")
        p.keyboard.press("Escape")
        first = p.locator("#results .result:has(.stamp) .primary").first
        key = first.get_attribute("data-open")
        row = p.evaluate("id => RAMA_DB.items.find(i=>i.id===id)",key)
        first.click()
        p.locator("#detail button[data-share-url]").click()
        url = self.base+f'video/{row["video"]}/?t={row["seconds"]}'
        expect(dialog.locator("input")).to_have_value(url)
        for attr in ("facebook","telegram","whatsapp"):
            params = parse_qs(urlsplit(dialog.locator(f"[data-{attr}]").get_attribute("href")).query)
            self.assertTrue(any(url in v for vals in params.values() for v in vals))
        dialog.locator("[data-copy]").click()
        expect(dialog.get_by_role("status")).to_have_text("Ссылка скопирована")
        self.assertEqual(p.evaluate("navigator.clipboard.readText()"),url)
        self.assertTrue(p.goto(url).ok)
        p.reload()
        expect(p.locator("[data-current-chapter]")).to_have_text(row["title"])
        self.assertTrue(p.locator("iframe").get_attribute("src").endswith("?start="+str(row["seconds"])))
        expect(p.locator('[aria-current="time"]')).to_have_id(row["id"])
        p.locator("[data-current-share]").click()
        expect(dialog.locator("input")).to_have_value(url)
        p.keyboard.press("Escape")
        for width in (320,390,768,820,1366):
            p.set_viewport_size({"width":width,"height":850})
            self.assertLessEqual(p.evaluate("document.documentElement.scrollWidth"),width)

    def test_global_navigation_on_public_pages(self):
        p = self.new_page(viewport={"width":390,"height":760},has_touch=True,is_mobile=True,device_scale_factor=2)
        # The navigation scenario exercises the watch URL independently of YouTube playback.
        p.route("https://www.youtube-nocookie.com/embed/**",
                lambda route: route.fulfill(content_type="text/html",body="<title>Video player</title>"))
        routes = ("","#mode=videos&sort=new","#kind=fragment","#q=варна","#cat=guru",
                  "#cat=war-seminar","#directory=people","#person=priya-gauranga","#saved=1",
                  "videos/","topics/","sections/war/","topics/gita/","seminars/war-seminar/",
                  "video/Mu3WB5fEOSk/","video/Mu3WB5fEOSk/?t=568","404.html")
        for route in routes:
            with self.subTest(route=route):
                p.goto(self.base+route)
                p.evaluate("scrollTo({top:900,behavior:'instant'})")
                toggle = p.locator("#globalMenuToggle")
                expect(toggle).to_be_in_viewport()
                box=toggle.bounding_box()
                self.assertGreaterEqual(min(box["width"],box["height"]),44)
                header=p.locator("header").bounding_box()
                toggle.tap()
                expect(toggle).to_have_attribute("aria-expanded","true")
                self.assertEqual(header,p.locator("header").bounding_box())
                links=p.locator("#globalMenuPanel a:not(.quote-link):visible")
                self.assertEqual(links.all_text_contents(),["Каталог","Все видео","Все видеофрагменты","Личности",
                                  "Хронологический указатель","Тематический указатель","Избранное"])
                self.assertEqual(links.evaluate_all("links=>links.map(a=>a.href)"),
                                 [self.base+r for r in ("","#mode=videos&sort=new","#kind=fragment","#directory=people",
                                                        "videos/","topics/","#saved=1")])
                p.keyboard.press("Escape")
                expect(toggle).to_be_focused()
                expect(toggle).to_have_attribute("aria-expanded","false")
        watch = self.base+"video/Mu3WB5fEOSk/?t=568"
        p.goto(watch)
        expect(p.locator("iframe.watch-player")).to_have_attribute("src",re.compile("start=568"))
        p.evaluate("scrollTo({top:700,behavior:'instant'})")
        y=p.evaluate("scrollY")
        p.locator("#globalMenuToggle").tap()
        p.locator("#globalMenuPanel [data-directory]").tap()
        expect(p.locator("#peopleTitle")).to_be_visible()
        p.locator("[data-close-directory]").first.tap()
        expect(p).to_have_url(watch)
        p.wait_for_function("y=>Math.abs(scrollY-y)<=2",arg=y)
        p.locator("#globalMenuToggle").tap()
        p.locator("#globalMenuPanel [data-theme]").tap()
        expect(p.locator("html")).to_have_class(re.compile("light"))
        expect(p.locator("#globalMenuToggle")).to_have_attribute("aria-expanded","false")

    def test_bot_navigation_without_javascript(self):
        p = self.new_page(java_script_enabled=False)
        p.goto(self.base)
        p.locator("footer").get_by_role("link",name="Тематический указатель",exact=True).click()
        war = p.locator("#themeIndex section").filter(has=p.get_by_role("heading",name="Война в Украине и общество",exact=True))
        expect(war.get_by_role("link",name="Семинар о войне в Украине")).to_have_count(0)
        p.get_by_role("link",name="Семинар о войне в Украине",exact=True).click()
        expect(p.locator("h1")).to_have_text("Семинар о войне в Украине")
        p.locator("main h2 a").first.click()
        expect(p.locator("iframe.watch-player")).to_have_count(1)
        self.assertTrue(p.reload().ok)
        self.assertIn("/rama-db/video/",p.url)
        self.assertEqual(p.goto(self.base+"missing-route/").status,404)

    def test_mobile_native_share(self):
        p = self.new_page()
        p.add_init_script("navigator.share = async data => {window.shared = data}")
        p.goto(self.base+"topics/gita/")
        p.locator("button[data-share-url]").first.click()
        p.locator("[data-native]").click()
        self.assertEqual(p.evaluate("window.shared.url"),self.base+"topics/gita/")

    def test_compact_indexes_and_navigation(self):
        p = self.new_page(viewport={"width":1440,"height":900})
        p.goto(self.base)
        expect(p.locator("#indexMenu")).to_be_hidden()
        link=p.locator('.header-secondary a[href="videos/"]')
        link.focus()
        p.keyboard.press("Enter")
        releases = p.locator(".release-list li:visible")
        expect(releases).to_have_count(147)
        p.locator("#indexYear").select_option("2027")
        expect(releases).to_have_count(1)
        expect(releases.locator("a")).to_have_text("Обзор всех выпусков и главных тем за 2026 год")
        p.locator("#indexYear").select_option("2025")
        expect(releases).to_have_count(59)
        p.locator("#indexOrder").select_option("old")
        dates = releases.locator("time").evaluate_all("els=>els.map(e=>e.dateTime)")
        self.assertEqual(dates,sorted(dates))
        title = releases.last.locator("a").inner_text()
        p.locator("#indexQuery").fill(title)
        expect(releases.last.locator("a")).to_have_text(title)
        p.locator("#indexQuery").fill("Нет такого выпуска 12345")
        expect(releases).to_have_count(0)
        p.goto(self.base+"topics/")
        p.locator("#indexQuery").fill("Кшатрии и подварны")
        topics = p.locator("[data-topic]:visible > div a")
        self.assertIn("Варны и подварны",topics.all_text_contents())
        self.assertIn("Кшатрии и подварны кшатриев",topics.all_text_contents())
        topics.last.click()
        p.get_by_role("link",name="Открыть тему в каталоге").click()
        expect(p.locator("#heading")).to_have_text("Кшатрии и подварны кшатриев")
        p.set_viewport_size({"width":390,"height":844})
        p.locator("#mobileCategories").click()
        p.locator(".drawer-indexes a").first.click()
        expect(p.locator("h1")).to_have_text("Хронологический указатель видео")

    def test_shortcut_capacity_and_quotes(self):
        p=self.new_page()
        p.goto(self.base)
        name="Цитаты Шрилы Прабхупады о войне и дхарме"
        docs="https://docs.google.com/document/d/1vngO7l3ncHoQoQ11piaPDWIt6X3z3jQE9A6Z3QSBgzc/"
        counts={}
        for width in (320,360,375,390,430,480,768,1024,1280,1440,1920,2560):
            with self.subTest(width=width):
                p.set_viewport_size({"width":width,"height":850})
                p.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                rows,count,last_id,extra_rows=p.locator("#quick").evaluate("""q=>{
                  const visible=()=>[...q.children].filter(x=>x.offsetWidth);
                  const lines=()=>new Set(visible().map(x=>x.offsetTop)).size;
                  const before=[lines(),visible().length,visible().at(-1).id];
                  const next=q.querySelector('a[hidden]');
                  if (next) next.hidden=false;
                  const extra=lines();
                  if (next) next.hidden=true;
                  return [...before,next?extra:null];
                }""")
                limit=3 if width<1024 else 2
                self.assertLessEqual(rows,limit)
                if extra_rows: self.assertGreater(extra_rows,limit)
                self.assertEqual(last_id,"allTopics")
                counts[width]=count
                link=p.locator(("#homeQuotes" if width<1024 else ".header-secondary")+" .quote-link")
                expect(link).to_have_accessible_name(name)
                expect(link).to_have_attribute("href",docs)
                expect(link).to_have_attribute("rel","noopener noreferrer")
                if width<1024:
                    self.assertGreaterEqual(link.bounding_box()["height"],44)
                    self.assertEqual(p.locator("#topicStrip, #currentTopic, #globalMenuPanel .quote-link").count(),0)
                self.assertEqual(p.evaluate("document.documentElement.scrollWidth"),width)
        self.assertLess(counts[320],counts[430])
        self.assertLess(counts[1024],counts[1440])
        p.context.route(docs,lambda route:route.fulfill(content_type="text/html",body="<title>Документ</title>"))
        original=p.url
        with p.expect_popup() as opened:
            p.locator(".header-secondary .quote-link").click()
        expect(opened.value).to_have_url(docs)
        self.assertIsNone(opened.value.evaluate("window.opener"))
        expect(p).to_have_url(original)

    def test_mobile_home_quote_follows_view_and_scroll(self):
        p=self.new_page(**self.phone)
        p.goto(self.base)
        link=p.locator("#homeQuotes a")
        for width in (320,360,375,390,430,480,768,932,1024):
            p.set_viewport_size({"width":width,"height":844})
            expect(p.locator("#topicStrip, #globalMenuPanel .quote-link")).to_have_count(0)
            if width==1024:
                expect(link).to_be_hidden()
                expect(p.locator(".header-secondary .quote-link")).to_be_visible()
                continue
            p.evaluate("scrollTo({top:0,behavior:'instant'})")
            expect(link).to_be_in_viewport()
            self.assertGreaterEqual(link.bounding_box()["y"],p.locator("header").bounding_box()["height"]-1)
            self.assertLess(link.bounding_box()["y"],p.locator(".hero").bounding_box()["y"])
            p.evaluate("scrollTo({top:900,behavior:'instant'})")
            expect(link).not_to_be_in_viewport()
            p.locator("#mobileCategories").tap()
            expect(p.locator("#topicDrawer")).to_be_visible()
            p.locator("#drawerClose").tap()
        p.set_viewport_size({"width":390,"height":844})
        for route in ("#kind=fragment","#mode=videos","#cat=guru","#section=war","#q=дхарма",
                      "#saved=1","#directory=people","#source=Mu3WB5fEOSk","videos/","topics/",
                      "topics/guru/","video/Mu3WB5fEOSk/","video/Mu3WB5fEOSk/?t=0"):
            p.goto(self.base+route)
            expect(p.locator(".quote-link:visible")).to_have_count(0)
        p.goto(self.base+"#kind=fragment")
        p.locator("#mobileHome").tap()
        expect(link).to_be_in_viewport()
        p.set_viewport_size({"width":844,"height":390})
        expect(p.locator("#mobileCategories")).to_be_in_viewport()

    def test_masthead_consistency(self):
        from header_consistency import compare
        for theme in ("dark","light"):
            p=self.new_page()
            # Seed the library origin once. Init scripts also run in the blocked YouTube iframe.
            p.goto(self.base)
            p.evaluate("""theme => {
                localStorage.setItem('rama-theme', theme);
                localStorage.setItem('rama-favorites', JSON.stringify(['video:Mu3WB5fEOSk']));
            }""", theme)
            compare(p,self.base)
            self.assertEqual(p.locator("html").evaluate("e => e.classList.contains('light')"), theme == "light")
            expect(p.locator("#savedCount")).to_have_text("(1)")
            p.close()

    def test_motion_diagnostics_and_restore(self):
        page=self.new_page(viewport={"width":1440,"height":850})
        path=self.base+"video/Mu3WB5fEOSk/?t=0"
        page.goto(path)
        self.assertEqual(page.locator(".motion-diagnostics").count(),0)
        page.goto(path+"&debugMotion=1")
        panel=page.locator(".motion-diagnostics")
        expect(panel).to_be_visible()
        panel.get_by_role("button",name="Запустить анимацию").click()
        brand=page.locator(".rama-brand")
        self.assertEqual(brand.evaluate("e=>e.getAnimations({subtree:true}).length"),5)
        panel.get_by_role("button",name="Остановить анимацию").click()
        self.assertEqual(brand.evaluate("e=>e.getAnimations({subtree:true}).length"),0)
        panel.get_by_role("button",name="По наведению").click()
        page.locator(".rama-art").hover()
        page.evaluate("window.dispatchEvent(new Event('blur'));window.dispatchEvent(new Event('focus'))")
        page.wait_for_timeout(850)
        self.assertEqual(brand.evaluate("e=>e.getAnimations({subtree:true}).length"),5)
        page.reload()
        page.wait_for_function("document.querySelector('.rama-brand').getAnimations({subtree:true}).length===5")
        # Real in-site navigation retains the referrer and keeps the physical mouse stationary.
        page.locator('.header-secondary a[href$="topics/"]').focus()
        page.keyboard.press("Enter")
        page.wait_for_url(self.base+"topics/")
        page.go_back()
        page.wait_for_function("document.querySelector('.rama-brand').getAnimations({subtree:true}).length===5")
        page.emulate_media(reduced_motion="reduce")
        panel.get_by_role("button",name="Запустить анимацию").click()
        expect(panel.locator("output")).to_contain_text("уменьшение движения")
        self.assertEqual(brand.evaluate("e=>e.getAnimations({subtree:true}).length"),0)

    def test_brand_motion_preferences(self):
        p=self.new_page(reduced_motion="no-preference",viewport={"width":1440,"height":850})
        p.goto(self.base)
        p.bring_to_front()
        art=p.locator(".rama-brand")
        nav=p.locator("#home").bounding_box()
        art.hover()
        p.wait_for_function("document.querySelector('.rama-title').getAnimations().some(a=>a.effect.getTiming().iterations===Infinity)")
        self.assertEqual(art.evaluate("b=>b.getAnimations({subtree:true}).filter(a=>a.effect.getTiming().iterations===Infinity).length"),5)
        self.assertEqual(p.locator(".rama-art").evaluate("b=>getComputedStyle(b).transform"),"none")
        self.assertEqual(p.locator("#home").bounding_box(),nav)
        p.locator("#home").hover()
        p.wait_for_function("!document.querySelector('.rama-brand').getAnimations({subtree:true}).length")
        p.emulate_media(reduced_motion="reduce")
        art.hover()
        self.assertEqual(art.evaluate("b=>b.getAnimations({subtree:true}).length"),0)

    def test_brand_moves_connected_pose_and_protects_face_and_costume(self):
        from io import BytesIO
        from PIL import Image, ImageChops
        p=self.new_page(viewport={"width":1920,"height":850},device_scale_factor=3)
        p.goto(self.base)
        p.bring_to_front()
        art=p.locator(".rama-art")
        before=Image.open(BytesIO(art.screenshot())).convert("RGB")
        art.hover()
        p.wait_for_function("document.querySelector('.crown-rays').getAnimations().some(a=>a.effect.getTiming().iterations===Infinity)")
        art.evaluate("""b=>{for(const a of b.getAnimations({subtree:true})){
          a.pause();a.currentTime=a.effect.getTiming().duration/2}}""")
        after=Image.open(BytesIO(art.screenshot())).convert("RGB")
        delta=ImageChops.difference(before,after)
        self.assertIsNotNone(delta.getbbox())
        from watch_brand_motion import MOVING, STILL, differences
        size=before.size
        boxes={name:tuple(round(v*size[i%2]) for i,v in enumerate(box))
               for name,box in {**MOVING,**STILL}.items()}
        changed=differences(before,after,boxes)
        for name in MOVING:
            self.assertGreater(changed[name],10,name)
        for name in STILL:
            self.assertEqual(changed[name],0,name)

    def test_visible_brand_motion(self):
        from io import BytesIO
        from PIL import Image
        from watch_brand_motion import MOVING, STILL, differences, rectangle
        page=self.new_page(reduced_motion="no-preference",viewport={"width":1440,"height":850})
        page.goto(self.base)
        page.bring_to_front()
        brand=page.locator(".rama-brand")
        art=page.locator(".rama-art")
        title=page.locator(".rama-title")
        for width in (1024,1280,1440,1920,2560):
            with self.subTest(width=width):
                page.set_viewport_size({"width":width,"height":850})
                page.mouse.move(width-10,400)
                page.wait_for_function("!document.querySelector('.rama-brand').getAnimations({subtree:true}).length")
                nav=page.locator(".headerinner nav").bounding_box()
                header=page.locator(".headerinner").bounding_box()
                origin=brand.bounding_box()
                box=art.bounding_box()
                letters=title.bounding_box()
                areas={name:rectangle(box,area) for name,area in {**MOVING,**STILL}.items()}
                areas["title"]=rectangle(letters,(0,-.06,1,1))
                areas={k:tuple(v-round(origin["x" if i%2==0 else "y"]) for i,v in enumerate(r))
                       for k,r in areas.items()}
                def pixels():
                    return Image.open(BytesIO(brand.screenshot())).convert("RGB")
                before=pixels()
                art.hover(position={"x":8,"y":12})
                page.wait_for_timeout(1300)
                first=differences(before,pixels(),areas)
                after_title=title.bounding_box()
                self.assertLess(after_title["y"],letters["y"]-.5)
                for name in (*MOVING,"title"):
                    self.assertGreater(first[name],8,name)
                for name in STILL:
                    self.assertEqual(first[name],0,name)
                self.assertEqual(nav,page.locator(".headerinner nav").bounding_box())
                self.assertEqual(header,page.locator(".headerinner").bounding_box())
                page.mouse.move(letters["x"]+10,letters["y"]+10)
                self.assertTrue(brand.evaluate("b=>b.getAnimations({subtree:true}).every(a=>a.currentTime>1000)"))
                page.mouse.move(width-10,400)
                page.wait_for_function("!document.querySelector('.rama-brand').getAnimations({subtree:true}).length")
                self.assertFalse(any(differences(before,pixels(),areas).values()))

    def test_brand_touch_and_reentry(self):
        page=self.new_page(has_touch=True,viewport={"width":1280,"height":800})
        page.goto(self.base)
        page.bring_to_front()
        brand=page.locator(".rama-brand")
        title=page.locator(".rama-title")
        brand.evaluate("b=>b.addEventListener('click',e=>e.preventDefault(),{once:true})")
        brand.tap()
        self.assertFalse(brand.evaluate("b=>b.getAnimations({subtree:true}).length"))
        page.mouse.move(700,350)
        title.hover()
        page.wait_for_timeout(1400)
        page.mouse.move(700,350)
        page.wait_for_timeout(140)
        letters=title.bounding_box()
        pos=letters["y"]
        page.mouse.move(letters["x"]+10,pos+10)
        self.assertAlmostEqual(title.bounding_box()["y"],pos,delta=.55)
        self.assertEqual(brand.evaluate("b=>b.getAnimations({subtree:true}).filter(a=>a.effect.getTiming().iterations===Infinity).length"),5)
        page.emulate_media(reduced_motion="reduce")
        page.wait_for_function("!document.querySelector('.rama-brand').getAnimations({subtree:true}).length")

    def test_mobile_bottom_bar_and_statistics(self):
        p=self.new_page(viewport={"width":320,"height":740},has_touch=True,is_mobile=True)
        p.goto(self.base)
        bar=p.locator(".bottom-bar")
        for theme in ("dark","light"):
            p.evaluate("v=>document.body.classList.toggle('light',v==='light')",theme)
            expect(bar).to_have_css("opacity","1")
            bg=bar.evaluate("b=>getComputedStyle(b).backgroundColor")
            self.assertTrue(bg.endswith("0.5)" if theme=="light" else "0.48)"),bg)
            self.assertEqual(bar.evaluate("b=>getComputedStyle(b).backdropFilter"),"blur(5px)")
            for button in bar.get_by_role("button").all():
                rect=button.bounding_box()
                self.assertGreaterEqual(min(rect["width"],rect["height"]),44)
            self.assertIn("247, 245, 237" if theme=="light" else "17, 27, 30",bg)
            stat=p.locator("#stats .stat").nth(1)
            number=stat.locator("strong").bounding_box()
            label=stat.locator("span").bounding_box()
            self.assertLessEqual(number["y"]+number["height"],label["y"])
            self.assertLessEqual(label["height"],20)
        p.locator("#mobileSearch").tap()
        p.evaluate("""()=>{Object.defineProperty(visualViewport,'height',{value:400,configurable:true});
          visualViewport.dispatchEvent(new Event('resize'))}""")
        expect(bar).to_be_hidden()
        p.evaluate("""()=>{delete visualViewport.height;visualViewport.dispatchEvent(new Event('resize'))}""")
        expect(bar).to_be_visible()
        p.locator("#search").blur()
        # Offscreen cards get their real heights during the scroll. Continue to
        # the current end, as a visitor would, and check the link clears the bar.
        p.wait_for_function("""()=>{
          scrollTo({top:document.documentElement.scrollHeight,behavior:'instant'});
          const last=[...document.querySelectorAll('footer a')].at(-1).getBoundingClientRect();
          return last.top>=0 && last.bottom<=document.querySelector('.bottom-bar').getBoundingClientRect().top+1;
        }""")

    def test_watch_favorite_tracks_selected_record(self):
        p=self.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
        p.route("https://www.youtube-nocookie.com/embed/**",lambda r:r.fulfill(content_type="text/html",body="<title>Player</title>"))
        url=self.base+"video/UWnHGLpapCw/"
        full="video:UWnHGLpapCw"
        p.goto(url)
        star=p.locator(".watch-heading-actions .bookmark")
        expect(star).to_have_attribute("data-bookmark",full)
        star.click()
        expect(star).to_have_attribute("aria-pressed","true")
        star.click()
        expect(star).to_have_attribute("aria-pressed","false")
        star.click()
        external="https://share.example/video"
        p.route(external,lambda r:r.fulfill(content_type="text/html",body=f'<a href="{url}?t=0">Видео</a>'))
        p.goto(external)
        p.locator("a").click()
        zero=p.locator("li[data-seconds='0']")
        zero_id=zero.get_attribute("id")
        expect(star).to_have_attribute("data-bookmark",zero_id)
        expect(star).to_have_attribute("aria-pressed","false")
        frame=p.locator(".watch-player").element_handle()
        before=p.evaluate("scrollY")
        star.click()
        expect(zero.locator(".bookmark")).to_have_attribute("aria-pressed","true")
        self.assertEqual(p.url,url+"?t=0")
        self.assertEqual(p.evaluate("scrollY"),before)
        self.assertTrue(frame.evaluate("f=>f.isConnected"))
        self.assertFalse(p.locator(".watch-topics").evaluate("d=>d.open"))
        self.assertCountEqual(p.evaluate("JSON.parse(localStorage.getItem('rama-favorites'))"),[full,zero_id])
        other=p.locator("li[data-seconds]").nth(1)
        other.locator(".chapter-name").click()
        expect(star).to_have_attribute("data-bookmark",other.get_attribute("id"))
        expect(star).to_have_attribute("aria-pressed","false")
        other.locator(".bookmark").click()
        expect(star).to_have_attribute("aria-pressed","true")
        p.go_back()
        expect(star).to_have_attribute("data-bookmark",zero_id)
        p.reload()
        expect(star).to_have_attribute("title","Убрать из избранного")
        star.click()
        expect(zero.locator(".bookmark")).to_have_attribute("aria-pressed","false")
        p.goto(self.base+"#saved=1")
        expect(p.locator(f'#results [data-bookmark="{full}"]')).to_have_attribute("aria-pressed","true")
        expect(p.locator(f'#results [data-bookmark="{zero_id}"]')).to_have_count(0)

    def test_legacy_release_favorite_across_indexes(self):
        p=self.new_page()
        p.goto(self.base)
        old="v034-full"
        full="video:RTSPlkOi8Hw"
        keep="v003-t000000"
        p.evaluate("ids=>localStorage.setItem('rama-favorites',JSON.stringify(ids))",[old,keep])
        p.goto(self.base+"video/RTSPlkOi8Hw/#"+old)
        star=p.locator(".watch-heading-actions .bookmark")
        expect(star).to_have_attribute("data-bookmark",full)
        expect(star).to_have_attribute("aria-pressed","true")
        expect(p.locator("li .bookmark")).to_have_attribute("aria-pressed","true")
        p.goto(self.base+"#saved=1")
        expect(p.locator(f'#results [data-bookmark="{full}"]')).to_have_count(1)
        self.assertCountEqual(p.evaluate("JSON.parse(localStorage.getItem('rama-favorites'))"),[old,keep])
        p.goto(self.base+"topics/chisinau-marches/")
        listed=p.locator(f'[data-legacy-favorite="{old}"] .bookmark')
        expect(listed).to_have_attribute("aria-pressed","true")
        listed.click()
        self.assertEqual(p.evaluate("JSON.parse(localStorage.getItem('rama-favorites'))"),[keep])
        listed.click()
        p.goto(self.base+"video/RTSPlkOi8Hw/")
        expect(star).to_have_attribute("aria-pressed","true")
        self.assertCountEqual(p.evaluate("JSON.parse(localStorage.getItem('rama-favorites'))"),[full,keep])

    def test_watch_favorite_layout(self):
        for theme in ("light","dark"):
            p=self.new_page()
            p.add_init_script(f"if (window.top===window) localStorage.setItem('rama-theme','{theme}')")
            for width in (320,360,390,430,768,1024,1440,1920):
                p.set_viewport_size({"width":width,"height":844})
                for vid in ("tNK9ydhNDGI","8rfnLWN0PEY"):
                    with self.subTest(width=width,theme=theme,video=vid):
                        p.goto(self.base+"video/"+vid+"/")
                        actions=p.locator(".watch-heading-actions")
                        star=actions.locator(".bookmark")
                        close=actions.locator("[data-watch-close]").bounding_box()
                        box=star.bounding_box()
                        title=p.locator("h1").bounding_box()
                        self.assertEqual(box["x"],close["x"])
                        self.assertGreaterEqual(box["y"],close["y"]+close["height"])
                        self.assertGreaterEqual(min(box["height"],box["width"]),44)
                        self.assertLessEqual(title["x"]+title["width"],box["x"])
                        self.assertLessEqual(box["y"]+box["height"],p.locator(".watch-player").bounding_box()["y"])
                        self.assertEqual(star.inner_text().strip(),"")
                        self.assertEqual(p.evaluate("document.documentElement.scrollWidth"),width)
                        star.focus()
                        star.press("Space")
                        expect(star).to_be_focused()
                        self.assertEqual(star.bounding_box(),box)
            p.close()

    def test_dialog_favorite_sync_with_catalog_and_watch_page(self):
        p=self.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
        for route in ("#mode=videos&sort=new","#source=tNK9ydhNDGI"):
            p.goto(self.base+route)
            card=p.locator("#results .result").first
            play=card.locator(".actions .primary")
            key=play.get_attribute("data-open")
            play.click()
            dialog=p.locator("#detail")
            star=dialog.locator(".watch-heading-actions .bookmark")
            expect(star).to_have_attribute("data-bookmark",key)
            frame=dialog.locator("iframe").element_handle()
            star.click()
            expect(card.locator(".actions .bookmark")).to_have_attribute("aria-pressed","true")
            self.assertTrue(frame.evaluate("f=>f.isConnected"))
            expect(dialog).to_be_visible()
            share=dialog.locator("[data-share-url]").get_attribute("data-share-url")
            other=p.context.new_page()
            other.goto(self.base+share)
            watch=other.locator(".watch-heading-actions .bookmark")
            expect(watch).to_have_attribute("data-bookmark",key)
            expect(watch).to_have_attribute("aria-pressed","true")
            watch.click()
            expect(star).to_have_attribute("aria-pressed","false")
            other.close()
            star.click()
            dialog.locator("#close").click()
            expect(play).to_be_focused()
            expect(card.locator(".actions .bookmark")).to_have_attribute("aria-pressed","true")
            expect(p).to_have_url(self.base+route)

    def test_watch_disclosure_and_controls(self):
        p=self.new_page(is_mobile=True,has_touch=True)
        p.route("https://www.youtube-nocookie.com/embed/**",lambda r:r.fulfill(content_type="text/html",body="<title>Player</title>"))
        for width in (320,360,375,390,430,768,1024,1280,1440,1920):
            p.set_viewport_size({"width":width,"height":800})
            for episode,light in (("-xAawaGkiNc",False),("Mu3WB5fEOSk",True)):
                p.goto(self.base+f"video/{episode}/?t=0")
                p.evaluate("v=>document.documentElement.classList.toggle('light',v)",light)
                topics=p.locator(".watch-topics")
                expect(topics.locator("nav")).to_be_hidden()
                frame=p.locator(".watch-player").element_handle()
                topics.locator("summary").click()
                links=topics.locator("nav a")
                names=links.all_text_contents()
                self.assertGreater(len(names),10)
                self.assertEqual(len(names),len(set(names)))
                expect(topics.locator("summary")).to_have_text(f"Темы выпуска ({len(names)})")
                self.assertFalse(topics.locator("nav").evaluate("el=>[...el.childNodes].some(n=>n.nodeType===3 && n.textContent.trim())"))
                self.assertEqual(p.evaluate("document.documentElement.scrollWidth"),width)
                youtube=p.locator("[data-youtube]").bounding_box()
                share=p.locator("[data-current-share]").bounding_box()
                self.assertEqual((youtube["y"],youtube["height"]),(share["y"],share["height"]))
                if width<=600:
                    date=p.locator(".watch-controls time").bounding_box()
                    self.assertLessEqual(date["y"]+date["height"],youtube["y"])
                topics.locator("summary").click()
                self.assertTrue(frame.evaluate("f=>f.isConnected"))
                expect(p.locator("li[aria-current=time]")).to_have_attribute("data-seconds","0")
        topics.locator("summary").click()
        p.locator(".chapter-name").nth(2).click()
        expect(topics.locator("nav")).to_be_visible()
        expect(p.locator("[data-youtube]")).to_have_attribute("href",re.compile(r"&t=\d+s"))
        p.reload()
        expect(topics.locator("nav")).to_be_hidden()
        topics.locator("summary").click()
        href=topics.locator("a").first.evaluate("a=>a.href")
        topics.locator("a").first.click()
        expect(p).to_have_url(href)

    def test_watch_close_to_origin_or_catalog(self):
        p=self.new_page(viewport={"width":390,"height":760},is_mobile=True,has_touch=True)
        p.route("https://www.youtube-nocookie.com/embed/**",lambda r:r.fulfill(content_type="text/html",body="<title>Player</title>"))
        p.goto(self.base+"videos/")
        p.locator("#indexYear").select_option("2025")
        link=p.locator(".release-list li:visible a").nth(12)
        link.scroll_into_view_if_needed()
        before=p.evaluate("scrollY")
        link.click()
        p.locator(".chapter-name").nth(1).click()
        p.locator(".chapter-name").nth(2).click()
        p.locator("[data-watch-close]").last.click()
        expect(p).to_have_url(self.base+"videos/")
        expect(p.locator("#indexYear")).to_have_value("2025")
        p.wait_for_function("y=>Math.abs(scrollY-y)<=2",arg=before)
        p.goto(self.base+"#cat=guru&sort=old")
        expect(p.locator("#heading")).to_have_text("Гуру, ученики, инициации и ритвики")
        link=p.locator("#results .stamp[href]").nth(5)
        target=link.evaluate("a=>a.href")
        link.evaluate("a=>a.scrollIntoView({block:'center',behavior:'instant'})")
        expect(link).to_be_in_viewport()
        link.tap()
        expect(p).to_have_url(target)
        p.locator("[data-watch-close]").first.click()
        expect(p).to_have_url(self.base+"#cat=guru&sort=old")
        expect(link).to_be_in_viewport()
        external="https://outside.example/shared"
        target=self.base+"video/Mu3WB5fEOSk/?t=568"
        p.route(external,lambda r:r.fulfill(content_type="text/html",body=f'<a href="{target}">Видео</a>'))
        p.goto(external)
        p.locator("a").click()
        p.locator(".chapter-name").first.click()
        p.locator("[data-watch-close]").last.click()
        expect(p).to_have_url(self.base)

    def test_single_share_and_chapter_return(self):
        p = self.new_page()
        p.goto(self.base+"video/Mu3WB5fEOSk/")
        share = p.locator("button[data-share-url]")
        expect(share).to_have_count(1)
        share.click()
        expect(p.locator(".share-dialog input")).to_have_value(p.url)
        p.keyboard.press("Escape")
        row = p.locator("li[data-seconds]").nth(2)
        title = row.locator(".chapter-name").text_content()
        row.locator(".time-link").click()
        expected_url = p.url
        expect(row).to_have_attribute("aria-current","time")
        self.assertTrue(p.locator(".watch-player").get_attribute("src").endswith("?start="+row.get_attribute("data-seconds")))
        share.click()
        expect(p.locator(".share-dialog input")).to_have_value(expected_url)
        p.keyboard.press("Escape")
        p.go_back()
        expect(p.locator("[data-current-chapter]")).to_be_empty()
        p.go_forward()
        row.locator(".bookmark").click()
        self.assertEqual(p.url,expected_url)
        p.locator("[data-catalog-return]").first.click()
        expect(p.locator("#detail")).to_be_visible()
        expect(p.locator("#detailTitle")).to_have_text(title)

    def test_index_layout_and_lightweight_loading(self):
        sizes = [(320,568),(360,800),(390,844),(430,932),(768,1024),(844,390),(1024,768),(1440,900),(1920,1080)]
        for theme in ("dark","light"):
            p = self.new_page(reduced_motion="reduce")
            p.add_init_script(f"if (window.top === window) localStorage.setItem('rama-theme','{theme}')")
            for width,height in sizes:
                p.set_viewport_size({"width":width,"height":height})
                for route in ("videos/","topics/","topics/bhagavatam/","video/Mu3WB5fEOSk/?t=568"):
                    with self.subTest(theme=theme,width=width,route=route):
                        p.goto(self.base+route)
                        self.assertLessEqual(p.evaluate("document.documentElement.scrollWidth"),width)
                        self.assertEqual(p.locator("html").evaluate("e=>e.classList.contains('light')"),theme=="light")
                        if not route.startswith("video/"):
                            self.assertEqual(p.locator("iframe,img,script[src$='catalog.js']").count(),0)
                        star = p.locator("li .bookmark").first
                        if star.count():
                            box = star.bounding_box()
                            self.assertGreaterEqual(min(box["width"],box["height"]),44)
            p.close()
        p = self.new_page(viewport={"width":320,"height":620})
        cdp = p.context.new_cdp_session(p)
        cdp.send("Network.enable")
        cdp.send("Network.emulateNetworkConditions",{"offline":False,"latency":180,"downloadThroughput":62500,"uploadThroughput":31250})
        p.goto(self.base+"topics/",wait_until="domcontentloaded")
        expect(p.locator("[data-topic]")).to_have_count(51)
        p.locator("#indexQuery").fill("Семинар о войне")
        expect(p.locator("[data-topic]:visible")).to_have_count(1)
        expect(p.locator("[data-topic]:visible h2 a")).to_have_attribute("href",re.compile("seminars/war-seminar/"))
        p.locator("#indexQuery").fill("Бхагавад")
        expect(p.locator("[data-topic]:visible > div > a")).to_have_text(["Бхагавад-гита"])
