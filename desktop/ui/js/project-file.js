/* Файл проекта, навигация и окно. */
'use strict';
/* ---------- файл проекта ---------- */
function toast(msg, ms = 3200) {
  const t = $('#toast');
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(toast.t);
  toast.t = setTimeout(() => {
    t.hidden = true;
  }, ms);
}
const FILTER = [{name: 'Проект ИТП-Конструктора', extensions: ['itp']}];
/** Несохранённая работа: сохранить, бросить или вернуться. true — можно продолжать. */
function confirmDiscard() {
  if (!S.dirty) return Promise.resolve(true);
  return new Promise(done => {
    const b = modal(`<div class="mh"><h2>Сохранить изменения?</h2></div>
      <div class="mb"><p style="margin:0">В проекте «${esc(D().project.code || 'без шифра')}» есть несохранённые изменения. Без сохранения они пропадут.</p></div>
      <div class="mf"><button class="btn" data-cd="drop">Не сохранять</button><span style="flex:1"></span><button class="btn" data-cd="">Отмена</button><button class="btn pri" data-cd="save">Сохранить</button></div>`);
    const end = ok => {
      watch.disconnect();
      done(ok);
    };
    // окно закрыли по Esc или щелчком мимо — это «Отмена»
    const watch = new MutationObserver(() => $('#modal').hidden && end(false));
    watch.observe($('#modal'), {attributes: true, attributeFilter: ['hidden']});
    b.querySelectorAll('[data-cd]').forEach(x => {
      x.onclick = async () => {
        watch.disconnect();
        const k = x.dataset.cd;
        closeModal();
        end(k === 'save' ? await saveProject(false) : k === 'drop');
      };
    });
    b.querySelector('[data-cd="save"]').focus();
  });
}

