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
