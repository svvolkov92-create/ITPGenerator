/* Листы комплекта, изменения, задания, обновление программы. */
'use strict';
/* ---------- экспорт: листы комплекта, изменения, задания ---------- */
const TASK = [
  ['eom', 'ЭОМ', 'электроприёмники, мощности, режимы'],
  ['ak', 'АК', 'точки контроля и управления, сигналы, уставки'],
  ['vk', 'ВК', 'холодная вода, ГВС, водоотведение'],
  ['ov', 'ОВ', 'тепловыделения и воздухообмен помещения'],
  ['ar', 'АР, КР', 'помещение, габариты, массы, нагрузки'],
];
function docs10() {
  const d = D(),
    g = S.gen,
    off = approved() ? ' disabled' : '',
    al = d.sheet.album !== false;
  const pages =
    al && g.pages?.length
      ? g.pages
          .map((p, i) => `<button class="pgc" data-pg="${i}"><b>${i + 1}</b><span>${esc(p.title)}</span><i>${esc(p.format)}</i></button>`)
          .join('')
      : '';
  const base = (d.versions || [])
      .slice()
      .sort((a, b) => b.ver - a.ver)
      .find(v => v.ver < d.ver),
    rv = d.revisions || [];
  const revs = rv
    .map(
      (
        r,
        i,
      ) => `<div class="chk"><span class="lvl n">Изм. ${r.no}</span><div><b style="font-weight:500">${esc(r.text || 'Без текста')}</b><p>${esc([r.doc && `№ док. ${r.doc}`, r.date, `участков схемы: ${new Set(r.keys).size}`, r.base && `к версии ${r.base}`].filter(Boolean).join(' · '))}</p></div>
    <div class="rva">${i === rv.length - 1 ? `<button class="link" data-rved${off}>Изменить</button><button class="link" data-rvdel${off}>Удалить</button>` : ''}</div></div>`,
    )
    .join('');
  return `<div class="grid2" style="margin-bottom:16px"><section class="card"><h2>Листы в DXF</h2><div class="cb">
      <label class="chkl"><input type="checkbox" id="albOn"${al ? ' checked' : ''}${off}> Комплект: общие данные, схема, спецификация по ГОСТ 21.110${d.room ? ', план, разрезы и аксонометрия ИТП' : ''}</label>
      ${al ? `<div class="pgs">${pages || '<span class="sub">Листы появятся после сборки схемы.</span>'}</div><p class="note">Все листы — в одном файле: в модели рядом и отдельными вкладками для печати. Щелчок — посмотреть лист.${d.room ? '' : ' План ИТП добавится, когда задано <a class="lnk" data-go="room">помещение</a>.'}</p>` : '<p class="note">В DXF — только схема, лист 1 из 1.</p>'}</div></section>
    ${
      base || rv.length
        ? `<section class="card"><h2>Изменения после выпуска</h2>${revs}
      <div class="bar">${base ? `<button class="btn" data-rvnew${off}>Оформить изменение ${rv.length ? Math.max(...rv.map(r => r.no)) + 1 : 1} к версии ${base.ver}…</button>` : ''}</div></section>`
        : ''
    }</div>
  ${S.taskRes ? `<div class="banner o"><b>Задания записаны</b><span>${esc(S.taskRes.folder)}</span>${TAURI ? '<button class="btn sm" data-tkrev>Открыть папку</button>' : ''}</div>` : ''}`;
}
async function loadTaskDiff() {
  const t = D().tasks || {},
    at = S.gen.at;
  if (S.gen.state !== 'ok' || !Object.keys(t).length || loadTaskDiff.at === at) return;
  loadTaskDiff.at = at;
  try {
    const r = await call('tasks_diff', {model: toModel(), issued: t});
    if (S.gen.at === at) {
      S.taskDiff = r;
      if (S.step === 'docs') renderPage();
    }
  } catch {
    /* схема не собралась — сравнивать нечего */
  }
}
function noteTasks(r) {
  D().tasks = {...(D().tasks || {})};
  for (const [k, v] of Object.entries(r.issued)) D().tasks[k] = {no: v.no, at: Date.now(), rows: v.rows};
  D().log.push({
    t: Date.now(),
    r: S.role === 'gip' ? 'ГИП' : 'Инженер',
    w: 'Задания смежникам',
    a: '',
    b: Object.entries(r.issued)
      .map(([k, v]) => `${TASK.find(x => x[0] === k)[1]} № ${v.no}`)
      .join(', '),
  });
  S.taskDiff = null;
  loadTaskDiff.at = 0;
  S.dirty = true;
}
async function issueTasks(kinds) {
  let folder;
  if (TAURI)
    folder = await TAURI.dialog.open({
      directory: true,
      multiple: false,
      title: 'Папка для заданий смежникам',
      defaultPath: S.path ? S.path.replace(/[\\/][^\\/]*$/, '') : undefined,
    });
  else folder = prompt('Папка для заданий', 'out');
  if (!folder) return;
  try {
    const r = await call('tasks_issue', {model: toModel(), kinds, folder, issued: D().tasks || {}});
    noteTasks(r);
    S.taskRes = r;
    toast(`Заданий выдано: ${r.files.length}`);
    render();
    loadTaskDiff();
  } catch (e) {
    toast('Задания не сформированы: ' + e.message, 7000);
  }
}
async function editRevision(last) {
  const d = D(),
    cur = last ? d.revisions.at(-1) : null;
  const base = cur
    ? d.versions.find(v => v.ver === cur.base)
    : d.versions
        .slice()
        .sort((a, b) => b.ver - a.ver)
        .find(v => v.ver < d.ver);
  let ch = {keys: cur?.keys || [], texts: []};
  if (base) {
    toast('Сравниваю с утверждённой версией…', 30000);
    const saved = S.d;
    let old;
    S.d = fromFile(structuredClone(base.data));
    S.d.revisions = [];
    try {
      old = toModel();
    } finally {
      S.d = saved;
    }
    try {
      ch = await call('changes', {old, new: toModel()});
      toast(`Изменённых участков: ${ch.keys.length}`);
    } catch (e) {
      toast('Версии не сравниваются: ' + e.message, 7000);
      if (!cur) return;
    }
  }
  const no = cur?.no || (d.revisions.length ? Math.max(...d.revisions.map(r => r.no)) + 1 : 1);
  const text =
    cur?.text || (ch.texts.length ? ch.texts.slice(0, 3).join('; ') + (ch.texts.length > 3 ? ` и ещё ${ch.texts.length - 3}` : '') : '');
  const b = modal(
    `<div class="mh"><h2>Изменение ${no}${base ? ` к версии ${base.ver}` : ''}</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <div class="mb"><div class="cb">${`<div class="f"><label>№ документа (разрешения)</label><div class="vin"><input class="t" id="rvDoc" value="${esc(cur?.doc || '')}" placeholder="например, 15-26"></div><span></span></div>
      <div class="f"><label>Дата</label><div class="vin"><input class="t" id="rvDate" value="${esc(cur?.date || new Date().toLocaleDateString('ru-RU', {day: '2-digit', month: '2-digit', year: '2-digit'}))}"></div><span></span></div>`}
      <label class="pf2" style="margin-top:8px"><span>Содержание изменения</span><textarea id="rvText" rows="3">${esc(text)}</textarea></label></div>
      <h3 class="h3">Что обвести на схеме · ${ch.keys.length}</h3>${ch.keys.length ? `<div class="tdl">${ch.keys.map((k, i) => `<label class="chkl"><input type="checkbox" data-rk2="${esc(k)}"${!cur || cur.keys.includes(k) ? ' checked' : ''}> ${esc(ch.texts[i] || k)}</label>`).join('')}</div>` : '<p class="muted">Элементы схемы не изменились.</p>'}
      ${ch.texts.length > ch.keys.length ? `<p class="note">Исключено из схемы (облаком не показать): ${esc(ch.texts.slice(ch.keys.length).join('; '))}</p>` : ''}</div>
    <div class="mf"><span class="sub">Облака и строка «Изм.» — на листе схемы и в DXF.</span><span style="flex:1"></span><button class="btn" data-mx>Отмена</button><button class="btn pri" id="rvSave">Сохранить</button></div>`,
    true,
  );
  b.querySelector('#rvSave').onclick = () => {
    const r = {
      no,
      base: base?.ver || cur?.base || null,
      doc: b.querySelector('#rvDoc').value.trim(),
      date: b.querySelector('#rvDate').value.trim(),
      text: b.querySelector('#rvText').value.trim(),
      keys: [...b.querySelectorAll('[data-rk2]:checked')].map(x => x.dataset.rk2),
    };
    if (cur) d.revisions[d.revisions.length - 1] = r;
    else d.revisions.push(r);
    closeModal();
    touch(true, `Изменение ${no}`);
  };
}
async function showSheet(i) {
  try {
    const r = await call('page', {n: i});
    const b = modal(
      `<div class="mh"><h2>Лист ${i + 1}. ${esc(r.title)}</h2><button class="x" data-mx aria-label="Закрыть">×</button></div><div class="mb shp">${r.svg}</div>`,
      true,
    );
    const s = b.querySelector('svg');
    s.removeAttribute('height');
    s.removeAttribute('width');
    s.style.width = '100%';
  } catch (e) {
    toast('Лист не показан: ' + e.message, 6000);
  }
}

