'use strict';
const RamaFavorites = (() => {
  const key = 'rama-favorites';
  function read() {
    try {
      const ids = JSON.parse(localStorage.getItem(key));
      return new Set(Array.isArray(ids) ? ids : []);
    } catch { return new Set() }
  }
  let ids = read();
  const label = saved => saved ? 'Убрать из избранного' : 'Добавить в избранное';
  function button(id, iconOnly=false) {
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
    if (saved) ids.add(id);
    else ids.delete(id);
    try { localStorage.setItem(key, JSON.stringify([...ids])) } catch {}
    notify({id, saved});
  }
  document.addEventListener('click', event => {
    const el = event.target.closest('[data-bookmark]');
    if (el) set(el.dataset.bookmark, !ids.has(el.dataset.bookmark));
  });
  window.addEventListener('storage', event => {
    if (event.key !== key && event.key !== null) return;
    ids = read();
    notify(null);
  });
  window.addEventListener('pageshow', event => {
    if (event.persisted) { ids = read(); notify(null) }
  });
  for (const slot of document.querySelectorAll('[data-favorite-slot]')) {
    slot.innerHTML = button(slot.dataset.favoriteSlot);
  }
  return {get ids() { return ids }, button, set};
})();
