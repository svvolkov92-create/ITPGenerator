/* Проверки: все замечания проекта одним списком. Сворачиваемые блоки. */
'use strict';
/* ---------- сворачиваемые блоки «Подбора» и «Проверок» ---------- */
/** Развёрнут ли блок: решение пользователя, а без него — пока в блоке есть что делать. */
const isOpen = (id, busy = true) => pkActive() || ((S.fold ||= {})[id] ?? S.foldDef?.[S.step] ?? busy);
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

/* ---------- проверки: один список на весь проект ---------- */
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
const vfIs = (x, k) =>
  k === 'all' ? true : k === 'ok' ? ['ok', 'seen'].includes(x.st) : k === 'todo' ? !['ok', 'seen'].includes(x.st) : x.st === k;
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
      const c = $('#leftCard');
      if (c) c.outerHTML = leftCard();
    });
}
/** Отметка «проверено» действует, пока не изменились сами значения. */
const vfSig = x => [x.value, x.need, x.note].join('|');
const vfState = x => (x.state === 'check' && D().checked?.[x.id] === vfSig(x) ? 'seen' : x.state);
const vfItem = x => ({item: '', value: '', need: '', note: '', go: '', path: '', pos: '', ...x});
/** Что проверяет экран: исходные данные, сборка схемы и готовность к выпуску. */
function vfScreen() {
  const g = S.gen,
    out = checks()
      .filter(x => x[0] !== 'n')
      .map(([l, t, p, go, path]) =>
        vfItem({
          id: `input:${t.slice(0, 60)}`,
          group: 'Исходные данные',
          name: t,
          state: {e: 'bad', w: 'check', o: 'ok'}[l],
          note: p,
          go,
          path,
        }),
      );
  if (g.state === 'error' || g.state === 'msg')
    out.push(vfItem({id: 'scheme:none', group: 'Схема', name: 'Схема не собрана', state: 'bad', note: (g.msg || '').replace('|', ': ')}));
  if (g.state === 'ok')
    for (const c of g.checks)
      out.push(
        vfItem({
          id: `scheme:${c.check}`,
          group: 'Схема',
          name: c.check,
          state: c.ok ? 'ok' : 'bad',
          note: [...c.errors.slice(0, 6), ...c.warnings.slice(0, 4)].join(' '),
        }),
      );
  for (const [l, t, p, go, path] of readiness())
    if (RD_OWN.includes(t))
      out.push(vfItem({id: `ready:${t}`, group: 'Готовность к выпуску', name: t, state: l === 'o' ? 'ok' : 'none', note: p, go, path}));
  return out;
}
/** Одно и то же замечание у нескольких позиций — одна строка с номерами позиций. */
function vfMerge(L) {
  const by = new Map(),
    out = [];
  for (const x of L) {
    const k = (x.state === 'check' && x.note) || (x.state === 'none' && x.pos) ? [x.group, x.name, x.note, x.st].join('|') : '',
      m = k && by.get(k);
    if (!m) {
      const y = {...x, rows: [x]};
      if (k) by.set(k, y);
      out.push(y);
    } else m.rows.push(x);
  }
  for (const m of out)
    if (m.rows.length > 1) {
      const short = a => a.slice(0, 3).join('; ') + (a.length > 3 ? ` и ещё ${a.length - 3}` : '');
      const all = f => [...new Set(m.rows.map(f).filter(Boolean))];
      Object.assign(m, {
        pos: all(x => x.pos)
          .sort((a, b) => a - b)
          .join(', '),
        item: short(all(x => x.item)),
        value: short(all(x => x.value)),
      });
      m.need = short(all(x => x.need));
    }
  return out;
}
function vfAll() {
  const scr = vfScreen(),
    end = x => x.id.startsWith('ready:'),
    items = S.gen.state === 'ok' && S.vf ? S.vf.items.map(vfItem) : [];
  return vfMerge([...scr.filter(x => !end(x)), ...items, ...scr.filter(end)].map(x => ({...x, st: vfState(x)})));
}
/** Счётчики для меню, «Проекта» и «Выпуска»; null — ещё считается. */
function vfCount() {
  if (S.gen.state === 'ok') {
    if (S.vf?.at !== S.gen.at) loadVerify();
    if (!S.vf) return null;
  } else if (S.gen.state === 'start') return null;
  const L = vfAll();
  return Object.fromEntries(VF_F.map(([k]) => [k, L.filter(x => vfIs(x, k)).length]));
}
function vfBadge() {
  const n = vfCount(),
    w = n ? n.none + n.check + rvOpen().length : 0;
  return !n ? null : n.bad ? ['e', n.bad] : w ? ['w', w] : null;
}
/** Как исправить замечание, не уходя со страницы: 'pick' — принять модель, список полей или null — только переход. */
function vfFix(x, path) {
  if (x.st === 'ok' || x.st === 'seen') return null;
  if (x.rows.some(r => /:marka$/.test(r.id)) && x.state === 'none' && !x.note) return 'pick';
  const step = /^ready:(Объект|Контуры|ГВС)/.exec(x.id)?.[1];
  let L = path ? [path] : [];
  if (step)
    L = stepFields({Объект: 'object', Контуры: 'circuits', ГВС: 'gvs'}[step])
      .filter(([, v]) => !filled(v))
      .map(([p]) => p);
  if (x.id === 'ready:Подписи основной надписи') L = ['dev', 'chk', 'nk', 'gip'].filter(k => !D().sheet[k]).map(k => `sheet.${k}`);
  if (x.rows.length > 1) L = [...new Set(x.rows.map(r => r.path || warnPath(r.note, r.id.split(/[.:]/)[0])).filter(Boolean))];
  L = L.filter(fieldAt).slice(0, 8);
  return L.length ? L : null;
}
/** Поле ввода отдельно от своего шага: та же подпись, проверка и единицы. */
function fieldAt(path) {
  const c = /^circuits\.(\d+)\.(\w+)$/.exec(path);
  if (c) {
    const [, i, k] = c,
      x = D().circuits[+i];
    if (!x) return '';
    const inp = MAP[k]
      ? sel2(i, k, Object.keys(MAP[k]), x[k]).replace('class="ci"', 'class="inp"')
      : k in COLU
        ? `<input inputmode="decimal" data-c="${i}.${k}" value="${plain(x[k], 2)}"><span class="u">${COLU[k]}</span>`
        : `<input class="t" data-c="${i}.${k}" value="${esc(x[k])}">`;
    return `<div class="f"><label>${x.id} · ${esc(CIRC_COL[k] || k)}<small>${esc(x.name)}</small></label><div class="vin">${inp}</div><span class="src-empty"></span></div>`;
  }
  if (path.startsWith('cfg.')) {
    const f = CFG_FIELDS.find(x => 'cfg.' + x[0] === path);
    return f ? fld(f[1], num(path, D().cfg[f[0]], f[2]), 'cfg', f[3] || '') : '';
  }
  return fieldMap().get(path) || '';
}
/** Все поля шагов с исходными данными: путь → разметка. Пока данные и расчёт те же, строится один раз. */
function fieldMap() {
  const key = `${S.gen.at}|${S.role}|${punit}|${S.cur}`;
  if (fieldMap.key !== key) {
    const tmp = document.createElement('div');
    fieldMap.key = key;
    fieldMap.m = new Map();
    for (const html of [P.object, P.gvs, () => sheetCard() + uuteCard()]) {
      tmp.innerHTML = html();
      tmp.querySelectorAll('.f').forEach(f => {
        const p = pathOf(f.querySelector('.vin').innerHTML);
        if (p && !fieldMap.m.has(p)) fieldMap.m.set(p, f.outerHTML);
      });
    }
  }
  return fieldMap.m;
}
function vfRow(x) {
  const path = x.path || (x.group === 'Расчёт элементов' && warnPath(x.note, x.id.split(/[.:]/)[0])) || '',
    own = vfFix(x, path),
    go = own
      ? own === 'pick'
        ? `<button class="btn sm" data-accept${approved() ? ' disabled' : ''}>Принять…</button>`
        : `<button class="btn sm" data-vffix="${esc(x.id)}" aria-expanded="${S.vfFix === x.id}">${S.vfFix === x.id ? 'Свернуть' : 'Исправить'}</button>`
      : path
        ? `<button class="link" data-gof="${esc(path)}">Перейти</button>`
        : x.go
          ? `<button class="link" data-go="${x.go}">Перейти</button>`
          : '';
  const tick =
    x.id === 'confirm'
      ? `<button class="btn sm" style="margin-top:5px" data-confirm${approved() ? ' disabled' : ''}>Отметить ответы…</button>`
      : x.state === 'check'
        ? `<label class="ck"><input type="checkbox" data-vf="${esc(x.id)}"${x.st === 'seen' ? ' checked' : ''}${approved() ? ' disabled' : ''}> проверено</label>`
        : '';
  const hyd = x.id.startsWith('hyd:') && S.gen.press?.checks.find(c => `hyd:${c.id}` === x.id),
    fix = hyd ? fixList(hyd) : '';
  return `<tr><td class="r" style="font-weight:600;white-space:normal">${esc(x.pos)}</td><td>${x.item ? `<div class="sub">${esc(x.item)}</div>` : ''}<div>${esc(x.name)}</div></td>
    <td>${esc(x.value || '')}</td><td>${esc(x.need || '')}</td><td><span class="pill ${VF[x.st][1]}">${x.id === 'ready:Версия утверждена ГИПом' && x.st === 'none' ? 'не утверждена' : VF[x.st][0]}</span>${tick}</td><td class="sub">${esc(x.note)}</td><td class="r">${go}</td></tr>${fix ? `<tr class="fxw"><td></td><td colspan="6">${fix}</td></tr>` : ''}${
      own && own !== 'pick' && S.vfFix === x.id
        ? `<tr class="fxw"><td></td><td colspan="6"><div class="vfx">${own.map(fieldAt).join('')}<div class="sub">Значение вступает в силу сразу. <button class="link" data-gof="${esc(own[0])}">К полю на своём шаге</button></div></div></td></tr>`
        : ''
    }`;
}
P.verify = () => {
  const head = `<div class="ph"><div><h1>Проверки</h1><p>Все замечания проекта: исходные данные, схема, расчёт, подбор, помещение, выпуск. «Проверить» — программа не может подтвердить сама: посмотрите и отметьте «проверено». Отметка снимется, если значение изменится.</p></div>${foldAll()}</div>`,
    review = D().review.length || S.role === 'gip' ? reviewSection() : '',
    n = vfCount(),
    wait = S.gen.state === 'start' || (S.gen.state === 'ok' && !S.vf);
  const L = vfAll(),
    f = S.vfF || 'todo';
  const cards = [...new Set(L.map(x => x.group))]
    .map(g => {
      const all = L.filter(x => x.group === g),
        rows = all.filter(x => vfIs(x, f) || x.id === S.vfFix),
        left = all.filter(x => vfIs(x, 'todo')).length,
        id = `vf:${g}`,
        open = rows.length > 0 && isOpen(id);
      return `<section class="card fold"><div class="bar">${foldBtn(id, esc(g), left ? `требует внимания ${left} из ${all.length}` : `всё в порядке, ${all.length}`, open)}<span style="flex:1"></span><span class="pill ${left ? (all.some(x => x.st === 'bad') ? 'p-none' : 'p-pre') : 'p-ok'}">${left || 'ок'}</span></div>
      ${open ? `<div class="tw"><table class="vft" style="min-width:900px"><thead><tr><th class="r" style="width:90px">Поз.</th><th style="width:26%">Параметр</th><th style="width:16%">Принято</th><th style="width:16%">Нужно</th><th style="width:170px">Состояние</th><th>Пояснение</th><th style="width:70px"></th></tr></thead><tbody>${rows.map(vfRow).join('')}</tbody></table></div>` : ''}</section>`;
    })
    .join('');
  return `${head}${review}
  ${wait ? '<p class="muted">Проверяю схему и подбор…</p>' : ''}${S.gen.state === 'ok' && S.vf?.err ? `<p class="bad">${esc(S.vf.err)}</p>` : ''}
  <div class="chips" style="margin:0 0 12px">${VF_F.map(([k, l]) => `<button class="chip ${f === k ? 'on' : ''}" data-vff="${k}">${l}${n ? ` · ${n[k]}` : ''}</button>`).join('')}</div>
  ${n && !n.todo ? '<div class="banner o"><b>Всё в порядке</b><span>Замечаний нет, все отметки «проверено» стоят.</span></div>' : ''}${cards}`;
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
      for (const r of x.rows)
        if (c.checked) seen[r.id] = vfSig(r);
        else delete seen[r.id];
      touch(true, `${c.checked ? 'Проверено' : 'Снята отметка'}: ${x.item ? x.item + ' — ' : ''}${x.name}`);
    };
  });
  pg.querySelectorAll('[data-vffix]').forEach(b => {
    b.onclick = () => {
      const id = b.dataset.vffix;
      S.vfFix = S.vfFix === id ? null : id;
      renderPage();
      $('#page').querySelector('.vfx input,.vfx select,.vfx textarea')?.focus();
    };
  });
  if (S.step === 'verify') bindFixes(pg);
}
/** Переход к списку замечаний: с фильтром или сразу к блоку. */
document.addEventListener('click', e => {
  const b = e.target.closest('[data-vfgo]');
  if (!b) return;
  const k = b.dataset.vfgo,
    group = !VF_F.some(x => x[0] === k);
  S.vfF = group ? 'todo' : k;
  if (group) (S.fold ||= {})[`vf:${k}`] = true;
  go('verify');
  if (group)
    $('#page')
      .querySelector(`[data-fold="${CSS.escape(`vf:${k}`)}"]`)
      ?.scrollIntoView({block: 'start'});
});

