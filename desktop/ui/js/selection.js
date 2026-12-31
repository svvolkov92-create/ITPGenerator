/* Подбор по каталогам: теплообменники, насосы, клапаны. */
'use strict';
/* ---------- теплообменники: предварительный подбор по каталогу Ридан НН ---------- */
/** Метки строки подбора: номера позиций — для связи со схемой, принято ли — для отбора. */
const rowAttr = (x, st) =>
  ` data-ppos="${esc(
    String(x.pos ?? '')
      .split(/,\s*/)
      .join(','),
  )}" data-acc="${x.marka && st?.[1] !== 'p-none' ? 1 : 0}"`;
const HX_V = {ok: 'подходит', area: 'мала площадь', velocity: 'велика скорость', large: 'велик типоразмер'};
function loadHx() {
  const at = S.gen.at;
  if (loadHx.at === at) return;
  loadHx.at = at;
  call('hx_select', {model: toModel()})
    .then(
      r => ({at, ...r}),
      e => ({at, items: [], err: e.message}),
    )
    .then(r => {
      if (S.gen.at !== at) return; // схема уже пересобрана — придёт свежий ответ
      S.hx = r;
      const c = $('#hxCard'); // только этот раздел: ввод в полях позиций не сбивается
      if (S.step === 'pick' && c) {
        c.innerHTML = hxCard();
        bindHx(c);
        pickApply();
      }
    });
}
function hxCard() {
  if (S.gen.state !== 'ok') return '';
  if (S.hx?.at !== S.gen.at) loadHx();
  const h = S.hx,
    fresh = h?.at === S.gen.at,
    off = approved() || !fresh ? ' disabled' : '';
  if (!h)
    return '<section class="card"><h2>Теплообменники · каталог Ридан НН</h2><p class="muted" style="padding:10px 16px;margin:0">Подбираю…</p></section>';
  if (!h.err && !h.items.length) return '';
  const row = (x, i) => {
    const cur = x.models.find(m => m.model === x.marka),
      sel = cur || x.models.find(m => m.best),
      ok = x.models.filter(m => m.verdict === 'ok');
    const list = cur && cur.verdict !== 'ok' ? [cur, ...ok] : ok;
    const st = x.predv
      ? cur?.verdict === 'ok' && x.area >= x.f_need * 0.999
        ? x.done
          ? ['подтверждено', 'p-ok']
          : ['предварительно', 'p-pre']
        : ['подбор устарел', 'p-none']
      : x.marka
        ? ['принято', 'p-ok']
        : ['не принято', 'p-none'];
    return `<tr${rowAttr(x, st)}><td class="r" style="font-weight:600">${x.pos ?? '—'}</td><td>${esc(x.title)}<div class="sub">${x.count > 1 ? `${x.count} шт. · ` : ''}${fmt(x.q, 0)} кВт · F треб. ${fmt(x.f_need, 2)} м²</div></td>
      <td>${list.length ? `<div class="selc"><select class="inp" data-hxs="${i}"${off} aria-label="Модель, ${esc(x.title)}">${list.map(m => `<option value="${esc(m.model)}"${m === sel ? ' selected' : ''}>${esc(m.model)} · DN ${m.dn} · ${m.n} пл. · ${fmt(m.area, 2)} м² · рама ${Math.round(m.fill * 100)} % · ${fmt(Math.max(m.v_heat, m.v_cold), 1)} м/с${m.best ? ' · наименьшая' : ''}${m.verdict !== 'ok' ? ' · ' + HX_V[m.verdict] : ''}</option>`).join('')}</select>${cmpBtn('hx', x, list.length)}</div>` : '<span class="bad">Подходящих моделей нет</span>'}</td>
      <td><span class="pill ${st[1]}">${st[0]}</span>${x.marka ? `<div class="sub">${esc(x.marka)}</div>` : ''}</td><td class="r"><button class="btn sm" data-hxp="${i}"${list.length ? off : ' disabled'}>Выбрать</button></td></tr>${cmpRow('hx', x, list, sel, 5)}`;
  };
  const c = pickedOf(h.items),
    open = isOpen('hx', !c.done);
  return `<section class="card fold"><div class="bar">${foldBtn('hx', 'Теплообменники · каталог Ридан НН', c.text, open)}<span style="flex:1"></span>
      <button class="btn sm" data-hxall${off} title="Наименьшая подходящая модель для каждого теплообменника без принятой марки">Подобрать все</button>
      <button class="btn sm" data-hxprot${fresh ? '' : ' disabled'} title="DOCX: исходные данные, расчёт площади, проверка всех моделей каталога, принятое решение">Протокол подбора…</button></div>
    ${
      !open
        ? ''
        : h.err
          ? `<p class="bad" style="padding:10px 16px;margin:0">${esc(h.err)}</p>`
          : `<div class="tw"><table style="min-width:600px"><thead><tr><th class="r" style="width:50px">Поз.</th><th>Назначение</th><th>Подходящие модели</th><th>Состояние</th><th></th></tr></thead><tbody>${h.items.map(row).join('')}</tbody></table></div>
    <div class="note" style="padding:0 14px 12px">Предварительно: k = ${fmt(D().cfg.k, 0)} Вт/(м²·К), скорость в патрубках до ${fmt(D().cfg.portV, 1)} м/с — допущения («Расчёт»). Потери давления не считаются, поэтому опросный лист остаётся до ответа изготовителя. Источник: ${esc(h.source)}.</div>`
    }
    ${S.hxRes ? `<div class="banner o" style="margin:0 14px 12px"><b>Протокол подбора</b><span>${esc(S.hxRes.path)}</span>${fileBtns(S.hxRes.path)}</div>` : ''}</section>`;
}
function applyHx(x, m) {
  const keys = rowByKey(x.key)?.keys || [x.key];
  for (const [c, v] of [
    ['MARKA', m.model],
    ['ZAVOD', S.hx.vendor],
    ['F', plain(m.area, 2)],
    ['PREDV', String(m.n)],
  ])
    setEquipment(keys, c, v);
}
async function doHxProtocol() {
  if (S.gen.state !== 'ok') {
    toast('Протокол строится по собранной схеме — сначала устраните ошибку схемы', 5000);
    return;
  }
  const path = await askPath(baseName('протокол подбора ТО'), 'docx', 'Документ Word');
  if (!path) return;
  try {
    S.hxRes = await call('hx_protocol', {model: toModel(), path});
    toast(`Протокол готов, теплообменников: ${S.hxRes.count}`);
    if (S.step === 'pick') renderPage();
  } catch (e) {
    toast('Протокол не сформирован: ' + e.message, 7000);
  }
}
function bindHx(pg) {
  pg.querySelectorAll('[data-hxp]').forEach(b => {
    b.onclick = () => {
      const x = S.hx.items[+b.dataset.hxp],
        m = x.models.find(q => q.model === pg.querySelector(`[data-hxs="${b.dataset.hxp}"]`).value);
      applyHx(x, m);
      touch(true, `Предварительный подбор: ${x.title} — ${m.model}`);
    };
  });
  pg.querySelectorAll('[data-hxall]').forEach(b => {
    b.onclick = () => {
      const L = S.hx.items.filter(x => (!x.marka || (x.predv && !x.done)) && x.models.some(m => m.best));
      if (!L.length) {
        toast('У всех теплообменников уже принята марка');
        return;
      }
      for (const x of L)
        applyHx(
          x,
          x.models.find(m => m.best),
        );
      touch(true, `Предварительный подбор ТО по каталогу: ${L.length}`);
      toast(`Подобрано предварительно: ${L.length}`);
    };
  });
  pg.querySelectorAll('[data-hxprot]').forEach(b => {
    b.onclick = doHxProtocol;
  });
}

