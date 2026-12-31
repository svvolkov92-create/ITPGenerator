/* Живая схема: пересборка, просмотр, карточка, отдельное окно. */
'use strict';
/* ---------- живая схема ---------- */
let genTimer = null,
  genBusy = false,
  genAgain = false;
function scheduleGen(delay = 350) {
  clearTimeout(genTimer);
  genTimer = setTimeout(runGen, delay);
  setPaneState('stale');
}
async function runGen() {
  genTimer = null;
  if (genBusy) {
    genAgain = true;
    return;
  }
  genBusy = true;
  setPaneState('busy');
  try {
    const r = await call('generate', {model: toModel(), hidden: S.hidden, have: S.gen.svg ? S.gen.svgKey : ''});
    const prev = S.prevGen;
    S.prevGen = {pick: r.pick, spec: r.spec};
    if (prev?.pick) {
      const df = diffGen(prev, S.prevGen);
      S.lastChg = df.items.length ? df : null;
      S.chg = df.keys;
      numsRemember(S.gen, r);
    }
    Object.assign(S.gen, {
      state: 'ok',
      summary: r.summary,
      svg: r.svg || S.gen.svg, // чертёж не изменился — остаётся прежний
      svgKey: r.svg_key,
      msg: '',
      ms: r.ms,
      at: Date.now(),
      checks: r.checks,
      checksOk: r.checks_ok,
      spec: r.spec,
      template: r.template,
      rows: r.rows,
      warnings: r.warnings,
      counts: r.counts,
      pick: r.pick,
      format: r.format,
      questionnaires: r.questionnaires,
      calcWarnings: r.calc_warnings || [],
      analysis: r.analysis,
      movable: r.movable || [],
      room: r.room,
      press: r.press,
      own: r.own || [],
      edits: r.edits || [],
      scene: r.scene,
      uute: r.uute,
      pages: r.pages || [],
    });
    S.gen.pipes = r.pipes;
    S.gen.calc = r.calc;
    afterGen();
  } catch (e) {
    Object.assign(S.gen, {
      state: 'error',
      msg:
        (e.kind === 'layout'
          ? 'Схема не укладывается в шаблон|'
          : e.kind === 'model'
            ? 'Не хватает данных для схемы|'
            : 'Ошибка модуля схемы|') + e.message,
    });
  }
  genBusy = false;
  drawPane();
  renderChrome();
  // поле, в котором ещё ничего не изменили, перерисовка не портит: курсор вернётся на место
  const act = document.activeElement,
    typing =
      $('#page').contains(act) &&
      act.matches('input,select,textarea') &&
      (act.matches('select') || !focusKey(act) || act.value !== act._orig);
  if (!typing) renderPage();
  else refreshCalc($('#page'));
  flashChanged();
  checkEdits();
  if (genAgain) {
    genAgain = false;
    runGen();
  }
}
function setPaneState(st) {
  pushScheme({kind: 'status', status: st});
  $('#pBar').hidden = !(st === 'busy' || st === 'stale');
  document.body.classList.toggle('genstale', st === 'busy' || st === 'stale');
  const el = $('#pSt');
  el.className = 'st ' + ({busy: 'busy', stale: 'stale', error: 'err'}[st] || '');
  el.lastChild.textContent = {busy: 'собирается…', stale: 'изменения…', error: 'ошибка'}[st] || el.lastChild.textContent;
}
const genStatusText = g =>
  g.state === 'ok'
    ? `обновлена · ${fmt(g.ms / 1000, 1)} с`
    : g.state === 'error'
      ? 'ошибка'
      : g.state === 'msg'
        ? 'нет шаблона'
        : 'запуск…';
