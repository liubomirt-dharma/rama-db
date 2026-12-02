"""Compare the header and its visible controls across catalog and static routes."""
import json
from pathlib import Path

ROUTES = ("", "#mode=videos&sort=new", "#kind=fragment", "#directory=people", "#saved=1",
          "sections/war/", "videos/", "topics/", "topics/abuse/", "video/Mu3WB5fEOSk/",
          "video/Mu3WB5fEOSk/?t=0", "seminars/war-seminar/")
WIDTHS = (320,360,390,430,768,1024,1280,1366,1440,1536,1920,2560)


def snapshot(page):
    return page.locator("header:has(.rama-brand)").evaluate("""h=>{
      const nodes=[h,h.querySelector('.rama-art'),h.querySelector('.rama-title'),h.querySelector('.rama-title strong'),
        ...h.querySelectorAll('nav > .nav-item,.header-secondary a,summary')];
      const entries=nodes.filter(e=>e.getClientRects().length).map(e=>{
        const s=getComputedStyle(e),r=e.getBoundingClientRect();
        return [e.id||e.className||e.tagName,[r.x,r.y,r.width,r.height],s.fontSize,s.fontWeight,s.lineHeight,
          s.padding,s.borderStyle==="none"?"":s.borderColor,e.matches('.quote-link')?s.color:'',s.backgroundImage];});
      return {entries,viewport:document.documentElement.clientWidth,wide:h.querySelector('nav').classList.contains('wide-row')};}""")


def compare(page, base, widths=WIDTHS, routes=ROUTES, out=None, observe=False):
    for width in widths:
        page.set_viewport_size({"width":width,"height":840})
        reference=None
        for i,route in enumerate(routes):
            page.goto(base+route,wait_until="domcontentloaded")
            page.evaluate("async()=>{await document.fonts.ready;await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))}")
            current=snapshot(page)
            if out and i in (0,len(routes)-1) and width in (390,1440):
                folder=Path(out)
                folder.mkdir(exist_ok=True,parents=True)
                page.locator("header").first.screenshot(path=folder/f"{width}-{i}.png")
                (folder/f"{width}-{i}.json").write_text(json.dumps(current,ensure_ascii=False,indent=2))
            if reference is None:
                reference=current
            if observe:
                continue
            assert reference["wide"]==current["wide"],(width,route,current)
            assert len(reference["entries"])==len(current["entries"]),(width,route,current)
            for expected,actual in zip(reference["entries"],current["entries"]):
                name,rect,*styles=actual
                assert max(abs(a-b) for a,b in zip(rect,expected[1]))<=1,(width,route,name,rect,expected[1])
                assert styles==expected[2:],(width,route,name,styles,expected[2:])
                assert rect[0]>=-1 and rect[0]+rect[2]<=current["viewport"]+1,(width,route,name,rect)
