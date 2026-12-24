/* Отдельное окно схемы. Схему собирает главное окно; сюда приходит готовый SVG и состояние.
   Связь: в программе — события Tauri, в режиме разработки (браузер) — BroadcastChannel. */
'use strict';
{
  const $ = s => document.querySelector(s);
  const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'})[c]);
  const TAURI = window.__TAURI__;
  // тема та же, что в главном окне: настройка общая, меняется сразу в обоих
  function applyTheme() {
    let ui = {};
    try {
      ui = JSON.parse(localStorage.getItem('itp-ui') || '{}');
    } catch {
      /* настройка недоступна — как в Windows */
    }
    for (const k of ['theme', 'accent'])
      if (ui[k]) document.documentElement.dataset[k] = ui[k];
      else delete document.documentElement.dataset[k];
  }
  applyTheme();
  window.addEventListener('storage', e => {
    if (e.key === 'itp-ui') applyTheme();
  });
  const view = $('#sView');
  let g = {state: 'start', svg: '', msg: 'Ожидание данных от главного окна…|', at: 0};
  let zoom = 1;

  view._after = () => SchemeView.overlays(view); // рамка выбранного элемента
  function draw() {
    SchemeView.draw(view, g, zoom);
  }

  function show(p) {
    if (p.kind === 'status') {
      // правка в главном окне: схема пересобирается
      const el = $('#sSt');
      el.className = 'st ' + ({busy: 'busy', stale: 'stale'}[p.status] || '');
      el.lastChild.textContent = {busy: 'собирается…', stale: 'изменения…'}[p.status] || el.lastChild.textContent;
      return;
    }
    g = p.gen;
    const el = $('#sSt');
    el.className = 'st ' + (g.state === 'error' ? 'err' : g.state === 'msg' ? 'stale' : '');
    el.lastChild.textContent = p.statusText;
    $('#sTitle').textContent = p.title ? `Схема · ${p.title}` : 'Схема';
    document.title = p.title ? `Схема · ${p.title} — ИТП-Конструктор` : 'Схема — ИТП-Конструктор';
    $('#sFoot').innerHTML =
      g.state === 'ok'
        ? `<span>Шаблон <b style="color:var(--ink)">${esc(p.template)}</b></span><span>Формат ${esc(p.format || '—')}</span><span>Элементов ${p.elements ?? '—'} · позиций ${p.positions ?? '—'}</span>
       <span>Проверки 7.4: ${p.bad ? `<b style="color:var(--err)">ошибок ${p.bad}</b>` : 'пройдены'}</span>`
        : '';
    draw();
  }

  function setZoom(z) {
    zoom = z;
    draw();
  }
  document.querySelectorAll('[data-z]').forEach(b => {
    b.onclick = () => setZoom(SchemeView.step(zoom, +b.dataset.z));
  });
  SchemeView.panZoom(view, () => zoom, setZoom);
  window.addEventListener('resize', draw);
  document.addEventListener('keydown', e => {
    if (!e.ctrlKey) return;
    if (e.key === '0') {
      e.preventDefault();
      setZoom(1);
    }
    if (e.key === '=' || e.key === '+') {
      e.preventDefault();
      setZoom(SchemeView.step(zoom, 1));
    }
    if (e.key === '-') {
      e.preventDefault();
      setZoom(SchemeView.step(zoom, -1));
    }
  });

  if (TAURI?.event) {
    TAURI.event.listen('scheme:update', e => show(e.payload));
    TAURI.event.emit('scheme:hello');
    TAURI.window.getCurrentWindow().onCloseRequested(() => TAURI.event.emit('scheme:bye'));
  } else {
    const ch = new BroadcastChannel('itp-scheme');
    ch.onmessage = e => {
      if (e.data.type === 'update') show(e.data.payload);
    };
    ch.postMessage({type: 'hello'});
    window.addEventListener('pagehide', () => ch.postMessage({type: 'bye'}));
  }
  draw();
}
