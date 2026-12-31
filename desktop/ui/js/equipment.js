/* Подбор вручную, ответы производителей, вставка из Excel. */
'use strict';
/* ---------- подбор оборудования: ввод вручную и ответы производителей ---------- */
const EQ_UNIT = {F: 'м²', G: 'м³/ч', H: 'м', N: 'кВт', KVS: 'м³/ч', V: 'л', MASSA: 'кг', PSET: 'МПа', DP_SET: 'кПа'};
const EQ_DEC = {F: 1, G: 2, H: 1, N: 2, KVS: 2, DN: 0, V: 0, MASSA: 1, PSET: 2, DP_SET: 0};
/** Значение поля подбора, как его хранит проект; null — не понял. */
function eqValue(code, raw) {
  const s = String(raw ?? '').trim();
  if (!s || !(code in EQ_DEC)) return s;
  const x = parseQty(s.replace(/^DN\s*/i, ''), EQ_UNIT[code] || '');
  if (x === null || x <= 0) return null;
  const v = plain(x, EQ_DEC[code]);
  return code === 'PSET' ? `${v} МПа` : code === 'DP_SET' ? `${v} кПа` : v;
}
const PMP_MARK = 'каталог насосов',
  VLV_MARK = 'каталог клапанов';
function setEquipment(keys, code, value) {
  for (const k of keys) {
    const eq = (D().equipment[k] ||= {});
    if (value) eq[code] = value;
    else delete eq[code];
    if (code === 'MARKA' && eq.PREDV === VLV_MARK) for (const c of ['KVS', 'DN', 'PN', 'Z', 'MASSA', 'INFO']) delete eq[c]; // данные прежнего клапана
    if (code === 'MARKA' && eq.PREDV === PMP_MARK) for (const c of ['QH', 'NOM', 'INFO']) delete eq[c]; // характеристика прежнего насоса
    if (code === 'MARKA' && eq.CAT) for (const c of ['CAT', 'KVS', 'PN', 'MASSA', 'INFO']) delete eq[c]; // данные прежнего изделия каталога
    if (['MARKA', 'ZAVOD', 'F'].includes(code)) delete eq.PODTV; // подтверждали другую марку
    if (['MARKA', 'ZAVOD', 'F'].includes(code)) delete eq.PREDV; // изменили вручную или по ответу — уже не предварительный подбор
    if (!Object.keys(eq).length) delete D().equipment[k];
  }
}
const rowByKey = k => S.gen.spec.find(r => r.keys.includes(k));
const PICK_F = [
  ['all', 'Все'],
  ['none', 'Нет данных'],
  ['pre', 'Предварительно'],
  ['ok', 'Подобрано'],
];
P.pick = () => {
  const g = S.gen,
    rows = g.state === 'ok' ? g.spec.filter(r => r.block) : [],
    n = k => rows.filter(r => r.status === k).length,
    wanted = L => !!S.pickOpen && L.some(r => r.keys.includes(S.pickOpen)); // открытая позиция не прячется в свёрнутом блоке
  const list = rows.filter(r => S.pickFilter === 'all' || r.status === S.pickFilter);
  const editor = r => {
    const k0 = r.keys[0],
      w = r.calc?.warnings || [];
    return `<tr class="pe"><td></td><td colspan="7"><div class="peg">${r.fields
      .map(
        f => `<label class="pf2"><span>${esc(f.label)}</span>
      <span class="vin"><input class="${f.code in EQ_DEC ? '' : 't'}" data-eq="${f.code}|${esc(k0)}"${f.code in EQ_DEC ? ` data-eqn="1"` : ''} value="${esc(f.value)}" placeholder="${esc(f.calc ? 'расчёт ' + f.calc : '')}"><span class="u">${esc(f.unit)}</span></span></label>`,
      )
      .join('')}</div>
      ${r.info ? `<div class="sub" style="margin-top:6px"><b>Сведения производителя:</b> ${esc(r.info)}</div>` : ''}
      ${w.map(x => `<div class="kw">${esc(x)}</div>`).join('')}
      ${pumpGraph(r)}
      ${catBlock(r)}
      ${dcBlock(r)}
      <div class="pea"><span class="sub">Элементы схемы: ${r.keys.map(esc).join(', ')}</span><span style="flex:1"></span>
      <button class="btn sm" data-pkshow="${r.pos}">Показать на схеме</button><button class="btn sm" data-pkclr="${esc(k0)}"${approved() ? ' disabled' : ''}>Очистить подбор</button></div></td></tr>`;
  };
  let body = '',
    last = '';
  for (const r of list) {
    const id = `eq:${r.section}`,
      sec = rows.filter(x => x.section === r.section);
    if (r.section !== last) {
      body += `<tr class="sec"><td colspan="8">${foldBtn(id, esc(r.section), pickedOf(sec).text, isOpen(id) || wanted(sec))}</td></tr>`;
      last = r.section;
    }
    if (!isOpen(id) && !wanted(sec)) continue;
    const st = STATUS[r.status] || STATUS.pre,
      open = S.pickOpen && r.keys.includes(S.pickOpen);
    body += `<tr class="pk${open ? ' on' : ''}" data-pos="${esc(r.pos)}" data-ppos="${esc(r.pos)}" data-acc="${r.marka ? 1 : 0}" data-pk="${esc(r.keys[0] || '')}"><td class="r" style="font-weight:600">${r.pos}</td><td><div>${esc(r.name)}</div>${r.summary ? `<div class="sub">${esc(r.summary)}</div>` : ''}</td>
      <td>${esc(r.marka || '—')}</td><td>${esc(r.vendor || '—')}</td><td class="r">${r.qty}</td><td><span class="pill ${st[1]}">${st[0]}</span></td><td>${dcBadges(r)}</td><td class="r"><span class="chev">${open ? '▾' : '▸'}</span></td></tr>${open ? editor(r) : ''}`;
  }
  return `<div class="ph"><div><h1>Подбор оборудования</h1><p>Марка, изготовитель и параметры принятого оборудования. Пустое поле — по расчёту (серым). В поле можно писать с единицами: «6 бар», «DN 25».</p></div>
    <button class="btn" id="bOl2"${!g.questionnaires ? ' disabled' : ''}>Опросные листы (${g.questionnaires || 0})…</button>
    <button class="btn" data-confirm title="Отметить позиции, марку которых подтвердил изготовитель"${approved() || !confirmRows().length ? ' disabled' : ''}>Подтверждено изготовителем…</button>
    <button class="btn" data-ans${approved() ? ' disabled' : ''}>Загрузить ответы…</button>${recBtn()}</div>
  ${pickBar()}
  ${rows.length ? `<div class="prog"><div style="width:${((n('ok') / rows.length) * 100).toFixed(1)}%"></div></div><p class="sub" style="margin:-6px 0 12px">Подобрано ${n('ok')} из ${rows.length} позиций</p>` : ''}
  <div id="hxCard">${hxCard()}</div>
  <div id="pmpCard">${pmpCard()}</div>
  <div id="vlvCard">${vlvCard()}</div>
  <div id="fitCard">${fitCard()}</div>
  ${ownMeterCard()}
  <section class="card fold"><div class="bar">${foldBtn('eq', 'Позиции спецификации', pickedOf(rows).text, isOpen('eq') || wanted(rows))}<span style="flex:1"></span>
    <div class="chips">${PICK_F.map(([k, l]) => `<button class="chip ${S.pickFilter === k ? 'on' : ''}" data-pkf="${k}">${l}${k === 'all' ? '' : ` · ${n(k)}`}</button>`).join('')}</div></div>
    <div class="tw" data-eng>${
      !(isOpen('eq') || wanted(rows))
        ? ''
        : rows.length
          ? `<table style="min-width:1040px"><thead><tr><th class="r" style="width:50px">Поз.</th><th>Наименование и техническая характеристика</th><th>Тип, марка</th><th>Изготовитель</th><th class="r">Кол.</th><th style="width:130px">Подбор</th><th style="width:150px">Документы</th><th style="width:30px"></th></tr></thead><tbody>${body}</tbody></table>`
          : '<p class="muted" style="padding:14px">Позиции появятся после сборки схемы.</p>'
    }</div>
    <div class="note" style="padding:0 14px 12px">Щелчок по строке — поля подбора. Значение записывается всем элементам позиции. Подобранное оборудование важнее расчёта: схема и спецификация пересобираются по нему.</div></section>`;
};
async function importAnswers() {
  if (approved()) {
    toast('Версия утверждена — подбор не меняется');
    return;
  }
  let path;
  if (TAURI) path = await TAURI.dialog.open({multiple: false, filters: [{name: 'Книга Excel', extensions: ['xlsx']}]});
  else path = prompt('Путь к заполненному файлу опросных листов (XLSX)', 'out/');
  if (!path) return;
  try {
    showImport(await call('import_questionnaires', {model: toModel(), path}));
  } catch (e) {
    toast('Ответы не загружены: ' + e.message, 6000);
  }
}
const IST = {
  ok: ['сходится', 'p-ok'],
  warn: ['проверить', 'p-pre'],
  bad: ['не сходится', 'p-none'],
  empty: ['без ответа', ''],
  missing: ['нет в схеме', 'p-none'],
};
function showImport(r) {
  const act = r.positions.filter(p => p.fields.length),
    idle = r.positions.filter(p => !p.fields.length);
  const blk = (
    p,
    i,
  ) => `<section class="ipos"><div class="iph"><b>Поз. ${p.pos ?? '—'}</b><span>${esc(p.name || p.sheet)}</span><span class="pill ${IST[p.status][1]}">${IST[p.status][0]}</span></div>
    ${p.checks.map(c => `<div class="ic ${c.level}">${esc(c.text)}</div>`).join('')}
    ${p.fields.length ? `<table class="itab"><thead><tr><th></th><th>Параметр</th><th>Было</th><th>Расчёт</th><th>Станет</th></tr></thead><tbody>${p.fields.map((f, j) => `<tr><td><input type="checkbox" data-ia="${i}.${j}"${f.apply ? ' checked' : ''}></td><td>${esc(f.label)}</td><td class="muted">${esc(f.old || '—')}</td><td class="muted">${esc(f.calc || '')}</td><td><b>${esc(f.new)}</b> <span class="sub">${esc(f.unit)}</span></td></tr>`).join('')}</tbody></table>` : ''}</section>`;
  const b = modal(
    `<div class="mh"><h2>Ответы производителей</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <p class="sub" style="margin:0 20px 8px">${esc(r.path)} · листов ${r.positions.length}, с ответами ${act.length}${r.legacy ? ' · файл сформирован до версии 0.7: позиции сопоставлены по номеру — проверьте' : ''}. Отметьте, что внести в подбор; значения записываются всем элементам позиции.</p>
    <div class="mb">${act.map(blk).join('') || '<p class="muted">В файле нет заполненных ответов.</p>'}
    ${idle.length ? `<details class="idle"><summary>Без ответа или без элементов в схеме: ${idle.length}</summary>${idle.map(p => `<div class="sub">Поз. ${p.pos ?? '—'} · ${esc(p.name || p.sheet)} — ${IST[p.status][0]}</div>`).join('')}</details>` : ''}</div>
    <div class="mf"><span class="sub" id="iaN"></span><span style="flex:1"></span><button class="btn" data-mx>Отмена</button><button class="btn pri" id="bApply"${act.length ? '' : ' disabled'}>Внести в подбор</button></div>`,
    true,
  );
  const cntN = () => {
    b.querySelector('#iaN').textContent = `Отмечено значений: ${b.querySelectorAll('[data-ia]:checked').length}`;
  };
  b.onchange = cntN;
  cntN();
  b.querySelector('#bApply').onclick = () => {
    let n = 0;
    const pos = new Set();
    b.querySelectorAll('[data-ia]:checked').forEach(x => {
      const [i, j] = x.dataset.ia.split('.').map(Number),
        p = act[i],
        f = p.fields[j];
      setEquipment(p.keys, f.code, f.new);
      n++;
      pos.add(p.pos);
    });
    closeModal();
    if (!n) return;
    touch(true, `Ответы производителей: ${pos.size} поз.`);
    toast(`Внесено значений: ${n}, позиций: ${pos.size}`);
  };
}

