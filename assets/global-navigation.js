// Shared by the catalog and by the small, statically rendered index and watch pages.
const headerInitializationErrors=[];
try {
(() => {
  const menu=document.getElementById('indexMenu');
  const toggle=menu.querySelector('summary');
  const panel=document.getElementById('globalMenuPanel');
  const themeRoot=document.documentElement.classList.contains('seo') ? document.documentElement : document.body;
  function close(returnFocus=false) {
    if (!menu.open) return;
    menu.open=false;
    if (returnFocus) toggle.focus({preventScroll:true});
  }
  // Mark a real departure from the current tab. A pasted URL has no such handoff.
  const root=new URL(document.getElementById('home').href);
  const videoPath=new URL('video/',root).pathname;
  let watchDeparture;
  document.addEventListener('click',event=>{
    const link=event.target.closest('a[href]');
    watchDeparture=null;
    if (!link || event.defaultPrevented || event.button!==0 || event.ctrlKey || event.metaKey ||
        event.shiftKey || event.altKey || (link.target && link.target!=='_self')) return;
    if (link.origin!==root.origin || !link.pathname.startsWith(videoPath) || location.pathname.startsWith(videoPath)) return;
    const source=link.closest('#detail,.record-info');
    watchDeparture={to:link.href,referrer:location.href.split('#')[0],
      topicsOpen:!!(link.matches('.time-link,.chapter-name') && source?.querySelector('.watch-topics[open]'))};
  });
  window.addEventListener('pagehide',()=>{
    if (watchDeparture) {
      try {sessionStorage.setItem('rama-watch-departure',JSON.stringify(watchDeparture))} catch {}
      watchDeparture=null;
    }
  });
  // The same viewport can fit different font metrics. Only use one row of links
  // when the labels actually fit between the brand and the right edge.
  const nav=menu.parentElement;
  const wide=matchMedia('(min-width:1400px)');
  function fitHeader() {
    nav.classList.toggle('wide-row',wide.matches);
    if (!wide.matches) return;
    const bounds=nav.getBoundingClientRect();
    const controls=nav.querySelectorAll(':scope > .nav-item,.header-secondary a');
    for (const control of controls) {
      const rect=control.getBoundingClientRect();
      if (rect.left<bounds.left-0.5 || rect.right>bounds.right+0.5) {
        nav.classList.remove('wide-row');
        break;
      }
    }
  }
  // Observe available width only. Wrapping a link must not trigger another layout choice.
  let lastWidth;
  new ResizeObserver(([entry])=>{
    if (entry.contentRect.width!==lastWidth) {lastWidth=entry.contentRect.width;fitHeader()}
  }).observe(nav);
  const count=document.getElementById('savedCount');
  new MutationObserver(fitHeader).observe(count,{subtree:true,childList:true,characterData:true});
  if (themeRoot===document.documentElement) {
    function showCount() {
      if (typeof RamaFavorites==='undefined') return;
      const size=RamaFavorites.ids.size;
      count.textContent=size?'('+size+')':'';
    }
    document.addEventListener('DOMContentLoaded',showCount);
    window.addEventListener('rama-favorites-change',showCount);
  }
  wide.addEventListener('change',fitHeader);
  document.fonts?.addEventListener('loadingdone',fitHeader);
  fitHeader();
  const expanded=()=>toggle.setAttribute('aria-expanded',String(menu.open));
  expanded();
  menu.addEventListener('toggle',expanded);
  document.addEventListener('click',e=>{
    if (e.target.closest('.headerinner [data-theme]')) {
      const light=themeRoot.classList.toggle('light');
      try {localStorage.setItem('rama-theme',light?'light':'dark')} catch {}
    }
    if (panel.contains(e.target) && e.target.closest('a,button')) close(panel.contains(document.activeElement));
    else if (!menu.contains(e.target)) close();
  });
  menu.addEventListener('focusout',e=>{
    if (e.relatedTarget && !menu.contains(e.relatedTarget)) close();
  });
  document.addEventListener('keydown',e=>{
    if (menu.open && e.key==='Escape') {e.preventDefault();close(true)}
  });
  window.addEventListener('pageshow',()=>{
    close();
    try {themeRoot.classList.toggle('light',localStorage.getItem('rama-theme')==='light')} catch {}
  });
  matchMedia('(max-width:1023px)').addEventListener('change',()=>close(panel.contains(document.activeElement)));
  if (themeRoot===document.documentElement) {
    new ResizeObserver(([entry])=>{
      themeRoot.style.setProperty('--global-header-height',entry.target.getBoundingClientRect().height+'px');
    }).observe(menu.closest('header'));
  }
})();

} catch (error) {headerInitializationErrors.push(String(error));console.error(error)}

