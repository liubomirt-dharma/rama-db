'use strict';
const RamaFavorites = (() => {
  const key = 'rama-favorites';
  function read() {
    try {
      const ids = JSON.parse(localStorage.getItem(key));
      return new Set(Array.isArray(ids) ? ids : []);
    } catch { return new Set() }
  }
  // Old whole-release records and catalog video cards describe the same favorite.
  const aliases = new Map();
  for (const item of window.RAMA_DB?.items || []) {
    if (item.type==='video' && item.seconds==null) aliases.set(item.id,'video:'+item.video);
  }
  for (const slot of document.querySelectorAll('[data-legacy-favorite]')) {
    aliases.set(slot.dataset.legacyFavorite,slot.dataset.favoriteSlot);
  }
  const canonical = id => aliases.get(id) || id;
  let stored = read();
  const currentIds = () => new Set([...stored].map(canonical));
  let ids = currentIds();
  function refresh() {
    stored = read();
    ids = currentIds();
    notify(null);
  }
  const label = saved => saved ? 'Убрать из избранного' : 'Добавить в избранное';
  function button(id, iconOnly=false) {
    id = canonical(id);
    const saved = ids.has(id);
    const encoded = id.replace(/[&"<>]/g, c => ({'&':'&amp;', '"':'&quot;', '<':'&lt;', '>':'&gt;'}[c]));
    return `<button type="button" class="bookmark" aria-pressed="${saved}" aria-label="${label(saved)}" title="${label(saved)}" data-bookmark="${encoded}"><span aria-hidden="true" class="favorite-star"></span>${iconOnly ? '' : 'Избранное'}</button>`;
  }
  function notify(detail) {
    for (const el of document.querySelectorAll('[data-bookmark]')) {
      const saved = ids.has(el.dataset.bookmark);
      if (el.getAttribute('aria-pressed') === String(saved)) continue;
      el.setAttribute('aria-pressed', String(saved));
      el.setAttribute('aria-label', label(saved));
      el.title = label(saved);
    }
    window.dispatchEvent(new CustomEvent('rama-favorites-change', {detail}));
  }
  function set(id, saved) {
    id = canonical(id);
    for (const prior of stored) {
      if (canonical(prior)===id) stored.delete(prior);
    }
    if (saved) stored.add(id);
    ids = currentIds();
    try { localStorage.setItem(key, JSON.stringify([...stored])) } catch {}
    notify({id, saved});
  }
  document.addEventListener('click', event => {
    const el = event.target.closest('[data-bookmark]');
    if (el) set(el.dataset.bookmark, !ids.has(el.dataset.bookmark));
  });
  window.addEventListener('storage', event => {
    if (event.key !== key && event.key !== null) return;
    refresh();
  });
  window.addEventListener('pageshow', event => {
    if (event.persisted) refresh();
  });
  for (const slot of document.querySelectorAll('[data-favorite-slot]')) {
    slot.innerHTML = button(slot.dataset.favoriteSlot);
  }
  return {get ids() { return ids }, button, set};
})();
