/* Просмотр схемы: общий для панели главного окна, страницы «Схема» и отдельного окна схемы.
   Щелчок по элементу показывает его параметры: карта элементов (g.pick) приходит от модуля схемы
   в миллиметрах листа, щелчок переводится в них по габариту SVG (g.pick.view). */
'use strict';
const SchemeView = (() => {
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const clamp = z => Math.min(8, Math.max(1, z));

  function draw(host, g, zoom) {
    host._g = g;
    if (g.state === 'ok' && g.svg) {
      if (host.dataset.svgAt !== String(g.at)) {
        host.innerHTML = g.svg; host.dataset.svgAt = String(g.at);
        host._card = host._hl = null;
      }
      const svg = host.querySelector('svg');
      if (svg) { svg.removeAttribute('height'); svg.style.width = Math.max(200, host.clientWidth * zoom - 2) + 'px'; svg.style.height = 'auto'; }
      if (host._sel) showSel(host, host._sel, true);    // после пересборки и масштаба — тот же элемент с новыми данными
      return;
    }
    host.dataset.svgAt = '';
    host._card = host._hl = null;
    const [title, ...rest] = (g.msg || 'Запуск модуля схемы…|Первый запуск после установки может занять несколько секунд.').split('|');
    host.innerHTML = `<div class="vmsg ${g.state === 'error' ? 'err' : ''}"><div><b>${esc(title)}</b>${esc(rest.join(' ')).replace(/\n/g, '<br>')}</div></div>`;
  }

  /** Перетаскивание мышью, Ctrl+колесо — увеличение вокруг курсора, щелчок без сдвига — выбор элемента. */
  function panZoom(view, getZ, setZ) {
    let d = null;
    view.onpointerdown = e => {
      if (e.button || e.target.closest('.pk-card')) return;
      d = {x: e.clientX, y: e.clientY, l: view.scrollLeft, t: view.scrollTop, moved: false};
      view.classList.add('grab'); view.setPointerCapture(e.pointerId);
    };
    view.onpointermove = e => {
      if (!d) return;
      if (Math.abs(e.clientX - d.x) + Math.abs(e.clientY - d.y) > 4) d.moved = true;
      view.scrollLeft = d.l - (e.clientX - d.x); view.scrollTop = d.t - (e.clientY - d.y);
    };
    view.onpointerup = e => {
      if (d && !d.moved) pick(view, e.clientX, e.clientY);
      d = null; view.classList.remove('grab');
    };
    view.onpointercancel = () => { d = null; view.classList.remove('grab'); };
    view.onwheel = e => {
      if (!e.ctrlKey) return;
      e.preventDefault();
      const z0 = getZ(), z = clamp(z0 * (e.deltaY < 0 ? 1.2 : 1 / 1.2));
      const r = view.getBoundingClientRect(), fx = (view.scrollLeft + e.clientX - r.left) / z0, fy = (view.scrollTop + e.clientY - r.top) / z0;
      setZ(z); view.scrollLeft = fx * z - (e.clientX - r.left); view.scrollTop = fy * z - (e.clientY - r.top);
    };
  }

  /* ---------- выбор элемента ---------- */
  function sheetPoint(host, cx, cy) {
    const g = host._g, svg = host.querySelector('svg');
    if (!g?.pick || !svg) return null;
    const r = svg.getBoundingClientRect(), v = g.pick.view;
    return {x: v.x0 + (cx - r.left) / r.width * v.w, y: v.y1 - (cy - r.top) / r.height * v.h, mmPerPx: v.w / r.width};
  }
  function segDist(px, py, [x0, y0, x1, y1]) {
    const dx = x1 - x0, dy = y1 - y0, L = dx * dx + dy * dy;
    const t = L ? Math.max(0, Math.min(1, ((px - x0) * dx + (py - y0) * dy) / L)) : 0;
    return Math.hypot(px - (x0 + t * dx), py - (y0 + t * dy));
  }
  function hit(g, p) {
    const tol = Math.max(0.8, 5 * p.mmPerPx);
    let best = null;
    for (const e of g.pick.elements) {
      const [x0, y0, x1, y1] = e.rect;
      if (p.x < x0 - tol || p.x > x1 + tol || p.y < y0 - tol || p.y > y1 + tol) continue;
      const a = (x1 - x0) * (y1 - y0);
      if (!best || a < best.a) best = {a, sel: {type: 'el', key: e.key, rect: e.rect}};
    }
    if (best) return best.sel;
    let near = null;
    for (const pp of g.pick.pipes) for (const s of pp.segs) {
      const dd = segDist(p.x, p.y, s);
      if (dd <= tol && (!near || dd < near.d)) near = {d: dd, sel: {type: 'pipe', code: pp.code, x: p.x, y: p.y}};
    }
    return near?.sel || null;
  }
  function pick(host, cx, cy) {
    const p = sheetPoint(host, cx, cy);
    if (!p) return;
    const sel = hit(host._g, p);
    if (!sel) { clear(host); return; }
    host._sel = sel;
    showSel(host, sel, true);
  }
  function clear(host) {
    host._sel = null;
    host._card?.remove(); host._hl?.remove();
    host._card = host._hl = null;
  }
  function place(host, x, y) {    // миллиметры листа → пиксели внутри области просмотра
    const svg = host.querySelector('svg'), v = host._g.pick.view;     // у SVG нет offsetLeft — через габариты
    const sr = svg.getBoundingClientRect(), hr = host.getBoundingClientRect();
    const ox = sr.left - hr.left - host.clientLeft + host.scrollLeft, oy = sr.top - hr.top - host.clientTop + host.scrollTop;
    return {left: ox + (x - v.x0) / v.w * sr.width, top: oy + (v.y1 - y) / v.h * sr.height};
  }
  function showSel(host, sel, fresh) {
    const g = host._g;
    if (!g?.pick || !host.querySelector('svg')) return;
    let html, box;
    if (sel.type === 'el') {
      const e = g.pick.elements.find(x => x.key === sel.key && (x.key || x.rect.join() === sel.rect.join()))
        || g.pick.elements.find(x => x.rect.join() === sel.rect.join());
      if (!e) { clear(host); return; }
      box = e.rect;
      const head = [e.pos && `Поз. ${e.pos}`, e.tag].filter(Boolean).join(' · ');
      html = `<div class="pk-h"><b>${esc(head || e.title)}</b><button class="x" data-pk-x aria-label="Закрыть">×</button></div>
        <div class="pk-t">${esc(e.title)}</div>
        ${e.spec ? `<div class="pk-s">${esc(e.spec)}${e.qty ? ` — ${e.qty} ${esc(e.unit)}` : ''}</div>` : ''}
        ${e.params.length ? `<table>${e.params.map(p => `<tr><td>${esc(p.name)}</td><td>${esc(p.value)}</td></tr>`).join('')}</table>` : '<div class="pk-n">Параметры не заданы — подбор оборудования на следующих этапах</div>'}
        <div class="pk-f">${esc([e.kontur, e.block].filter(Boolean).join(' · '))}</div>`;
    } else {
      const pp = g.pick.pipes.find(x => x.code === sel.code);
      if (!pp) { clear(host); return; }
      html = `<div class="pk-h"><b>Трубопровод ${esc(pp.code)}</b><button class="x" data-pk-x aria-label="Закрыть">×</button></div>
        <div class="pk-t">${esc(pp.name || 'Обозначение не из таблицы ГОСТ 21.205')}</div>
        <table><tr><td>Условный проход</td><td>${esc(pp.dn || 'не определён')}</td></tr></table>`;
    }
    if (!host._card) {
      host._card = document.createElement('div'); host._card.className = 'pk-card';
      host._card.onpointerdown = e => e.stopPropagation();
      host.appendChild(host._card);
    }
    host._card.innerHTML = html;
    host._card.querySelector('[data-pk-x]').onclick = () => clear(host);
    host._hl?.remove(); host._hl = null;
    if (box) {
      const a = place(host, box[0], box[3]), b = place(host, box[2], box[1]);
      host._hl = document.createElement('div'); host._hl.className = 'pk-hl';
      Object.assign(host._hl.style, {left: a.left - 3 + 'px', top: a.top - 3 + 'px', width: b.left - a.left + 6 + 'px', height: b.top - a.top + 6 + 'px'});
      host.appendChild(host._hl);
    }
    const anchor = box ? place(host, box[2], box[3]) : place(host, sel.x, sel.y);
    if (fresh || !host._card.style.left) {
      const maxL = host.scrollLeft + host.clientWidth - host._card.offsetWidth - 8;
      host._card.style.left = Math.max(host.scrollLeft + 8, Math.min(anchor.left + 12, maxL)) + 'px';
      host._card.style.top = Math.max(host.scrollTop + 8, anchor.top - 8) + 'px';
    }
  }
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') document.querySelectorAll('.view').forEach(h => { if (h._sel) clear(h); });
  });

  return {draw, panZoom, clamp, step: (z, dir) => dir === 0 ? 1 : clamp(z * (dir > 0 ? 1.25 : 0.8))};
})();
