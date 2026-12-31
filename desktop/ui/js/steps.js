/* Низ шага: назад, дальше и чего не хватает. Тихое сообщение о пересборке — в строке состояния. */
'use strict';
/* ---------- назад и дальше ---------- */
const STEP_ROW = STEPS.filter(x => x[0] !== 'g');
/** Чего не хватает на шаге: поля со ссылками или одна строка с действием. */
function stepLeft(k) {
  const miss = stepFields(k)
    .filter(([, v]) => !filled(v))
    .map(([p]) => p);
  if (miss.length) {
    const idx = fieldIndex(),
      L = miss
        .slice(0, 3)
        .map(p => `<button class="lnk" data-gof="${esc(p)}">${esc(pathLabel(p, D(), idx))}</button>`)
        .join(', ');
    return `Не заполнено: ${L}${miss.length > 3 ? ` и ещё ${miss.length - 3}` : ''}`;
  }
  if (S.gen.state === 'error') return '<span class="bad">Схема не собрана</span> — <button class="lnk" data-go="verify">почему</button>';
  if (k === 'pick' && S.gen.state === 'ok') {
    const n = S.gen.spec.filter(r => r.block && !r.marka).length;
    return n ? `Не принята марка: ${n} поз.` : 'Все позиции приняты';
  }
  if (k === 'room' && !D().room) return 'Помещение не задано: без него нет плана и длин труб';
  const w = Object.entries(S.fi).filter(
    ([p, l]) =>
      l.some(x => x[0] !== 'r') &&
      (k === 'circuits' ? p.startsWith('circuits.') : k === 'gvs' ? p.startsWith('gvs.') : k === 'object' && /^(project|tu)\./.test(p)),
  );
  if (w.length)
    return `Проверьте: ${w
      .slice(0, 2)
      .map(([p]) => `<button class="lnk" data-gof="${esc(p)}">${esc(pathLabel(p, D()))}</button>`)
      .join(', ')}${w.length > 2 ? ` и ещё ${w.length - 2}` : ''}`;
  return ['object', 'circuits', 'gvs'].includes(k) ? 'Всё заполнено' : '';
}
function drawStepBar() {
  const i = STEP_ROW.findIndex(x => x[0] === S.step),
    a = STEP_ROW[i - 1],
    b = STEP_ROW[i + 1];
  $('#stepBar').innerHTML =
    `${a ? `<button class="btn sm" data-go="${a[0]}">← ${a[1]}</button>` : ''}<span class="stl">${stepLeft(S.step)}</span>${b ? `<button class="btn sm pri" data-go="${b[0]}">Дальше: ${b[1]} →</button>` : ''}`;
}
$('#stepBar').addEventListener('click', e => {
  const p = e.target.closest('[data-gof]');
  if (p) goPath(p.dataset.gof);
});

/* ---------- что изменилось при пересборке ---------- */
const chgBtn = () => {
  const c = S.lastChg;
  return c
    ? `<button class="chgb" data-chg aria-expanded="${!$('#chg').hidden}">Пересобрано · изменилось ${c.items.length} ${$('#chg').hidden ? '▴' : '▾'}</button>`
    : '';
};
function toggleChanges(on = $('#chg').hidden) {
  const el = $('#chg'),
    c = S.lastChg;
  el.hidden = !on || !c;
  if (!el.hidden) {
    el.innerHTML = `<div class="cgh"><b>Изменилось при пересборке</b><button class="x" data-chg aria-label="Закрыть">×</button></div>
    <div class="cgl">${c.items.map(([n, a, b]) => `<div class="cgr"><span>${esc(n)}</span><span>${b === '' ? `<b>${esc(a)}</b>` : `${esc(a)} → <b>${esc(b)}</b>`}</span></div>`).join('')}</div>
    ${c.keys.length ? '<button class="btn sm pri" data-chgs>Показать на схеме</button>' : ''}`;
    const r = $('#foot .chgb')?.getBoundingClientRect();
    if (r) el.style.left = Math.max(8, Math.min(r.left, innerWidth - el.offsetWidth - 8)) + 'px';
  }
  renderChrome();
}
document.addEventListener('click', e => {
  if (e.target.closest('[data-chg]')) return toggleChanges();
  if (e.target.closest('[data-chgs]')) {
    const keys = S.lastChg.keys;
    toggleChanges(false);
    if (S.mode === 'data' && !schemeWin) setMode('split');
    requestAnimationFrame(() => {
      S.flash = keys;
      overlays();
      clearTimeout(S.flashT);
      S.flashT = setTimeout(() => {
        S.flash = null;
        overlays();
      }, 4000);
    });
    return;
  }
  if (!$('#chg').hidden && !e.target.closest('#chg')) toggleChanges(false);
});
