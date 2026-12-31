/* Меню правой кнопки, выделение одинаковых элементов на схеме, связь со строками подбора. */
'use strict';
/* ---------- всплывающее меню ---------- */
/** items: [текст, действие, недоступно] или null — черта. Стрелки — выбор, Esc — закрыть. */
function popMenu(x, y, title, items) {
  closePop();
  const m = document.createElement('div'),
    back = document.activeElement;
  m.className = 'pop';
  m.id = 'pop';
  m.setAttribute('role', 'menu');
  m.innerHTML =
    `<div class="pop-h">${esc(title)}</div>` +
    items
      .map((it, i) => (it ? `<button role="menuitem" data-i="${i}"${it[2] ? ' disabled' : ''}>${esc(it[0])}</button>` : '<hr>'))
      .join('');
  document.body.append(m);
  m.style.left = Math.max(8, Math.min(x, innerWidth - m.offsetWidth - 8)) + 'px';
  m.style.top = Math.max(8, Math.min(y, innerHeight - m.offsetHeight - 8)) + 'px';
  m.onclick = e => {
    const b = e.target.closest('[data-i]');
    if (!b) return;
    closePop();
    items[+b.dataset.i][1]();
  };
  m.onkeydown = e => {
    const L = [...m.querySelectorAll('button:not(:disabled)')],
      i = L.indexOf(document.activeElement);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      L[(i + (e.key === 'ArrowDown' ? 1 : -1) + L.length) % L.length]?.focus();
    }
    if (e.key === 'Escape') {
      e.stopPropagation();
      closePop();
      if (back?.isConnected) back.focus({preventScroll: true});
    }
  };
  m.querySelector('button:not(:disabled)')?.focus();
}
const closePop = () => $('#pop')?.remove();
document.addEventListener('pointerdown', e => {
  if (!e.target.closest('#pop')) closePop();
});
window.addEventListener('blur', closePop);

/* ---------- одинаковые элементы: вся позиция спецификации ---------- */
const elsOf = pos => S.gen.pick?.elements.filter(e => e.pos && e.pos === String(pos)) || [];
const specOf = pos => S.gen.spec.find(r => String(r.pos) === String(pos));
function sameOverlay(list) {
  const own = view._sel?.type === 'el' ? view._sel.rect : null;
  if (S.same) for (const e of elsOf(S.same)) if (e.rect !== own) list.push({rect: e.rect, cls: 'pk-chg still', pad: 1.4});
  if (S.hoverPos) for (const p of S.hoverPos) for (const e of elsOf(p)) list.push({rect: e.rect, cls: 'pk-chg still', pad: 1.8});
}
/** «Скрыть остальное»: лист бледнеет везде, кроме выбранной позиции. */
function sameMask() {
  view.querySelector('.pk-mask')?.remove();
  sameBar();
  if (!S.same || !S.sameOnly || S.gen.state !== 'ok' || !view.querySelector('svg')) return;
  const ns = 'http://www.w3.org/2000/svg',
    svg = document.createElementNS(ns, 'svg'),
    path = document.createElementNS(ns, 'path'),
    W = view.scrollWidth,
    H = view.scrollHeight;
  svg.setAttribute('class', 'pk-mask');
  svg.setAttribute('width', W);
  svg.setAttribute('height', H);
  path.setAttribute(
    'd',
    `M0 0H${W}V${H}H0Z` +
      elsOf(S.same)
        .map(e => {
          const a = SchemeView.place(view, e.rect[0] - 2, e.rect[3] + 2),
            b = SchemeView.place(view, e.rect[2] + 2, e.rect[1] - 2);
          return `M${a.left} ${a.top}V${b.top}H${b.left}V${a.top}Z`;
        })
        .join(''),
  );
  path.setAttribute('fill-rule', 'evenodd');
  svg.append(path);
  view.append(svg);
}
function sameBar() {
  const el = $('#sameBar'),
    L = S.same && S.gen.state === 'ok' && paneShown() ? elsOf(S.same) : [];
  el.hidden = L.length < 2;
  if (L.length < 2) {
    el.innerHTML = '';
    return;
  }
  const r = specOf(S.same);
  el.innerHTML = `<b>Поз. ${esc(S.same)} · на схеме ${L.length} шт.</b><span>${esc(r?.marka || r?.name || L[0].title)}</span>${r?.block ? '<button class="btn sm" data-same="pick">Подобрать всем…</button>' : ''}<button class="btn sm" data-same="only">${S.sameOnly ? 'Показать всё' : 'Скрыть остальное'}</button><button class="x" data-same="x" aria-label="Снять выделение">×</button>`;
}
$('#sameBar').onclick = e => {
  const k = e.target.closest('[data-same]')?.dataset.same;
  if (k === 'pick') toPick(S.same);
  if (k === 'only') S.sameOnly = !S.sameOnly;
  if (k === 'x') S.same = null;
  if (k) overlays();
};

