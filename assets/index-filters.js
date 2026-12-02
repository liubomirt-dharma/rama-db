// Enhance the lists rendered by build_seo.py, keeping the initial HTML usable on its own.
(() => {
  const controls = document.querySelector('[data-index-controls]');
  const query = document.querySelector('#indexQuery');
  const status = document.querySelector('#indexStatus');
  const normalize = text => text.trim().toLocaleLowerCase('ru').replaceAll('ё','е');
  const chronology = document.querySelector('#chronology');
  let update;
  if (chronology) {
    const year = document.querySelector('#indexYear');
    const order = document.querySelector('#indexOrder');
    const groups = [...chronology.children].map(section => ({
      section, list:section.querySelector('ul'),
      rows:[...section.querySelectorAll('li')].map(el => ({el, title:normalize(el.querySelector('a').textContent)}))
    }));
    let previousOrder = order.value;
    update = () => {
      const term = normalize(query.value);
      const reverse = order.value === 'old';
      const reorder = previousOrder !== order.value;
      let total = 0;
      for (const group of (reverse ? [...groups].reverse() : groups)) {
        const {section,list,rows} = group;
        const validYear = !year.value || year.value === section.dataset.year;
        if (reorder && section.dataset.year !== 'unknown') chronology.append(section);
        let visible = 0;
        for (const row of (reverse ? [...rows].reverse() : rows)) {
          if (reorder) list.append(row.el);
          row.el.hidden = !validYear || !row.title.includes(term);
          if (!row.el.hidden) visible++;
        }
        section.hidden = !visible;
        total += visible;
      }
      if (reorder && groups.at(-1)?.section.dataset.year === 'unknown') chronology.append(groups.at(-1).section);
      previousOrder = order.value;
      status.textContent = term || year.value ? (total ? 'Найдено видео: '+total : 'Выпуски не найдены.') : '';
    };
  } else {
    const sections = [...document.querySelectorAll('#themeIndex section')];
    function filterTopic(item, term, parentMatches) {
      const label = item.querySelector(':scope > div a');
      const matches = parentMatches || normalize(label.textContent).includes(term);
      let visible = matches;
      for (const child of item.querySelectorAll(':scope > ul > li')) {
        if (filterTopic(child,term,matches)) visible = true;
      }
      item.hidden = !visible;
      return visible;
    }
    update = () => {
      const term = normalize(query.value);
      for (const section of sections) {
        const matches = normalize(section.querySelector('h2').textContent).includes(term);
        const roots = section.querySelectorAll(':scope > ul > li');
        const visible = [...roots].map(root => filterTopic(root,term,matches));
        section.hidden = !(matches || visible.some(Boolean));
      }
      const count = document.querySelectorAll('#themeIndex [data-topic]:not([hidden])').length;
      status.textContent = term ? (count ? 'Показано тем: '+count : 'Темы не найдены.') : '';
    };
  }
  controls.hidden = false;
  controls.addEventListener('input',update);
  const fields=[...controls.querySelectorAll('input,select')];
  window.addEventListener('pagehide',()=>{
    const values=Object.fromEntries(fields.map(field=>[field.id,field.value]));
    history.replaceState({...history.state,indexView:{values,y:scrollY}},'');
  });
  window.addEventListener('pageshow',event=>{
    const view=history.state?.indexView;
    const returning=event.persisted || performance.getEntriesByType('navigation')[0]?.type==='back_forward';
    if (returning && view) {
      for (const field of fields) field.value=view.values[field.id] ?? field.value;
      update();
      scrollTo({top:view.y,behavior:'instant'});
    } else update();
  });
  update();
})();
