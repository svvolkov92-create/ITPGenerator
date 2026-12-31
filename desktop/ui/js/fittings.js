/* Подбор арматуры, приборов учёта, КИП и баков по каталогам российских изготовителей. */
'use strict';
/* ---------- арматура, приборы и баки ---------- */
const fitVendor = g => (S.fitV ||= {})[g] || '';
function loadFit() {
  const at = S.gen.at;
  if (loadFit.at === at) return;
  loadFit.at = at;
  call('fit_select', {model: toModel()})
    .then(
      r => ({at, ...r}),
      e => ({at, items: [], sources: [], groups: {}, vendors: {}, err: e.message}),
    )
    .then(r => {
      if (S.gen.at !== at) return; // схема уже пересобрана — придёт свежий ответ
      S.fit = r;
      const c = $('#fitCard');
      if (S.step === 'pick' && c) {
        c.innerHTML = fitCard();
        bindFit(c);
        pickApply();
      }
    });
}
/** Что предложить: лучшая модель выбранного изготовителя, без выбора — общая рекомендация. */
const fitBest = x => {
  const v = fitVendor(x.group);
  return x.models.find(m => (v ? m.best && m.vendor === v : m.rec));
};
/** Позиции, которые можно подобрать разом: без марки или с устаревшим подбором из каталога. */
const fitOpen = L => L.filter(x => x.ready && (!x.marka || (x.cat && x.stale)));

