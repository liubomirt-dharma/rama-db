(() => {
  // Chapter links use ordinary document navigation, including Back and Forward.
  const seconds = new URLSearchParams(location.search).get('t');
  if (seconds === null) return;
  const row = [...document.querySelectorAll('[data-seconds]')].find(el => el.dataset.seconds === seconds);
  if (!row) return;

  row.setAttribute('aria-current','time');
  const frame = document.querySelector('.watch-player');
  frame.src += '?start=' + row.dataset.seconds;
  const title = row.querySelector('.chapter-name').textContent;
  document.querySelector('[data-current-chapter]').textContent = title;
  document.querySelector('[data-youtube]').href = row.querySelector('.youtube-time').href;
  const share = document.querySelector('[data-current-share]');
  share.dataset.shareUrl = row.querySelector('.time-link').href;
  share.dataset.shareTitle = title;
  for (const link of document.querySelectorAll('[data-catalog-return]')) {
    link.href += '&clip='+encodeURIComponent(row.id);
  }
})();