/* ---------- проект из другой версии программы ---------- */
/** Расчётные значения элементов — чтобы после обновления программы показать, что в расчёте стало другим. */
function calcSnapshot() {
  if (S.gen.state !== 'ok' || !S.gen.pick) return D().calcSnap || null;
  const el = {};
  for (const e of S.gen.pick.elements)
    if (e.key && !(e.key in el)) {
      const v = {};
      for (const p of e.params) if (WATCH[p.name]) v[WATCH[p.name]] = p.value;
      for (const g of e.calc?.groups || []) for (const r of g.rows) if (r.name === 'Площадь F (оценка)') v['F, оценка'] = r.value;
      if (Object.keys(v).length) el[e.key] = v;
    }
  return {app: S.appVersion || '', el};
}
function afterGen() {
  loadTaskDiff();
  const o = S.opened;
  if (!o) return;
  S.opened = null;
  if (o.ver === S.appVersion || (!o.changes.length && !o.snap)) return;
  const now = calcSnapshot().el,
    rows = [];
  if (o.snap?.el)
    for (const [k, v] of Object.entries(now))
      for (const [n, x] of Object.entries(v)) {
        const was = o.snap.el[k]?.[n];
        if (was !== undefined && was !== x) rows.push([`${k} · ${n}`, was, x]);
      }
  if (!rows.length && !o.changes.length) return;
  modal(
    `<div class="mh"><h2>Проект сохранён в версии ${esc(o.ver || 'до 0.5')}, сейчас ${esc(S.appVersion || '')}</h2><button class="x" data-mx aria-label="Закрыть">×</button></div><div class="mb">
    ${o.changes.map(c => `<h3 class="h3">Что изменилось в расчёте · ${esc(c.version)}</h3><ul class="srl">${c.items.map(x => `<li>${esc(x)}</li>`).join('')}</ul>`).join('')}
    <h3 class="h3">Значения этого проекта</h3>${
      rows.length
        ? `<table class="itab"><thead><tr><th>Элемент</th><th>Было</th><th>Стало</th></tr></thead><tbody>${rows
            .slice(0, 80)
            .map(([a, b, c]) => `<tr><td>${esc(a)}</td><td class="muted">${esc(b)}</td><td><b>${esc(c)}</b></td></tr>`)
            .join('')}</tbody></table>`
        : `<p class="muted">${o.snap ? 'Расчётные значения не изменились.' : 'В файле нет прежних расчётных значений — их программа записывает с версии 0.10. При следующем обновлении сравнение будет.'}</p>`
    }</div>
    <div class="mf"><span class="sub">Файл не изменён, пока вы его не сохраните.</span><span style="flex:1"></span><button class="btn pri" data-mx>Понятно</button></div>`,
    true,
  );
}