/* ---------- подбор ↔ схема ---------- */
const rowsAt = pos => [...$('#page').querySelectorAll('tr[data-ppos]')].filter(tr => tr.dataset.ppos.split(',').includes(String(pos)));
/** Строка подбора позиции: сначала в каталогах, иначе — в позициях спецификации. */
function showRow(pos) {
  const shown = () => rowsAt(pos).find(tr => tr.offsetParent);
  let tr = shown();
  if (!tr) {
    S.pickOpen = specOf(pos)?.keys[0] || null; // открытая позиция видна и в свёрнутом блоке
    S.pickFilter = 'all';
    S.pkQ = '';
    S.pkSt = 'all';
    renderPage();
    tr = shown();
  }
  if (!tr) return;
  tr.scrollIntoView({block: 'center', behavior: 'smooth'});
  tr.classList.remove('flash');
  void tr.offsetWidth;
  tr.classList.add('flash');
}
function toPick(pos) {
  go('pick');
  showRow(pos);
}
function rowOfPick(sel) {
  if (S.step === 'pick' && sel?.type === 'el' && specOf(sel.e.pos)?.block) showRow(sel.e.pos);
}
function rowHover(tr) {
  const pos = tr?.dataset.ppos.split(',') || null;
  if (String(pos) === String(S.hoverPos || null)) return;
  S.hoverPos = pos;
  clearTimeout(rowHover.t);
  rowHover.t = setTimeout(() => {
    if (!paneShown()) return;
    overlays();
    const L = (S.hoverPos || []).flatMap(elsOf);
    if (!L.length) return;
    // прокрутить, только если ни одного элемента не видно
    const at = L.map(e => [SchemeView.place(view, e.rect[0], e.rect[3]), SchemeView.place(view, e.rect[2], e.rect[1])]),
      seen = ([a, b]) =>
        a.left >= view.scrollLeft &&
        b.left <= view.scrollLeft + view.clientWidth &&
        a.top >= view.scrollTop &&
        b.top <= view.scrollTop + view.clientHeight;
    if (!at.some(seen)) {
      const [a, b] = at[0];
      view.scrollTo({
        left: (a.left + b.left - view.clientWidth) / 2,
        top: (a.top + b.top - view.clientHeight) / 2,
        behavior: 'smooth',
      });
    }
  }, 120);
}
$('#page').addEventListener('mouseover', e => {
  if (S.step === 'pick') rowHover(e.target.closest('tr[data-ppos]'));
});
$('#page').addEventListener('mouseleave', () => {
  if (S.hoverPos) rowHover(null);
});

/* ---------- меню правой кнопки на схеме ---------- */
view.addEventListener('contextmenu', e => {
  if (e.target.closest('.pk-mv,.pk-pin') || S.gen.state !== 'ok') return;
  const sel = SchemeView.at(view, e.clientX, e.clientY);
  e.preventDefault();
  if (!sel) return;
  const card = () => {
    view._sel = sel;
    view._onPick(sel);
    overlays();
  };
  if (sel.type === 'pipe') {
    popMenu(e.clientX, e.clientY, `Трубопровод ${sel.code}`, [
      ['Параметры участка', card],
      ['Гидравлика', () => go('pipes')],
    ]);
    return;
  }
  const el = sel.e,
    pos = el.pos,
    r = pos && specOf(pos),
    n = pos ? elsOf(pos).length : 0,
    room = S.gen.room?.items.some(x => x.key === el.key),
    off = approved();
  popMenu(e.clientX, e.clientY, [pos && `Поз. ${pos}`, el.tag, el.title].filter(Boolean).join(' · '), [
    ['Параметры и расчёт', card],
    ...(r?.block ? [['Подобрать модель…', () => toPick(pos)]] : []),
    ...(n > 1
      ? [
          [
            `Выделить одинаковые: ${n}`,
            () => {
              card();
              S.sameOnly = true;
              overlays();
            },
          ],
        ]
      : []),
    ...(r ? [['Показать в спецификации', () => openSpec(pos)]] : []),
    ...(room
      ? [
          [
            'Показать в помещении',
            () => {
              S.room3d = false;
              S.roomHi = el.key;
              go('room');
              $('#page .rsvg')?.scrollIntoView({block: 'nearest'});
            },
          ],
        ]
      : []),
    ...(el.add || (el.slot && !el.keep) ? [['Убрать со схемы', () => cutElement(sel), off]] : []),
    null,
    [S.role === 'gip' ? 'Замечание…' : 'Отметить с пояснением…', () => cardAct('rv', sel, r), off],
  ]);
});
/** Спецификация сбоку: вся, с выделенной позицией. */
function openSpec(pos) {
  $('#dT').textContent = `Спецификация · позиций ${S.gen.spec.length}`;
  $('#dB').innerHTML = `<table class="itab spt"><tbody>${S.gen.spec
    .map(
      r =>
        `<tr class="${String(r.pos) === String(pos) ? 'on' : ''}"><td class="r"><b>${esc(r.pos ?? '')}</b></td><td>${esc(r.name)}${r.marka ? `<div class="sub">${esc([r.marka, r.vendor].filter(Boolean).join(', '))}</div>` : ''}</td><td class="r">${esc(r.qty)} ${esc(r.unit)}</td></tr>`,
    )
    .join('')}</tbody></table>`;
  $('#drawer').classList.add('open');
  $('#dB tr.on')?.scrollIntoView({block: 'center'});
}