// CSS owns the cycles. Keep the current phase alive during the return to rest.
(() => {
  const brand=document.querySelector('.rama-brand');
  if (!brand) return;
  const reduce=matchMedia('(prefers-reduced-motion: reduce)');
  const mouse=matchMedia('(any-hover:hover) and (any-pointer:fine)');
  let lastPointer='', override='', timer, point=null, carried=false;
  // A new Chrome document can have no :hover target until the stationary mouse moves.
  // Hand off only a point over the brand, once, inside the same tab.
  const key='rama-header-pointer';
  window.addEventListener('pagehide',()=>{
    try {
      if (point && lastPointer==='mouse' && (brand.matches(':hover') || carried)) {
        sessionStorage.setItem(key,JSON.stringify({point,path:location.pathname,width:innerWidth,time:Date.now()}));
      } else sessionStorage.removeItem(key);
    } catch {}
  });
  function restore() {
    try {
      const hint=JSON.parse(sessionStorage.getItem(key));
      sessionStorage.removeItem(key);
      const historyVisit=performance.getEntriesByType('navigation')[0]?.type==='back_forward';
      if (hint && hint.width===innerWidth && Date.now()-hint.time<30000 &&
          (hint.path===location.pathname || historyVisit || document.referrer.startsWith(location.origin+'/')) &&
          brand.contains(document.elementFromPoint(...hint.point))) {
        point=hint.point;lastPointer='mouse';carried=true;
      }
    } catch {}
    sync();
  }
  function clearHint(e) {
    if (!carried) return;
    carried=false;
    if (!brand.contains(e.target)) {point=null;sync()}
  }
  document.addEventListener('pointermove',clearHint,true);
  document.addEventListener('pointerdown',clearHint,true);
  function sync(over) {
    clearTimeout(timer);
    const blocked=document.hidden || reduce.matches || override==='stop';
    brand.toggleAttribute('data-inhibit',blocked);
    const inside=over!==false && (brand.matches(':hover') || carried) && (lastPointer==='mouse' || (!lastPointer && mouse.matches));
    if (!blocked && (inside || override==='start')) {
      brand.setAttribute('data-cycle','');
      brand.removeAttribute('data-returning');
    } else if (!blocked && brand.hasAttribute('data-cycle')) {
      brand.setAttribute('data-returning','');
      timer=setTimeout(clear,780);
    } else clear();
  }
  function clear() {
    brand.removeAttribute('data-cycle');
    brand.removeAttribute('data-returning');
  }
  function pointer(e) {
    brand.removeAttribute('data-outside');
    point=[e.clientX,e.clientY];
    const type=e.pointerType || (mouse.matches?'mouse':'');
    if (type===lastPointer && brand.hasAttribute('data-cycle') && !brand.hasAttribute('data-returning')) return;
    lastPointer=type;
    brand.toggleAttribute('data-touch',type==='touch' || type==='pen');
    sync();
  }
  brand.addEventListener('pointerenter',pointer);
  brand.addEventListener('pointermove',pointer);
  brand.addEventListener('pointerleave',()=>{
    brand.setAttribute('data-outside','');
    point=null;carried=false;sync(false);
  });
  brand.addEventListener('pointercancel',()=>{lastPointer='';clear()});
  window.addEventListener('pageshow',restore);
  window.addEventListener('focus',sync);
  document.addEventListener('visibilitychange',sync);
  reduce.addEventListener('change',sync);
  mouse.addEventListener('change',sync);
  restore();
  if (new URLSearchParams(location.search).get('debugMotion')==='1') {
    showMotionDiagnostics(brand,()=>({lastPointer,override,carried}),mode=>{override=mode;sync()});
  }
})();

