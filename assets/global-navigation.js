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

// Let the actual pointer choose the interaction on mixed mouse/touch devices.
(() => {
  const brand=document.querySelector('.rama-brand');
  if (!brand?.animate) return;
  const reduced=matchMedia('(prefers-reduced-motion:reduce)');
  const layers=[
    ['.leaves-left','transform','translateX(0px) rotate(0deg)','translateX(1.8px) rotate(3.8deg)',5400],
    ['.leaves-lower','transform','translateX(0px) rotate(0deg)','translateX(-1.8px) rotate(-3deg)',6500],
    ['.crown-rays','opacity','0','0.96',5600],
    ['.rama-title','transform','translateY(0px)','translateY(-3.5px)',5800]
  ].map(([selector,property,rest,peak,duration])=>({el:brand.querySelector(selector),property,rest,peak,duration}));
  let mouseInside=false, active=false;
  function update() {
    const enabled=!reduced.matches && !document.hidden;
    const run=enabled && mouseInside;
    if (enabled && active===run) return;
    active=run;
    for (const layer of layers) {
      const {el,property,rest,peak,duration}=layer;
      const previous=layer.animation;
      const current=getComputedStyle(el)[property];
      previous?.cancel();
      layer.animation=null;
      if (!enabled) continue;
      if (run) {
        // On re-entry, join the loop at its peak from the visible return position.
        const loop=()=>{
          layer.animation=el.animate([{[property]:rest,easing:'ease-in-out'},
            {[property]:peak,easing:'ease-in-out'},{[property]:rest}],{duration,iterations:Infinity});
        };
        if (previous) {
          const join=el.animate([{[property]:current},{[property]:peak}],{duration:duration/2,easing:'ease-in-out'});
          layer.animation=join;
          join.onfinish=()=>{
            if (active && layer.animation===join) {loop();layer.animation.currentTime=duration/2}
          };
        } else loop();
      } else {
        const back=el.animate([{[property]:current},{[property]:rest}],{duration:760,easing:'ease-out'});
        layer.animation=back;
        back.onfinish=()=>{if (layer.animation===back) layer.animation=null};
      }
    }
  }
  function pointer(event) {
    mouseInside=event.pointerType==='mouse';
    update();
  }
  function leave() {mouseInside=false;update()}
  brand.addEventListener('pointerenter',pointer);
  brand.addEventListener('pointermove',pointer);
  brand.addEventListener('pointerleave',leave);
  brand.addEventListener('pointercancel',leave);
  reduced.addEventListener('change',update);
  document.addEventListener('visibilitychange',()=>document.hidden?leave():update());
  window.addEventListener('blur',leave);
})();
