/* Вопросы смежникам одним списком. Возврат в сеть выше графика: снизить t2 или согласовать с ТСО. */
'use strict';
/* ---------- откуда взять: поля контура ---------- */
const CIRC_HINT = {
  q: ['нагрузка', 'кВт', 'расчётная тепловая нагрузка контура'],
  dp: ['сопротивление системы', 'кПа', 'потери давления в системе'],
  h: ['отметка верхней точки', 'м', 'отметка верха системы над ИТП'],
  v: ['объём системы', 'л', 'объём воды в системе'],
  pa: ['допустимое давление', 'МПа', 'допустимое рабочее давление системы (приборы, арматура)'],
};
const circOf = path => /^circuits\.(C\d+)\.(\w+)$/.exec(path);
/** Откуда взять значение поля; у контура путь — по обозначению, а не по номеру строки: строки переставляют. */
function hintOf(path) {
  const m = circOf(path);
  return m ? `раздел ОВ: ${CIRC_HINT[m[2]][2]}` : HINTS[path] || '';
}
function askValue(path) {
  const m = circOf(path),
    v = m ? D().circuits.find(c => c.id === m[1])?.[m[2]] : getPath(path);
  return Array.isArray(v) ? v[0] : v;
}
const isEmpty = path => !filled(askValue(path));

/* ---------- список вопросов ---------- */
/** Кому вопрос: по источнику из подсказки. */
const ASK_WHO = [
  [/^ТУ водоканала/, 'Водоканал'],
  [/^ТУ/, 'ТСО'],
  [/^раздел ВК/, 'Раздел ВК'],
  [/^раздел ОВ/, 'Раздел ОВ'],
];
const askWho = path => (path.startsWith('agree.') ? 'ТСО' : ASK_WHO.find(([re]) => re.test(hintOf(path)))?.[1] || 'Заказчик');
/** Вопрос снят, когда поле заполнено, контура больше нет или возврат согласован. */
function askLive(path) {
  if (path.startsWith('agree.')) return !!tauOver(path.slice(6));
  const m = circOf(path);
  if (m && !D().circuits.some(c => c.id === m[1])) return false;
  if (path.startsWith('gvs.') && (!hasGvs() || (path.startsWith('gvs.z2.') && D().gvs.zones !== 2))) return false;
  return isEmpty(path);
}
const askOpen = () => (D().asks || []).filter(askLive);
/** Ответы, которые уже вписаны, из списка уходят насовсем: очистят поле снова — вопрос не вернётся сам. */
function askPrune() {
  const d = D();
  if (d.asks?.length) d.asks = d.asks.filter(p => p.startsWith('agree.') || askLive(p));
}
const askHas = path => (D().asks || []).includes(path);
const askBtn = path =>
  approved() ? '' : ` <button type="button" class="link" data-ask="${esc(path)}">${askHas(path) ? 'спрошено ✓' : 'Спросить'}</button>`;
