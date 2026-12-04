"""Check the served header in a real Chrome profile at native browser zoom."""
import argparse
import ctypes
import hashlib
import io
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

from header_consistency import compare, snapshot
from watch_brand_motion import MOVING, STILL, SITE, differences, rectangle, desktop_pointer

ROOT=Path(__file__).resolve().parents[1]
FRAGMENT="video/Mu3WB5fEOSk/?t=0"
RESOURCES={"global-navigation.js","masthead.css","rama-archer.webp","rama-rays.webp","rama-draw.webp",
           "rama-leaves-backdrop.webp","rama-leaves-upper.webp","rama-leaves-lower.webp"}


def shift(before, after, area):
    """Track distinctive leaf edges by matching 7×7 reference patches in a ±7 px window."""
    base=np.asarray(before.convert("L"),dtype=float)
    live=np.asarray(after.convert("L"),dtype=float)
    x0,y0,x1,y1=area
    gy,gx=np.gradient(base)
    detail=(gx*gx+gy*gy)[y0:y1,x0:x1].copy()
    distances=[]
    for _ in range(12):
        y,x=np.unravel_index(np.argmax(detail),detail.shape)
        if detail[y,x]<64:
            break
        detail[max(0,y-3):y+4,max(0,x-3):x+4]=0
        x+=x0
        y+=y0
        if min(x,y,base.shape[1]-x-1,base.shape[0]-y-1)<10:
            continue
        patch=base[y-3:y+4,x-3:x+4]
        window=live[y-10:y+11,x-10:x+11]
        patches=np.lib.stride_tricks.sliding_window_view(window,(7,7))
        error=((patches-patch)**2).mean(axis=(-1,-2))
        dy,dx=np.unravel_index(np.argmin(error),error.shape)
        distances.append(math.hypot(dx-7,dy-7))
    return round(float(np.median(distances)),2) if distances else 0


def layers(page):
    return page.locator(".rama-brand").evaluate("""brand=>[...brand.querySelectorAll('i,.rama-title')].map(e=>{
      const s=getComputedStyle(e),m=new DOMMatrixReadOnly(s.transform==='none'?undefined:s.transform);
      return {angle:Math.atan2(m.b,m.a)*180/Math.PI,opacity:+s.opacity,y:e.getBoundingClientRect().y,
              animations:e.getAnimations().length}
    })""")