/* ---------- подтверждение изготовителем ---------- */
const confirmRows = () =>
  S.gen.state !== 'ok' ? [] : S.gen.spec.filter(r => r.block && r.marka && r.keys.some(k => D().equipment[k]?.PREDV));
/** Ответы изготовителей на опросные листы: одним окном на все позиции, подобранные по каталогу. */
function openConfirm() {
  const L = confirmRows(),
    of = r => r.keys.map(k => D().equipment[k]?.PODTV).find(Boolean) || '';
  if (!L.length) {
    toast('Нет позиций, подобранных по каталогу');
    return;
  }
  const b = modal(
    `<div class="mh"><h2>Подтверждено изготовителем</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <div class="mb"><p class="sub" style="margin-top:0">Отметьте позиции, по которым изготовитель подтвердил марку. Опросный лист по ним больше не нужен. Отметка снимется, если марка изменится.</p>
    <label class="pf2"><span>Основание</span><input class="inp" id="cfB" placeholder="например: письмо № 15 от 12.01.2027"></label>
    <table class="itab" style="margin-top:10px"><thead><tr><th style="width:30px"><input type="checkbox" id="cfAll" aria-label="Отметить все"${L.every(of) ? ' checked' : ''}></th><th class="r">Поз.</th><th>Наименование</th><th>Марка</th><th>Изготовитель</th><th>Отметка</th></tr></thead><tbody>
    ${L.map((r, i) => `<tr><td><input type="checkbox" data-cf="${i}" aria-label="Поз. ${r.pos}"${of(r) ? ' checked' : ''}></td><td class="r">${r.pos}</td><td>${esc(r.name)}</td><td>${esc(r.marka)}</td><td>${esc(r.vendor || '—')}</td><td class="sub">${esc(of(r) || 'ждёт ответа')}</td></tr>`).join('')}</tbody></table></div>
    <div class="mf"><span style="flex:1"></span><button class="btn" data-mx>Отмена</button><button class="btn pri" id="cfOk">Сохранить</button></div>`,
    true,
  );
  const box = [...b.querySelectorAll('[data-cf]')];
  b.querySelector('#cfAll').onchange = e => {
    for (const x of box) x.checked = e.target.checked;
  };
  b.querySelector('#cfOk').onclick = () => {
    const base = b.querySelector('#cfB').value.trim(),
      text = `подтверждено ${new Date().toLocaleDateString('ru-RU')}${base ? `, ${base}` : ''}`;
    box.forEach((x, i) => {
      const was = of(L[i]);
      if (x.checked !== !!was) setEquipment(L[i].keys, 'PODTV', x.checked ? text : '');
    });
    closeModal();
    touch(true, 'Подтверждение изготовителей');
  };
}
document.addEventListener('click', e => {
  if (e.target.closest('[data-confirm]')) openConfirm();
});
