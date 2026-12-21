/* Просмотр схемы: общий для панели главного окна и отдельного окна схемы. */
'use strict';
const SchemeView = {
  /** Вписать SVG в область просмотра с увеличением zoom (1 — по ширине области). */
  draw(host, g, zoom) {
    if (g.state === 'ok' && g.svg) {
      if (host.dataset.svgAt !== String(g.at)) { host.innerHTML = g.svg; host.dataset.svgAt = String(g.at); }
      const svg = host.querySelector('svg');
      if (svg) { svg.removeAttribute('height'); svg.style.width = Math.max(200, host.clientWidth * zoom - 2) + 'px'; svg.style.height = 'auto'; }
      return;
    }
    host.dataset.svgAt = '';
    const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
    const [title, ...rest] = (g.msg || 'Запуск модуля схемы…|Первый запуск после установки может занять несколько секунд.').split('|');
    host.innerHTML = `<div class="vmsg ${g.state === 'error' ? 'err' : ''}"><div><b>${esc(title)}</b>${esc(rest.join(' ')).replace(/\n/g, '<br>')}</div></div>`;
  },

  /** Перетаскивание мышью и увеличение Ctrl+колесо вокруг курсора. */
  panZoom(view, getZ, setZ) {
    let d = null;
    view.onpointerdown = e => { if (e.button) return; d = {x: e.clientX, y: e.clientY, l: view.scrollLeft, t: view.scrollTop}; view.classList.add('grab'); view.setPointerCapture(e.pointerId); };
    view.onpointermove = e => { if (d) { view.scrollLeft = d.l - (e.clientX - d.x); view.scrollTop = d.t - (e.clientY - d.y); } };
    view.onpointerup = view.onpointercancel = () => { d = null; view.classList.remove('grab'); };
    view.onwheel = e => {
      if (!e.ctrlKey) return;
      e.preventDefault();
      const z0 = getZ(), z = SchemeView.clamp(z0 * (e.deltaY < 0 ? 1.2 : 1 / 1.2));
      const r = view.getBoundingClientRect(), fx = (view.scrollLeft + e.clientX - r.left) / z0, fy = (view.scrollTop + e.clientY - r.top) / z0;
      setZ(z); view.scrollLeft = fx * z - (e.clientX - r.left); view.scrollTop = fy * z - (e.clientY - r.top);
    };
  },

  clamp: z => Math.min(8, Math.max(1, z)),
  /** Кнопки − / Вписать / +: шаг 1,25. */
  step: (z, dir) => dir === 0 ? 1 : SchemeView.clamp(z * (dir > 0 ? 1.25 : 0.8)),
};