/* ---------- обновление программы ---------- */
const REL_API = 'https://api.github.com/repos/svvolkov92-create/ITPGenerator/releases/latest';
const verN = v =>
  String(v || '')
    .split('.')
    .map(Number)
    .reduce((a, x) => a * 1000 + (x || 0), 0);
async function updCheck(manual) {
  let rel;
  try {
    const r = await fetch(REL_API, {headers: {Accept: 'application/vnd.github+json'}});
    if (!r.ok) throw new Error(`ответ ${r.status}`);
    rel = await r.json();
  } catch (e) {
    if (manual) toast(`Не удалось проверить обновление: нет связи с GitHub (${e.message})`, 6000);
    return;
  }
  const ver = String(rel.tag_name || '').replace(/^v/, ''),
    has = (rel.assets || []).some(a => a.name === `ITP-Konstruktor-${ver}-setup.exe`);
  S.upd = has && /^\d+\.\d+\.\d+$/.test(ver) && verN(ver) > verN(S.appVersion) ? {ver, notes: String(rel.body || '')} : null;
  const c = $('#hUpd');
  c.hidden = !S.upd;
  if (S.upd) c.textContent = `Обновление ${S.upd.ver}`;
  if (manual) {
    if (S.upd) updShow();
    else toast(`Установлена последняя версия — ${S.appVersion}`);
  }
}
$('#hUpd').onclick = () => updShow();
function updShow() {
  const u = S.upd;
  if (!u) return;
  const notes = u.notes
    .split('\n')
    .map(l => l.trim())
    .filter(Boolean)
    .slice(0, 40)
    .map(l =>
      /^#+ /.test(l)
        ? `<h3 class="h3">${esc(l.replace(/^#+ /, ''))}</h3>`
        : `<p style="margin:3px 0">${esc(l.replace(/\*\*|`/g, '').replace(/^[-*] /, '— '))}</p>`,
    )
    .join('');
  const b = modal(
    `<div class="mh"><h2>Версия ${esc(u.ver)} <span class="sub">установлена ${esc(S.appVersion || '')}</span></h2><button class="x" data-mx aria-label="Закрыть">×</button></div><div class="mb">${notes}</div>
    <div class="mf"><label class="chkl"><input type="checkbox" id="uAuto"${UI.noUpd ? '' : ' checked'}> Проверять при запуске</label><span class="sub" id="uSt"></span><span style="flex:1"></span><button class="btn" data-mx>Позже</button><button class="btn pri" id="uGo"${TAURI ? '' : ' disabled title="Работает в установленной программе"'}>Скачать и установить</button></div>`,
    true,
  );
  b.querySelector('#uAuto').onchange = e => setUi({noUpd: !e.target.checked});
  b.querySelector('#uGo').onclick = async () => {
    if (S.dirty && !(await saveProject(false))) return;
    const st = b.querySelector('#uSt'),
      go = b.querySelector('#uGo');
    go.disabled = true;
    st.textContent = 'Загружаю установщик, около 40 МБ…';
    try {
      await call('update_get', {version: u.ver});
      st.textContent = 'Запускаю установщик, программа закроется…';
      await call('update_run', {version: u.ver});
      S.dirty = false;
      setTimeout(() => TAURI.core.invoke('quit'), 800);
    } catch (e) {
      st.textContent = '';
      go.disabled = false;
      toast(e.message, 8000);
    }
  };
}

function bindPage10(pg) {
  const q = s => pg.querySelector(s);
  if (S.step === 'room') bindRoom(pg);
  if (S.step === 'pipes') bindPipes(pg);
  if (q('#pzId'))
    q('#pzId').onchange = e => {
      S.pzId = e.target.value;
      renderPage();
    };
  pg.querySelectorAll('[data-pzr]').forEach(b => {
    b.onclick = () => {
      S.pzReg = b.dataset.pzr;
      renderPage();
    };
  });
  pg.querySelectorAll('[data-cavz]').forEach(e => {
    e.onchange = () => {
      const s = e.value.trim(),
        v = s ? parseQty(s) : null;
      if (s && (v === null || v <= 0 || v > 1)) {
        bad(e);
        return;
      }
      setEquipment(rowByKey(e.dataset.cavz)?.keys || [e.dataset.cavz], 'Z', s ? plain(v, 2) : '');
      touch(true, `Коэффициент z: ${e.dataset.cavz}`);
    };
  });
  if (q('#metDn'))
    q('#metDn').onchange = e => {
      S.metDn = +e.target.value;
      renderPage();
    };
  pg.querySelectorAll('[data-met]').forEach(e => {
    e.onchange = () => {
      const v = parseQty(e.value, 'м³/ч');
      if (v === null || v <= 0) {
        bad(e);
        return;
      }
      const dn = +q('#metDn').value,
        a = anl().meter.meters.find(x => x.dn === dn),
        L = (D().meters ||= []);
      let m = L.find(x => x.dn === dn);
      const n = {dn, gmin: m?.gmin ?? a.gmin, gmax: m?.gmax ?? a.gmax, name: m?.name || '', [e.dataset.met]: v};
      if (n.gmin >= n.gmax) {
        toast('Gmin должен быть меньше Gmax');
        e.value = e._orig ?? '';
        return;
      }
      if (m) Object.assign(m, n);
      else L.push(n);
      S.metDn = dn;
      touch(true, `Диапазон расходомера DN ${dn}`);
    };
  });
  pg.querySelectorAll('[data-metset]').forEach(b => {
    b.onclick = () => {
      const dn = b.dataset.metset;
      for (const k of ['INLET.fe1', 'INLET.fe2']) setEquipment([k], 'DN', dn);
      S.metDn = null;
      touch(true, `Расходомеры узла учёта: DN ${dn}`);
    };
  });
  pg.querySelectorAll('[data-metclr]').forEach(b => {
    b.onclick = () => {
      D().meters = D().meters.filter(m => m.dn !== +b.dataset.metclr);
      touch(true, `Диапазон DN ${b.dataset.metclr} — допущение`);
    };
  });
  if (q('#albOn'))
    q('#albOn').onchange = e => {
      D().sheet.album = e.target.checked;
      touch(true);
    };
  pg.querySelectorAll('[data-pg]').forEach(b => {
    b.onclick = () => showSheet(+b.dataset.pg);
  });
  if (q('[data-rvnew]')) q('[data-rvnew]').onclick = () => editRevision(false);
  if (q('[data-rved]')) q('[data-rved]').onclick = () => editRevision(true);
  if (q('[data-rvdel]'))
    q('[data-rvdel]').onclick = () => {
      const r = D().revisions.pop();
      touch(true, `Изменение ${r.no} удалено`);
    };
  pg.querySelectorAll('[data-tk1]').forEach(b => {
    b.onclick = () => issueTasks([b.dataset.tk1]);
  });
  pg.querySelectorAll('[data-rel]').forEach(b => {
    b.onchange = () => {
      relSel()[b.dataset.rel] = b.checked;
      renderPage();
    };
  });
  pg.querySelectorAll('[data-exp1]').forEach(b => {
    b.onclick = doExport;
  });
  pg.querySelectorAll('[data-spf]').forEach(b => {
    b.onclick = () => doSpec(b.dataset.spf);
  });
  if (q('[data-sprev]')) q('[data-sprev]').onclick = () => TAURI.opener.revealItemInDir(S.specRes.path).catch(e => toast(String(e)));
  pg.querySelectorAll('[data-ol1]').forEach(b => {
    b.onclick = doQuestionnaires;
  });
  pg.querySelectorAll('.dn').forEach(x => {
    x.ontoggle = () => {
      S.doneOpen = x.open;
    };
  });
  if (q('[data-sheet]'))
    q('[data-sheet]').onclick = () => {
      S.modeBy.scheme = 'scheme';
      go('scheme');
    };
  if (q('[data-tkrev]')) q('[data-tkrev]').onclick = () => TAURI.opener.revealItemInDir(S.taskRes.files[0]).catch(e => toast(String(e)));
}