const view = $('#pView');
view._onPick = sel => {
  const m = sel?.type === 'el' ? sel.e.module : null;
  if (m && D().circuits.some(c => c.id === m) && S.circuit !== m) {
    S.circuit = m;
    markCircuitRow();
  }
  S.same = sel?.type === 'el' && sel.e.pos ? sel.e.pos : null;
  S.sameOnly = false;
  renderCard();
  rowOfPick(sel);
};
view._after = () => {
  overlays();
  drawMove();
};
function overlays() {
  const list = [],
    pk = S.gen.pick;
  const c = D().circuits.find(x => x.id === S.circuit);
  const mid = S.modOn || (c && ['circuits', 'calc'].includes(S.step) ? c.id : null);
  if (mid && pk) {
    const els = pk.elements.filter(e => e.module === mid),
      cc = D().circuits.find(x => x.id === mid);
    const name = cc ? `${cc.id} · ${cc.name}` : MOD_NAME[mid] || mid;
    if (els.length)
      list.push({rect: SchemeView.boxOf(els), cls: 'pk-mod' + (S.spot ? ' spot' : ''), label: S.spot ? `${name} · Esc — весь лист` : name});
  }
  view.classList.toggle('dim', !!(S.statusMap && pk));
  if (S.statusMap && pk) {
    const st = new Map(S.gen.spec.map(r => [String(r.pos), r.status]));
    for (const e of pk.elements) if (e.pos && st.has(e.pos)) list.push({rect: e.rect, cls: `pk-st st-${st.get(e.pos)}`, pad: 1.2});
  }
  if (S.flash && pk) for (const e of pk.elements) if (S.flash.includes(e.key)) list.push({rect: e.rect, cls: 'pk-chg', pad: 2});
  if (pk)
    D().review.forEach((r, i) => {
      if (r.status === 'accepted' || r.target.type !== 'el') return;
      const e = pk.elements.find(x => x.key === r.target.key);
      if (!e) return;
      list.push({
        rect: [e.rect[2], e.rect[3], e.rect[2], e.rect[3]],
        cls: `pk-pin rv-${r.status}`,
        pad: 0,
        label: String(i + 1),
        data: {rv: r.id},
        title: r.text,
      });
    });
  sameOverlay(list);
  hydOverlay(list);
  SchemeView.overlays(view, list);
  sameMask();
}
view.addEventListener('click', e => {
  const p = e.target.closest('.pk-pin');
  if (p) {
    S.hlRv = p.dataset.rv;
    go('verify');
  }
});
const paneShown = () => !schemeWin && S.mode !== 'data';
function drawPane() {
  const g = S.gen;
  if (!genBusy && !genTimer) {
    $('#pBar').hidden = true;
    document.body.classList.remove('genstale');
  }
  const el = $('#pSt');
  el.className = 'st ' + (g.state === 'error' ? 'err' : g.state === 'msg' ? 'stale' : '');
  el.lastChild.textContent = genStatusText(g);
  pushScheme();
  if (paneShown()) SchemeView.draw(view, g, S.zoom);
  renderCard();
  const bad = g.checks.filter(c => !c.ok).length;
  drawMods();
  const sc = k => g.spec.filter(r => r.block && r.status === k).length;
  $('#pFoot').innerHTML =
    g.state === 'ok' && S.statusMap
      ? `<span class="pill p-ok">подобрано ${sc('ok')}</span><span class="pill p-pre">предварительно ${sc('pre')}</span><span class="pill p-none">нет данных ${sc('none')}</span><a data-go="pick">Подбор</a>`
      : g.state === 'ok'
        ? `<span>Шаблон <b style="color:var(--ink)">${esc(g.template)}</b></span><span>Формат ${esc(g.format || '—')}${g.rows > 1 ? `, ${rowsName(g.rows)}` : ''}</span><span>Элементов ${g.counts?.elements ?? '—'} · позиций ${g.counts?.positions ?? '—'}</span>
       <span>Проверки 7.4: <a data-go="verify">${bad ? `ошибок ${bad}` : 'пройдены'}</a></span>${g.questionnaires ? `<span>Нужны опросные листы: <a data-go="pick">${g.questionnaires} поз.</a></span>` : ''}`
        : '';
}
function renderCard() {
  const el = $('#card'),
    sel = view._sel;
  if (el.contains(document.activeElement) && document.activeElement.matches('input') && el._sel === sel?.key) return; // правка подбора в карточке
  el._sel = sel?.key;
  const was = !el.hidden;
  el.hidden = !sel;
  $('.pane').classList.toggle('carded', !!sel);
  if (!sel) {
    el.innerHTML = '';
    if (was) {
      if (S.zoom < 1) setZoom(1);
      else updMini();
    }
    return;
  }
  const spec = sel.type === 'el' && sel.e.pos ? S.gen.spec.find(r => String(r.pos) === sel.e.pos) : null;
  el.innerHTML = SchemeView.cardHtml(sel, spec, true) + quickEdit(spec) + dcCard(spec) + editCard(sel) + cardActions(sel, spec);
  el.querySelector('[data-pk-x]').onclick = () => {
    view._sel = null;
    renderCard();
    overlays();
  };
  if (sel.type === 'pipe' && S.gen.press) el.querySelector('.kg')?.insertAdjacentHTML('beforebegin', runPressure(sel.run?.id));
  bindQuickEdit(el, spec);
  bindEditCard(el, sel);
  el.querySelectorAll('[data-act]').forEach(b => {
    b.onclick = () => cardAct(b.dataset.act, sel, spec);
  });
  if (!was) {
    revealSel(sel);
    updMini();
  }
}
/** Карточка сужает окно схемы, но не лист: масштаб от щелчка не прыгает. */
view._baseW = () => view.clientWidth + $('#card').offsetWidth;
const fitZoom = () => view.clientWidth / view._baseW();
/** Выбранное не должно оказаться под открывшейся карточкой. */
function revealSel(sel) {
  const svg = view.querySelector('svg'),
    v = S.gen.pick?.view;
  if (!svg || !v) return;
  const right = (((sel.type === 'el' ? sel.rect[2] : sel.x) - v.x0) / v.w) * svg.getBoundingClientRect().width + 24;
  if (right > view.scrollLeft + view.clientWidth) view.scrollLeft = right - view.clientWidth;
}
/** Переходы из карточки: строка спецификации, контур, подбор, опросные листы, замечание. */
function cardActions(sel, spec) {
  if (sel.type !== 'el') return '';
  const m = sel.e.module,
    a = [];
  if (spec) a.push(['pick', 'Изменить подбор']);
  if (D().circuits.some(c => c.id === m)) a.push(['circ', `Контур ${m}`]);
  if (/^GVS/.test(m)) a.push(['gvs', m === 'GVS2' ? 'ГВС, 2-я зона' : 'ГВС']);
  if (spec?.status === 'none') a.push(['ol', 'Опросные листы…']);
  if (!approved()) a.push(['rv', S.role === 'gip' ? '⚑ Замечание' : '⚑ Отметить']);
  return `<div class="kacts">${a.map(([k, t]) => `<button class="btn sm${k === 'ol' ? ' pri' : ''}" data-act="${k}">${t}</button>`).join('')}</div>`;
}
function cardAct(k, sel, spec) {
  const m = sel.e.module;
  if (k === 'pick') {
    S.pickOpen = spec.keys[0];
    S.pickFilter = 'all';
    go('pick');
  }
  if (k === 'circ') {
    S.circuit = m;
    go('circuits');
  }
  if (k === 'gvs') go('gvs');
  if (k === 'ol') {
    go('docs');
    doQuestionnaires();
  }
  if (k === 'rv')
    addReview({
      type: 'el',
      key: sel.e.key,
      pos: sel.e.pos,
      label: `Элемент: ${[sel.e.pos && 'поз. ' + sel.e.pos, sel.e.tag, sel.e.title, sel.e.kontur].filter(Boolean).join(' · ')}`,
    });
}
function focusModule(id) {
  const els = S.gen.pick?.elements.filter(e => e.module === id) || [];
  if (!els.length || !paneShown()) return;
  S.spot = true;
  overlays();
  SchemeView.focus(view, SchemeView.boxOf(els), () => S.zoom, setZoom);
}