function fitRow(x, i, off) {
  const need = x.params.map(([a, b]) => `${a}: ${b}`).join(' · '),
    cur = x.models.find(m => m.model === x.marka),
    sel = cur || fitBest(x),
    st = !x.marka ? ['не принято', 'p-none'] : x.stale ? ['подбор устарел', 'p-none'] : ['принято', 'p-ok'];
  const vendors = [...new Set(x.models.map(m => m.vendor))];
  const opt = m =>
    `<option value="${esc(m.model)}"${m === sel ? ' selected' : ''}>${esc(m.model)}${m.kvs ? ` · Kvs ${fmt(m.kvs, m.kvs < 100 ? 1 : 0)}` : ''}${m.qmax ? ` · ${plain(m.qmin, 3)}–${plain(m.qmax, 1)} м³/ч` : ''}${m.best ? ' · рекомендуется' : ''}${m === cur && x.stale ? ` · ${esc(x.stale)}` : ''}</option>`;
  const list = !x.ready
    ? `<span class="muted">Подбор появится, когда хватит данных: ${esc(x.why)}</span>`
    : x.models.length
      ? `<div class="selc"><select class="inp" data-fits="${i}"${off} aria-label="Модель, ${esc(x.title)}">${sel ? '' : '<option value="">выберите модель</option>'}${vendors
          .map(
            v =>
              `<optgroup label="${esc(v)}">${x.models
                .filter(m => m.vendor === v)
                .map(opt)
                .join('')}</optgroup>`,
          )
          .join(
            '',
          )}</select>${cmpBtn('fit', x, x.models.length)}</div>${x.none ? `<div class="sub bad">Подходящей нет: ${esc(x.none)}</div>` : ''}`
      : `<span class="bad">Подходящей модели нет</span><div class="sub">${esc(x.none)}</div>`;
  return `<tr${rowAttr(x, st)}><td class="r" style="font-weight:600">${esc(x.pos)}</td><td>${esc(x.title)}<div class="sub">${esc(need)}</div></td><td class="r">${x.qty}</td><td>${list}</td>
    <td><span class="pill ${st[1]}">${st[0]}</span>${x.marka ? `<div class="sub">${esc(x.marka)}</div>` : ''}</td><td class="r"><button class="btn sm" data-fitp="${i}"${x.models.length ? off : ' disabled'}>Выбрать</button></td></tr>${cmpRow(
      'fit',
      x,
      vendors.flatMap(v => x.models.filter(m => m.vendor === v)),
      sel,
      6,
    )}`;
}
function fitCard() {
  if (S.gen.state !== 'ok') return '';
  if (S.fit?.at !== S.gen.at) loadFit();
  const h = S.fit,
    fresh = h?.at === S.gen.at,
    off = approved() || !fresh ? ' disabled' : '',
    title = 'Арматура, приборы и баки · каталоги изготовителей';
  if (!h) return `<section class="card"><h2>${title}</h2><p class="muted" style="padding:10px 16px;margin:0">Подбираю…</p></section>`;
  const groups = Object.entries(h.groups)
    .map(([g, n]) => {
      const rows = h.items.map((x, i) => [x, i]).filter(([x]) => x.group === g);
      if (!rows.length) return '';
      const L = h.vendors[g] || [],
        v = fitVendor(g);
      const c = pickedOf(rows.map(([x]) => x)),
        id = `fit:${g}`,
        open = isOpen(id, !c.done);
      return `<tr class="sec"><td colspan="6"><div class="fitg">${foldBtn(id, esc(n), c.text, open)}<span style="flex:1"></span>${L.length > 1 ? `<select class="inp" data-fitv="${g}"${off} aria-label="Изготовитель: ${esc(n)}"><option value="">любой изготовитель</option>${L.map(x => `<option${x === v ? ' selected' : ''}>${esc(x)}</option>`).join('')}</select>` : `<span class="sub">${esc(L[0] || '')}</span>`}</div></td></tr>${open ? rows.map(([x, i]) => fitRow(x, i, off)).join('') : ''}`;
    })
    .join('');
  const left = fitOpen(h.items).filter(fitBest).length;
  const all = pickedOf(h.items),
    open = isOpen('fit');
  return `<section class="card fold"><div class="bar">${foldBtn('fit', title, all.text, open)}<span style="flex:1"></span>
      <button class="btn sm" data-fitall${left ? off : ' disabled'} title="Рекомендуемая модель для каждой позиции без марки">Подобрать все${left ? ` (${left})` : ''}</button>
      <button class="btn sm" data-fitprot${fresh ? '' : ' disabled'} title="DOCX: требования, принятые изделия, каталоги">Протокол подбора…</button></div>
    ${
      !open
        ? ''
        : h.err
          ? `<p class="bad" style="padding:10px 16px;margin:0">${esc(h.err)}</p>`
          : `<div class="tw"><table style="min-width:640px"><thead><tr><th class="r" style="width:64px">Поз.</th><th>Изделие и требования</th><th class="r">Кол.</th><th>Подходящие модели</th><th>Состояние</th><th></th></tr></thead><tbody>${groups}</tbody></table></div>
    <div class="note" style="padding:0 14px 12px">Проверяются DN, температура и давление среды, у расходомеров — диапазон по всем режимам, у баков — объём и давление настройки. Паспортные Kvs и диапазоны идут в расчёт. Расходомер согласуйте с ТСО; материалы для питьевой воды и действующие документы подтверждает изготовитель. Код заказа шкафа автоматики программа собирает по числу контуров и насосов — подтвердите его у изготовителя.
    <details><summary>Источники</summary>${h.sources.map(s => `${esc(s.name)} — ${esc(s.source)}`).join('; ')}.</details></div>`
    }
    ${S.fitRes ? `<div class="banner o" style="margin:0 14px 12px"><b>Протокол подбора</b><span>${esc(S.fitRes.path)}</span>${fileBtns(S.fitRes.path)}</div>` : ''}</section>`;
}
/** Расходомер не из каталога: DN и диапазон вводятся по паспорту. */
function ownMeterCard() {
  const m = anl()?.meter;
  if (!m) return '';
  const off = approved() ? ' disabled' : '',
    cur = +(D().equipment['INLET.fe1']?.DN || 0),
    sel = S.metDn || cur || m.pick || m.dn_speed,
    md = m.meters.find(x => x.dn === +sel) || m.meters[0],
    own = md.src === 'pick',
    open = isOpen('met', false);
  return `<section class="card fold"><div class="bar">${foldBtn('met', 'Свой расходомер, не из каталога', cur ? `принят DN ${cur}` : 'DN не принят', open)}</div>${
    !open
      ? ''
      : `<div class="cb" style="max-width:720px">
    ${fld(
      'Прибор',
      `<select id="metDn">${opt2(
        m.meters.map(x => [x.dn, `DN ${x.dn}${x.ok ? '' : ' — не покрывает'}`]),
        md.dn,
      )}</select>`,
      'in',
      `по диапазону режимов подходит DN ${m.pick ?? '—'}`,
    )}
    ${fld('Gmin прибора', `<input data-met="gmin" value="${own ? plain(md.gmin, 3) : ''}" placeholder="${plain(md.gmin, 2)}"><span class="u">м³/ч</span>`, md.src, own ? 'по паспорту' : 'серым — допущение, впишите паспортное')}
    ${fld('Gmax прибора', `<input data-met="gmax" value="${own ? plain(md.gmax, 3) : ''}" placeholder="${plain(md.gmax, 1)}"><span class="u">м³/ч</span>`, md.src)}
    ${fld('Скорость при наибольшем расходе', calcOut(fmt(md.v, 2), 'м/с'), 'calc')}
    <div style="display:flex;gap:8px;margin:10px 0 4px;flex-wrap:wrap"><button class="btn sm pri" data-metset="${md.dn}"${off}${cur === md.dn ? ' disabled' : ''}>Принять DN ${md.dn} на Т1 и Т2</button>${own ? `<button class="btn sm" data-metclr="${md.dn}"${off}>Убрать паспортные</button>` : ''}</div>
    <p class="note">Марку и изготовителя впишите в позиции расходомера ниже. График режимов — шаг «Режимы».</p></div>`
  }</section>`;
}
function applyFit(x, m) {
  const put = (c, v, keys = x.keys) => setEquipment(keys, c, v);
  put('MARKA', m.model);
  put('ZAVOD', m.vendor);
  if (x.group === 'press') put('DIAP', `0–${plain(m.top, 1)} МПа`);
  if (m.pn && !['tank', 'upd', 'meter', 'water', 'rtd', 'probe', 'outdoor', 'cabinet'].includes(x.group)) put('PN', plain(m.pn * 10, 0));
  put('KVS', m.kvs ? plain(m.kvs, 2) : '');
  put('MASSA', m.mass ? plain(m.mass, 2) : '');
  put('INFO', m.info);
  if (x.group === 'tank' || (x.group === 'upd' && m.v)) put('V', plain(m.v, 0));
  if (x.group === 'upd') put('N', plain(m.n, 2));
  if (['meter', 'water'].includes(x.group)) put('DN', String(m.dn));
  else if (x.dn_keys.length) put('DN', String(m.dn), x.dn_keys);
  if (x.group === 'meter') {
    // паспортный диапазон — вместо допущения из настроек
    const d = D();
    d.meters = [...(d.meters || []).filter(q => q.dn !== m.dn), {dn: m.dn, gmin: m.qmin, gmax: m.qmax, name: m.model}];
  }
  put('CAT', '1');
}
async function doFitProtocol() {
  if (S.gen.state !== 'ok') {
    toast('Протокол строится по собранной схеме — сначала устраните ошибку схемы', 5000);
    return;
  }
  const path = await askPath(baseName('протокол подбора арматуры и приборов'), 'docx', 'Документ Word');
  if (!path) return;
  try {
    S.fitRes = await call('fit_protocol', {model: toModel(), path});
    toast(`Протокол готов, строк: ${S.fitRes.count}`);
    if (S.step === 'pick') renderPage();
  } catch (e) {
    toast('Протокол не сформирован: ' + e.message, 7000);
  }
}
function bindFit(pg) {
  pg.querySelectorAll('[data-fitv]').forEach(e => {
    e.onchange = () => {
      S.fitV[e.dataset.fitv] = e.value;
      const c = $('#fitCard');
      c.innerHTML = fitCard();
      bindFit(c);
      pickApply();
    };
  });
  pg.querySelectorAll('[data-fitp]').forEach(b => {
    b.onclick = () => {
      const x = S.fit.items[+b.dataset.fitp],
        m = x.models.find(q => q.model === pg.querySelector(`[data-fits="${b.dataset.fitp}"]`).value);
      if (!m) {
        toast('Выберите модель из списка');
        return;
      }
      applyFit(x, m);
      touch(true, `Подбор: ${x.title} — ${m.model}`);
    };
  });
  pg.querySelectorAll('[data-fitall]').forEach(b => {
    b.onclick = () => {
      const open = fitOpen(S.fit.items),
        L = open.filter(fitBest);
      for (const x of L) applyFit(x, fitBest(x));
      touch(true, `Подбор арматуры и приборов: ${L.length}`);
      toast(`Подобрано позиций: ${L.length}${open.length > L.length ? `, без подходящей модели: ${open.length - L.length}` : ''}`, 5000);
    };
  });
  pg.querySelectorAll('[data-fitprot]').forEach(b => {
    b.onclick = doFitProtocol;
  });
}