/* ---------- насосы: предварительный подбор по каталогам Ридан и CNP TD ---------- */
const PMP_V = {
  ok: 'подходит',
  vfd: 'с регулированием',
  chart: 'проверить по графику',
  head: 'мал напор',
  flow: 'мала подача',
  large: 'велик',
  temp: 'вода горячее допустимой',
  pressure: 'давление выше допустимого',
};
const PMP_VEND = ['Ридан', 'CNP']; // российский изготовитель — первым
function loadPmp() {
  const at = S.gen.at;
  if (loadPmp.at === at) return;
  loadPmp.at = at;
  call('pump_select', {model: toModel()})
    .then(
      r => ({at, ...r}),
      e => ({at, items: [], sources: [], err: e.message}),
    )
    .then(r => {
      if (S.gen.at !== at) return; // схема уже пересобрана — придёт свежий ответ
      S.pmp = r;
      const c = $('#pmpCard');
      if (S.step === 'pick' && c) {
        c.innerHTML = pmpCard();
        bindPmp(c);
        pickApply();
      }
    });
}
const pmpGood = m => ['ok', 'vfd', 'chart'].includes(m.verdict);
function pmpCard() {
  if (S.gen.state !== 'ok') return '';
  if (S.pmp?.at !== S.gen.at) loadPmp();
  const h = S.pmp,
    fresh = h?.at === S.gen.at,
    off = approved() || !fresh ? ' disabled' : '';
  if (!h)
    return '<section class="card"><h2>Насосы · каталоги Ридан и CNP</h2><p class="muted" style="padding:10px 16px;margin:0">Подбираю…</p></section>';
  const opt = (m, sel) =>
    `<option value="${esc(m.model)}"${m === sel ? ' selected' : ''}>${esc(m.model)} · ${plain(m.n, 2)} кВт · DN ${m.dn} · ${m.qw ? `раб. точка ${fmt(m.qw, 1)} м³/ч, ${fmt(m.hw, 1)} м` : `номинал ${plain(m.q, 1)} м³/ч, ${plain(m.h, 1)} м`} · ${PMP_V[m.verdict]}${m.best ? ' · наименьшая мощность' : ''}</option>`;
  const row = (x, i) => {
    const name = `<td class="r" style="font-weight:600">${x.pos ?? '—'}</td><td>${esc(x.title)}<div class="sub">${x.ready ? `нужно ${fmt(x.q, 2)} м³/ч, ${fmt(x.h, 1)} м · вода ${fmt(x.t, 0)} °C` : 'нет требуемых подачи и напора'}</div></td>`;
    if (!x.ready)
      return `<tr${rowAttr(x)}>${name}<td class="muted">Введите подачу и напор — подбор появится</td><td><span class="pill ${x.marka ? 'p-ok' : 'p-none'}">${x.marka ? 'принято' : 'не принято'}</span>${x.marka ? `<div class="sub">${esc(x.marka)}</div>` : ''}</td><td class="r"><button class="btn sm" data-pmpopen="${esc(x.key)}"${approved() ? ' disabled' : ''}>Ввести Q и H</button></td></tr>`;
    const cur = x.models.find(m => m.model === x.marka),
      good = x.models.filter(pmpGood).sort((a, b) => a.n - b.n),
      list = cur && !good.includes(cur) ? [cur, ...good] : good;
    const sel = cur || good.find(m => m.best) || good[0];
    const st = x.predv
      ? cur && pmpGood(cur)
        ? x.done
          ? ['подтверждено', 'p-ok']
          : ['предварительно', 'p-pre']
        : ['подбор устарел', 'p-none']
      : x.marka
        ? ['принято', 'p-ok']
        : ['не принято', 'p-none'];
    return `<tr${rowAttr(x, st)}>${name}<td>${
      list.length
        ? `<div class="selc"><select class="inp" data-pmps="${i}"${off} aria-label="Модель, ${esc(x.title)}">${PMP_VEND.map(v => {
            const L = list.filter(m => m.vendor === v);
            return L.length ? `<optgroup label="${v}">${L.map(m => opt(m, sel)).join('')}</optgroup>` : '';
          }).join('')}</select>${cmpBtn('pmp', x, list.length)}</div>`
        : '<span class="bad">В каталогах нет подходящей модели</span><div class="sub">ни одна модель не даёт нужные подачу и напор</div>'
    }</td>
      <td><span class="pill ${st[1]}">${st[0]}</span>${x.marka ? `<div class="sub">${esc(x.marka)}</div>` : ''}</td><td class="r"><button class="btn sm" data-pmpp="${i}"${list.length ? off : ' disabled'}>Выбрать</button></td></tr>${cmpRow(
        'pmp',
        x,
        PMP_VEND.flatMap(v => list.filter(m => m.vendor === v)),
        sel,
        5,
      )}`;
  };
  const c = pickedOf(h.items),
    open = isOpen('pump', !c.done);
  return `<section class="card fold"><div class="bar">${foldBtn('pump', 'Насосы · каталоги Ридан и CNP', c.text, open)}<span style="flex:1"></span>
      ${[...PMP_VEND]
        .sort((a, b) => (b === WS.pick.pump) - (a === WS.pick.pump))
        .map(
          v =>
            `<button class="btn sm${v === WS.pick.pump ? ' pri' : ''}" data-pmpall="${v}"${off} title="Насосы ${v} наименьшей мощности для всех позиций без принятой марки">Подобрать все · ${v}</button>`,
        )
        .join('')}
      <button class="btn sm" data-pmpprot${fresh ? '' : ' disabled'} title="DOCX: требования, подходящие модели, графики, принятое решение">Протокол подбора…</button></div>
    ${
      !open
        ? ''
        : h.err
          ? `<p class="bad" style="padding:10px 16px;margin:0">${esc(h.err)}</p>`
          : `<div class="tw"><table style="min-width:600px"><thead><tr><th class="r" style="width:50px">Поз.</th><th>Назначение</th><th>Подходящие модели</th><th>Состояние</th><th></th></tr></thead><tbody>${h.items.map(row).join('')}</tbody></table></div>
    <div class="note" style="padding:0 14px 12px">Ридан — по номинальной точке, рабочую смотрите по графику изготовителя; CNP TD — по характеристике из каталога. RMV — многоступенчатые, для подпитки и повышения давления. «С регулированием» — напора заметно больше, нужен частотный преобразователь или балансировка. Для ГВС заказывайте корпус из нержавеющей стали или бронзы. Подбор предварительный до ответа изготовителя.${h.sources.length ? ` Источники: ${h.sources.map(s => esc(`${s.name} — ${s.source}`)).join('; ')}.` : ''}</div>`
    }
    ${S.pmpRes ? `<div class="banner o" style="margin:0 14px 12px"><b>Протокол подбора</b><span>${esc(S.pmpRes.path)}</span>${fileBtns(S.pmpRes.path)}</div>` : ''}</section>`;
}
function applyPmp(x, m) {
  const keys = rowByKey(x.key)?.keys || [x.key];
  for (const [c, v] of [
    ['MARKA', m.model],
    ['ZAVOD', m.vendor],
    ['N', plain(m.n, 3)],
    ['MASSA', m.mass ? plain(m.mass, 1) : ''],
    ['QH', m.curve],
    ['NOM', m.nom],
    ['INFO', m.info],
    ['PREDV', PMP_MARK],
  ])
    setEquipment(keys, c, v);
}
async function doPmpProtocol() {
  if (S.gen.state !== 'ok') {
    toast('Протокол строится по собранной схеме — сначала устраните ошибку схемы', 5000);
    return;
  }
  const path = await askPath(baseName('протокол подбора насосов'), 'docx', 'Документ Word');
  if (!path) return;
  try {
    S.pmpRes = await call('pump_protocol', {model: toModel(), path});
    toast(`Протокол готов, насосов: ${S.pmpRes.count}`);
    if (S.step === 'pick') renderPage();
  } catch (e) {
    toast('Протокол не сформирован: ' + e.message, 7000);
  }
}
function bindPmp(pg) {
  pg.querySelectorAll('[data-pmpp]').forEach(b => {
    b.onclick = () => {
      const x = S.pmp.items[+b.dataset.pmpp],
        m = x.models.find(q => q.model === pg.querySelector(`[data-pmps="${b.dataset.pmpp}"]`).value);
      applyPmp(x, m);
      touch(true, `Предварительный подбор: ${x.title} — ${m.model}`);
    };
  });
  pg.querySelectorAll('[data-pmpall]').forEach(b => {
    b.onclick = () => {
      const v = b.dataset.pmpall,
        best = x => x.models.find(m => m.best && m.vendor === v),
        open = S.pmp.items.filter(x => x.ready && (!x.marka || (x.predv && !x.done))),
        L = open.filter(best);
      if (!L.length) {
        toast(open.length ? `В каталоге ${v} нет подходящих моделей` : 'У всех насосов уже принята марка или нет требуемых данных');
        return;
      }
      for (const x of L) applyPmp(x, best(x));
      touch(true, `Предварительный подбор насосов ${v}: ${L.length}`);
      toast(
        `Подобрано предварительно: ${L.length}${open.length > L.length ? `, без подходящей модели: ${open.length - L.length}` : ''}`,
        5000,
      );
    };
  });
  pg.querySelectorAll('[data-pmpopen]').forEach(b => {
    b.onclick = () => {
      const k = b.dataset.pmpopen;
      S.pickOpen = k;
      S.pickFilter = 'all';
      renderPage();
      const e = $('#page').querySelector(`[data-eq="G|${CSS.escape(rowByKey(k)?.keys[0] || k)}"]`);
      e?.scrollIntoView({block: 'center'});
      e?.focus();
    };
  });
  pg.querySelectorAll('[data-pmpprot]').forEach(b => {
    b.onclick = doPmpProtocol;
  });
}