/** Поля, чьи короткие подписи в письме непонятны. */
const ASK_TEXT = {
  'project.code': 'шифр проекта',
  'project.name': 'наименование объекта',
  'project.addr': 'строительный адрес',
  'project.tso': 'организация, выдавшая технические условия',
  'project.tuNo': 'номер и дата технических условий (копия ТУ)',
};
/** Всё, что не заполнено и берётся у других. */
function askAll() {
  const d = D(),
    out = Object.keys(HINTS).filter(p => !p.startsWith('sheet.') && p !== 'tu.meter' && !p.startsWith('uute.'));
  for (const c of d.circuits) for (const k of Object.keys(CIRC_HINT)) out.push(`circuits.${c.id}.${k}`);
  return out.filter(askLive);
}
function askText(path, idx) {
  if (path.startsWith('agree.')) {
    const o = tauOver(path.slice(6));
    return `можно ли согласовать температуру возврата в сеть ${plain(o.tau2, 1)} °C при ${plain(o.sched, 1)} °C по температурному графику (${o.c.name.toLowerCase()}, режим ${o.reg})`;
  }
  const m = circOf(path);
  if (m) return `${D().circuits.find(c => c.id === m[1]).name}: ${CIRC_HINT[m[2]][0]}, ${CIRC_HINT[m[2]][1]}`;
  if (ASK_TEXT[path]) return ASK_TEXT[path];
  const f = idx.find(x => x.path === path),
    low = f ? f.label[0].toLowerCase() + f.label.slice(1) : path,
    what = hintOf(path)
      .replace(/^[^:]*: /, '')
      .replace(/[«»]/g, '')
      .split('; ')[0];
  return `${low}${f?.unit ? `, ${f.unit}` : ''}${what.toLowerCase().startsWith(low.toLowerCase()) ? '' : ` — ${what}`}`;
}
function askLetter(L, idx) {
  const p = D().project;
  return `Добрый день!

По проекту теплового пункта (${[p.code, p.name, p.addr].filter(Boolean).join(', ') || 'объект уточняется'}) просим сообщить:
${L.map((x, i) => `${i + 1}. ${askText(x, idx)}`).join('\n')}

Просим прислать ответ письмом.
${D().sheet.org || ''}`.trim();
}
function openAsks() {
  const L = askOpen(),
    idx = fieldIndex(),
    rest = approved() ? [] : askAll().filter(p => !L.includes(p)),
    who = [...new Set(L.map(askWho))];
  const b = modal(
    `<div class="mh"><h2>Вопросы смежникам: ${L.length}</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <div class="mb">${
      who
        .map((w, i) => {
          const l = L.filter(p => askWho(p) === w);
          return `<section class="askg"><h3 class="h3">${esc(w)} · ${l.length}</h3>${l
            .map(
              p =>
                `<div class="askr"><span>${esc(askText(p, idx))}</span><button class="link" data-askgo="${esc(p)}">К полю</button><button class="link" data-askx="${esc(p)}"${approved() ? ' disabled' : ''}>Снять</button></div>`,
            )
            .join(
              '',
            )}<label class="pf2"><span>Письмо</span><textarea class="t" rows="${Math.min(12, l.length + 7)}" data-askt="${i}">${esc(askLetter(l, idx))}</textarea></label>
          <button class="btn sm pri" data-askc="${i}">Скопировать письмо</button></section>`;
        })
        .join('') || '<p class="muted">Вопросов нет. Нажмите «Спросить» у пустого поля — вопрос попадёт сюда, а письмо соберётся само.</p>'
    }</div>
    <div class="mf"><span class="sub">Вопрос уходит сам, когда поле заполнено.</span><span style="flex:1"></span>${
      rest.length ? `<button class="btn" data-askall>Добавить всё незаполненное: ${rest.length}</button>` : ''
    }<button class="btn" data-mx>Закрыть</button></div>`,
    true,
  );
  b.onclick = async e => {
    const t = e.target.closest('button');
    if (!t) return;
    const d = t.dataset;
    if (d.askx) askSet([d.askx], false);
    else if (d.askall !== undefined) askSet(rest, true);
    else if (d.askgo) {
      closeModal();
      const m = /^(?:agree|circuits)\.(C\d+)(?:\.(\w+))?$/.exec(d.askgo);
      goPath(m ? `circuits.${D().circuits.findIndex(c => c.id === m[1])}.${m[2] || 't2'}` : d.askgo);
      return;
    } else if (d.askc) {
      const ta = b.querySelector(`[data-askt="${d.askc}"]`);
      try {
        await navigator.clipboard.writeText(ta.value);
        toast('Письмо скопировано');
      } catch {
        ta.select();
        toast('Текст выделен: Ctrl+C');
      }
      return;
    } else return;
    openAsks();
  };
}
function askSet(paths, on) {
  const s = new Set(D().asks || []);
  for (const p of paths)
    if (on) s.add(p);
    else s.delete(p);
  D().asks = [...s];
  touch(true, on ? 'Вопрос смежникам' : 'Вопрос снят');
}
document.addEventListener('click', e => {
  const a = e.target.closest('[data-ask]');
  if (a) askSet(a.dataset.ask.split('|'), !askHas(a.dataset.ask.split('|')[0]));
  if (e.target.closest('[data-asks]')) openAsks();
});
/** Кнопка в заголовке шагов с исходными данными. */
const askHead = () => {
  const n = askOpen().length;
  return `<button class="btn" data-asks title="Чего не хватает и у кого спросить, с готовым письмом">Вопросы смежникам${n ? `: ${n}` : ''}</button>`;
};