/* ---------- копия на случай сбоя ---------- */
const DRAFT = {id: `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`, sig: '', busy: false};
const DRAFT_MS = 10000;
/** Копия несохранённой работы: отдельно от файла инженера, раз в 10 секунд и только если что-то изменилось. */
async function draftTick() {
  if (DRAFT.busy) return;
  const sig = S.dirty ? JSON.stringify(D()) : '';
  if (sig === DRAFT.sig) return;
  DRAFT.busy = true;
  try {
    if (sig) await call('draft_put', {draft: DRAFT.id, project: D(), path: S.path || ''});
    else await call('draft_drop', {draft: DRAFT.id});
    DRAFT.sig = sig;
    DRAFT.err = '';
  } catch (e) {
    if (DRAFT.err !== e.message) toast('Копия на случай сбоя не записана: ' + e.message, 7000); // один раз на причину
    DRAFT.err = e.message;
  } finally {
    DRAFT.busy = false;
  }
}
/** При запуске: предложить работу, которую прошлый запуск не успел сохранить. */
async function draftOffer() {
  const L = (await call('draft_list')).items;
  if (!L.length) return;
  const b = modal(
    `<div class="mh"><h2>Есть несохранённая работа</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <div class="mb"><p class="sub" style="margin-top:0">Прошлый раз программа закрылась, не сохранив изменения. Копия снята автоматически, файл проекта не тронут.</p>
    ${L.map(
      (x, i) => `<div class="tpr"><div><b>${esc(x.code || 'без шифра')}${x.name ? ` · ${esc(x.name)}` : ''}</b>
      <div class="sub">${esc(new Date(x.at * 1000).toLocaleString('ru-RU'))} · ${esc(x.path || 'в файл не сохранялся')}${x.newer ? ' · <span class="bad">файл проекта новее копии</span>' : ''}</div></div>
      <button class="btn sm pri" data-dr="${i}">Восстановить</button><button class="link" data-drx="${i}">Удалить копию</button></div>`,
    ).join('')}</div>
    <div class="mf"><span class="sub">Если закрыть окно, копии останутся до следующего запуска.</span><span style="flex:1"></span><button class="btn" data-mx>Позже</button></div>`,
    true,
  );
  b.querySelectorAll('[data-dr]').forEach(q => {
    q.onclick = async () => {
      const x = L[+q.dataset.dr];
      try {
        const r = await call('draft_load', {draft: x.id});
        closeModal();
        startProject(r.project, true, 'home');
        S.path = r.path || null;
        await draftTick(); // сначала своя копия, потом удаляем прежнюю
        if (DRAFT.sig) await call('draft_drop', {draft: x.id});
        renderChrome();
        toast('Работа восстановлена. Сохраните проект — Ctrl+S', 6000);
      } catch (e) {
        toast('Не восстановлено: ' + e.message, 7000);
      }
    };
  });
  b.querySelectorAll('[data-drx]').forEach(q => {
    q.onclick = async () => {
      await call('draft_drop', {draft: L[+q.dataset.drx].id}).catch(e => toast(e.message, 6000));
      closeModal();
      draftOffer();
    };
  });
}
async function saveProject(as = false) {
  let path = S.path;
  if (!path || as) {
    if (!TAURI) {
      toast('Сохранение файла работает в установленной программе');
      return false;
    }
    path = await TAURI.dialog.save({defaultPath: `${(D().project.code || 'Проект').replace(/[\\/:*?"<>|]/g, '_')}.itp`, filters: FILTER});
    if (!path) return false;
  }
  D().calcSnap = calcSnapshot();
  try {
    await call('save', {path, project: D()});
    S.path = path;
    S.dirty = false;
    addRecent(path);
    renderChrome();
    if (S.step === 'home' || S.step === 'docs') renderPage();
    toast('Сохранено');
    return true;
  } catch (e) {
    toast('Не удалось сохранить: ' + e.message, 6000);
    return false;
  }
}
/** Проект из файла: недостающие поля (файлы прежних версий программы) — из значений по умолчанию. */
function fromFile(p) {
  const d = Object.assign(EXAMPLE(), p);
  d.cfg = {...CFG(), ...(p.cfg || {})};
  d.gvs = {...EXAMPLE().gvs, ...(p.gvs || {})};
  d.gvs.z2 = {...Z2(), ...(p.gvs?.z2 || {})};
  for (const c of d.circuits) if (c.conn === 'зависимое') c.conn = 'насос смешения'; // до 0.10 — без вида схемы
  if (!d.tu.rddPlace) d.tu.rddPlace = 'return';
  d.sheet = {...EXAMPLE().sheet, ...(p.sheet || {})};
  for (const k of ['meters', 'revisions', 'ownReg', 'edits', 'asks']) d[k] = Array.isArray(p[k]) ? p[k] : [];
  for (const k of ['checked', 'shifts', 'tasks', 'pipeLen', 'pipeDn', 'agreed']) d[k] = p[k] && typeof p[k] === 'object' ? p[k] : {};
  d.room = p.room || null;
  d.uute = {...EXAMPLE().uute, ...(p.uute || {})};
  d.review = Array.isArray(p.review) ? p.review : [];
  d.log = Array.isArray(p.log) ? p.log : [];
  d.versions = Array.isArray(p.versions) ? p.versions : [];
  return d;
}
function resetView() {
  view._sel = null;
  S.same = null;
  S.fold = S.foldDef = {};
  S.vf = null;
  S.circuit = null;
  S.zoom = 1;
  S.cmp = null;
  S.pickOpen = null;
  S.modOn = null;
  $('#chg').hidden = true;
  S.lastChg = S.numWas = S.wi = S.vfFix = S.docPv = null;
  S.pkQ = '';
  S.pkSt = 'all';
  resetHistory();
}
async function openProject() {
  if (!TAURI) {
    toast('Открытие файла работает в установленной программе');
    return;
  }
  if (!(await confirmDiscard())) return;
  const path = await TAURI.dialog.open({multiple: false, filters: FILTER});
  if (path) openPath(path);
}
async function openPath(path) {
  try {
    const r = await call('open', {path});
    S.d = fromFile(r.project);
    S.path = path;
    S.dirty = false;
    S.exportRes =
      S.olRes =
      S.relRes =
      S.repRes =
      S.startRes =
      S.pdfRes =
      S.uuteRes =
      S.hxRes =
      S.hx =
      S.pmpRes =
      S.pmp =
      S.vlvRes =
      S.vlv =
      S.relSel =
      S.taskRes =
      S.taskDiff =
        null;
    addRecent(path);
    resetView();
    S.opened = r.calc_changes ? {ver: r.app_version, changes: r.calc_changes, snap: r.project.calcSnap || null} : null;
    go('home');
    scheduleGen(0);
  } catch (e) {
    toast(e.message, 6000);
  }
}
function startProject(d, dirty = false, step = 'object') {
  S.d = fromFile(d);
  S.path = null;
  S.dirty = dirty;
  S.exportRes =
    S.olRes =
    S.relRes =
    S.repRes =
    S.uuteRes =
    S.hxRes =
    S.hx =
    S.pmpRes =
    S.pmp =
    S.vlvRes =
    S.vlv =
    S.relSel =
    S.taskRes =
    S.taskDiff =
      null;
  resetView();
  go(step);
  scheduleGen(0);
}
async function newProject() {
  let tpl = [];
  try {
    tpl = (await call('templates')).items;
  } catch {
    /* шаблонов нет — только мастер и пустой проект */
  }
  const b = modal(
    `<div class="mh"><h2>Новый проект</h2><button class="x" data-mx aria-label="Закрыть">×</button></div>
    <div class="mb"><div class="np">
      <button class="npc pri" data-np="wizard"><b>Мастер — 4 шага</b><span>Объект → ТУ → контуры → ГВС. Только обязательные поля, проверка перед «Дальше».</span></button>
      <button class="npc" data-np="blank"><b>Пустой проект</b><span>Все разделы сразу; под пустыми полями — откуда взять значение.</span></button>
      <button class="npc" data-np="example"><b>Пример</b><span>Жилой дом, два контура отопления, ГВС по двухступенчатой схеме.</span></button></div>
    <h3 class="h3">Шаблоны мастерской</h3>
    ${
      tpl.length
        ? `<div class="tpl">${tpl
            .map(
              (
                t,
                i,
              ) => `<div class="tpr"><div><b>${esc(t.name)}</b><div class="sub">${esc(t.note || '')}${t.saved ? ` · ${esc(new Date(t.saved).toLocaleDateString('ru-RU'))}` : ''}</div></div>
      <button class="btn sm pri" data-npt="${i}">Создать</button><button class="link" data-npd="${i}">Удалить</button></div>`,
            )
            .join('')}</div>`
        : '<p class="sub">Шаблонов пока нет. Откройте типовой проект и «Файл → Сохранить как шаблон…» — контуры, настройки расчёта, подписи и подбор войдут в шаблон.</p>'
    }</div>
    <div class="mf"><span style="flex:1"></span><button class="btn" data-mx>Отмена</button></div>`,
    true,
  );
  const go2 = async f => {
    if (!(await confirmDiscard())) return;
    closeModal();
    f();
  };
  b.querySelector('[data-np="wizard"]').onclick = () => go2(() => wizard());
  b.querySelector('[data-np="blank"]').onclick = () => go2(() => startProject(blankProject()));
  b.querySelector('[data-np="example"]').onclick = () => go2(() => startProject(EXAMPLE()));
  b.querySelectorAll('[data-npt]').forEach(x => {
    x.onclick = () =>
      go2(async () => {
        try {
          const r = await call('template_load', {name: tpl[+x.dataset.npt].name});
          startProject(fromTemplate(r.project), true);
          toast(`Проект по шаблону «${r.name}»: укажите шифр, объект и ТУ`, 5000);
        } catch (e) {
          toast('Шаблон не открылся: ' + e.message, 6000);
        }
      });
  });
  b.querySelectorAll('[data-npd]').forEach(x => {
    x.onclick = async () => {
      const t = tpl[+x.dataset.npd];
      if (
        TAURI &&
        !(await TAURI.dialog.ask(`Удалить шаблон «${t.name}»?`, {
          title: 'ИТП-Конструктор',
          kind: 'warning',
          okLabel: 'Удалить',
          cancelLabel: 'Отмена',
        }))
      )
        return;
      try {
        await call('template_delete', {name: t.name});
        newProject();
      } catch (e) {
        toast(e.message, 6000);
      }
    };
  });
}
const baseName = s => `${(D().project.code || 'Схема ИТП').replace(/[\\/:*?"<>|]/g, '_')} ${s}`;
/** Кнопки у сохранённого файла: открыть сразу или показать в папке. */
const fileBtns = path =>
  TAURI
    ? `<button class="btn sm pri" data-fopen="${esc(path)}">Открыть</button><button class="btn sm" data-fshow="${esc(path)}">Показать в папке</button>`
    : '';
