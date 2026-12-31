/* Просмотр схемы: общий для главного окна и отдельного окна схемы.
   Щелчок по элементу показывает его параметры: карта элементов (g.pick) приходит от модуля схемы
   в миллиметрах листа, щелчок переводится в них по габариту SVG (g.pick.view).
   Главное окно показывает параметры в боковой карточке (host._onPick), отдельное окно — во всплывающей. */
'use strict';
const SchemeView = (() => {
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'})[c]);
  const clamp = z => Math.min(8, Math.max(1, z));
  const SRC = {calc: 'расчёт', pre: 'предв.', tu: 'ТУ', cfg: 'настройка', pick: 'подбор', ref: 'справочник', none: 'нет данных', in: ''};
  const STATUS = {ok: ['подобрано', 'p-ok'], pre: ['предварительно', 'p-pre'], none: ['нет данных', 'p-none']};
  /** «8,59 т/ч» → число и единица мельче: числа читаются столбиком, единица не спорит с числом. */
  const NU = /^([−\-]?\d[\d\s]*(?:,\d+)?(?:\s*(?:\/|…|–|→)\s*[−\-]?\d[\d\s]*(?:,\d+)?)*)\s+([^\d]{1,14})$/;
  const numUnit = v => {
    const m = NU.exec(String(v ?? ''));
    return m ? `${esc(m[1])}<small class="un">${esc(m[2])}</small>` : esc(v);
  };

  function draw(host, g, zoom) {
    host._g = g;
    if (g.state === 'ok' && g.svg) {
      const at = String(g.svgKey || g.at);
      if (host.dataset.svgAt !== at) {
        host.querySelectorAll('svg,.vmsg').forEach(n => n.remove());
        host.insertAdjacentHTML('afterbegin', g.svg);
        host.dataset.svgAt = at;
      }
      const svg = host.querySelector('svg');
      if (svg) {
        svg.removeAttribute('height');
        svg.style.width = Math.max(200, (host._baseW ? host._baseW() : host.clientWidth) * zoom - 2) + 'px';
        svg.style.height = 'auto';
      }
      if (host._sel) host._sel = resolve(g, host._sel); // после пересборки — тот же элемент с новыми данными
      if (!host._onPick) showCard(host);
      host._after?.();
      return;
    }
    host.dataset.svgAt = '';
    host._card = null;
    const [title, ...rest] = (g.msg || 'Запуск модуля схемы…|Первый запуск после установки может занять несколько секунд.').split('|');
    host.innerHTML = `<div class="vmsg ${g.state === 'error' ? 'err' : ''}"><div><b>${esc(title)}</b>${esc(rest.join(' ')).replace(/\n/g, '<br>')}</div></div>`;
    host._after?.();
  }

  /** Перетаскивание мышью, Ctrl+колесо — увеличение вокруг курсора, щелчок без сдвига — выбор элемента. */
  function panZoom(view, getZ, setZ) {
    let d = null;
    view.onpointerdown = e => {
      if (e.button || e.target.closest('.pk-card,.pk-pin,.mini,.pk-mv')) return;
      d = {x: e.clientX, y: e.clientY, l: view.scrollLeft, t: view.scrollTop, moved: false};
      view.classList.add('grab');
      view.setPointerCapture(e.pointerId);
    };
    view.onpointermove = e => {
      if (!d) {
        hover(view, e.clientX, e.clientY);
        return;
      }
      if (Math.abs(e.clientX - d.x) + Math.abs(e.clientY - d.y) > 4) d.moved = true;
      view.scrollLeft = d.l - (e.clientX - d.x);
      view.scrollTop = d.t - (e.clientY - d.y);
    };
    view.onpointerup = e => {
      if (d && !d.moved) pick(view, e.clientX, e.clientY);
      d = null;
      view.classList.remove('grab');
    };
    view.onpointercancel = () => {
      d = null;
      view.classList.remove('grab');
    };
    view.onpointerleave = () => {
      if (view._hov) {
        view._hov = null;
        trace(view);
      }
    };
    view.onwheel = e => {
      if (!e.ctrlKey) return;
      e.preventDefault();
      const z0 = getZ(),
        z = clamp(z0 * (e.deltaY < 0 ? 1.2 : 1 / 1.2));
      const r = view.getBoundingClientRect(),
        fx = (view.scrollLeft + e.clientX - r.left) / z0,
        fy = (view.scrollTop + e.clientY - r.top) / z0;
      setZ(z);
      view.scrollLeft = fx * z - (e.clientX - r.left);
      view.scrollTop = fy * z - (e.clientY - r.top);
    };
  }

  /* ---------- выбор элемента ---------- */
  function sheetPoint(host, cx, cy) {
    const g = host._g,
      svg = host.querySelector('svg');
    if (!g?.pick || !svg) return null;
    const r = svg.getBoundingClientRect(),
      v = g.pick.view;
    return {x: v.x0 + ((cx - r.left) / r.width) * v.w, y: v.y1 - ((cy - r.top) / r.height) * v.h, mmPerPx: v.w / r.width};
  }
  function segDist(px, py, [x0, y0, x1, y1]) {
    const dx = x1 - x0,
      dy = y1 - y0,
      L = dx * dx + dy * dy;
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
      if (!best || a < best.a) best = {a, e};
    }
    if (best) return {type: 'el', key: best.e.key, rect: best.e.rect, e: best.e};
    return pipeAt(g, p, tol);
  }
  /** Ближайший к точке участок трубопровода — от тройника или аппарата до следующего. */
  function pipeAt(g, p, tol) {
    let near = null;
    for (const pp of g.pick.pipes)
      for (const r of pp.runs || [{id: '', segs: pp.segs}])
        for (const s of r.segs) {
          const dd = segDist(p.x, p.y, s);
          if (dd <= tol && (!near || dd < near.d))
            near = {d: dd, sel: {type: 'pipe', code: pp.code, id: r.id, x: p.x, y: p.y, p: pp, run: r.segs === pp.segs ? null : r}};
        }
    return near?.sel || null;
  }
  /** Наведение на трубопровод — его участок подсвечивается (без щелчка). */
  function hover(host, cx, cy) {
    if (hover.f) return;
    hover.f = requestAnimationFrame(() => {
      hover.f = 0;
      const p = sheetPoint(host, cx, cy);
      const s = p ? pipeAt(host._g, p, Math.max(0.8, 5 * p.mmPerPx)) : null;
      const k = s ? `${s.code}|${s.id}` : '';
      if (k === (host._hov?.k || '')) return;
      host._hov = s ? {k, run: s.run, p: s.p} : null;
      host.style.cursor = s ? 'pointer' : '';
      trace(host);
    });
  }
  /** Участок трубопровода поверх схемы: выбранный — ярко, под курсором — светлее. */
  function trace(host) {
    host.querySelectorAll('.pk-trace').forEach(n => n.remove());
    if (!host._g?.pick || !host.querySelector('svg')) return;
    const runs = (host._ways || []).map(segs => [segs, 'way']);
    if (host._sel?.type === 'pipe') runs.push([host._sel.run?.segs || host._sel.p.segs, 'on', host._sel.p.color]);
    if (host._hov && !(host._sel?.type === 'pipe' && `${host._sel.code}|${host._sel.id}` === host._hov.k))
      runs.push([host._hov.run?.segs || host._hov.p.segs, 'hov', host._hov.p.color]);
    if (!runs.length) return;
    const ns = 'http://www.w3.org/2000/svg',
      svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('class', 'pk-trace');
    svg.setAttribute('width', host.scrollWidth);
    svg.setAttribute('height', host.scrollHeight);
    for (const [segs, cls] of runs) {
      let d = '';
      for (const s of segs) {
        const a = place(host, s[0], s[1]),
          b = place(host, s[2], s[3]);
        d += `M${a.left.toFixed(1)} ${a.top.toFixed(1)}L${b.left.toFixed(1)} ${b.top.toFixed(1)}`;
      }
      const path = document.createElementNS(ns, 'path');
      path.setAttribute('d', d);
      path.setAttribute('class', cls);
      svg.appendChild(path);
    }
    host.appendChild(svg);
  }
  /** Тот же выбор в новой карте: по ключу элемента, среди одинаковых ключей — ближайший к прежнему месту. */
  function resolve(g, sel) {
    if (!g?.pick) return null;
    if (sel.type === 'pipe') {
      const p = g.pick.pipes.find(x => x.code === sel.code);
      if (!p) return null;
      // номера участков при пересборке меняются: берём ближайший к месту щелчка, лучше — с теми же концами
      const old = sel.run,
        same = (p.runs || []).filter(r => old && r.from === old.from && r.to === old.to && r.module === old.module);
      let run = null,
        best = Infinity;
      for (const r of same.length ? same : p.runs || [])
        for (const s of r.segs) {
          const d = segDist(sel.x, sel.y, s);
          if (d < best) {
            best = d;
            run = r;
          }
        }
      return {...sel, p, run, id: run ? run.id : ''};
    }
    const cx = (sel.rect[0] + sel.rect[2]) / 2,
      cy = (sel.rect[1] + sel.rect[3]) / 2;
    let best = null;
    for (const e of g.pick.elements) {
      if (sel.key ? e.key !== sel.key : e.block !== sel.e?.block) continue;
      const d = Math.hypot((e.rect[0] + e.rect[2]) / 2 - cx, (e.rect[1] + e.rect[3]) / 2 - cy);
      if (!best || d < best.d) best = {d, e};
    }
    return best ? {type: 'el', key: best.e.key, rect: best.e.rect, e: best.e} : null;
  }
  function pick(host, cx, cy) {
    const p = sheetPoint(host, cx, cy);
    if (!p) return;
    host._sel = hit(host._g, p);
    if (host._onPick) host._onPick(host._sel);
    else showCard(host, true);
    host._after?.();
  }
  function place(host, x, y) {
    // миллиметры листа → пиксели внутри области просмотра
    const svg = host.querySelector('svg'),
      v = host._g.pick.view; // у SVG нет offsetLeft — через габариты
    const sr = svg.getBoundingClientRect(),
      hr = host.getBoundingClientRect();
    const ox = sr.left - hr.left - host.clientLeft + host.scrollLeft,
      oy = sr.top - hr.top - host.clientTop + host.scrollTop;
    return {left: ox + ((x - v.x0) / v.w) * sr.width, top: oy + ((v.y1 - y) / v.h) * sr.height};
  }
  /** Рамки поверх схемы: выбранный элемент и дополнительные (list — [{rect, cls, label, pad}]). */
  function overlays(host, list) {
    host.querySelectorAll('.pk-hl,.pk-mod,.pk-st,.pk-pin,.pk-chg').forEach(n => n.remove());
    trace(host);
    if (!host._g?.pick || !host.querySelector('svg')) return;
    const all = [...(list || [])];
    if (host._sel?.type === 'el') all.push({rect: host._sel.rect, cls: 'pk-hl', pad: 1.2});
    for (const o of all) {
      const pad = o.pad ?? 6,
        a = place(host, o.rect[0] - pad, o.rect[3] + pad),
        b = place(host, o.rect[2] + pad, o.rect[1] - pad);
      const d = document.createElement('div');
      d.className = o.cls;
      Object.assign(d.style, {left: a.left + 'px', top: a.top + 'px', width: b.left - a.left + 'px', height: b.top - a.top + 'px'});
      if (o.label) d.innerHTML = `<span>${esc(o.label)}</span>`;
      if (o.data) for (const [k, v] of Object.entries(o.data)) d.dataset[k] = v;
      if (o.title) d.title = o.title;
      host.appendChild(d);
    }
  }
  const boxOf = els =>
    els.reduce(
      (b, e) => [Math.min(b[0], e.rect[0]), Math.min(b[1], e.rect[1]), Math.max(b[2], e.rect[2]), Math.max(b[3], e.rect[3])],
      [Infinity, Infinity, -Infinity, -Infinity],
    );
  /** Приблизить и прокрутить к области листа rect (мм). */
  function focus(host, rect, getZ, setZ) {
    const svg = host.querySelector('svg'),
      v = host._g?.pick?.view;
    if (!svg || !v) return;
    const w1 = svg.getBoundingClientRect().width / getZ(),
      h1 = (w1 * v.h) / v.w; // лист при масштабе 1
    const needW = ((rect[2] - rect[0] + 24) / v.w) * w1,
      needH = ((rect[3] - rect[1] + 24) / v.h) * h1;
    setZ(clamp(Math.min((host.clientWidth - 30) / needW, (host.clientHeight - 30) / needH)));
    const a = place(host, rect[0] - 12, rect[3] + 12),
      b = place(host, rect[2] + 12, rect[1] - 12);
    host.scrollTo({
      left: a.left - (host.clientWidth - (b.left - a.left)) / 2,
      top: a.top - (host.clientHeight - (b.top - a.top)) / 2,
      behavior: 'smooth',
    });
  }

  /* ---------- карточка элемента ---------- */
  const srcChip = s => (s && s !== 'in' ? `<span class="src s-${s}">${SRC[s] || s}</span>` : '<span class="src-empty"></span>');
  function cardHtml(sel, spec, closable) {
    const x = closable ? '<button class="x" data-pk-x aria-label="Закрыть">×</button>' : '';
    if (!sel) return '';
    if (sel.type === 'pipe') {
      const pp = sel.p,
        r = sel.run,
        row = (n, v, s, f) =>
          `<div class="kr ${s === 'calc' ? 'c' : ''}"${f ? ` title="${esc(f)}"` : ''}><span class="nm">${n}</span><span class="v">${numUnit(v)}</span>${srcChip(s)}</div>`;
      const n2 = v => (Number.isFinite(v) ? String(v).replace('.', ',') : '—');
      // расход, температура и скорость по режимам; режим с наибольшим расходом — расчётный, по нему DN
      const regs = r =>
        `<table class="pk-regs"><tr><th></th>${r.regimes.map(q => `<th class="${q.name === r.regime ? 'on' : ''}">${esc(q.name)}</th>`).join('')}</tr>${[
          ['Расход, т/ч', 'g'],
          ['Температура, °C', 't'],
          ['Скорость, м/с', 'v'],
        ]
          .map(
            ([n, k]) =>
              `<tr><td>${n}</td>${r.regimes.map(q => `<td class="${q.name === r.regime ? 'on' : ''}">${n2(q[k])}</td>`).join('')}</tr>`,
          )
          .join('')}</table>`;
      return `<div class="kh"><i class="sw" style="background:${esc(pp.color || '#1b1a18')}"></i><b>Трубопровод ${esc(pp.code)}</b>${x}</div>
        <div class="kt">${esc(pp.name || 'Обозначение не из таблицы ГОСТ 21.205')}</div>
        ${r ? `<div class="km pk-way"><span>${esc(r.from)}</span><i>→</i><span>${esc(r.to)}</span></div>` : ''}
        <div class="kg">Параметры участка</div>
        ${r ? regs(r) : ''}
        ${row('Условный проход', r?.dn || pp.dn || '—', r?.dn || pp.dn ? 'pre' : 'none', 'По арматуре на участке; если её нет — по магистрали или по скорости воды не более заданной')}
        ${r?.note ? `<div class="kn">${esc(r.note[0].toUpperCase() + r.note.slice(1))}.</div>` : ''}
        ${r?.items?.length ? `<div class="kg">На участке, по ходу</div><div class="kit">${r.items.map(t => `<div>${esc(t)}</div>`).join('')}</div>` : ''}
        <div class="kn">Наведите на трубопровод — участок подсвечивается; щелчок — параметры.</div>`;
    }
    const e = sel.e,
      c = e.calc;
    const head = [e.pos && `Поз. ${e.pos}`, e.tag].filter(Boolean).join(' · ') || e.title;
    const st = c && STATUS[c.status];
    let body;
    if (c && c.groups.length) {
      body =
        c.groups
          .map(
            g =>
              `<div class="kg">${esc(g.name)}</div>${g.rows.map(r => `<div class="kr ${r.bad ? 'bad' : r.src === 'calc' ? 'c' : ''}"${r.formula ? ` title="${esc(r.formula)}"` : ''}><span class="nm">${esc(r.name)}</span><span class="v">${numUnit(r.value)}</span>${srcChip(r.src)}</div>`).join('')}`,
          )
          .join('') + c.warnings.map(w => `<div class="kw">${esc(w)}</div>`).join('');
    } else if (e.params.length) {
      body = `<div class="kg">Атрибуты</div>${e.params.map(p => `<div class="kr"><span class="nm">${esc(p.name)}</span><span class="v">${esc(p.value)}</span><span class="src-empty"></span></div>`).join('')}`;
    } else body = '<div class="kn">Параметров нет — элемент не входит в спецификацию.</div>';
    return `<div class="kh"><b>${esc(head)}</b>${st ? `<span class="pill ${st[1]}">${st[0]}</span>` : ''}${x}</div>
      <div class="kt">${esc(e.title)}</div>
      <div class="km">${esc(e.kontur || '')}${spec ? ` · в спецификации ${spec.qty} ${esc(spec.unit)}` : ''}</div>${body}
      <div class="kn">Наведите на значение — формула и исходные числа.</div>`;
  }
  function showCard(host, fresh) {
    const sel = host._sel;
    if (!sel || !host.querySelector('svg')) {
      host._card?.remove();
      host._card = null;
      return;
    }
    if (!host._card) {
      host._card = document.createElement('div');
      host._card.className = 'pk-card';
      host._card.onpointerdown = e => e.stopPropagation();
      host.appendChild(host._card);
    }
    const spec = sel.type === 'el' && sel.e.pos ? host._g.spec?.find(r => String(r.pos) === sel.e.pos) : null;
    host._card.innerHTML = cardHtml(sel, spec, true);
    host._card.querySelector('[data-pk-x]').onclick = () => {
      host._sel = null;
      showCard(host);
      host._after?.();
    };
    const box = sel.type === 'el' ? sel.rect : null;
    const anchor = box ? place(host, box[2], box[3]) : place(host, sel.x, sel.y);
    if (fresh || !host._card.style.left) {
      const maxL = host.scrollLeft + host.clientWidth - host._card.offsetWidth - 8;
      host._card.style.left = Math.max(host.scrollLeft + 8, Math.min(anchor.left + 12, maxL)) + 'px';
      host._card.style.top = Math.max(host.scrollTop + 8, anchor.top - 8) + 'px';
    }
  }
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    document.querySelectorAll('.view').forEach(h => {
      if (!h._sel) return;
      h._sel = null;
      if (h._onPick) h._onPick(null);
      else showCard(h);
      h._after?.();
    });
  });

  return {
    draw,
    panZoom,
    clamp,
    step: (z, dir) => (dir === 0 ? 1 : clamp(z * (dir > 0 ? 1.25 : 0.8))),
    overlays,
    focus,
    boxOf,
    cardHtml,
    srcChip,
    numUnit,
    place,
    trace,
    at: (host, cx, cy) => {
      const p = sheetPoint(host, cx, cy);
      return p && hit(host._g, p);
    },
    SRC,
    STATUS,
    esc,
  };
})();