/* ---------- схема в отдельном окне ----------
   Окно схемы только показывает: SVG собирает главное окно и пересылает после каждой сборки.
   В программе — события Tauri, в режиме разработки (браузер) — BroadcastChannel. */
const schemeCh = TAURI?.event ? null : new BroadcastChannel('itp-scheme');
let schemeWin = false;
function schemePayload() {
  const g = S.gen,
    d = D();
  return {
    kind: 'gen',
    gen: {state: g.state, svg: g.svg, svgKey: g.svgKey, msg: g.msg, at: g.at, pick: g.pick, spec: g.spec},
    statusText: genStatusText(g),
    title: [d.project.code, d.project.name].filter(Boolean).join(' · '),
    template: g.template,
    elements: g.counts?.elements,
    positions: g.counts?.positions,
    bad: g.checks.filter(c => !c.ok).length,
    format: g.format,
  };
}
function pushScheme(p) {
  if (!schemeWin) return;
  p = p || schemePayload();
  if (TAURI?.event) TAURI.event.emitTo('scheme', 'scheme:update', p).catch(() => {});
  else schemeCh.postMessage({type: 'update', payload: p});
}
function schemeOpened() {
  if (!schemeWin) {
    schemeWin = true;
    renderChrome();
  }
  pushScheme();
}
function schemeClosed() {
  if (!schemeWin) return;
  schemeWin = false;
  renderChrome();
  requestAnimationFrame(drawPane);
}
async function openSchemeWindow() {
  if (!TAURI?.webviewWindow) {
    window.open('scheme.html', 'itp-scheme', 'width=1200,height=800');
    return;
  }
  const W = TAURI.webviewWindow.WebviewWindow;
  const w = await W.getByLabel('scheme');
  if (w) {
    await w.unminimize();
    await w.setFocus();
    return;
  }
  const nw = new W('scheme', {
    url: 'scheme.html',
    title: 'Схема — ИТП-Конструктор',
    width: 1280,
    height: 820,
    minWidth: 600,
    minHeight: 400,
    center: true,
  });
  nw.once('tauri://error', e => toast('Окно схемы не открылось: ' + (e.payload || ''), 6000));
}
if (TAURI?.event) {
  TAURI.event.listen('scheme:hello', schemeOpened);
  TAURI.event.listen('scheme:bye', schemeClosed);
} else {
  schemeCh.onmessage = e => {
    if (e.data.type === 'hello') schemeOpened();
    if (e.data.type === 'bye') schemeClosed();
  };
}