/* ---------- возврат в сеть выше графика ТСО ---------- */
/** Наибольшее превышение возврата по режимам контура, пока оно не согласовано. */
function tauOver(id, warns = S.gen.state === 'ok' ? S.gen.calcWarnings : []) {
  const c = D().circuits.find(x => x.id === id);
  let out = null;
  for (const w of warns || []) {
    const m = /^Контур (C\d+) .*возврат в сеть в режиме (\S+): τ2 [^\d]*([\d,]+) °C выше графика ТСО ([\d,]+) °C/.exec(w);
    if (!c || !m || m[1] !== id) continue;
    const [tau2, sched] = [m[3], m[4]].map(v => parseQty(v));
    if (!out || tau2 - sched > out.tau2 - out.sched) out = {c, reg: m[2], tau2, sched};
  }
  return out;
}
/** Температура обратной воды контура, при которой возврат укладывается в график. */
const t2Fit = o => Math.floor(o.c.t2 - (o.tau2 - o.sched));
/** Снизить t2 с проверкой расчётом: в точке излома возврат меняется меньше, чем t2. */
async function fitT2(id, btn) {
  const o = tauOver(id),
    i = D().circuits.findIndex(c => c.id === id);
  if (!o) return;
  btn.disabled = true;
  btn.textContent = 'Проверяю расчётом…';
  const at = S.gen.at;
  for (let t = t2Fit(o), n = 0; n < 6 && t > 20; t--, n++) {
    let r;
    try {
      r = await tryModel(d => {
        d.circuits[i].t2 = t;
      });
    } catch (e) {
      toast('Вариант не рассчитан: ' + e.message, 6000);
      break;
    }
    if (S.gen.at !== at || !D().circuits[i]) return; // пока считали, данные изменились
    if (tauOver(id, r.calc_warnings)) continue;
    D().circuits[i].t2 = t;
    touch(true, 'Возврат в сеть — по графику');
    toast(`${id}: t2 = ${t} °C, возврат укладывается в график. Согласуйте график системы с ОВ`, 6000);
    return;
  }
  toast('Подобрать t2 не удалось — согласуйте возврат с ТСО', 6000);
  renderPage();
}
function openAgree(id) {
  const o = tauOver(id),
    was = D().agreed?.[id],
    c = D().circuits.find(x => x.id === id);
  const b = modal(`<div class="mh"><h2>Возврат согласован с ТСО</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <div class="mb"><p class="sub" style="margin-top:0">${esc(c.name)}${o ? `: возврат ${plain(o.tau2, 1)} °C, по графику ${plain(o.sched, 1)} °C` : ''}. Пока возврат не выше согласованного, замечания не будет; согласование попадёт в расчётную записку.</p>
    <label class="pf2"><span>Согласованная температура возврата, не более, °C</span><input class="inp" id="agT" inputmode="decimal" value="${plain(was?.max ?? o?.tau2, 1)}"></label>
    <label class="pf2" style="margin-top:8px"><span>Основание: номер и дата письма или ТУ</span><input class="inp" id="agD" value="${esc(was?.doc || '')}"></label></div>
    <div class="mf"><span style="flex:1"></span><button class="btn" data-mx>Отмена</button><button class="btn pri" id="agOk">Сохранить</button></div>`);
  b.querySelector('#agD').focus();
  b.querySelector('#agOk').onclick = () => {
    const max = parseQty(b.querySelector('#agT').value, '°C'),
      doc = b.querySelector('#agD').value.trim();
    if (max === null || max <= 0 || max > 150) return b.querySelector('#agT').focus();
    if (!doc) return b.querySelector('#agD').focus();
    D().agreed = {...D().agreed, [id]: {max, doc}};
    closeModal();
    touch(true, `${id}: возврат согласован с ТСО`);
  };
}
/** Под строкой контура: почему поле жёлтое и что сделать; чего не хватает и у кого спросить. */
function circNotes(c) {
  const o = tauOver(c.id),
    ag = D().agreed?.[c.id],
    off = approved() ? ' disabled' : '',
    out = [];
  if (o)
    out.push(
      `<div class="cnote w"><span><b>Возврат в сеть ${plain(o.tau2, 1)} °C, по графику ТСО — ${plain(o.sched, 1)} °C</b> (${esc(o.reg)})</span>
      ${t2Fit(o) > 20 ? `<button class="btn sm" data-t2fit="${c.id}"${off}>Снизить t2 до ${t2Fit(o)} °C</button>` : ''}<button class="btn sm" data-agree="${c.id}"${off}>Согласовано с ТСО…</button><button class="btn sm" data-ask="agree.${c.id}"${off}>${askHas('agree.' + c.id) ? 'Спрошено у ТСО ✓' : 'Спросить у ТСО'}</button></div>`,
    );
  else if (ag)
    out.push(
      `<div class="cnote"><span>Возврат до ${plain(ag.max, 1)} °C согласован с ТСО: ${esc(ag.doc)}</span><button class="link" data-agree="${c.id}"${off}>Изменить</button><button class="link" data-agreex="${c.id}"${off}>Снять</button></div>`,
    );
  const miss = Object.keys(CIRC_HINT).filter(k => !filled(c[k]));
  if (miss.length) {
    const ps = miss.map(k => `circuits.${c.id}.${k}`);
    out.push(
      `<div class="cnote"><span>Не заполнено: ${miss.map(k => CIRC_HINT[k][0]).join(', ')}. Откуда взять: раздел ОВ</span>${
        approved() ? '' : `<button class="link" data-ask="${ps.join('|')}">${askHas(ps[0]) ? 'спрошено ✓' : 'Спросить'}</button>`
      }</div>`,
    );
  }
  return out.join('');
}
function bindAsks(pg) {
  pg.querySelectorAll('[data-t2fit]').forEach(b => {
    b.onclick = () => fitT2(b.dataset.t2fit, b);
  });
  pg.querySelectorAll('[data-agree]').forEach(b => {
    b.onclick = () => openAgree(b.dataset.agree);
  });
  pg.querySelectorAll('[data-agreex]').forEach(b => {
    b.onclick = () => {
      delete D().agreed[b.dataset.agreex];
      touch(true, `${b.dataset.agreex}: согласование возврата снято`);
    };
  });
}