def measure(page, move, route, out, index, observe):
    art=page.locator(".rama-art")
    brand=page.locator(".rama-brand")
    # Deliver an actual motion after each navigation, even when the OS cursor was
    # already at the previous page's exit point. Use coordinates outside the video iframe.
    move(620,150)
    page.wait_for_timeout(90)
    move(550,18)
    page.wait_for_function("!document.querySelector('.rama-brand').matches(':hover') && !document.querySelector('.rama-brand').getAnimations({subtree:true}).length")
    page.wait_for_timeout(200)
    page.evaluate("document.fonts.ready")
    src=art.bounding_box()
    title=page.locator(".rama-title").bounding_box()
    box=brand.bounding_box()
    clip={"x":0,"y":0,"width":math.ceil(box["x"]+box["width"]),"height":math.ceil(box["height"]+box["y"])}
    areas={k:rectangle(src,r) for k,r in {**MOVING,**STILL}.items()}
    areas["title"]=rectangle(title,(0,0,1,1))
    def frame():
        return Image.open(io.BytesIO(page.screenshot(scale="css"))).convert("RGB").crop((0,0,clip["width"],clip["height"]))
    rest=frame()
    if index in (0,5):
        header=page.locator("header").first.bounding_box()
        screen=Image.open(io.BytesIO(page.screenshot(scale="css")))
        screen.crop((0,round(header["y"]),round(header["width"]),round(header["y"]+header["height"]))).save(out/f"header-{index}.png")
    neutral=layers(page)
    assert not any(item["animations"] for item in neutral),(route,neutral)
    move(src["x"]+src["width"]*.46,src["y"]+src["height"]*.32)
    start=time.monotonic()
    frames=[]
    for instant in (.25,.55,.85,1.75,2.15,3.3):
        time.sleep(max(0,instant+start-time.monotonic()))
        image=frame()
        pixels=differences(rest,image,areas)
        styles=layers(page)
        light=image.crop(areas["rays"]).convert("L")
        old=rest.crop(areas["rays"]).convert("L")
        frames.append(dict(time=round(time.monotonic()-start,3),pixels=pixels,
                           upper=shift(rest,image,areas["upper"]),lower=shift(rest,image,areas["lower"]),
                           angles=[round(s["angle"],2) for s in styles[:2]],
                           title=round(neutral[-1]["y"]-styles[-1]["y"],2),
                           brightness=round(float(np.asarray(light).mean()-np.asarray(old).mean()),2)))
    move(title["x"]+10,title["y"]+10)
    move(src["x"]+10,src["y"]+14)
    move(550,18)
    release=[]
    ended=time.monotonic()
    for instant in (.06,.28,.53,.85):
        time.sleep(max(0,ended+instant-time.monotonic()))
        release.append(round(neutral[-1]["y"]-layers(page)[-1]["y"],2))
    if not observe:
        for k in STILL:
            assert not any(f["pixels"][k] for f in frames),(route,k,frames)
        assert all(max(f["pixels"][k] for f in frames[:3])>10 for k in ("upper","lower","rays")),(route,frames[:3])
        assert all(max(f["pixels"][k] for f in frames)>20 for k in (*MOVING,"title")),(route,frames)
        assert max(f["title"] for f in frames)>4 and max(f["brightness"] for f in frames)>9,(route,frames)
        for k in ("upper","lower"):
            assert max(f[k] for f in frames)>=1,(route,k,frames)
        assert all(b<=a+.3 for a,b in zip(release,release[1:])) and abs(release[-1])<.1,release
        try:
            page.wait_for_function("!document.querySelector('.rama-brand').getAnimations({subtree:true}).length",timeout=2200)
        except Exception as exc:
            info=brand.evaluate("b=>[b.matches(':hover'),{...b.dataset},document.elementFromPoint(550,18)?.outerHTML.slice(0,100)]")
            raise AssertionError((route,release,info,layers(page))) from exc
        restored=differences(rest,frame(),areas)
        assert not any(restored.values()),(route,restored,layers(page))
    return {"frames":frames,"release":release,"geometry":snapshot(page)}


def demo(page,base,out,move):
    page.goto(base,wait_until="domcontentloaded")
    move(560,18)
    page.wait_for_timeout(1000)
    # The OS capture includes Chrome and its cursor. Produce the detail view from the same footage.
    cmd=["ffmpeg","-nostdin","-loglevel","error","-y","-f","x11grab","-draw_mouse","1","-framerate","24",
         "-video_size","1440x900","-i",os.environ["DISPLAY"]+"+0,0","-c:v","libx264","-preset","veryfast",
         "-threads","2","-pix_fmt","yuv420p",str(out/"browser.mp4")]
    # ffmpeg handles SIGINT by flushing the MP4 trailer.
    import signal
    proc=subprocess.Popen(cmd)
    try:
        for route in ("",FRAGMENT):
            if route:
                page.goto(base+route,wait_until="domcontentloaded")
            page.wait_for_timeout(950)
            a=page.locator(".rama-art").bounding_box()
            move(a["width"]*.46,a["y"]+a["height"]*.32)
            page.wait_for_timeout(12700)
            move(14,a["y"]+14)
            page.wait_for_timeout(1300)
            t=page.locator(".rama-title").bounding_box()
            move(t["x"]+16,t["y"]+16)
            page.wait_for_timeout(2500)
            move(550,18)
            page.wait_for_timeout(1050)
    finally:
        proc.send_signal(signal.SIGINT)
        proc.wait(timeout=20)
    subprocess.run(["ffmpeg","-nostdin","-loglevel","error","-y","-i",str(out/"browser.mp4"),"-vf",
        "crop=540:290:0:0,scale=1080:580","-threads","2","-c:v","libx264","-pix_fmt","yuv420p",
        str(out/"header-detail.mp4")],check=True)
    for file in out.glob("*.mp4"):
        duration=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of",
                        "csv=p=0",str(file)],text=True))
        assert duration>27,(file,duration)


