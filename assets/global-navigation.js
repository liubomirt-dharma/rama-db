// Shared by the catalog and by the small, statically rendered index and watch pages.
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
  const labels=[...nav.querySelectorAll(':scope > .nav-item,.header-secondary .nav-item')];
  const wide=matchMedia('(min-width:1400px)');
  function fitHeader() {
    const gap=parseFloat(getComputedStyle(nav).columnGap);
    const width=labels.reduce((sum,link)=>sum+link.scrollWidth,0)+gap*(labels.length-1);
    nav.classList.toggle('wide-row',wide.matches && width+8<=nav.clientWidth);
  }
  const headerObserver=new ResizeObserver(fitHeader);
  headerObserver.observe(nav);
  for (const link of labels) headerObserver.observe(link);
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

// Animate only the masked leaves, upper rays and lettering, over the original still artwork.
(() => {
  const brand=document.querySelector('.rama-brand');
  const motion=matchMedia('(hover:hover) and (pointer:fine) and (prefers-reduced-motion:no-preference)');
  const layers=[
    ['.leaves-left','transform','rotate(0deg)','rotate(1.8deg)',6200],
    ['.leaves-lower','transform','rotate(0deg)','rotate(-1.6deg)',7400],
    ['.crown-rays','opacity','0','0.52',6800],
    ['.rama-title','transform','translateY(0px)','translateY(-1.5px)',7200]
  ].map(([selector,property,rest,peak,duration])=>({el:brand.querySelector(selector),property,rest,peak,duration}));
  let active=false;
  function update(hovered) {
    const run=hovered && motion.matches && !document.hidden && document.hasFocus();
    if (active===run) {
      if (!motion.matches || document.hidden) for (const layer of layers) layer.animation?.cancel();
      return;
    }
    active=run;
    for (const layer of layers) {
      const {el,property,rest,peak,duration}=layer;
      const current=getComputedStyle(el)[property];
      layer.animation?.cancel();
      if (run) {
        // Scale motion up from the current position when re-entering during a return.
        const intro=el.animate([{[property]:current},{[property]:rest}],{duration:220,easing:'ease-out'});
        layer.animation=intro;
        intro.onfinish=()=>{
          if (layer.animation===intro && active)
            layer.animation=el.animate([{[property]:rest,easing:'ease-in-out'},{[property]:peak,easing:'ease-in-out'},{[property]:rest}],
              {duration,iterations:Infinity});
        };
      } else if (motion.matches && !document.hidden) {
        layer.animation=el.animate([{[property]:current},{[property]:rest}],{duration:320,easing:'ease-out'});
      }
    }
  }
  if (!brand.animate) return;
  brand.addEventListener('pointerenter',()=>update(true));
  brand.addEventListener('pointerleave',()=>update(false));
  const resume=()=>update(brand.matches(':hover'));
  motion.addEventListener('change',resume);
  document.addEventListener('visibilitychange',resume);
  window.addEventListener('blur',()=>update(false));
  window.addEventListener('focus',resume);
})();
