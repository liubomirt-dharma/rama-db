"""Measure real-time painted motion in desktop Chrome on the public Pages site."""
import argparse
import ctypes
import hashlib
import io
import json
import math
import os
import shutil
import subprocess
import tempfile
import time
from urllib.parse import urljoin, urlsplit
from pathlib import Path

from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright

SITE = "https://liubomirt-dharma.github.io/rama-db/"
# Regions follow painted details on the 584 × 390 original. The string crosses
# the lower cheek and the necklace, so use the eyes and pendant away from its path.
MOVING = {"upper": (.01,.09,.20,.36), "lower": (.54,.82,.73,.99), "rays": (.26,.046,.494,.185),
          "hand": (.32,.405,.42,.48), "elbow": (.119,.476,.216,.56),
          "string": (.55,.25,.70,.35), "arrow": (.849,.407,.969,.477)}
STILL = {"face": (.39,.284,.455,.355), "right_hand": (.813,.503,.857,.548),
         "clothing": (.335,.665,.41,.75), "jewelry": (.389,.568,.416,.601),
         "bow": (.801,.204,.868,.351)}

def rectangle(box, area):
    return tuple(round(box["x" if i%2==0 else "y"] + v*box["width" if i%2==0 else "height"])
                 for i,v in enumerate(area))

def differences(before, after, areas):
    delta=ImageChops.difference(before,after)
    channels=delta.split()
    contrast=ImageChops.lighter(channels[0],ImageChops.lighter(channels[1],channels[2]))
    return {name:sum(contrast.crop(box).histogram()[12:]) for name,box in areas.items()}

def state(page):
    return page.locator(".rama-brand").evaluate("""b=>({
      focused:document.hasFocus(),visible:document.visibilityState,hover:b.matches(':hover'),
      touch:navigator.maxTouchPoints,media:Object.fromEntries(['hover:hover','pointer:fine','any-hover:hover',
      'any-pointer:fine','prefers-reduced-motion:reduce'].map(q=>[q,matchMedia('('+q+')').matches])),
      layers:[...b.querySelectorAll('.rama-art i,.rama-title')].map(e=>{
        const s=getComputedStyle(e),r=e.getBoundingClientRect();return {name:e.className,width:r.width,height:r.height,y:r.y,display:s.display,background:s.backgroundImage,
        transform:s.transform,opacity:s.opacity,origin:s.transformOrigin,filter:s.filter,pointer:s.pointerEvents,
        animation:[s.animationName,s.animationDuration,s.animationDelay,s.animationIterationCount,s.animationPlayState,s.animationFillMode],
        transition:s.transition,waapi:e.getAnimations().map(a=>[a.playState,a.currentTime,String(a.effect.getTiming().iterations)])}})})""")

def desktop_pointer():
    x=ctypes.CDLL("libX11.so.6")
    xt=ctypes.CDLL("libXtst.so.6")
    x.XOpenDisplay.restype=ctypes.c_void_p
    display=ctypes.c_void_p(x.XOpenDisplay(None))
    if not display:
        raise RuntimeError("X11 display unavailable")
    def move(left,top):
        xt.XTestFakeMotionEvent(display,-1,int(left),int(top),0)
        x.XFlush(display)
    return move

