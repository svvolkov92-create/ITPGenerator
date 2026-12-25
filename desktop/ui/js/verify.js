/* Проверка параметров: что сходится, что проверить, чего не хватает. Сворачиваемые блоки. */
'use strict';
/* ---------- сворачиваемые блоки «Подбора» и «Проверки параметров» ---------- */
/** Развёрнут ли блок: решение пользователя, а без него — пока в блоке есть что делать. */
const isOpen = (id, busy = true) => (S.fold ||= {})[id] ?? S.foldDef?.[S.step] ?? busy;
/** Заголовок блока, по которому он сворачивается. count — короткий итог, виден и в свёрнутом виде. */
const foldBtn = (id, title, count, open) =>
  `<button type="button" class="foldb" data-fold="${esc(id)}" aria-expanded="${open}"><span class="chev">${open ? '▾' : '▸'}</span><b>${title}</b>${count ? `<small>${count}</small>` : ''}</button>`;
/** Итог подбора: сколько позиций с маркой. */
const pickedOf = L => {
  const n = L.filter(x => x.marka).length;
  return {done: n === L.length, text: `подобрано ${n} из ${L.length}`};
};
document.addEventListener('click', e => {
  const b = e.target.closest('[data-fold]');
  if (!b) return;
  (S.fold ||= {})[b.dataset.fold] = b.getAttribute('aria-expanded') !== 'true';
  renderPage();
  $('#page')
    .querySelector(`[data-fold="${CSS.escape(b.dataset.fold)}"]`)
    ?.focus({preventScroll: true});
});
document.addEventListener('click', e => {
  const b = e.target.closest('[data-foldall]');
  if (!b) return;
  S.fold = {};
  S.foldDef = {...S.foldDef, [S.step]: b.dataset.foldall === '1'};
  renderPage();
});
const foldAll = () =>
  '<button class="btn sm" data-foldall="0">Свернуть все</button><button class="btn sm" data-foldall="1">Развернуть все</button>';

/* ---------- проверка параметров ---------- */
const VF = {
  bad: ['не сходится', 'p-none'],
  none: ['нет данных', 'p-miss'],
  check: ['проверить', 'p-pre'],
  seen: ['проверено', 'p-ok'],
  ok: ['ок', 'p-ok'],
};
const VF_F = [
  ['todo', 'Требует внимания'],
  ['bad', 'Не сходится'],
  ['none', 'Нет данных'],
  ['check', 'Проверить'],
  ['ok', 'Ок'],
  ['all', 'Все'],
];
function loadVerify() {
  const at = S.gen.at;
  if (loadVerify.at === at) return;
  loadVerify.at = at;
  call('verify', {model: toModel()})
    .then(
      r => ({at, ...r}),
      e => ({at, items: [], err: e.message}),
    )
    .then(r => {
      if (S.gen.at !== at) return; // схема уже пересобрана — придёт свежий ответ
      S.vf = r;
      renderChrome();
      if (S.step === 'verify') renderPage();
    });
}
/** Отметка «проверено» действует, пока не изменились сами значения. */
const vfSig = x => [x.value, x.need, x.note].join('|');
const vfState = x => (x.state === 'check' && D().checked?.[x.id] === vfSig(x) ? 'seen' : x.state);
/** Исходные данные проверяет экран: в общий список они идут первой группой. */
const vfInput = () =>
  checks()
    .filter(x => x[0] !== 'n')
    .map(([l, t, p, go, path]) => ({
      id: `input:${t.slice(0, 60)}`,
      group: 'Исходные данные',
      item: '',
      name: t,
      value: '',
      need: '',
      state: {e: 'bad', w: 'check', o: 'ok'}[l],
      note: p,
      go: go || '',
      path: path || '',
      pos: '',
    }));
