(() => {
  let frame=document.querySelector('.watch-player');
  const topics=document.querySelector('.watch-topics');
  const heading=document.querySelector('[data-current-chapter]');
  const youtube=document.querySelector('[data-youtube]');
  const share=document.querySelector('[data-current-share]');
  const base={frame:frame.src,youtube:youtube.href,share:share.dataset.shareUrl,title:share.dataset.shareTitle};
  const clips=new Map();
  for (const row of document.querySelectorAll('li[data-seconds]')) {
    if (!clips.has(row.dataset.seconds)) clips.set(row.dataset.seconds,row);
  }
  const catalogLinks=[...document.querySelectorAll('[data-catalog-return]')].map(link=>[link,link.href]);
  const project=new URL(document.querySelector('#home').href);
  const key='rama-watch-departure';
  let departure;
  try {
    departure=JSON.parse(sessionStorage.getItem(key));
    sessionStorage.removeItem(key);
  } catch {}
  const arrival=performance.getEntriesByType('navigation')[0]?.type;
  // Consume only an observed same-tab link to this exact watch URL from this project.
  if (arrival==='navigate' && departure?.to===location.href && document.referrer &&
      new URL(document.referrer).href===departure.referrer && document.referrer.startsWith(project.href) &&
      history.length>1) {
    history.replaceState({...history.state,watchDistance:1},'');
    if (topics) topics.open=departure.topicsOpen;
  } else if (topics) {
    topics.open=false;
  }

  const favorite=document.querySelector('[data-watch-favorite]');
  function updateFavorite(row) {
    // Older catalog links can also select an untimed record by its DOM id.
    const record=row || document.getElementById(location.hash.slice(1));
    const id=record?.querySelector(':scope > [data-favorite-slot]')?.dataset.favoriteSlot || favorite.dataset.watchFavorite;
    if (favorite.firstElementChild?.dataset.bookmark!==id) favorite.innerHTML=RamaFavorites.button(id,true);
  }
  let activeRow;
  function selectChapter() {
    const row=clips.get(new URL(location.href).searchParams.get('t'));
    activeRow?.removeAttribute('aria-current');
    row?.setAttribute('aria-current','time');
    activeRow=row;
    updateFavorite(row);
    const title=row?.querySelector('.chapter-name').textContent || '';
    const src=base.frame+(row ? '?start='+row.dataset.seconds : '');
    // A fresh frame navigates directly to the requested time. Navigating an already
    // loaded child frame can add another Back step for a single chapter selection.
    if (frame.src!==src) {
      const next=frame.cloneNode(false);
      next.src=src;
      frame.replaceWith(next);
      frame=next;
    }
    heading.textContent=title;
    youtube.href=row?.querySelector('.youtube-time').href || base.youtube;
    share.dataset.shareUrl=row?.querySelector('.time-link').href || base.share;
    share.dataset.shareTitle=title || base.title;
    for (const [link,href] of catalogLinks) link.href=href+(row ? '&clip='+encodeURIComponent(row.id) : '');
  }
  document.addEventListener('click',event=>{
    const link=event.target.closest('a');
    if (!link || event.defaultPrevented || event.button!==0 || event.ctrlKey || event.metaKey ||
        event.shiftKey || event.altKey || link.target==='_blank') return;
    if (link.hasAttribute('data-watch-close')) {
      event.preventDefault();
      const distance=history.state?.watchDistance;
      if (Number.isSafeInteger(distance) && distance>0 && distance<history.length) history.go(-distance);
      else location.replace(project.href);
    } else if (link.hasAttribute('data-watch-top')) {
      event.preventDefault();
      document.querySelector('.watch-heading h1').focus({preventScroll:true});
      window.scrollTo({top:0,behavior:'instant'});
    } else if (link.matches('.chapter-list .time-link,.chapter-list .chapter-name')) {
      event.preventDefault();
      if (location.href!==link.href) {
        const distance=history.state?.watchDistance;
        history.pushState(distance ? {watchDistance:distance+1} : null,'',link.href);
      }
      selectChapter();
      frame.scrollIntoView({block:'start'});
    }
  });
  window.addEventListener('hashchange',()=>updateFavorite(activeRow));
  window.addEventListener('popstate',selectChapter);
  selectChapter();
})();
