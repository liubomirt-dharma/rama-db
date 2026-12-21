'use strict';
const $=id=>document.getElementById(id), db=window.RAMA_DB||{sections:[],categories:[],videos:[],items:[],people:[]};
const safe=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const norm=v=>String(v??'').toLowerCase().replace(/ё/g,'е').normalize('NFKC');
const searchAliases = new Map(db.people.flatMap(p=>(p.aliases || []).map(alias=>[norm(alias),norm(p.name)])));
function searchText(q) {
  let value=norm(q).trim();
  if (searchAliases.has(value)) return searchAliases.get(value);
  // A short name can be part of another person's full name (Чайтанья Чандра Чаран).
  for (const [alias,name] of searchAliases) {
    if (!name.includes(alias)) value=value.replaceAll(alias,name);
  }
  return value;
}
const tokens=q=>searchText(q).match(/"[^"]+"|[\p{L}\p{N}]+/gu)?.map(s=>s.replace(/"/g,''))||[];
const catMap=new Map(db.categories.map(c=>[c.id,c])), vidMap=new Map(db.videos.map(v=>[v.id,v]));
const chapters=new Map();for(const item of db.items){if(!chapters.has(item.video))chapters.set(item.video,[]);chapters.get(item.video).push(item)}
const catNames=ids=>ids.map(c=>catMap.get(c)?.name||'').join(' ');
const byId=new Map();
const typeName={fragment:'Фрагмент',video:'Полное видео',overview:'Обзор',service:'Служебный фрагмент'};
const videoText=new Map(db.videos.map(v=>[v.id,norm([v.title,...(v.descriptions||[]),...(v.references||[]).map(r=>r.text),v.date].join(' '))]));
const index=db.items.map(i=>{const v=vidMap.get(i.video)||{};return {...i,v,titleIndex:norm(i.title),topicIndex:norm(i.title+' '+catNames(i.cats||[])+' '+(i.keywords||[]).join(' ')),videoIndex:videoText.get(i.video)||''}});
function isTimedFragment(item) {
  return item.type==='fragment' && Number.isInteger(item.seconds) && item.seconds>=0;
}
const fragments = index.filter(isTimedFragment);
const chapterVideos = new Set(fragments.map(item=>item.video));
const videoIndex = [...vidMap.values()].map(v => {
  const items = chapters.get(v.id) || [];
  const cats = [...new Set(items.filter(i=>i.type!=='service').flatMap(i=>i.cats || []))];
  const topics = items.map(i=>[i.title,...(i.keywords || [])].join(' '));
  return {
    id:'video:'+v.id, video:v.id, v, title:v.title, type:'video', cats,
    titleIndex:norm(v.title), topicIndex:norm([v.title,catNames(cats),...topics].join(' ')),
    videoIndex:videoText.get(v.id)
  };
});
for(const i of [...index,...videoIndex])byId.set(i.id,i);
// Имена из публичных меток каталога. Связи вычисляются по точному совпадению.
const people = new Map(db.people.map(profile => [profile.name, {...profile, items:new Set(), videos:new Set()}]));
for (const item of db.items) {
  for (const keyword of item.keywords || []) {
    const entry = people.get(keyword);
    if (entry) {
      if (isTimedFragment(item)) entry.items.add(item.id);
      entry.videos.add(item.video);
    }
  }
}
const collator = new Intl.Collator('ru', {sensitivity:'accent'});
const publicPeople = [...people.values()].filter(entry => entry.videos.size)
  .sort((a,b) => collator.compare(a.name,b.name));