def sample(page, out, label, headed=False, record=False):
    brand=page.locator(".rama-brand")
    # Layout and decoded CSS images must be ready before the neutral reference frame.
    page.evaluate(r"""async()=>{await document.fonts.ready;
      const art=document.querySelector('.rama-art');
      const backgrounds=[getComputedStyle(art),getComputedStyle(art,'::before'),
        ...Array.from(art.children,e=>getComputedStyle(e))].map(s=>s.backgroundImage);
      const urls=[...new Set(backgrounds.flatMap(v=>[...v.matchAll(/url\("([^"]+)"\)/g)].map(m=>m[1])))];
      await Promise.all(urls.map(src=>{const img=new Image();img.src=src;return img.decode()}));
      await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))) }""")
    box=brand.bounding_box()
    clip={"x":math.floor(box["x"]),"y":math.floor(box["y"]),"width":math.ceil(box["width"])+1,"height":math.ceil(box["height"])+1}
    art=page.locator(".rama-art").bounding_box()
    title=page.locator(".rama-title").bounding_box()
    areas={k:rectangle(art,v) for k,v in {**MOVING,**STILL}.items()}
    areas["title"]=rectangle(title,(0,-.05,1,1.05))
    areas={k:(x-clip["x"],y-clip["y"],r-clip["x"],b-clip["y"]) for k,(x,y,r,b) in areas.items()}
    def shot():
        return Image.open(io.BytesIO(page.screenshot(clip=clip,scale="css"))).convert("RGB")
    def point(el,x,y):
        return (el["x"]+el["width"]*x,el["y"]+el["height"]*y)
    move=page.mouse.move
    recorder=None
    if headed:
        native=desktop_pointer()
        page.mouse.move(549,399)
        page.mouse.move(550,400)
        page.wait_for_function("window.lastPointer!==undefined")
        dx,dy=page.evaluate("lastPointer")
        move=lambda x,y:native(x+dx,y+dy)
    move(600,400)
    before=shot()
    before.save(out/(label+"-rest.png"))
    initial=state(page)
    if record:
        recorder=subprocess.Popen(["ffmpeg","-nostdin","-loglevel","error","-y","-f","x11grab","-draw_mouse","1",
            "-framerate","30","-video_size","640x300","-i",os.environ["DISPLAY"]+"+0,0","-t","26",
            "-c:v","libx264","-preset","veryfast","-pix_fmt","yuv420p","-movflags","+faststart",str(out/"chrome-hover.mp4")])
        time.sleep(.8)
    try:
        move(*point(art,.46,.32))
        start=time.monotonic()
        frames=[]
        hits=[]
        first=None
        for instant in (.4,1.2,2.6,3.5,5.3,7.1,9.2,11.7,14.0,15.2,15.6,16.0,18.2,20.1,22.2):
            time.sleep(max(0,start+instant-time.monotonic()))
            if instant==15.6: move(*point(art,.10,.24))
            if instant==16: move(*point(title,.5,.5))
            if instant in (.4,15.6,16.0):
                coords=point(title,.5,.5) if instant==16.0 else point(art,.10,.24) if instant==15.6 else point(art,.46,.32)
                hits.append(page.evaluate("([x,y])=>!!document.elementFromPoint(x,y)?.closest('.rama-brand')",coords))
            picture=shot()
            if first is None: first=state(page)
            if instant in (1.2,3.5,7.1,14.0): picture.save(out/f"{label}-{instant}.png")
            frames.append({"time":round(time.monotonic()-start,2),"pixels":differences(before,picture,areas),"state":state(page)})
        move(550,18)
        returning=state(page)
        page.wait_for_timeout(1000)
        rest=differences(before,shot(),areas)
        peak={k:max(f["pixels"][k] for f in frames) for k in areas}
        return {"hits":hits,"initial":initial,"first":first,"peak":peak,"frames":frames,"returning":returning,"rest":rest,
                "end":state(page),"events":page.evaluate("window.brandEvents")}
    finally:
        if recorder and recorder.wait(timeout=15):
            raise RuntimeError("Chrome recording failed")

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--url",default=SITE)
    parser.add_argument("--route",default="",help="Project-relative route, for example video/Mu3WB5fEOSk/?t=0")
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--observe",action="store_true",help="Collect an initial baseline without release thresholds")
    parser.add_argument("--headless",action="store_true")
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    report={}
    errors=[]
    executable=shutil.which("google-chrome") or shutil.which("chromium")
    flags=["--window-position=0,0","--window-size=1440,900","--kiosk","--no-first-run"]
    with sync_playwright() as pw,tempfile.TemporaryDirectory() as profile:
        for label in ("normal-dark","private-light"):
            options=dict(executable_path=executable,headless=args.headless,args=flags)
            if label=="normal-dark":
                ctx=pw.chromium.launch_persistent_context(profile,no_viewport=True,**options)
                browser=None
            else:
                browser=pw.chromium.launch(**options)
                ctx=browser.new_context(no_viewport=True) if not args.headless else browser.new_context(viewport={"width":1440,"height":900})
            page=ctx.pages[0] if ctx.pages else ctx.new_page()
            page.on("pageerror",lambda exc:errors.append(str(exc)))
            loaded={}
            def remember(response):
                name=Path(urlsplit(response.url).path).name
                if name in ("masthead.css","global-navigation.js","rama-archer.webp","rama-rays.webp","rama-draw.webp") or name.startswith("rama-leaves-"):
                    loaded[response.url]=response
            page.on("response",remember)
            console=[]
            page.on("console",lambda msg:console.append([msg.type,msg.text[:250]]) if msg.type in ("warning","error") else None)
            session=ctx.new_cdp_session(page)
            session.send("Network.enable")
            if browser: session.send("Network.setCacheDisabled",{"cacheDisabled":True})
            response=page.goto(urljoin(args.url,args.route),wait_until="domcontentloaded")
            assert response and response.ok
            if browser: page.locator("#theme").click()
            else: page.reload(wait_until="domcontentloaded")
            page.bring_to_front()
            page.evaluate("""()=>{window.brandEvents=[];const b=document.querySelector('.rama-brand');
              document.addEventListener('pointermove',e=>window.lastPointer=[e.screenX-e.clientX,e.screenY-e.clientY]);
              for(const type of ['pointerenter','pointerleave','mouseenter','mouseleave']) b.addEventListener(type,e=>{
                brandEvents.push([type,e.pointerType,document.elementFromPoint(e.clientX,e.clientY)?.className])})}""")
            result=sample(page,args.out,label,headed=not args.headless,record=not args.headless and not browser)
            result["browser"]=session.send("Browser.getVersion")["product"]
            result["console"]=console
            result["assets"]=page.evaluate(r"""[...new Set(performance.getEntriesByType('resource')
              .filter(r=>/masthead\.css|global-navigation\.js|rama-(?:archer|leaves|rays|draw)/.test(r.name)).map(r=>r.name))]""")
            result["assetHashes"]={}
            for url in result["assets"]:
                resource=loaded[url]
                assert resource.ok, (url,resource.status)
                filename=Path(urlsplit(url).path).name
                digest=hashlib.sha256(resource.body()).hexdigest()
                result["assetHashes"][filename]=digest
                if not args.observe:
                    assert digest==hashlib.sha256((Path(__file__).resolve().parents[1]/"assets"/filename).read_bytes()).hexdigest(), filename
            result["theme"]=page.evaluate("document.querySelector('html.light,body.light')?'light':'dark'")
            result["serviceWorker"]=page.evaluate("!!navigator.serviceWorker?.controller")
            session.send("Performance.enable")
            def metrics():
                return {m["name"]:m["value"] for m in session.send("Performance.getMetrics")["metrics"]}
            page.locator(".rama-art").hover()
            page.wait_for_timeout(200)
            start=metrics()
            page.wait_for_timeout(1250)
            finish=metrics()
            result["performance"]={k:round(finish[k]-start[k],4) for k in ("LayoutCount","RecalcStyleCount","TaskDuration","Timestamp")}
            page.mouse.move(550,18)
            page.wait_for_timeout(850)
            # CDP touch emulation reports a primary coarse pointer even when CDP sends a real mouse event.
            session.send("Emulation.setTouchEmulationEnabled",{"enabled":True,"maxTouchPoints":5})
            page.mouse.move(600,220)
            page.locator(".rama-art").hover()
            page.wait_for_timeout(600)
            result["hybridMouse"]=state(page)
            report[label]=result
            ctx.close()
            if browser: browser.close()
    (args.out/"measurements.json").write_text(json.dumps({"profiles":report,"errors":errors},ensure_ascii=False,indent=2))
    for name,r in report.items():
        line=f"{name} {r['browser']}: {r['peak']} ; hybrid loops {sum(bool(l['waapi']) for l in r['hybridMouse']['layers'])}; return {max(r['rest'].values())}"
        print(line)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as summary: print(line,file=summary)
        if not args.observe:
            expected={"masthead.css","global-navigation.js","rama-archer.webp","rama-leaves-backdrop.webp",
                      "rama-leaves-upper.webp","rama-leaves-lower.webp","rama-rays.webp","rama-draw.webp"}
            assert expected==set(r["assetHashes"]) and name.endswith(r["theme"])
            assert all(r["hits"]) and len([e for e in r["events"] if e[0]=="pointerenter"])==1,r["events"]
            for i in range(5):
                clocks=[f["state"]["layers"][i]["waapi"][0][1] for f in r["frames"]]
                assert all(b>a for a,b in zip(clocks,clocks[1:])),clocks
            title_y=r["initial"]["layers"][-1]["y"]
            assert title_y-min(f["state"]["layers"][-1]["y"] for f in r["frames"])>3
            for k,minimum in {"upper":100,"lower":60,"rays":70,"title":400,
                              "hand":12,"elbow":12,"string":8,"arrow":8}.items():
                for begin,end in ((0,7),(7,14),(14,23)):
                    assert max(f["pixels"][k] for f in r["frames"] if begin<=f["time"]<end)>=minimum,line
            assert all(r["peak"][k]==0 for k in STILL),line
            assert max(r["rest"].values())==0 and not any(l["waapi"] for l in r["end"]["layers"]),line
            assert all(l["waapi"] for l in r["hybridMouse"]["layers"]),line
    assert not errors,errors
    if not args.headless:
        video=args.out/"chrome-hover.mp4"
        length=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration",
                     "-of","default=noprint_wrappers=1:nokey=1",str(video)],text=True))
        assert 25<=length<=27 and video.stat().st_size>10_000,(length,video.stat().st_size)

if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        if os.environ.get("GITHUB_ACTIONS"):
            import traceback
            where = traceback.extract_tb(exc.__traceback__)
            frame = next(f for f in reversed(where) if f.filename == __file__)
            print(f"::error::Diagnostic line {frame.lineno}: {str(exc).splitlines()[0]}", flush=True)
        raise