function showMotionDiagnostics(brand, input, setMode) {
  const panel=document.createElement('aside');
  panel.className='motion-diagnostics';
  panel.setAttribute('aria-label','Диагностика анимации шапки');
  panel.innerHTML='<strong>Диагностика шапки</strong><pre tabindex="0"></pre><div>' +
    '<button type="button" data-mode="start">Запустить анимацию</button>' +
    '<button type="button" data-mode="stop">Остановить анимацию</button>' +
    '<button type="button" data-mode="">По наведению</button>' +
    '<button type="button" data-copy>Копировать диагностику</button></div><output role="status"></output>';
  document.body.append(panel);
  const output=panel.querySelector('pre'), feedback=panel.querySelector('output');
  const names=['.leaves-left','.leaves-lower','.crown-rays','.draw-pose','.rama-title'];
  const assets={}, errors=[...headerInitializationErrors];
  const css=document.querySelector('link[href*="masthead.css"]');
  const revision=url=>new URL(url).searchParams.get('v');
  const script=document.querySelector('script[src*="global-navigation.js"]');
  // Resolve the actual versioned URLs from the loaded stylesheet, also under reduced motion.
  try {
    const rules=Array.from(css.sheet.cssRules,r=>r.cssText).join('\n');
    for (const [,path] of rules.matchAll(/url\(["']?([^)"']+\.webp[^)"']*)["']?\)/g)) {
      if (path in assets) continue;
      assets[path]='загрузка';
      const img=new Image();
      img.src=new URL(path,css.href).href;
      img.decode().then(()=>{assets[path]=img.naturalWidth+' × '+img.naturalHeight},()=>{assets[path]='ошибка загрузки'});
    }
  } catch (e) {errors.push(e.message)}
  for (const name of names) if (!brand.querySelector(name)) errors.push('Отсутствует '+name);
  let lastHoverSample=null;
  function render() {
    const media=Object.fromEntries(['prefers-reduced-motion:reduce','hover:hover','any-hover:hover','pointer:fine',
      'any-pointer:fine','pointer:coarse','any-pointer:coarse'].map(q=>[q,matchMedia('('+q+')').matches]));
    const layers=Object.fromEntries(names.map(name=>{
      const el=brand.querySelector(name);
      if (!el) return [name,null];
      const style=getComputedStyle(el);
      return [name,{transform:style.transform,opacity:style.opacity,pose:name==='.draw-pose'?style.backgroundPosition:null,animations:el.getAnimations().map(a=>({
        name:a.animationName,state:a.playState,ms:Math.round(a.currentTime||0)}))}];
    }));
    const hovered=brand.matches(':hover'), state=input();
    const report={build:revision(css.href)+' / '+revision(script.src),browser:navigator.userAgent,
      viewport:[innerWidth,innerHeight],devicePixelRatio,maxTouchPoints:navigator.maxTouchPoints,media,
      ...state,hovered,mouseInside:(state.carried || hovered) && !brand.hasAttribute('data-touch'),visibility:document.visibilityState,
      focused:document.hasFocus(),active:brand.hasAttribute('data-cycle') && !brand.hasAttribute('data-returning'),
      activeAnimations:brand.getAnimations({subtree:true}).length,layers,assets,errors};
    if (hovered && !state.override && report.active) lastHoverSample={time:new Date().toISOString(),layers};
    report.lastHoverSample=lastHoverSample;
    output.textContent=JSON.stringify(report,null,2);
    return output.textContent;
  }
  panel.addEventListener('click',async event=>{
    const button=event.target.closest('button');
    if (!button) return;
    if (button.hasAttribute('data-copy')) {
      try {await navigator.clipboard.writeText(render());feedback.textContent='Диагностика скопирована.'}
      catch {
        const range=document.createRange();range.selectNodeContents(output);
        const selection=getSelection();selection.removeAllRanges();selection.addRange(range);
        feedback.textContent='Текст выделен. Скопируйте его сочетанием Ctrl+C или ⌘C.';
      }
    } else {
      setMode(button.dataset.mode);
      feedback.textContent=matchMedia('(prefers-reduced-motion:reduce)').matches
        ? 'В системе включено уменьшение движения.' : button.textContent;
      render();
    }
  });
  render();
  let timer;
  function refresh() {
    clearInterval(timer);
    if (!document.hidden) {render();timer=setInterval(render,400)}
  }
  window.addEventListener('pagehide',()=>clearInterval(timer));
  window.addEventListener('pageshow',refresh);
  document.addEventListener('visibilitychange',refresh);
  refresh();
}