document.addEventListener('click', e => {
  const b = e.target.closest('[data-fopen],[data-fshow]');
  if (!b) return;
  const p = b.dataset.fopen ? TAURI.core.invoke('open_file', {path: b.dataset.fopen}) : TAURI.opener.revealItemInDir(b.dataset.fshow);
  p.catch(err => toast('Файл не открылся: ' + err, 7000));
});
async function askPath(name, ext, label) {
  if (!TAURI) return `out/${name}.${ext}`;
  const dir = S.path ? S.path.replace(/[\\/][^\\/]*$/, '') : undefined;
  return TAURI.dialog.save({defaultPath: dir ? `${dir}\\${name}.${ext}` : `${name}.${ext}`, filters: [{name: label, extensions: [ext]}]});
}
async function doExport() {
  const path = await askPath(baseName('схема'), 'dxf', 'Чертёж DXF');
  if (!path) return;
  try {
    S.exportRes = await call('export', {model: toModel(), path});
    renderPage();
    toast('Экспорт выполнен');
  } catch (e) {
    toast('Экспорт не выполнен: ' + e.message, 6000);
  }
}
/** Проект узла учёта: записка Word или чертежи DXF. */
async function doUute(kind) {
  if (S.gen.state !== 'ok') return toast('Проект узла учёта строится по собранной схеме — сначала устраните ошибку схемы', 5000);
  const path = await askPath(
    baseName(kind === 'docx' ? 'УУТЭ записка' : 'УУТЭ чертежи'),
    kind,
    {docx: 'Документ Word', dxf: 'Чертёж DXF', pdf: 'Документ PDF'}[kind],
  );
  if (!path) return;
  try {
    S.uuteRes = await call('uute', {model: toModel(), path, kind});
    toast('Проект узла учёта записан');
    if (S.step === 'docs') renderPage();
  } catch (e) {
    toast('Проект узла учёта не записан: ' + e.message, 7000);
  }
}
/** Только спецификация: Word или Excel. */
async function doSpec(kind) {
  if (S.gen.state !== 'ok') return toast('Спецификация строится по собранной схеме — сначала устраните ошибку схемы', 5000);
  const path = await askPath(baseName('спецификация'), kind, kind === 'docx' ? 'Документ Word' : 'Книга Excel');
  if (!path) return;
  try {
    S.specRes = await call('spec_file', {model: toModel(), path, kind});
    toast(`Спецификация готова: позиций ${S.specRes.count}`);
    if (S.step === 'docs') renderPage();
  } catch (e) {
    toast('Спецификация не выгружена: ' + e.message, 7000);
  }
}
async function doQuestionnaires() {
  const path = await askPath(baseName('опросные листы'), 'xlsx', 'Книга Excel');
  if (!path) return;
  try {
    S.olRes = await call('questionnaires', {model: toModel(), path});
    renderPage();
    toast(`Опросные листы: ${S.olRes.count}`);
  } catch (e) {
    toast('Опросные листы не сформированы: ' + e.message, 6000);
  }
}