const initialOf = name => [...name.trim().normalize('NFC').toLocaleUpperCase('ru')][0];
const initials = new Set(publicPeople.map(entry => initialOf(entry.name)));
const alphabet = new Set([...'АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ', ...initials]);
const personCount = n => quantity(n,'личность','личности','личностей');
const plural = new Intl.PluralRules('ru');
function displayPeople(letter = '') {
  const selected = initials.has(letter) ? letter : '';
  const entries = selected ? publicPeople.filter(p => initialOf(p.name) === selected) : publicPeople;
  for (const button of $('peopleAlphabet').children) {
    button.setAttribute('aria-pressed', String(button.dataset.letter === selected));
  }
  $('letterCount').textContent = selected ? `На букву «${selected}»: ${personCount(entries.length)}` : '';
  $('peopleList').innerHTML = entries.map(entry => `<li><a href="#${new URLSearchParams({person:entry.id})}"><span>${safe(entry.name)}</span><small aria-label="Видеофрагментов: ${entry.items.size}, видео: ${entry.videos.size}">${entry.items.size ? quantity(entry.items.size,'фрагмент','фрагмента','фрагментов')+' · ' : ''}${entry.videos.size} видео</small></a></li>`).join('');
}
$('peopleAlphabet').innerHTML = ['', ...alphabet].map(letter =>
  `<button type="button" data-letter="${safe(letter)}" ${letter && !initials.has(letter) ? 'disabled' : ''}>${safe(letter || 'Все')}</button>`
).join('');
$('peopleAlphabet').onclick = event => {
  const button = event.target.closest('button[data-letter]');
  if (!button || button.disabled) return;
  history.replaceState({...history.state, letter:button.dataset.letter, directoryY:0}, '');
  displayPeople(button.dataset.letter);
};
$('peopleList').addEventListener('click', event => {
  const link = event.target.closest('a');
  if (link) history.replaceState({...history.state, directoryY:window.scrollY, selectedLink:link.hash}, '');
});
$('directoryCount').textContent = 'Всего: ' + personCount(publicPeople.length);
const expandedVideos = new Set();
let onlyVideos=false, untimedCount=0;
function videoResults() {
  return !savedOnly && (mode === 'videos' || onlyVideos);
}
function layoutTab() { return videoResults() ? 'videos' : mode }
$('peopleTotal').textContent=publicPeople.length;
let directoryOpen=false, person='', source='', linkedChapter='';
try{if(localStorage.getItem('rama-theme')==='light')document.body.classList.add('light')}catch(e){}
const archive=createShellingPanel(db.items,vidMap,()=>{limit=24;render(true)});
function archiveActive(){return category==='shelling' && !savedOnly && !directoryOpen}
let category='',section='',mode='items',savedOnly=false,limit=24,last=[],searchTimer; function readLocation(){
const params=new URLSearchParams(location.hash.slice(1));
expandedVideos.clear();
directoryOpen=params.get('directory')==='people';
source=vidMap.has(params.get('source'))?params.get('source'):'';
const clip = byId.get(params.get('clip'));
linkedChapter = source && clip?.video === source ? clip.id : '';
const requestedPerson=params.get('person');
const profile=db.people.find(p=>p.id===requestedPerson || p.name===requestedPerson || p.aliases?.includes(requestedPerson));
person=profile?.name || '';
if (requestedPerson==='Тривикрама дас') directoryOpen=true;
savedOnly=params.get('saved')==='1';
mode=params.get('mode')==='videos' || params.get('kind')==='video' ? 'videos' : 'items';limit=24;$('sort').value='relevance';
$('search').value=params.get('q')||'';category=catMap.has(params.get('cat'))?params.get('cat'):'';section=db.sections.some(s=>s.id===params.get('section'))?params.get('section'):'';category ||= db.sections.find(s=>s.id===section)?.category || '';if(category)section='';if(['relevance','new','old'].includes(params.get('sort'))) $('sort').value=params.get('sort');$('scope').value=params.get('scope')==='context'?'context':'topic';
archive.activate(archiveActive());archive.read(params);
}
readLocation();
function hasResultsRoute() {
  return person || source || category || section || savedOnly || $('search').value ||
    mode==='videos' || location.hash==='#kind=fragment';
}
// Routed entries position the heading explicitly; the browser's saved pixel
// offset can refer to a different viewport and cover it with the sticky header.
if (hasResultsRoute()) history.scrollRestoration='manual';
function focusRoutedView(){
  if ($('topicDrawer').open) closeTopics();
  if (directoryOpen) {
    const state = history.state;
    const link = state?.selectedLink && [...$('peopleList').querySelectorAll('a')].find(a => a.hash === state.selectedLink);
    (link || $('peopleTitle')).focus({preventScroll:true});
    window.scrollTo({top:state?.directoryY || 0,behavior:'instant'});
  }
  else if(hasResultsRoute()){jumpResults();$('heading').focus({preventScroll:true})}
  if (location.hash === '#indexes') {
    $('indexes').scrollIntoView();
    $('indexes').querySelector('a').focus({preventScroll:true});
  }
  if (linkedChapter) { openItem(linkedChapter); linkedChapter=''; }
}
// A directory opened from another public page can return through native history.
if (directoryOpen && !history.state && history.length > 1 && document.referrer) {
  const previous = new URL(document.referrer);
  const project = new URL('./',location.href);
  if (previous.origin===project.origin && previous.pathname.startsWith(project.pathname) &&
      previous.pathname!==location.pathname) history.replaceState({fromSite:true},'');
}
let pendingDirectoryReturn;
function showDirectory(opener) {
  if (directoryOpen) return;
  const from={hash:location.hash, y:window.scrollY, limit, opener:opener?.id};
  if ($('topicDrawer').open) closeTopics();
  history.pushState({fromCatalog:from},'', '#directory=people');
  readLocation(); categories(); render(); focusRoutedView();
}
function closeDirectory() {
  if (!directoryOpen) return;
  pendingDirectoryReturn=history.state?.fromCatalog;
  if (pendingDirectoryReturn || history.state?.fromSite) history.back();
  else {
    history.replaceState(null,'',location.pathname+location.search);
    readLocation(); categories(); render();
    window.scrollTo(0,0);
  }
}
$('peopleNav').onclick=e=>{
  if(e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
  e.preventDefault();showDirectory();
};
for (const button of $('peopleDirectory').querySelectorAll('[data-close-directory]')) button.onclick=closeDirectory;
document.addEventListener('keydown',e=>{
  if(!e.defaultPrevented && directoryOpen && e.key==='Escape' && !document.querySelector('dialog[open]')) closeDirectory();
});
window.addEventListener('hashchange',()=>{
  readLocation();
  const restore=pendingDirectoryReturn;
  pendingDirectoryReturn=null;
  if (restore?.hash===location.hash) limit=restore.limit;
  categories();render();
  if (restore?.hash===location.hash) {
    const opener = $(restore.opener);
    const fallback = $('peopleNav').offsetHeight ? $('peopleNav') : $('mobileCategories');
    (opener?.offsetHeight ? opener : fallback).focus({preventScroll:true});
    window.scrollTo({top:restore.y,behavior:'instant'});
  } else focusRoutedView();
});
function yt(id,t){return 'https://www.youtube.com/watch?v='+encodeURIComponent(id)+(t!=null?'&t='+Number(t)+'s':'')}
function timestamp(t){if(t==null)return '';const n=Number(t);return [Math.floor(n/3600),Math.floor(n%3600/60),n%60].map(x=>String(x).padStart(2,'0')).join(':')}
function linkURL(s){try{const u=new URL(s);return ['https:','http:'].includes(u.protocol)?u.href:''}catch{return ''}}
let highlightQuery, highlightPattern;
function hl(value) {
  const text = String(value ?? '');
  const query = $('search').value;
  if (highlightQuery !== query) {
    highlightQuery = query;
    const ts = tokens(query).sort((a,b) => b.length - a.length);
    highlightPattern = ts.length ? new RegExp(ts.map(t=>t.replace(/[.*+?^${}()|[\]\\]/g,'\\$&').replace(/е/g,'[её]')).join('|'),'giu') : null;
  }
  if (!highlightPattern) return safe(text);
  let html = '', offset = 0;
  for (const match of text.matchAll(highlightPattern)) {
    html += safe(text.slice(offset,match.index)) + '<mark>' + safe(match[0]) + '</mark>';
    offset = match.index + match[0].length;
  }
  return html + safe(text.slice(offset));
}
function score(i,ts){let s=0;const contextual=videoResults()||$('scope').value==='context';for(const t of ts){if(i.titleIndex.includes(t))s+=12;else if(i.topicIndex.includes(t))s+=6;else if(contextual&&i.videoIndex.includes(t))s+=1;else return -1}return s}
function countCats(){const m=new Map();for(const i of fragments)for(const c of i.cats||[])m.set(c,(m.get(c)||0)+1);return m}const counts=countCats();
function inSection(i,id){return i.cats?.some(c=>catMap.get(c)?.section===id)}
const sectionCounts=new Map(db.sections.map(s=>[s.id,fragments.filter(i=>inSection(i,s.id)).length]));
const videoCounts=new Map(db.categories.map(c=>[c.id,videoIndex.filter(i=>i.cats.includes(c.id)).length]));
const videoSectionCounts=new Map(db.sections.map(s=>[s.id,videoIndex.filter(i=>inSection(i,s.id)).length]));
// The same scroll container lives in the rail and in the modal drawer.
const panel = $('categoryPanel');
const returning = performance.getEntriesByType('navigation')[0]?.type === 'back_forward';
const storedNav = returning ? history.state?.catalog : null;
const restoredTopics=new Set(storedNav?.topics || []);
let panelTop = storedNav?.top || 0;
const openBranches = new Set(storedNav?.open || []);
let departureLink;
function saveNavigation() {
  rememberBranches();
  const catalog = {
    top:panel.clientHeight ? panel.scrollTop : panelTop, open:[...openBranches],
    limit, expanded:[...expandedVideos], closed:[...closedGroups], y:window.scrollY,
    topics:[...$('results').querySelectorAll('.record-info:has(.watch-topics[open])')].map(record=>record.dataset.record),
    link:departureLink, modal:$('detail').open ? {id:detailOrigin.id,top:$('detail').scrollTop,
      openerClass:detailOrigin.opener?.className,y:detailOrigin.y,
      topics:!!$('detail').querySelector('.watch-topics[open]')} : null
  };
  history.replaceState({...history.state, catalog}, '');
}
panel.addEventListener('scroll', () => {
  if (panel.clientHeight) panelTop = panel.scrollTop;
}, {passive:true});
document.addEventListener('click', event => {
  const link=event.target.closest('a[href]');
  if (!link || link.target==='_blank' || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  if (link.origin===location.origin && link.pathname!==location.pathname) {
    const region = link.closest('#detail, #results, #indexes, #stats');
    departureLink = region && {region:region.id, href:link.getAttribute('href'), className:link.className,
      offset:link.getBoundingClientRect().top};
    saveNavigation();
  }
});
window.addEventListener('pagehide',saveNavigation);
function rememberBranches() {
  for (const branch of panel.querySelectorAll('details')) {
    if (branch.open) openBranches.add(branch.dataset.branch);
    else openBranches.delete(branch.dataset.branch);
  }
}
panel.addEventListener('toggle', rememberBranches, true);
function revealTopic(restore=false) {
  if (!panel.clientHeight) return;
  if (restore) panel.scrollTop = panelTop;
  const active = panel.querySelector('[aria-current="page"]');
  if (active) {
    const box = panel.getBoundingClientRect(), row = active.getBoundingClientRect();
    if (row.top < box.top) panel.scrollTop += row.top - box.top - 8;
    else if (row.bottom > box.bottom) panel.scrollTop += row.bottom - box.bottom + 8;
  }
  panelTop = panel.scrollTop;
}
const availableTopics = db.categories.filter(c=>c.active!==false && videoCounts.get(c.id));
function topicButton(row, isSection=false, root=false) {
  const attr = isSection ? 'data-section-select' : 'data-cat';
  const label = isSection ? 'Все видеофрагменты раздела' : row.name;
  // Supply discretionary breaks for browsers without a Russian hyphenation dictionary.
  const menuLabel = safe(label).replace('псевдотрансцендентализм', 'псевдо&shy;транс&shy;цен&shy;ден&shy;та&shy;лизм');
  return `<button class="cat ${root?'root-topic':isSection?'sectionlink':row.parent?'child':''}" ${attr}="${safe(row.id)}"><span>${menuLabel}</span><small></small></button>`;
}
function branch(row, isSection=false) {
  if (isSection && row.category) return topicButton(catMap.get(row.category),false,true);
  const children = availableTopics.filter(c => isSection ? c.section===row.id && !c.parent : c.parent===row.id);
  if (!children.length) return isSection ? '' : topicButton(row);
  const key = (isSection?'section:':'cat:') + row.id;
  return `<details data-branch="${safe(key)}" ${openBranches.has(key)?'open':''}><summary>${safe(row.name)} <small></small></summary>${topicButton(row,isSection)}${children.map(child=>branch(child)).join('')}</details>`;
}
function matchesCollection(i) {
  const selectedPerson=people.get(person);
  return (!source || i.video===source)
      && (!selectedPerson || (i.id.startsWith('video:') ? selectedPerson.videos.has(i.video) : selectedPerson.items.has(i.id)))
      && (!category || i.cats?.includes(category)) && (!section || inSection(i,section));
}

// Composition is independent of the current query, sort order and selected tab.
function updateComposition() {
  onlyVideos=false;
  untimedCount=0;
  if (directoryOpen || savedOnly || !(category || section || person || source)) return;
  const videos=videoIndex.filter(matchesCollection);
  onlyVideos=videos.length>0 && !fragments.some(matchesCollection);
  if (onlyVideos) mode='items';
  untimedCount=videos.filter(item=>!chapterVideos.has(item.video)).length;
}
let menuShowsVideos;
function categories() {
  updateComposition();
  if (!$('categories').childElementCount) {
    $('categories').innerHTML = db.sections.map(row=>branch(row,true)).join('');
  }
  const videos=videoResults();
  if (menuShowsVideos!==videos) {
    menuShowsVideos=videos;
    const categoryTotals=videos ? videoCounts : counts;
    const sectionTotals=videos ? videoSectionCounts : sectionCounts;
    for (const button of panel.querySelectorAll('.cat')) {
      const cat=button.dataset.cat;
      const count=(cat ? categoryTotals.get(cat) : sectionTotals.get(button.dataset.sectionSelect)) || 0;
      if (!cat) button.querySelector('span').textContent=videos ? 'Все видео раздела' : 'Все видеофрагменты раздела';
      const fullCount=cat ? videoCounts.get(cat) : videoSectionCounts.get(button.dataset.sectionSelect);
      const timedCount=cat ? counts.get(cat) : sectionCounts.get(button.dataset.sectionSelect);
      const label=!timedCount && fullCount ? fullCount+' видео' : count;
      button.querySelector('small').textContent=label;
      button.querySelector('small').setAttribute('aria-label',!timedCount && fullCount ? label : (videos ? 'Видео: ' : 'Видеофрагментов: ')+count);
      const summary=button.previousElementSibling;
      if (summary?.matches('summary')) summary.querySelector('small').textContent=label;
    }
  }
  const chain = [];
  for (let row=catMap.get(category); row; row=catMap.get(row.parent)) chain.unshift({cat:row.id,name:row.name});
  const group = db.sections.find(s=>s.id===(catMap.get(category)?.section || section));
  if (group && group.category!==category) chain.unshift({section:group.id,name:group.name});
  const path = $('topicPath');
  path.hidden = !chain.length;
  path.innerHTML = chain.map((row,i)=> i===chain.length-1
    ? `<span aria-current="page">${safe(row.name)}</span>`
    : `<a href="#${row.cat?'cat='+row.cat:'section='+row.section}">${safe(row.name)}</a>`).join('<span aria-hidden="true">›</span>');
  $('mobileCategories').setAttribute('aria-label',chain.length ? 'Темы · '+chain.at(-1).name : 'Темы');
  for (const el of panel.querySelectorAll('.cat.active, .current-branch')) {
    el.classList.remove('active','current-branch'); el.removeAttribute('aria-current');
  }
  const selected = category ? panel.querySelector(`[data-cat="${CSS.escape(category)}"]`) :
    section ? panel.querySelector(`[data-section-select="${CSS.escape(section)}"]`) : null;
  if (selected) {
    selected.classList.add('active');
    selected.setAttribute('aria-current','page');
    for (let d=selected.closest('details'); d; d=d.parentElement.closest('details')) {
      d.open=true; d.classList.add('current-branch');
    }
  }
  revealTopic();
}
function clearFilters(){archive.activate(false);directoryOpen=false;person='';source='';clearTimeout(searchTimer);$('search').value='';$('scope').value='topic';savedOnly=false;limit=24}
function jumpResults() {
  if ($('topicDrawer').open) closeTopics();
  const target = $('topicPath').hidden ? $('heading') : $('topicPath');
  const offset = document.querySelector('.sticky-navigation').getBoundingClientRect().height + 8;
  window.scrollBy({top:target.getBoundingClientRect().top - offset, behavior:'instant'});
}
// A newly selected topic opens its fragments. Direct URLs retain their explicit tab.
function selectTopic(cat, group, query=$('search').value) {
  savedOnly=false; directoryOpen=false; source=''; person='';
  mode='items'; category=cat; section=group; limit=24; expandedVideos.clear();
  $('search').value=query;
  categories(); render(true); jumpResults();
}
function selectTab(next) {
  mode=next; savedOnly=false; limit=24; expandedVideos.clear();
  categories(); render(true,next==='items');
}
function stats() {
  const entries = [
    [vidMap.size, 'Видео', '#mode=videos&sort=new'],
    [fragments.length, countNoun(fragments.length, 'Видеофрагмент', 'Видеофрагмента', 'Видеофрагментов'), '#kind=fragment'],
    [availableTopics.length, countNoun(availableTopics.length, 'Тематическая категория', 'Тематические категории', 'Тематических категорий'), 'topics/'],
    [publicPeople.length, countNoun(publicPeople.length, 'Личность', 'Личности', 'Личностей'), '#directory=people']
  ];
  $('stats').innerHTML = entries.map(([count, title, href]) => {
    const content = `<strong>${count.toLocaleString('ru-RU')}</strong><span>${title}</span>`;
    return `<a class="stat" href="${href}">${content}</a>`;
  }).join('');
  $('stats').querySelector('[href="#directory=people"]').onclick = $('peopleNav').onclick;

  if(db.preview||!db.items.length){$('notice').hidden=false;$('notice').innerHTML='<strong>Предварительная версия.</strong> '+(db.items.length?'Загружен только небольшой проверяемый образец из таблицы. ':'База ещё не импортирована. ')+'Полная база появится после сборки с исходным Excel.'}}
const layouts = ['list', 'grid', 'text'];
function preference(key, fallback) {
  try { return localStorage.getItem(key) ?? fallback } catch { return fallback }
}
function remember(key, value) {
  try { localStorage.setItem(key, value) } catch {}
}
function layoutPreference(tab, fallback) {
  const stored = preference('rama-layout-' + tab, fallback);
  return layouts.includes(stored) ? stored : fallback;
}
const views = {items: layoutPreference('items', 'list'), videos: layoutPreference('videos', matchMedia('(max-width:580px), (max-height:500px) and (pointer:coarse)').matches ? 'list' : 'grid')};
let groupEnabled = preference('rama-group', '0') === '1';
let groupedResults;
const closedGroups = new Set();
function countNoun(n,one,few,many) {
  return {one,few,many}[plural.select(n)] || many;
}
function quantity(n, one, few, many) {
  return n.toLocaleString('ru-RU') + ' ' + countNoun(n,one,few,many);
}
function thumbnail(video) {
  return `<span class="preview" aria-hidden="true"><img width="160" height="90" loading="lazy" alt="" src="https://i.ytimg.com/vi/${encodeURIComponent(video)}/mqdefault.jpg" onerror="this.hidden=true"></span>`;
}
function youtubeLink(video, seconds) {
  return `<a class="external" href="${safe(yt(video, seconds))}" target="_blank" rel="noopener noreferrer">YouTube ↗</a>`;
}
function keywordButton(item,k) {
  const city=archive.enabled && archive.city(k);
  return city && archive.meta(item.id)?.cities.includes(city)
    ? `<button data-event-place="${safe(city)}" aria-pressed="${archive.selected.has(city)}">${hl(k)}</button>`
    : `<button data-query="${safe(k)}" title="Поиск по метке">${hl(k)}</button>`;
}
const favoriteButton = RamaFavorites.button;
function videoCard(item) {
  const id = safe(item.id), video = item.v;
  const records = (chapters.get(video.id) || []).filter(isTimedFragment);
  return `<article class="result video-record">
    <h3><a href="video/${encodeURIComponent(video.id)}/">${hl(video.title)}</a></h3>
    ${views[layoutTab()] === 'text' ? '' : `<button class="thumb-link" data-open="${id}" aria-label="Смотреть полное видео">${thumbnail(video.id)}</button>`}
    <div class="meta">${safe(video.date)} ${records.length ? ` · <a href="#source=${encodeURIComponent(video.id)}">${recordQuantity(records)}</a>` : ''}</div>
    <div class="actions"><button class="primary" data-open="${id}">▷ Смотреть</button>
    ${youtubeLink(video.id)}
    ${favoriteButton(item.id)}</div>
    <details class="record-info" data-record="${safe(video.id)}" ${expandedVideos.has(video.id)?'open':''}>
    <summary>${records.length?'О выпуске и тайм-коды':'О выпуске'}</summary></details></article>`;
}
function recordQuantity(rows) {
  return rows.every(row=>row.type==='fragment')
    ? quantity(rows.length,'видеофрагмент','видеофрагмента','видеофрагментов')
    : quantity(rows.length,'запись','записи','записей');
}
function chapterLinks(item) {
  const href=safe(videoSharePath(item));
  return `<a class="time-link" href="${href}">${timestamp(item.seconds)||'Смотреть'}</a><a class="chapter-name" href="${href}">${hl(item.title)}</a>`;
}
const collapseControl = '<button type="button" class="collapse-record"><span aria-hidden="true">⌃</span> Свернуть</button>';
function episodeTopics(items) {
  const ids = [...new Set(items.flatMap(item=>item.cats || []))].filter(id=>catMap.get(id)?.active);
  if (!ids.length) return '';
  const links = ids.map(id=>`<a href="#cat=${encodeURIComponent(id)}">${safe(catMap.get(id).name)}</a>`);
  return `<details class="watch-topics"><summary>Темы выпуска (${ids.length})</summary>
    <nav class="topic-chips" aria-label="Темы выпуска">${links.join('')}</nav></details>`;
}
function recordContent(id) {
  const video = vidMap.get(id);
  const items = [...(chapters.get(id) || [])].sort((a,b)=>(a.seconds??Infinity)-(b.seconds??Infinity));
  const words = new Set(items.flatMap(i=>i.keywords || []));
  const links = (video.references || []).filter(r=>linkURL(r.url));
  return `<div class="record-content">
    ${episodeTopics(items)}
    ${chapterVideos.has(id) ? '<h4>Записи выпуска</h4>'+items.map(i=>`<div class="chapter">${chapterLinks(i)}${favoriteButton(i.id)}</div>`).join('') : ''}
    ${(video.descriptions||[]).map(d=>`<p>${hl(d)}</p>`).join('')}
    ${words.size ? '<h4>Ключевые слова</h4><div class="tags">'+[...words].map(k=>`<button data-query="${safe(k)}">${hl(k)}</button>`).join('')+'</div>' : ''}
    ${links.length ? '<h4>Дополнительные источники</h4>'+links.map(r=>`<p><a target="_blank" rel="noopener noreferrer" href="${safe(linkURL(r.url))}">${safe(r.text||r.url)} ↗</a></p>`).join('') : ''}
    ${collapseControl}
  </div>`;
}
function card(i, nested=false) {
  const id = safe(i.id);
  const video = i.v;
  const showImage = !nested && views[layoutTab()] !== 'text';
  const label = !category && catMap.get(i.cats?.[0])?.name;
  const tags = (i.keywords || []).map(k => keywordButton(i,k));
  if (label && !nested) tags.unshift(`<button data-cat="${safe(i.cats[0])}">${hl(label)}</button>`);
  const terms = tokens($('search').value);
  const context = $('scope').value === 'context' && terms.length
    ? video.descriptions?.find(text => terms.some(term => norm(text).includes(term)))
    : '';
  const description = i.description || context || ((i.type === 'video' || i.type === 'overview') && video.descriptions?.[0]);
  const source = !nested && video.title !== i.title ? hl(video.title) : '';
  const singleton = (archive.enabled ? archive.group==='video' : groupEnabled) && mode === 'items' && !nested;
  const info = !nested ? [source, archive.enabled && video.date ? 'Опубликовано: '+safe(video.date) : safe(video.date), singleton && recordQuantity([i])].filter(Boolean).join(' · ') : '';
  const event = archive.enabled && archive.meta(i.id);
  return `<article class="result">
    <h3><a href="${safe(videoSharePath(i))}">${eventTitle(i)}</a></h3>
    ${event?.inferred ? `<div class="event-date">${safe(eventLabel(event.spec))} · предположительный год по публикации видео</div>` : ''}
    ${event?.evidence ? `<div class="event-date">События: ${safe(eventLabel(event.spec))} · <button class="external" data-open="${safe(event.evidence[1])}" title="${safe(event.evidence[2])}">Источник даты</button></div>` : ''}
    ${showImage ? `<button class="thumb-link" data-open="${id}" aria-label="Открыть видео">${thumbnail(i.video)}</button>` : ''}
    ${description ? `<p class="excerpt">${context ? 'Из описания видео · ' : ''}${hl(description)}</p>` : ''}
    ${tags.length ? `<div class="tags">${tags.join('')}</div>` : ''}
    ${info ? `<div class="meta">${info}</div>` : ''}
    <div class="actions">
      ${i.seconds != null ? `<a class="stamp" href="${safe(videoSharePath(i))}" aria-label="Открыть с ${timestamp(i.seconds)}">${timestamp(i.seconds)}</a>` : `<span class="meta-type">${safe(typeName[i.type])}</span>`}
      <button class="primary" data-open="${id}">▷ Смотреть</button>
      ${youtubeLink(i.video, singleton ? null : i.seconds)}
      ${favoriteButton(i.id)}
    </div></article>`;
}
function groupResults() {
  const map = new Map();
  for (const item of last) {
    if (!map.has(item.video)) map.set(item.video, []);
    map.get(item.video).push(item);
  }
  const groups = [...map.values()];
  for (const items of groups) items.sort((a,b) => (a.seconds ?? Infinity) - (b.seconds ?? Infinity));
  return groups;
}
function eventTitle(item) {
  const quote=archive.enabled && archive.meta(item.id)?.quote;
  const pos=quote ? item.title.indexOf(quote) : -1;
  if(pos<0) return hl(item.title);
  return hl(item.title.slice(0,pos))+'<span class="event-date" title="Дата события">'+hl(quote)+'</span>'+hl(item.title.slice(pos+quote.length));
}
function archiveGroupCard(row) {
  return `<details class="video-group" data-video="${safe(row.key)}" ${closedGroups.has(row.key)?'':'open'}>
    <summary><span><strong>${safe(row.label)}</strong><small>${recordQuantity(row.items)}</small></span></summary>
    <div class="group-items">${row.items.map(i=>card(i)).join('')}</div>${collapseControl}</details>`;
}
function groupCard(items) {
  if (items.length === 1) return card(items[0]);
  const video = items[0].v;
  return `<details class="video-group" data-video="${safe(video.id)}" ${closedGroups.has(video.id) ? '' : 'open'}>
    <summary><span><strong>${hl(video.title)}</strong><small>${archive.enabled?'Опубликовано: ':''}${safe(video.date)} · ${recordQuantity(items)}</small></span>
    ${views[layoutTab()] === 'text' ? '' : thumbnail(video.id)}</summary>
    <div class="group-source">${youtubeLink(video.id)}</div>
    <div class="group-items">${items.map(i => card(i,true)).join('')}</div>${collapseControl}</details>`;
}
// Share only compact tracks. Expanded descriptions and chapters keep their natural height.
const trackSelectors = ['h3', '.meta', '.actions'];
let gridVideos = [];
const videoTrackObserver = new ResizeObserver(alignVideoRows);
function alignVideoRows() {
  const rows = new Map();
  for (const card of gridVideos) {
    const top = card.offsetTop;
    if (!rows.has(top)) rows.set(top, []);
    rows.get(top).push(card);
  }
  const updates = [];
  for (const row of rows.values()) {
    let template = '';
    if (row.length > 1) {
      const [title, meta, actions] = trackSelectors.map(selector =>
        Math.max(...row.map(card => card.querySelector(selector).getBoundingClientRect().height)));
      template = `${title}px auto ${meta}px ${actions}px auto`;
    }
    updates.push([row, template]);
  }
  for (const [row, tracks] of updates) {
    for (const card of row) card.style.gridTemplateRows = tracks;
  }
}
function observeVideoRows(results) {
  videoTrackObserver.disconnect();
  gridVideos = results.dataset.layout === 'grid' ? [...results.querySelectorAll(':scope > .video-record')] : [];
  for (const card of gridVideos) {
    for (const selector of trackSelectors) videoTrackObserver.observe(card.querySelector(selector));
  }
  alignVideoRows();
}
function paintResults(append=false) {
  const results = $('results');
  const grouping = videoResults() ? 'none' : archive.enabled ? archive.group : groupEnabled && mode==='items' ? 'video' : 'none';
  const grouped = grouping !== 'none';
  const eventGroups = grouped && grouping !== 'video';
  results.dataset.layout = views[layoutTab()];
  results.classList.toggle('grouped', grouped);
  for (const button of $('layouts').querySelectorAll('button')) {
    button.setAttribute('aria-pressed', String(button.dataset.layout === views[layoutTab()]));
  }
  $('groupOption').hidden = archive.enabled || videoResults();
  $('eventGrouping').hidden = !archive.enabled || videoResults();
  $('groupBy').checked = groupEnabled;
  if (grouped && !groupedResults) groupedResults = eventGroups ? archive.groupRows(last) : groupResults();
  const rows = grouped ? groupedResults : last;
  const visible = grouped ? Math.ceil(limit / 4) : limit;
  $('groupTools').hidden = videoResults() ? !rows.length : !grouped || !(eventGroups ? rows.length : rows.some(g => g.length > 1));
  $('count').textContent = grouping==='video'
    ? `Найдено: ${recordQuantity(last)} · ${rows.length} видео`
    : !savedOnly && !videoResults()
      ? `Найдено: ${recordQuantity(last)} · ${new Set(last.map(item=>item.video)).size} видео`
      : `Найдено: ${last.length.toLocaleString('ru-RU')}${videoResults()?' видео':''}`;
  const start = append ? results.childElementCount : 0;
  const html = rows.slice(start,visible).map(row => eventGroups ? archiveGroupCard(row) : grouped ? groupCard(row) : row.id.startsWith('video:') ? videoCard(row) : card(row)).join('');
  const terms = tokens($('search').value);
  const profiles = !rows.length && terms.length && !savedOnly && !category && !section && !source && !person
    ? publicPeople.filter(entry => terms.every(term => norm(entry.name).includes(term))) : [];
  if (append) results.insertAdjacentHTML('beforeend',html);
  else if (profiles.length) {
    $('count').textContent = 'В справочнике: ' + personCount(profiles.length);
    results.innerHTML = profiles.map(entry =>
      `<div class="empty"><a href="#person=${encodeURIComponent(entry.id)}">${safe(entry.name)} · ${entry.videos.size} видео</a></div>`
    ).join('');
  } else results.innerHTML = html || `<div class="empty"><strong>${savedOnly ? 'В избранном пока нет подходящих материалов.' : 'По выбранным условиям ничего не найдено.'}</strong><p>Измените запрос или снимите ограничения.</p><button class="subtle" data-clear-filters>Снять ограничения</button></div>`;
  $('more').hidden = rows.length <= visible;
  observeVideoRows(results);
}
$('layouts').onclick = e => {
  const button = e.target.closest('button[data-layout]');
  if (!button || views[layoutTab()] === button.dataset.layout) return;
  views[layoutTab()] = button.dataset.layout;
  remember('rama-layout-' + layoutTab(), views[layoutTab()]);
  paintResults();
};
$('groupBy').onchange = e => {
  groupEnabled = e.target.checked;
  remember('rama-group', groupEnabled ? '1' : '0');
  paintResults();
};
$('results').addEventListener('click', event => {
  const button = event.target.closest('.collapse-record');
  if (!button) return;
  const details = button.closest('details');
  const card = details.closest('.video-record') || details;
  details.open = false;
  details.querySelector('summary').focus({preventScroll:true});

  const top = card.getBoundingClientRect().top;
  const visibleTop = document.querySelector('header').getBoundingClientRect().bottom;
  const bottomBar = document.querySelector('.bottom-bar').getBoundingClientRect();
  const visibleBottom = bottomBar.height ? bottomBar.top : window.innerHeight;
  if (top < visibleTop || top >= visibleBottom) {
    window.scrollBy({top:top - visibleTop - 8,
      behavior:matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'});
  }
});
$('results').addEventListener('toggle', e => {
  const details = e.target;
  if (details.matches('.record-info') && details.isConnected) {
    const id = details.dataset.record;
    if (details.open) {
      expandedVideos.add(id);
      if (!details.querySelector('.record-content')) details.insertAdjacentHTML('beforeend',recordContent(id));
      const topics=details.querySelector('.watch-topics');
      if (topics && restoredTopics.delete(id)) topics.open=true;
    } else {
      expandedVideos.delete(id);
      details.querySelector('.record-content')?.remove();
    }
    return;
  }
  if (!e.target.matches('.video-group') || !e.target.isConnected) return;
  if (e.target.open) closedGroups.delete(e.target.dataset.video);
  else closedGroups.add(e.target.dataset.video);
}, true);
$('groupTools').onclick = e => {
  const button = e.target.closest('button');
  if (!button) return;
  const open = button.id === 'expandAll';
  if (videoResults()) {
    expandedVideos.clear();
    if (open) for (const item of last) expandedVideos.add(item.video);
    for (const record of $('results').querySelectorAll('.record-info')) record.open=open;
    return;
  }
  closedGroups.clear();
  if (!open) for (const items of groupedResults) closedGroups.add(items.key ?? items[0].video);
  for (const group of $('results').querySelectorAll('.video-group')) group.open = open;
};
function filterChips() {
  const filters = [
    ...(archive.enabled ? archive.chips() : []),
    ['source',vidMap.get(source)?.title], ['person', person], ['category',catMap.get(category)?.name],
    ['section',db.sections.find(s => s.id === section)?.name],
    ['search',$('search').value],
    ['scope',mode === 'items' && $('scope').value === 'context' && $('scope').selectedOptions[0].textContent]
  ].filter(([,label]) => label);
  $('activeFilters').innerHTML = filters.map(([key,label]) => `<button class="chip" data-remove="${key}" aria-label="Снять фильтр: ${safe(label)}">${safe(label)} ×</button>`).join(' ');
  $('filterToggle').textContent = filters.length ? 'Фильтры · '+filters.length : 'Фильтры';
  $('activeFilters').hidden = !filters.length;
  $('clearFilters').hidden = !filters.length;
}
$('activeFilters').onclick = e => {
  const key = e.target.closest('button')?.dataset.remove;
  if (!key) return;
  if(archive.enabled)archive.remove(key);
  if (key === 'category') category='';
  if (key === 'section') section='';
  if (key === 'person') person='';
  if (key === 'source') source='';
  if (key === 'search') $('search').value='';
  if (key === 'scope') $('scope').value='topic';
  limit=24; categories(); render(true);
};
function render(navigate=false,explicitFragments=false){
  document.documentElement.classList.toggle('favorites-view',savedOnly);
  clearTimeout(searchTimer);
  archive.activate(archiveActive());
  const collection = videoResults() && !category && !section && !person && !source && !$('search').value && !directoryOpen;
  const fragmentsHome=(explicitFragments || (location.hash==='#kind=fragment' && !navigate)) && !category && !section && !person && !source && !savedOnly && !directoryOpen && !$('search').value && !videoResults();
  if (fragmentsHome) $('allFragments').setAttribute('aria-current','page');
  else $('allFragments').removeAttribute('aria-current');
  if (collection) $('allVideos').setAttribute('aria-current','page');
  else $('allVideos').removeAttribute('aria-current');
  const shareTopic=$('shareTopic');
  shareTopic.hidden=!(category || section);
  if (!shareTopic.hidden) {
    shareTopic.dataset.shareUrl=category
      ? (category.split('-').includes('seminar')?'seminars/':'topics/')+encodeURIComponent(category)+'/'
      : 'sections/'+encodeURIComponent(section)+'/';
    shareTopic.dataset.shareTitle=category?catMap.get(category).name:db.sections.find(row=>row.id===section).name;
  }
  const viewTitle = directoryOpen ? 'Личности' : collection ? 'Все видео' : '';
  document.title = viewTitle ? viewTitle + ' · Центр изучения варнашрамы «Рама»' : 'Центр изучения варнашрамы «Рама» — Библиотека видео';
  for (const chip of $('quick').querySelectorAll('[data-shortcut]')) {
    const active = chip.hash === '#cat='+category || chip.hash === '#section='+section || directoryOpen && chip.hash === '#directory=people';
    if (active) chip.setAttribute('aria-current','page'); else chip.removeAttribute('aria-current');
  }
  for (const link of document.querySelectorAll('.headerinner [data-directory]')) {
    if (directoryOpen || person) link.setAttribute('aria-current','page');
    else link.removeAttribute('aria-current');
  }
  $('peopleDirectory').hidden=!directoryOpen;
  $('catalogPage').hidden=directoryOpen;
  if(directoryOpen){
    displayPeople(history.state?.letter);
    $('peopleNav').setAttribute('aria-current','page');
    return;
  }
  $('peopleNav').removeAttribute('aria-current');
  const ts=tokens($('search').value),sort=$('sort').value;
  const full = videoResults();
  let pool = full ? videoIndex : fragments;
  if (savedOnly) pool = [...index,...videoIndex].filter(i=>RamaFavorites.ids.has(i.id));
  let list = pool.filter(matchesCollection)
    .map(i=>({i,s:score(i,ts)})).filter(row=>row.s>=0);
  let sortedByEvent=false;
  if (archive.enabled) {
    if (full) {
      const selected = new Map(list.map(row=>[row.i.video,row]));
      const rows = archive.filter(index.filter(i=>selected.has(i.video) && matchesCollection(i)).map(i=>({i})),true);
      const eventOrder = archive.sortRows(rows,sort);
      const allowed = new Set(rows.map(row=>row.i.video));
      list = [...allowed].map(id=>selected.get(id));
      sortedByEvent = eventOrder;
    } else list = archive.filter(list);
  }
  if(!sortedByEvent && !(archive.enabled && !full && archive.sortRows(list,sort)))list.sort((a,b)=>sort==='old'?String(a.i.v.date).localeCompare(String(b.i.v.date))||((a.i.seconds??0)-(b.i.seconds??0)):sort==='new'?String(b.i.v.date).localeCompare(String(a.i.v.date))||((a.i.seconds??0)-(b.i.seconds??0)):b.s-a.s||String(b.i.v.date).localeCompare(String(a.i.v.date))||((a.i.seconds??0)-(b.i.seconds??0)));
  last=list.map(x=>x.i);
  const collectionTitle = category ? catMap.get(category)?.name : db.sections.find(s=>s.id===section)?.name;
  $('heading').textContent=savedOnly ? 'Избранное' : vidMap.get(source)?.title || person || collectionTitle ||
    (full ? 'Все видео' : 'Все видеофрагменты');
  groupedResults=undefined;
  paintResults();
  for (const [id,active] of [['fragments', !savedOnly && !full], ['videos', full]]) {
    $(id).classList.toggle('active',active);
    $(id).setAttribute('aria-pressed',String(active));
  }
  $('kind').value=full?'video':'fragment';
  $('fragments').hidden=onlyVideos;
  $('kind').hidden=onlyVideos;
  $('scope').hidden=onlyVideos;
  const mixed=!full && !savedOnly && untimedCount>0 && !ts.length && !(archive.enabled && archive.chips().length);
  $('untimedNotice').hidden=!mixed;
  if (mixed) $('untimedNumber').textContent=untimedCount+' видео без тайм-кодов.';
  $('kind').disabled=savedOnly;
  $('scope').disabled=full;
  $('savedCount').textContent=RamaFavorites.ids.size?'('+RamaFavorites.ids.size+')':'';
  filterChips();
  const p=new URLSearchParams();
  archive.write(p);
  if(source) p.set('source',source);
  if(person) p.set('person',people.get(person).id);
  if(savedOnly) p.set('saved','1');
  if($('search').value) p.set('q',$('search').value);
  if(category) p.set('cat',category);
  if(section) p.set('section',section);
  if(full) p.set('mode','videos');
  if(sort!=='relevance') p.set('sort',sort);
  if($('scope').value==='context') p.set('scope','context');
  // The statistics link also scrolls to results on an otherwise unfiltered home page.
  if(!p.size && fragmentsHome) p.set('kind','fragment');
  const hash=p.size?'#'+p:(!navigate && location.hash==='#indexes'?'#indexes':'');
  $('homeQuotes').hidden=!!hash;
  if(location.hash!==hash){
    const method=navigate===true?'pushState':'replaceState';
    try{history[method](null,'',location.pathname+location.search+hash)}catch{}
  }
}
function reset(){
  for (const branch of panel.querySelectorAll('details[open]')) branch.open=false;
  openBranches.clear();
  panelTop=panel.scrollTop=0;
  clearFilters();category='';section='';mode='items';$('sort').value='relevance';categories();render(true)}
function clearInPlace(){
  clearFilters();
  category='';
  section='';
  categories();
  render(true)
}
function videoSharePath(item) {
  const path='video/'+encodeURIComponent(item.video)+'/';
  if (item.seconds != null) return path+'?t='+item.seconds;
  return item.id.startsWith('video:') ? path : path+'#'+encodeURIComponent(item.id);
}
let detailOrigin;
function openItem(id,opener=document.activeElement) {
  const item=byId.get(id);
  if (!item) return;
  detailOrigin={id,y:window.scrollY,opener,hash:location.hash};
  const video=item.v;
  const records=chapters.get(item.video) || [];
  const timed=records.filter(c=>c.seconds!=null).sort((a,b)=>a.seconds-b.seconds);
  const refs=(video.references || []).filter(r=>linkURL(r.url));
  const start=item.seconds == null ? '' : '?start='+Number(item.seconds);
  const showItemTitle=item.seconds!=null || item.title!==video.title;
  const words=(item.keywords || []).map(k=>archive.enabled ? keywordButton(item,k) : `<button data-query="${safe(k)}">${safe(k)}</button>`);
  $('detailContent').innerHTML=`<div class="watch-heading"><div class="watch-heading-copy"><span class="eyebrow">ВИДЕОМАТЕРИАЛ</span>
    <h2 id="${showItemTitle ? 'detailEpisodeTitle' : 'detailTitle'}" tabindex="-1">${safe(video.title)}</h2></div>
    <div class="watch-heading-actions"><button type="button" class="watch-close" id="close" autofocus aria-label="Закрыть">×</button>${favoriteButton(item.id,true)}</div></div>
    <iframe title="Видео YouTube" src="https://www.youtube-nocookie.com/embed/${encodeURIComponent(item.video)}${start}" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
    ${showItemTitle ? `<h3 id="detailTitle" class="watch-chapter-title">${safe(item.title)}</h3>` : ''}
    <div class="watch-controls"><span class="meta">${safe(video.date || 'Дата не указана')}</span><div class="watch-buttons">
    <a class="primary" href="${safe(yt(item.video,item.seconds))}" target="_blank" rel="noopener noreferrer">Открыть на YouTube ↗</a>
    <button class="subtle" data-share-url="${safe(videoSharePath(item))}" data-share-title="${safe(item.title)}">Поделиться</button></div></div>
    ${episodeTopics(records)}
    ${timed.length ? `<h3>Все тайм-коды (${timed.length})</h3>${timed.map(c=>`<div class="chapter">${chapterLinks(c)}${youtubeLink(c.video,c.seconds)}${favoriteButton(c.id)}</div>`).join('')}` : '<p class="meta">Это видео не имеет тайм-кодов в исходной базе.</p>'}
    ${words.length ? '<div class="tags">'+words.join('')+'</div>' : ''}
    ${(video.descriptions || []).map(d=>`<p>${safe(d)}</p>`).join('')}
    ${refs.length ? `<div class="detailslinks"><h3>Дополнительные источники</h3>${refs.map(r=>`<p><a href="${safe(linkURL(r.url))}" target="_blank" rel="noopener noreferrer">${safe(r.text || r.url)} ↗</a></p>`).join('')}</div>` : ''}
    <div class="detail-end watch-buttons"><button type="button" id="detailTop">↑ Наверх</button><button type="button" id="detailEndClose">× Закрыть</button></div>`;
  $('close').onclick=closeDetail;
  $('detailTop').onclick=()=>{
  $('detailContent').querySelector('h2').focus({preventScroll:true});
  $('detail').scrollTo({top:0,behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'instant':'smooth'});
};
$('detailEndClose').onclick=closeDetail;$('detail').showModal();$('detail').scrollTop=0}
$('detailContent').addEventListener('click',e=>{
  if (e.target.closest('.topic-chips a') && !e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey) closeDetail();
});
function refreshFavorites() {
  if (savedOnly) {
    const previousY = window.scrollY;
    const buttons = [...$('results').querySelectorAll('[data-bookmark]')];
    const focused = buttons.indexOf(document.activeElement);
    render();
    if (focused >= 0) {
      const next = $('results').querySelectorAll('[data-bookmark]');
      (next[Math.min(focused,next.length-1)] || $('heading')).focus({preventScroll:true});
    }
    if (window.scrollY !== previousY) window.scrollTo({top:previousY,behavior:'instant'});
  }
  $('savedCount').textContent = RamaFavorites.ids.size ? '('+RamaFavorites.ids.size+')' : '';
}
let toastTimer, removedFavorite;
function hideFavoriteToast() {
  clearTimeout(toastTimer);
  $('favoriteToast').hidden = true;
  removedFavorite = null;
}
window.addEventListener('rama-favorites-change', event => {
  refreshFavorites();
  if (!event.detail) { hideFavoriteToast(); return }
  const {id,saved} = event.detail;
  clearTimeout(toastTimer);
  removedFavorite = saved ? null : id;
  $('favoriteToast').hidden = false;
  $('favoriteMessage').textContent = saved ? 'Материал добавлен в избранное' : 'Материал удалён из избранного';
  $('undoFavorite').hidden = saved;
  toastTimer = setTimeout(hideFavoriteToast,8000);
});
$('undoFavorite').onclick = () => {
  if (removedFavorite) RamaFavorites.set(removedFavorite,true);
};
function closeDetail() {
  $('detail').close();
  if(detailOrigin?.hash===location.hash) {
    const target=detailOrigin.opener?.isConnected ? detailOrigin.opener :
      $('results').querySelector(`[data-open="${CSS.escape(detailOrigin.id)}"]`) || $('heading');
    target.focus({preventScroll:true});
    window.scrollTo({top:detailOrigin.y,behavior:'instant'});
  }
}
$('detail').addEventListener('cancel',e=>{e.preventDefault();closeDetail()});
$('detail').addEventListener('close',()=>{if (!$('detail').open) $('detailContent').replaceChildren()});document.addEventListener('click',e=>{const place=e.target.closest('[data-event-place]');if(place){if($('detail').open)$('detail').close();archive.toggleCity(place.dataset.eventPlace);return}const b=e.target.closest('[data-cat],[data-section-select],[data-open],[data-query],[data-clear-filters]');if(!b)return;if(b.dataset.clearFilters!==undefined){clearInPlace();return}if(b.dataset.cat!==undefined){selectTopic(b.dataset.cat,'');return}if(b.dataset.sectionSelect!==undefined){selectTopic('',b.dataset.sectionSelect);return}if(b.dataset.open)openItem(b.dataset.open,b);if(b.dataset.query){if($('detail').open)$('detail').close();mode='items';selectTopic('','',b.dataset.query.includes(' ')?'"'+b.dataset.query+'"':b.dataset.query)}});
$('quick').onclick = e => {
  const link = e.target.closest('a');
  if (!link || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
  e.preventDefault();
  const params=new URLSearchParams(link.hash.slice(1));
  if (params.has('directory')) {showDirectory(); return}
  selectTopic(params.get('cat') || '',params.get('section') || '');
};
$('search').oninput=()=>{limit=24;clearTimeout(searchTimer);searchTimer=setTimeout(render,130)};$('search').onkeydown=e=>{if(e.key==='Enter'){render();jumpResults()}};$('clear').onclick=()=>{$('search').value='';limit=24;render();$('search').focus()};$('kind').onchange=()=>selectTab($('kind').value==='video'?'videos':'items');
$('sort').onchange=$('scope').onchange=()=>{limit=24;render()};$('more').onclick=()=>{limit+=24;paintResults(true)};$('reset').onclick=reset;$('clearFilters').onclick=clearInPlace;
function toggleSaved(){const was=savedOnly;clearFilters();category='';section='';mode='items';$('sort').value='relevance';savedOnly=!was;categories();render(true);jumpResults()}
$('fragments').onclick=()=>selectTab('items');$('videos').onclick=()=>selectTab('videos');const mq=matchMedia('(max-width:1023px), (max-height:500px) and (pointer:coarse)');
let topicOpener;
new ResizeObserver(() => revealTopic()).observe(panel);
function drawerExpanded(value) {
  for (const id of ['mobileCategories','allTopics']) $(id).setAttribute('aria-expanded',String(value));
}
function closeTopics() {
  if ($('topicDrawer').open) {
    panelTop = panel.scrollTop;
    $('topicDrawer').close();
    restoreTopics();
  }
}
function restoreTopics() {
  if ($('topicDrawer').open || panel.parentElement === $('topicRail')) return;
  $('topicRail').insertBefore(panel,$('topicDrawer'));
  panel.hidden=mq.matches;
  drawerExpanded(false);
  topicOpener?.focus({preventScroll:true});
  revealTopic(true);
}
function openTopics(button) {
  $('indexMenu').open=false;
  if (directoryOpen) reset();
  if (!mq.matches) {
    $('topicRail').scrollIntoView({block:'start'});
    revealTopic();
    (panel.querySelector('.active') || $('peopleNav')).focus({preventScroll:true});
    return;
  }
  topicOpener=button;
  $('topicDrawer').append(panel);
  panel.hidden=false;
  $('topicDrawer').showModal();
  drawerExpanded(true);
  $('drawerClose').focus({preventScroll:true});
  for (const d of panel.querySelectorAll('.current-branch')) d.open=true;
  revealTopic(true);
}
$('topicDrawer').addEventListener('close',restoreTopics);
$('topicDrawer').addEventListener('cancel',e=>{e.preventDefault();closeTopics()});
$('topicDrawer').addEventListener('click',e=>{
  if(e.target!==$('topicDrawer')) return;
  const r=e.currentTarget.getBoundingClientRect();
  if(e.clientX<r.left || e.clientX>r.right || e.clientY<r.top || e.clientY>r.bottom) closeTopics();
});
$('topicPath').onclick=e=>{
  const link=e.target.closest('a');
  if (!link || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
  e.preventDefault();
  const params=new URLSearchParams(link.hash.slice(1));
  selectTopic(params.get('cat') || '',params.get('section') || '');
};
$('showCollectionVideos').onclick=()=>{selectTab('videos');jumpResults();$('heading').focus({preventScroll:true})};
$('drawerClose').onclick=closeTopics;
$('drawerReset').onclick=()=>{reset();jumpResults()};
$('mobileCategories').onclick=e=>openTopics(e.currentTarget);
$('allTopics').onclick=e=>openTopics(e.currentTarget);
function responsive() {
  closeTopics();
  $('categoryPanel').hidden=mq.matches;
  revealTopic(true);
}
mq.addEventListener('change',responsive);
responsive();
$('filterToggle').onclick=()=>{
  const open=$('filterFields').classList.toggle('expanded');
  $('filterToggle').setAttribute('aria-expanded',String(open));
};
// A different hash uses the normal router. Reactivating the same collection
// must also clear pending search input and return to the results heading.
document.addEventListener('click', e=>{
  const link=e.target.closest('.headerinner a, #stats a');
  if (!link || !link.hash || link.hash!==location.hash ||
      !['#kind=fragment','#mode=videos&sort=new'].includes(link.hash) ||
      e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
  e.preventDefault();
  readLocation(); categories(); render(); focusRoutedView();
});
function showHome(){reset();window.scrollTo(0,0)}
$('mobileHome').onclick=showHome;
document.querySelector('.headerinner').addEventListener('click',e=>{
  const link=e.target.closest('[data-home],[data-directory],[data-saved]');
  if (!link || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
  e.preventDefault();
  if (link.hasAttribute('data-directory')) showDirectory(link.id ? link : $('indexMenu').querySelector('summary'));
  else if (link.hasAttribute('data-saved')) toggleSaved();
  else showHome();
});
$('mobileSearch').onclick=()=>{if(directoryOpen)reset();$('search').scrollIntoView({block:'center'});$('search').focus({preventScroll:true})};
$('mobileSaved').onclick=()=>$('saved').click();
new ResizeObserver(([entry])=>{
  document.documentElement.style.setProperty('--header-height',entry.target.getBoundingClientRect().height+'px');
}).observe(document.querySelector('header'));
new ResizeObserver(([entry])=>{
  document.documentElement.style.setProperty('--bottom-height',entry.target.offsetHeight+'px');
}).observe(document.querySelector('.bottom-bar'));
if (storedNav) {
  limit = storedNav.limit;
  for (const id of storedNav.expanded) expandedVideos.add(id);
  for (const id of storedNav.closed || []) closedGroups.add(id);
}
// Measure a priority prefix with the final directory button reserved on every trial.
(() => {
  const quick=$('quick'), all=$('allTopics'), links=[...quick.querySelectorAll('[data-shortcut]')];
  function fit() {
    if (!quick.clientWidth) return;
    for (const link of links) link.hidden=false;
    const style=getComputedStyle(quick), gap=parseFloat(style.columnGap), limit=Number(style.getPropertyValue('--shortcut-rows'));
    const width=quick.getBoundingClientRect().width, lastWidth=all.getBoundingClientRect().width;
    const widths=links.map(link=>link.getBoundingClientRect().width);
    let row=1, used=0;
    for (let i=0;i<links.length;i++) {
      const next=widths[i];
      if (used && used+gap+next>width) {row++; used=0}
      used+=next+(used ? gap : 0);
      if (row>limit || (row===limit && used+gap+lastWidth>width)) {
        for (const link of links.slice(i)) link.hidden=true;
        break;
      }
    }
  }
  let previous='';
  const observer=new ResizeObserver(()=>{
    const size=quick.clientWidth+'|'+all.offsetWidth+'|'+all.offsetHeight+'|'+getComputedStyle(quick).getPropertyValue('--shortcut-rows');
    if (size!==previous) {previous=size;fit()}
  });
  observer.observe(quick);observer.observe(all);
  document.fonts?.addEventListener('loadingdone',fit);
  fit();
})();

stats();categories();panelTop=storedNav?.top || 0;revealTopic(true);render();$('workspace').classList.add('ready');
if (storedNav) {
  window.scrollTo({top:storedNav.y,behavior:'instant'});
  if (storedNav.modal) {
    const {id,openerClass,y}=storedNav.modal;
    const openers=[...$('results').querySelectorAll(`[data-open="${CSS.escape(id)}"]`)];
    openItem(id,openers.find(el=>el.className===openerClass) || openers[0] || $('heading'));
    detailOrigin.y=y ?? storedNav.y;
    const topics=$('detail').querySelector('.watch-topics');
    if (topics) topics.open=!!storedNav.modal.topics;
    $('detail').scrollTop=storedNav.modal.top;
  }
  // Restore the selected row even when offscreen cards use estimated heights.
  window.addEventListener('pageshow', () => requestAnimationFrame(() => {
    const entry=storedNav.link;
    if (!entry) return;
    const link=[...$(entry.region).querySelectorAll('a')].find(a=>
      a.getAttribute('href')===entry.href && a.className===entry.className);
    if (!link) return;
    link.focus({preventScroll:true});
    const scroller=entry.region==='detail' ? $('detail') : window;
    scroller.scrollBy({top:link.getBoundingClientRect().top-entry.offset,behavior:'instant'});
  }),{once:true});
} else focusRoutedView();

// A keyboard that overlays the layout viewport can otherwise cover the fixed bar.
if (window.visualViewport) {
  const bar=document.querySelector('.bottom-bar');
  const syncKeyboard=()=>{
    bar.toggleAttribute('data-keyboard',document.activeElement?.matches('input,textarea,[contenteditable="true"]') &&
      window.visualViewport.scale===1 && innerHeight-window.visualViewport.height>140);
  };
  window.visualViewport.addEventListener('resize',syncKeyboard);
  document.addEventListener('focusin',syncKeyboard);
  document.addEventListener('focusout',()=>requestAnimationFrame(syncKeyboard));
}