/* ---------- клапаны и регулятор перепада: предварительный подбор по каталогу Ридан ---------- */
const VLV_V = {
  ok: 'подходит',
  small: 'мал: велики потери',
  large: 'велик: мал авторитет',
  over: 'велик: регулирует у закрытия',
  cav: 'возможна кавитация',
  close: 'привод не закроет',
  pressure: 'давление выше PN',
  temp: 'вода горячее допустимой',
  range: 'настройка вне диапазона',
  dn: 'DN меньше требуемого',
};
function loadVlv() {
  const at = S.gen.at;
  if (loadVlv.at === at) return;
  loadVlv.at = at;
  call('valve_select', {model: toModel()})
    .then(
      r => ({at, ...r}),
      e => ({at, items: [], sources: [], err: e.message}),
    )
    .then(r => {
      if (S.gen.at !== at) return; // схема уже пересобрана — придёт свежий ответ
      S.vlv = r;
      const c = $('#vlvCard');
      if (S.step === 'pick' && c) {
        c.innerHTML = vlvCard();
        bindVlv(c);
        pickApply();
      }
    });
}
function vlvCard() {
  if (S.gen.state !== 'ok') return '';
  if (S.vlv?.at !== S.gen.at) loadVlv();
  const h = S.vlv,
    fresh = h?.at === S.gen.at,
    off = approved() || !fresh ? ' disabled' : '';
  if (!h)
    return '<section class="card"><h2>Клапаны и регулятор перепада · каталог Ридан</h2><p class="muted" style="padding:10px 16px;margin:0">Подбираю…</p></section>';
  const about = (x, m) =>
    x.kind === 'valve'
      ? ` · потери ${fmt(m.dp, 0)} кПа · авторитет ${fmt(m.auth, 2)}`
      : x.kind === 'rdd'
        ? ` · загрузка ${Math.round(m.load * 100)} %`
        : '';
  const row = (x, i) => {
    const need = x.params
      .slice(0, 3)
      .map(([a, b]) => `${/^[А-Я][а-я]/.test(a) ? a[0].toLowerCase() + a.slice(1) : a}: ${b}`)
      .join(' · ');
    const name = `<td class="r" style="font-weight:600">${x.pos ?? '—'}</td><td>${esc(x.title)}<div class="sub">${esc(x.ready ? need : x.why)}</div></td>`;
    const mark = x.marka ? `<div class="sub">${esc(x.marka)}</div>` : '';
    if (!x.ready)
      return `<tr${rowAttr(x)}>${name}<td class="muted">Подбор появится, когда хватит данных</td><td><span class="pill ${x.marka ? 'p-ok' : 'p-none'}">${x.marka ? 'принято' : 'не принято'}</span>${mark}</td><td></td></tr>`;
    const cur = x.models.find(m => m.model === x.marka),
      good = x.models.filter(m => m.verdict === 'ok'),
      list = cur && !good.includes(cur) ? [cur, ...good] : good,
      sel = cur || good.find(m => m.best);
    const st = x.predv
      ? cur?.verdict === 'ok'
        ? x.done
          ? ['подтверждено', 'p-ok']
          : ['предварительно', 'p-pre']
        : ['подбор устарел', 'p-none']
      : x.marka
        ? ['принято', 'p-ok']
        : ['не принято', 'p-none'];
    const why = [...new Set(x.models.map(m => VLV_V[m.verdict]))].join('; ');
    return `<tr${rowAttr(x, st)}>${name}<td>${list.length ? `<div class="selc"><select class="inp" data-vlvs="${i}"${off} aria-label="Модель, ${esc(x.title)}">${list.map(m => `<option value="${esc(m.model)}"${m === sel ? ' selected' : ''}>${esc(m.model)}${about(x, m)}${m.best ? ' · рекомендуется' : ''}${m.verdict !== 'ok' ? ' · ' + VLV_V[m.verdict] : ''}</option>`).join('')}</select>${cmpBtn('vlv', x, list.length)}</div>` : `<span class="bad">В каталоге нет подходящей модели</span><div class="sub">${esc(why)}</div>`}</td>
      <td><span class="pill ${st[1]}">${st[0]}</span>${mark}</td><td class="r"><button class="btn sm" data-vlvp="${i}"${list.length ? off : ' disabled'}>Выбрать</button></td></tr>${cmpRow('vlv', x, list, sel, 5)}`;
  };
  const c = pickedOf(h.items),
    open = isOpen('valve', !c.done);
  return `<section class="card fold"><div class="bar">${foldBtn('valve', 'Клапаны и регулятор перепада · каталог Ридан', c.text, open)}<span style="flex:1"></span>
      <button class="btn sm" data-vlvall${off} title="Рекомендуемая модель для каждой позиции без принятой марки">Подобрать все</button>
      <button class="btn sm" data-vlvprot${fresh ? '' : ' disabled'} title="DOCX: требования, проверка моделей, принятое решение">Протокол подбора…</button></div>
    ${
      !open
        ? ''
        : h.err
          ? `<p class="bad" style="padding:10px 16px;margin:0">${esc(h.err)}</p>`
          : `<div class="tw"><table style="min-width:600px"><thead><tr><th class="r" style="width:50px">Поз.</th><th>Назначение</th><th>Подходящие модели</th><th>Состояние</th><th></th></tr></thead><tbody>${h.items.map(row).join('')}</tbody></table></div>
    <div class="note" style="padding:0 14px 12px">Регулирующие клапаны проверены по потерям, авторитету, кавитации и закрытию приводом; регулятор — по Kv и настройке блока. Предохранительные — по DN (СП 510.1325800, табл. 8.3) и настройке: коэффициента расхода в открытом каталоге нет, впишите его и диаметр седла из паспорта в подбор позиции — программа проверит пропускную способность. Подбор предварительный до ответа изготовителя.${h.sources.length ? ` Источники: ${h.sources.map(s => esc(`${s.name} — ${s.source}`)).join('; ')}.` : ''}</div>`
    }
    ${S.vlvRes ? `<div class="banner o" style="margin:0 14px 12px"><b>Протокол подбора</b><span>${esc(S.vlvRes.path)}</span>${fileBtns(S.vlvRes.path)}</div>` : ''}</section>`;
}
function applyVlv(x, m) {
  const f = [
    ['MARKA', m.model],
    ['ZAVOD', m.vendor],
    ['DN', String(m.dn)],
    ['KVS', m.kvs ? plain(m.kvs, 2) : ''],
    ['PN', x.kind === 'safety' ? '' : plain(m.pn * 10, 0)],
    ['Z', m.z ? plain(m.z, 2) : ''],
    ['MASSA', m.mass ? plain(m.mass, 2) : ''],
    ['INFO', m.info],
    ['PREDV', VLV_MARK],
  ];
  for (const [c, v] of f) setEquipment([x.key], c, v);
}
async function doVlvProtocol() {
  if (S.gen.state !== 'ok') {
    toast('Протокол строится по собранной схеме — сначала устраните ошибку схемы', 5000);
    return;
  }
  const path = await askPath(baseName('протокол подбора клапанов'), 'docx', 'Документ Word');
  if (!path) return;
  try {
    S.vlvRes = await call('valve_protocol', {model: toModel(), path});
    toast(`Протокол готов, клапанов: ${S.vlvRes.count}`);
    if (S.step === 'pick') renderPage();
  } catch (e) {
    toast('Протокол не сформирован: ' + e.message, 7000);
  }
}
function bindVlv(pg) {
  pg.querySelectorAll('[data-vlvp]').forEach(b => {
    b.onclick = () => {
      const x = S.vlv.items[+b.dataset.vlvp],
        m = x.models.find(q => q.model === pg.querySelector(`[data-vlvs="${b.dataset.vlvp}"]`).value);
      applyVlv(x, m);
      touch(true, `Предварительный подбор: ${x.title} — ${m.model}`);
    };
  });
  pg.querySelectorAll('[data-vlvall]').forEach(b => {
    b.onclick = () => {
      const open = S.vlv.items.filter(x => x.ready && (!x.marka || (x.predv && !x.done))),
        L = open.filter(x => x.models.some(m => m.best));
      if (!L.length) {
        toast(open.length ? 'В каталоге нет подходящих моделей' : 'У всех клапанов уже принята марка или не хватает данных');
        return;
      }
      for (const x of L)
        applyVlv(
          x,
          x.models.find(m => m.best),
        );
      touch(true, `Предварительный подбор клапанов: ${L.length}`);
      toast(
        `Подобрано предварительно: ${L.length}${open.length > L.length ? `, без подходящей модели: ${open.length - L.length}` : ''}`,
        5000,
      );
    };
  });
  pg.querySelectorAll('[data-vlvprot]').forEach(b => {
    b.onclick = doVlvProtocol;
  });
}