/* ---------- вставка таблицы контуров из Excel ---------- */
const PASTE_TO = [
  ['', '—'],
  ['name', 'Наименование'],
  ['q:1', 'Нагрузка, кВт'],
  ['q:1163', 'Нагрузка, Гкал/ч → кВт'],
  ['q:0.001163', 'Нагрузка, ккал/ч → кВт'],
  ['q:1000', 'Нагрузка, МВт → кВт'],
  ['t12', 'График t1/t2'],
  ['t1', 't подачи, °C'],
  ['t2', 't обратки, °C'],
  ['dp:1', 'Δp системы, кПа'],
  ['dp:9.80665', 'Δp системы, м → кПа'],
  ['dp:1000', 'Δp системы, МПа → кПа'],
  ['h', 'Отметка верха системы, м'],
  ['v:1', 'Объём, л'],
  ['v:1000', 'Объём, м³ → л'],
  ['pa:1', 'Pдоп, МПа'],
  ['pa:0.0980665', 'Pдоп, кгс/см² → МПа'],
  ['pa:0.1', 'Pдоп, бар → МПа'],
  ['pipes', 'Трубы (Т11/Т21)'],
];
function guessCol(h, vals) {
  const s = h.toLowerCase();
  if (/гкал/.test(s)) return 'q:1163';
  if (/ккал/.test(s)) return 'q:0.001163';
  if (/мвт/.test(s)) return 'q:1000';
  if (/нагруз|мощн|квт|^q\b/.test(s)) return 'q:1';
  if (/граф|\/|под.*обр/.test(s) || vals.every(v => /^\d+\s*[/-]\s*\d+$/.test(v))) return 't12';
  if (/потер|сопрот|δp|dp|перепад/.test(s))
    return /мпа/.test(s) ? 'dp:1000' : /кпа/.test(s) ? 'dp:1' : /\bм\b|м\s*вод|мвс/.test(s) ? 'dp:9.80665' : 'dp:1';
  if (/t1|т1|подач|прям/.test(s)) return 't1';
  if (/t2|т2|обрат/.test(s)) return 't2';
  if (/отмет|высот|^h\b/.test(s)) return 'h';
  if (/объ[её]м|вмест|^v\b/.test(s)) return /м3|м³/.test(s) ? 'v:1000' : 'v:1';
  if (/допуст|рдоп|pдоп|давлен/.test(s)) return /кгс/.test(s) ? 'pa:0.0980665' : /бар/.test(s) ? 'pa:0.1' : 'pa:1';
  if (/труб|обознач/.test(s)) return 'pipes';
  if (/наимен|контур|систем|назнач|потреб/.test(s) || vals.some(v => /[а-яa-z]{3}/i.test(v))) return 'name';
  return '';
}
function onPaste(e) {
  if (S.step !== 'circuits' || approved()) return;
  const text = e.clipboardData?.getData('text/plain') || '';
  if (!text.includes('\t')) return;
  e.preventDefault();
  const rows = text
    .replace(/\r/g, '')
    .split('\n')
    .filter(l => l.trim())
    .map(l => l.split('\t').map(c => c.trim()));
  const head = rows.length > 1 && rows[0].some(c => /[а-яa-z]/i.test(c) && parseQty(c) === null) && rows[1].some(c => parseQty(c) !== null);
  const data = head ? rows.slice(1) : rows,
    ncol = Math.max(...rows.map(r => r.length));
  const heads = Array.from({length: ncol}, (_, j) => (head ? rows[0][j] || '' : `Столбец ${j + 1}`));
  const map = heads.map((h, j) =>
    guessCol(
      head ? h : '',
      data.map(r => r[j] || ''),
    ),
  );
  pastePreview({data, heads, map});
}
function pasteBuild(st) {
  const ids = new Set(D().circuits.map(c => c.id)),
    out = [];
  for (const r of st.data) {
    let k = 1;
    while (ids.has('C' + k)) k++;
    const c = {
      id: 'C' + k,
      type: 'Отопление',
      name: '',
      pipes: `Т1${k}/Т2${k}`,
      q: NaN,
      t1: 80,
      t2: 60,
      conn: 'авто',
      dp: 20,
      h: 10,
      v: 500,
      pa: 0.6,
      hx: '1×100 %',
      pump: '1 раб. + 1 рез.',
    };
    st.map.forEach((m, j) => {
      const cell = r[j] || '';
      if (!m || !cell) return;
      const [to, f] = m.split(':'),
        x = parseQty(cell);
      if (to === 'name' || to === 'pipes') c[to] = cell;
      else if (to === 't12') {
        const [a, b] = cell.split(/\s*[/-]\s*/).map(v => parseQty(v));
        if (a !== null && b !== null) {
          c.t1 = a;
          c.t2 = b;
        }
      } else if (x !== null) c[to] = +(x * (+f || 1)).toFixed(4);
    });
    if (!c.name) c.name = `Контур ${c.id}`;
    c.type = /вент|калор|п[ву]-?\d/i.test(c.name)
      ? 'Вентиляция'
      : /пол/i.test(c.name)
        ? 'Тёплые полы'
        : /отоп/i.test(c.name)
          ? 'Отопление'
          : 'Прочее';
    if (!Number.isFinite(c.q)) continue;
    ids.add(c.id);
    out.push(c);
  }
  return out;
}
function pastePreview(st) {
  const res = pasteBuild(st),
    room = 6 - D().circuits.length;
  const b = modal(
    `<div class="mh"><h2>Вставка контуров из таблицы</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <p class="sub" style="margin:0 20px 8px">Строк в буфере: ${st.data.length}. Проверьте, что куда попадёт; единицы переводятся при вставке.</p>
    <div class="mb"><div class="tw"><table class="itab"><thead><tr>${st.heads.map(h => `<th>${esc(h)}</th>`).join('')}</tr><tr>${st.map.map((m, j) => `<th><select class="inp" data-pm="${j}">${PASTE_TO.map(([v, l]) => `<option value="${v}"${v === m ? ' selected' : ''}>${l}</option>`).join('')}</select></th>`).join('')}</tr></thead>
    <tbody>${st.data
      .slice(0, 8)
      .map(r => `<tr>${st.heads.map((_, j) => `<td>${esc(r[j] || '')}</td>`).join('')}</tr>`)
      .join('')}</tbody></table></div>
    <h3 style="font-size:13.5px;margin:14px 0 6px">Получится</h3>
    <div class="tw"><table class="itab"><thead><tr><th>Контур</th><th class="r">Q, кВт</th><th class="r">t1/t2, °C</th><th class="r">Δp, кПа</th><th class="r">Отметка, м</th><th class="r">Объём, л</th><th class="r">Pдоп, МПа</th></tr></thead>
    <tbody>${res.map(c => `<tr><td>${c.id} · ${esc(c.name)}</td><td class="r">${fmt(c.q, 0)}</td><td class="r">${fmt(c.t1, 0)}/${fmt(c.t2, 0)}</td><td class="r">${fmt(c.dp, 1)}</td><td class="r">${fmt(c.h, 1)}</td><td class="r">${fmt(c.v, 0)}</td><td class="r">${fmt(c.pa, 2)}</td></tr>`).join('') || '<tr><td colspan="7" class="muted">Нет строк с нагрузкой — укажите столбец нагрузки.</td></tr>'}</tbody></table></div></div>
    <div class="mf"><span class="sub">До 6 контуров в проекте${res.length > room ? `: добавятся первые ${Math.max(0, room)}` : ''}.</span><span style="flex:1"></span><button class="btn" data-mx>Отмена</button>
    <button class="btn" id="pRep"${res.length ? '' : ' disabled'}>Заменить контуры (${Math.min(res.length, 6)})</button><button class="btn pri" id="pAdd"${res.length && room > 0 ? '' : ' disabled'}>Добавить ${Math.min(res.length, Math.max(0, room))}</button></div>`,
    true,
  );
  b.querySelectorAll('[data-pm]').forEach(s => {
    s.onchange = () => {
      st.map[+s.dataset.pm] = s.value;
      pastePreview(st);
    };
  });
  b.querySelector('#pAdd').onclick = () => {
    D().circuits.push(...res.slice(0, room));
    closeModal();
    touch(true, 'Вставка контуров из таблицы');
  };
  b.querySelector('#pRep').onclick = () => {
    const keep = D().circuits;
    D().circuits = [];
    const again = pasteBuild(st).slice(0, 6);
    if (!again.length) {
      D().circuits = keep;
      return;
    }
    D().circuits = again;
    closeModal();
    touch(true, 'Контуры заменены из таблицы');
  };
}