/* ---------- навигация и окно ---------- */
function go(step) {
  if (step === 'check') step = 'verify'; // до 0.30 замечаний было два списка
  if (step === 'ready') step = 'docs'; // до 0.16 готовность была отдельным шагом: адреса и ссылки прежние
  if (step !== S.step) S.nav = {}; // раскрытые вручную этапы меню — до перехода
  if (!P[step]) step = 'object';
  S.step = step;
  S.editDec = null;
  $('#drawer').classList.remove('open');
  S.mode = S.modeBy[step] || MODE_DEF[step] || 'split';
  if (!D().circuits.some(c => c.id === S.circuit)) S.circuit = D().circuits[0]?.id || null;
  render();
  $('main').scrollTop = 0;
  if (location.hash !== '#' + step) history.replaceState(null, '', '#' + step);
}
function setMode(m) {
  if (schemeWin) return;
  S.mode = S.modeBy[S.step] = m;
  renderChrome();
  requestAnimationFrame(drawPane);
}
function setZoom(z) {
  S.zoom = z;
  SchemeView.draw(view, S.gen, z);
  updMini();
}
window.addEventListener('hashchange', () => go(location.hash.slice(1)));
window.addEventListener('resize', () => drawPane());
$('#dX').onclick = () => {
  $('#drawer').classList.remove('open');
};
const menu = $('#fileMenu');
const closeMenu = () => {
  menu.classList.remove('open');
  $('#bFile').setAttribute('aria-expanded', 'false');
};
const FILE = {
  new: newProject,
  open: openProject,
  save: () => saveProject(false),
  saveas: () => saveProject(true),
  export: () => go('docs'),
  window: openSchemeWindow,
  answers: importAnswers,
  log: openLog,
  tasks: () => go('docs'),
  update: () => updCheck(true),
  wizard: () => confirmDiscard().then(ok => ok && wizard()),
  tpl: () => saveTemplate(),
  tu: () => tuFromPdf(),
  catalog: () => openCatalog(),
  report: () => doReport(),
  startup: () => doStartup(),
  pdf: () => doPdf(),
  release: () => doRelease(),
  settings: () => openSettings(),
  hxprot: () => doHxProtocol(),
  pmpprot: () => doPmpProtocol(),
  fitprot: () => doFitProtocol(),
};
document.addEventListener('click', e => {
  const f = e.target.closest('[data-file]');
  if (f) {
    closeMenu();
    FILE[f.dataset.file]();
    return;
  }
  if (e.target.closest('#bFile')) {
    const o = !menu.classList.contains('open');
    menu.classList.toggle('open', o);
    $('#bFile').setAttribute('aria-expanded', String(o));
    return;
  }
  if (!e.target.closest('#fileMenu')) closeMenu();
  const m = e.target.closest('[data-mode]');
  if (m && !m.disabled) {
    setMode(m.dataset.mode);
    return;
  }
  const g = e.target.closest('[data-go]');
  if (g) go(g.dataset.go);
  const u = e.target.closest('[data-ui]');
  if (u) {
    const k = u.dataset.ui;
    setUi(k === 'compact' ? {compact: !UI.compact} : {zoom: UI.zoom + (k === '+' ? 0.1 : -0.1)});
  }
  if (e.target.closest('[data-refs="cfg"]') && S.step !== 'calc') {
    hideTip();
    go('calc');
  }
});
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') {
    $('#dX').click();
    closeMenu();
    closeCmd();
    closeModal();
    hideTip();
    $('#layMenu').classList.remove('open');
    closePop();
    if (S.same) {
      S.same = null;
      overlays();
    }
    if (S.spot) {
      S.spot = false;
      S.modOn = null;
      drawMods();
      overlays();
    }
  }
  if (e.ctrlKey && !e.altKey) {
    const k = e.key.toLowerCase(),
      inText = e.target.matches?.('input:not([type=checkbox]),textarea');
    if (e.code === 'Comma') {
      e.preventDefault();
      openSettings();
      return;
    }
    if (k === 'k' || k === 'л') {
      e.preventDefault();
      openCmd();
      return;
    }
    if ((k === 'z' || k === 'я') && !inText) {
      e.preventDefault();
      if (e.shiftKey) redo();
      else undo();
      return;
    }
    if ((k === 'y' || k === 'н') && !inText) {
      e.preventDefault();
      redo();
      return;
    }
    if (k === 'h' || k === 'р') {
      e.preventDefault();
      openLog();
      return;
    }
    if (k === '=' || k === '+') {
      e.preventDefault();
      setUi({zoom: UI.zoom + 0.1});
      return;
    }
    if (k === '-') {
      e.preventDefault();
      setUi({zoom: UI.zoom - 0.1});
      return;
    }
    if (k === '0') {
      e.preventDefault();
      setUi({zoom: 1});
      return;
    }
    if (k === 's' || k === 'ы') {
      e.preventDefault();
      saveProject(e.shiftKey);
    }
    if (k === 'o' || k === 'щ') {
      e.preventDefault();
      openProject();
    }
    if (k === 'n' || k === 'т') {
      e.preventDefault();
      newProject();
    }
    if (e.shiftKey && (k === 'w' || k === 'ц')) {
      e.preventDefault();
      openSchemeWindow();
    }
  }
});
$('#bWin').onclick = openSchemeWindow;
$('#bUndo').onclick = undo;
$('#bRedo').onclick = redo;
$('#hRv').onclick = () => go('verify');
$('#page').addEventListener('paste', onPaste);
bindSmartInputs($('#page'));
applyUi();
$('#role').onchange = e => {
  S.role = e.target.value;
  render();
};
$('#bSend').onclick = () => {
  const d = D();
  const was = d.status;
  if (S.role !== 'gip') d.status = 'rev';
  else if (!approved()) {
    d.status = 'ok';
    d.approvedBy = `ГИП, ${new Date().toLocaleDateString('ru-RU')}`;
    d.versions = [
      ...(d.versions || []).filter(v => v.ver !== d.ver),
      {ver: d.ver, at: Date.now(), by: d.approvedBy, data: versionData()},
    ].slice(-20);
  } else {
    d.status = 'draft';
    d.ver++;
    d.approvedBy = '';
    d.review = [];
  }
  const nm = {draft: 'черновик', rev: 'на проверке', ok: 'утверждена'};
  d.log.push({t: Date.now(), r: S.role === 'gip' ? 'ГИП' : 'Инженер', w: `Версия ${d.ver}`, a: nm[was], b: nm[d.status]});
  S.cur = snap();
  S.dirty = true;
  render();
};
document.querySelectorAll('[data-zoom]').forEach(b => {
  b.onclick = () => {
    const k = +b.dataset.zoom;
    setZoom(!k || (k < 0 && S.zoom <= 1) ? fitZoom() : SchemeView.step(S.zoom, k));
  };
});
SchemeView.panZoom(view, () => S.zoom, setZoom);
if (TAURI?.window?.getCurrentWindow) {
  const w = TAURI.window.getCurrentWindow();
  w.onCloseRequested(async ev => {
    if (S.dirty && !(await confirmDiscard())) {
      ev.preventDefault();
      return;
    }
    clearInterval(DRAFT.timer);
    await call('draft_drop', {draft: DRAFT.id}).catch(() => {}); // копия не удалилась — её предложат при запуске
    const sw = await TAURI.webviewWindow.WebviewWindow.getByLabel('scheme'); // окно схемы без главного не нужно
    if (sw) await sw.destroy();
  });
}

/* ====================== 0.8: удобство и выпуск ====================== */