def mouse_for(page,headless):
    move=page.mouse.move
    if not headless:
        if sys.platform=="win32":
            ctypes.windll.user32.SetProcessDPIAware()
            native=ctypes.windll.user32.SetCursorPos
        else: native=desktop_pointer()
        page.evaluate("""document.addEventListener('pointermove',e=>window.pointerOffset=[e.screenX-e.clientX,e.screenY-e.clientY],{once:true})""")
        page.mouse.move(400,14)
        page.mouse.move(405,18)
        page.wait_for_function("Array.isArray(window.pointerOffset)")
        dx,dy=page.evaluate("pointerOffset")
        def move(x,y):
            native(round(x+dx),round(y+dy))
    return move


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--url",default=SITE)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--observe",action="store_true")
    parser.add_argument("--headless",action="store_true")
    parser.add_argument("--video",action="store_true")
    args=parser.parse_args()
    out=args.out
    out.mkdir(parents=True,exist_ok=True)
    results={}
    def save():
        (out/"report.json").write_text(json.dumps(results,indent=2,ensure_ascii=False),encoding="utf-8")
    expected={}
    if not args.observe:
        for filename in RESOURCES:
            content=(subprocess.check_output(["git","show","HEAD:assets/"+filename],cwd=ROOT)
                     if args.url==SITE else (ROOT/"assets"/filename).read_bytes())
            expected[filename]=hashlib.sha256(content).hexdigest()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile,sync_playwright() as pw:
        options=dict(headless=args.headless,args=["--window-position=0,0","--window-size=1440,900"])
        if sys.platform=="win32": options["channel"]="chrome"
        else: options["executable_path"]=shutil.which("google-chrome") or shutil.which("chromium")
        ctx=pw.chromium.launch_persistent_context(profile,no_viewport=True,**options)
        page=ctx.pages[0]
        results["browser"]=ctx.browser.version
        results["gpu"]=ctx.browser.new_browser_cdp_session().send("SystemInfo.getInfo")["gpu"]["devices"]
        page.goto(args.url,wait_until="domcontentloaded")
        page.bring_to_front()
        move=mouse_for(page,args.headless)
        # Revalidation may legitimately return a bodyless 304. Request full responses
        # for byte verification here. The persistent-profile revisit below uses normal caching.
        network=ctx.new_cdp_session(page)
        network.send("Network.enable")
        network.send("Network.setCacheDisabled",{"cacheDisabled":True})
        for index,route in enumerate(("", "videos/","topics/","topics/abuse/","video/Mu3WB5fEOSk/",FRAGMENT)):
            loaded={}
            def response(r):
                filename=Path(urlsplit(r.url).path).name
                if filename in RESOURCES: loaded[filename]=r
            page.on("response",response)
            page.goto(args.url+route,wait_until="domcontentloaded")
            m=measure(page,move,route,out,index,args.observe)
            assert set(loaded)==(RESOURCES-{"rama-draw.webp"} if args.observe and not page.locator(".draw-pose").count() else RESOURCES),(route,list(loaded))
            m["resourceHashes"]={}
            for filename,r in list(loaded.items()):
                digest=hashlib.sha256(r.body()).hexdigest()
                m["resourceHashes"][filename]=digest
                if not args.observe:
                    assert r.ok and digest==expected[filename],(route,r.url,r.status,digest,expected[filename])
                    if filename.endswith(".webp"): assert urlsplit(r.url).query=="v="+digest[:12],r.url
            m["serviceWorker"]=page.evaluate("!!navigator.serviceWorker?.controller")
            page.remove_listener("response",response)
            results[route]=m
            save()
        if not args.observe:
            for route in ("?debugMotion=1",FRAGMENT+"&debugMotion=1"):
                page.goto(args.url+route,wait_until="domcontentloaded")
                panel=page.locator(".motion-diagnostics")
                panel.get_by_role("button",name="Запустить анимацию").click()
                page.wait_for_timeout(650)
                debug=json.loads(panel.locator("pre").inner_text())
                assert debug["active"] and debug["activeAnimations"]>=5 and len(debug["assets"])==6,debug
                panel.get_by_role("button",name="Остановить анимацию").click()
                assert not any(s["animations"] for s in layers(page))
        settings=ctx.new_page()
        settings.goto("chrome://settings/appearance",wait_until="domcontentloaded")
        results["zoom"]={}
        for factor in (.8,.9,1,1.1,1.25,1.5):
            settings.evaluate("f=>new Promise(done=>chrome.settingsPrivate.setDefaultZoom(f,done))",factor)
            page.bring_to_front()
            pairs=[]
            for route in ("",FRAGMENT):
                page.goto(args.url+route,wait_until="domcontentloaded")
                page.wait_for_timeout(200)
                pairs.append(snapshot(page))
            results["zoom"][factor]=[page.evaluate("devicePixelRatio"),pairs[0]["viewport"]]
            if not args.observe:
                for a,b in zip(pairs[0]["entries"],pairs[1]["entries"]):
                    assert max(abs(x-y) for x,y in zip(a[1],b[1]))<=1,(factor,a,b)
                    assert b[1][0]+b[1][2]<=pairs[1]["viewport"]+1,(factor,b)
        raw_dpr=results["zoom"][1][0]
        assert all(abs(measured[0]/raw_dpr-factor)<.02 for factor,measured in results["zoom"].items()),results["zoom"]
        settings.evaluate("new Promise(done=>chrome.settingsPrivate.setDefaultZoom(1,done))")
        settings.close()
        page.bring_to_front()
        if args.video: demo(page,args.url,out,move)
        ctx.close()
        # Reopen a cached ordinary profile, then use a separate private context with caching disabled.
        warm=pw.chromium.launch_persistent_context(profile,no_viewport=True,**options)
        warm.pages[0].goto(args.url+FRAGMENT,wait_until="domcontentloaded")
        warm.pages[0].locator(".rama-art").hover()
        warm.pages[0].wait_for_timeout(800)
        results["warm"]=layers(warm.pages[0])
        assert all(s["animations"] for s in results["warm"]),results["warm"]
        warm.close()
        browser=pw.chromium.launch(**options)
        private=browser.new_context(no_viewport=True)
        private.add_init_script("localStorage.setItem('rama-theme','light')")
        p=private.new_page()
        cdp=private.new_cdp_session(p)
        cdp.send("Network.enable")
        cdp.send("Network.setCacheDisabled",{"cacheDisabled":True})
        p.goto(args.url+FRAGMENT,wait_until="domcontentloaded")
        p.bring_to_front()
        results["private"]=measure(p,mouse_for(p,args.headless),FRAGMENT,out,6,args.observe)
        if sys.platform=="win32" and not args.observe:
            for theme in ("dark","light"):
                view=browser.new_context(viewport={"width":1440,"height":900})
                view.add_init_script(f"localStorage.setItem('rama-theme','{theme}')")
                test_page=view.new_page()
                test_page.mouse.move(550,18)
                compare(test_page,args.url,routes=("",FRAGMENT),out=out/theme)
                view.close()
        browser.close()
        # Exercise high pixel density and software rendering separately from the system default.
        software=pw.chromium.launch(**{**options,"args":[*options["args"],"--disable-gpu"]})
        dense=software.new_context(viewport={"width":1440,"height":900},device_scale_factor=2)
        p=dense.new_page()
        p.goto(args.url+FRAGMENT,wait_until="domcontentloaded")
        p.locator(".rama-art").hover()
        p.wait_for_timeout(900)
        results["softwareDpr2"]={"dpr":p.evaluate("devicePixelRatio"),"layers":layers(p)}
        assert all(s["animations"] for s in results["softwareDpr2"]["layers"])
        p.emulate_media(reduced_motion="reduce")
        p.wait_for_function("!document.querySelector('.rama-brand').getAnimations({subtree:true}).length")
        software.close()
        save()
    example=results[FRAGMENT]["frames"]
    for route in ("",FRAGMENT):
        g=results[route]["geometry"]
        print(f"::notice::{route or 'catalog'} viewport {g['viewport']}, header {g['entries'][0][1]}, art {g['entries'][1][1]}, quote {next((e[7] for e in g['entries'] if e[0]=='quote-link'),None)}",flush=True)
    print(f"::notice::Chrome {results['browser']}, GPU {results['gpu']}, zoom {results['zoom']}, fragment frames {example[:2]+example[-1:]}, return {results[FRAGMENT]['release']}",flush=True)


if __name__=="__main__":
    try:
        main()
    except Exception as error:
        import traceback
        print("::error::"+traceback.format_exc()[-4500:].replace("\n","%0A"),flush=True)
        raise