const vfAll = () => (S.gen.state === 'ok' && S.vf ? [...vfInput(), ...S.vf.items].map(x => ({...x, st: vfState(x)})) : []);
/** Сколько осталось: для меню слева. */
function vfBadge() {
  if (S.gen.state !== 'ok') return null;
  if (S.vf?.at !== S.gen.at) loadVerify();
  const L = vfAll(),
    n = s => L.filter(x => x.st === s).length;
  return n('bad') ? ['e', n('bad')] : n('none') + n('check') ? ['w', n('none') + n('check')] : null;
}
function vfRow(x) {
  const go = x.path
    ? `<button class="link" data-gof="${esc(x.path)}">Перейти</button>`
    : x.go
      ? `<button class="link" data-go="${x.go}">Перейти</button>`
      : '';
  const tick =
    x.state === 'check'
      ? `<label class="ck"><input type="checkbox" data-vf="${esc(x.id)}"${x.st === 'seen' ? ' checked' : ''}${approved() ? ' disabled' : ''}> проверено</label>`
      : '';
  return `<tr><td class="r" style="font-weight:600">${esc(x.pos)}</td><td>${x.item ? `<div class="sub">${esc(x.item)}</div>` : ''}<div>${esc(x.name)}</div></td>
    <td>${esc(x.value || '')}</td><td>${esc(x.need || '')}</td><td><span class="pill ${VF[x.st][1]}">${VF[x.st][0]}</span>${tick}</td><td class="sub">${esc(x.note)}</td><td class="r">${go}</td></tr>`;
}
P.verify = () => {
  const head = `<div class="ph"><div><h1>Проверка параметров</h1><p>Принятые значения рядом с требуемыми. «Проверить» — программа не может подтвердить сама: посмотрите и отметьте «проверено». Отметка снимется, если значение изменится.</p></div>${foldAll()}</div>`;
  if (S.gen.state !== 'ok') return `${head}<div class="banner w"><b>Схема не собрана</b><span>Причина — на шаге «Проверки».</span></div>`;
  if (S.vf?.at !== S.gen.at) loadVerify();
  if (!S.vf) return `${head}<p class="muted">Проверяю…</p>`;
  if (S.vf.err) return `${head}<p class="bad">${esc(S.vf.err)}</p>`;
  const L = vfAll(),
    f = S.vfF || 'todo',
    is = (x, k) =>
      k === 'all' ? true : k === 'ok' ? ['ok', 'seen'].includes(x.st) : k === 'todo' ? !['ok', 'seen'].includes(x.st) : x.st === k,
    n = k => L.filter(x => is(x, k)).length;
  const cards = [...new Set(L.map(x => x.group))]
    .map(g => {
      const all = L.filter(x => x.group === g),
        rows = all.filter(x => is(x, f)),
        left = all.filter(x => is(x, 'todo')).length,
        id = `vf:${g}`,
        open = rows.length > 0 && isOpen(id);
      return `<section class="card fold"><div class="bar">${foldBtn(id, esc(g), left ? `требует внимания ${left} из ${all.length}` : `всё в порядке, ${all.length}`, open)}<span style="flex:1"></span><span class="pill ${left ? (all.some(x => x.st === 'bad') ? 'p-none' : 'p-pre') : 'p-ok'}">${left || 'ок'}</span></div>
      ${open ? `<div class="tw"><table class="vft" style="min-width:900px"><thead><tr><th class="r" style="width:50px">Поз.</th><th style="width:26%">Параметр</th><th style="width:16%">Принято</th><th style="width:16%">Нужно</th><th style="width:120px">Состояние</th><th>Пояснение</th><th style="width:70px"></th></tr></thead><tbody>${rows.map(vfRow).join('')}</tbody></table></div>` : ''}</section>`;
    })
    .join('');
  return `${head}
  <div class="chips" style="margin:0 0 12px">${VF_F.map(([k, l]) => `<button class="chip ${f === k ? 'on' : ''}" data-vff="${k}">${l} · ${n(k)}</button>`).join('')}</div>
  ${n('todo') ? '' : '<div class="banner o"><b>Всё в порядке</b><span>Замечаний нет, все отметки «проверено» стоят.</span></div>'}${cards}`;
};
function bindVerify(pg) {
  pg.querySelectorAll('[data-vff]').forEach(b => {
    b.onclick = () => {
      S.vfF = b.dataset.vff;
      renderPage();
    };
  });
  pg.querySelectorAll('[data-vf]').forEach(c => {
    c.onchange = () => {
      const x = vfAll().find(q => q.id === c.dataset.vf),
        seen = (D().checked ||= {});
      if (!x) return;
      if (c.checked) seen[x.id] = vfSig(x);
      else delete seen[x.id];
      touch(true, `${c.checked ? 'Проверено' : 'Снята отметка'}: ${x.item ? x.item + ' — ' : ''}${x.name}`);
    };
  });
}
