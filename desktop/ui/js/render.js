/* Отрисовка меню и страницы. */
'use strict';
/* ---------- отрисовка ---------- */
function renderChrome() {
  const r = checks(),
    c = cnt(r),
    g = S.gen,
    d = D(),
    cn = cnt(calcNotes());
  const rvN = rvOpen().length;
  const badge = {
    pick: g.state === 'ok' && g.questionnaires ? ['i', g.questionnaires] : null,
  };
  const fi = (S.fi = fieldIssues()),
    stepErr = k =>
      Object.keys(fi).some(
        p =>
          fi[p].some(x => x[0] === 'e') &&
          (k === 'circuits' ? p.startsWith('circuits.') : k === 'gvs' ? p.startsWith('gvs.') : /^(project|tu)\./.test(p)),
      );
  const done = {
    object: stepProgress('object') === 1 && !stepErr('object'),
    circuits: stepProgress('circuits') === 1 && !stepErr('circuits'),
    gvs: stepProgress('gvs') === 1 && !stepErr('gvs'),
    scheme: g.state === 'ok',
    calc: g.state === 'ok' && !cn.w,
    pick: stepProgress('pick') === 1,
    docs: !!S.exportRes || !!S.relRes,
  };
  const rd = readiness(),
    rdE = rd.filter(x => x[0] === 'e').length;
  if (rdE) badge.docs = ['e', rdE];
  badge.verify = vfBadge();
  done.verify = g.state === 'ok' && !!S.vf && !badge.verify;
  badge.eqdocs = dcBadge();
  done.eqdocs = g.state === 'ok' && !!S.dc?.groups.length && !badge.eqdocs;
  done.room = !!d.room;
  done.pipes = !!g.pipes?.rows?.length && g.pipes.rows.every(x => x.len !== null);
  let n = 0;
  const link = ([k, t]) => {
    if (k === 'home')
      return `<a href="#home" class="${k === S.step ? 'on' : ''}"><span class="d hm" aria-hidden="true">⌂</span><span>${t}</span></a>`;
    n++;
    const b = badge[k];
    return `<a href="#${k}" class="${k === S.step ? 'on' : ''}"${k === 'pick' && b ? ' title="Нужны опросные листы"' : ''}>${ring(n, stepProgress(k), done[k])}<span>${t}</span>${b ? `<span class="b ${b[0]}">${b[1]}</span>` : ''}</a>`;
  };
  const stages = [];
  for (const x of STEPS)
    if (x[0] === 'g') stages.push([x[1], []]);
    else if (stages.length) stages.at(-1)[1].push(x);
  const cur =
    stages.find(([, L]) => L.some(x => x[0] === S.step)) || stages.find(([, L]) => L.some(x => x[0] in done && !done[x[0]])) || stages[0];
  $('#nav').innerHTML =
    link(STEPS[0]) +
    stages
      .map(st => {
        const [t, L] = st,
          open = S.nav[t] ?? st === cur,
          html = L.map(link).join('');
        if (L.length === 1) return `<div class="stg one">${html}</div>`;
        const m = L.filter(x => x[0] in done),
          ok = m.filter(x => done[x[0]]).length,
          bs = L.map(x => badge[x[0]]).filter(Boolean);
        const lv = ['e', 'w', 'i'].find(l => bs.some(b => b[0] === l)),
          sum = bs.filter(b => b[0] === lv).reduce((a, b) => a + b[1], 0);
        return `<details class="stg" data-stg="${t}"${open ? ' open' : ''}><summary title="Готово шагов: ${ok} из ${m.length}${m.length < L.length ? '. «Режимы» — справочный шаг, в счёт не входит' : ''}"><span>${t}</span>${lv ? `<span class="b ${lv}">${sum}</span>` : ''}<small>${ok}/${m.length}</small><i><u style="width:${((ok / m.length) * 100).toFixed(0)}%"></u></i></summary>${html}</details>`;
      })
      .join('');
  $('#hRv').hidden = !rvN;
  $('#hRv').textContent = `Замечания ГИП: ${rvN}`;
  $('#bUndo').disabled = !S.undo.length || approved();
  $('#bRedo').disabled = !S.redo.length || approved();
  const st = {draft: ['draft', 'черновик'], rev: ['rev', 'на проверке'], ok: ['ok', 'утверждена']}[d.status];
  const fname = S.path ? S.path.split(/[\\/]/).pop() : 'Новый проект';
  $('#hProj').textContent = `${d.project.code || 'без шифра'} · ${d.project.name || ''}${d.project.addr ? ', ' + d.project.addr : ''}`;
  $('#hSub').textContent = `Версия ${d.ver} · ${st[1]} · ${fname}`;
  $('#hSub').classList.toggle('dirty', S.dirty);
  document.title = `${S.dirty ? '• ' : ''}${fname} — ИТП-Конструктор`;
  const gip = S.role === 'gip';
  $('#bSend').textContent = gip
    ? approved()
      ? `Создать версию ${d.ver + 1}`
      : 'Утвердить версию'
    : d.status === 'rev'
      ? 'Отправлено ГИПу'
      : 'На проверку ГИПу';
  $('#bSend').disabled = gip ? !approved() && (c.e > 0 || g.state !== 'ok' || rvN > 0) : d.status !== 'draft';
  $('#bSend').title = gip && !approved() && rvN ? `Не приняты замечания: ${rvN}` : '';
  // режим окна: если схема открыта в отдельном окне, здесь только данные
  const mode = schemeWin ? 'data' : S.mode;
  $('#work').className =
    'work ' + {split: 'split', data: 'data-only', scheme: 'scheme-only'}[mode] + (mode === 'split' && orient() === 'right' ? ' right' : '');
  applySplit(mode);
  document.querySelectorAll('#modes button').forEach(b => {
    b.classList.toggle('on', b.dataset.mode === mode);
    b.disabled = schemeWin && b.dataset.mode !== 'data';
  });
  $('#modes').title = schemeWin ? 'Схема открыта в отдельном окне' : '';
  drawNums();
  drawStepBar();
  $('#foot').innerHTML =
    `${chgBtn()}<span>Модуль схемы: <b>${g.state === 'ok' ? `готов · ${fmt(g.ms / 1000, 1)} с` : g.state === 'error' ? 'ошибка' : g.state === 'msg' ? 'нет шаблона' : 'запуск'}</b></span><span>Библиотека УГО: <b>ITP_UGO ${esc(S.libVersion || '—')}</b></span><span>Формат: <b>${esc(g.format || '—')}</b></span><span>Файл: <b>${esc(S.path || 'не сохранён')}</b></span><span>Программа: <b>${esc(S.appVersion || '—')}</b></span>
    <span class="uictl"><button data-ui="compact" title="Плотность строк">${UI.compact ? 'Компактно' : 'Удобно'}</button><button data-ui="-" title="Мельче (Ctrl −)">−</button><b>${Math.round(UI.zoom * 100)} %</b><button data-ui="+" title="Крупнее (Ctrl +)">+</button></span>`;
}
/** Пояснение шага — под «?» у заголовка: нужно один раз, а место занимает всегда. */
function foldHelp(pg) {
  for (const p of pg.querySelectorAll('.ph>div>p:not(.keep)')) {
    const h = p.previousElementSibling,
      b = document.createElement('button');
    if (!h) continue;
    const set = on => {
      p.hidden = !on;
      b.setAttribute('aria-expanded', String(on));
    };
    Object.assign(b, {
      className: 'hq',
      type: 'button',
      textContent: '?',
      title: p.textContent.trim(),
      onclick: () => {
        S.help[S.step] = p.hidden;
        set(p.hidden);
      },
    });
    b.setAttribute('aria-label', 'Пояснение к шагу');
    h.append(b);
    set(!!S.help[S.step]);
  }
}
function renderPage() {
  const pg = $('#page'),
    act = document.activeElement,
    fk = pg.contains(act) ? focusKey(act) : null,
    caret = fk && act.matches('input:not([type=checkbox]),textarea') ? [act.selectionStart, act.selectionEnd] : null;
  S.fi = fieldIssues();
  pg.innerHTML =
    (approved()
      ? `<div class="banner o"><b>Версия ${D().ver} утверждена${D().approvedBy ? ' · ' + esc(D().approvedBy) : ''}</b><span>Данные заблокированы. Изменения — через новую версию.</span></div>`
      : '') + P[S.step]();
  if (approved())
    pg.querySelectorAll('input:not([data-free]),select:not([data-free]),textarea').forEach(e => {
      e.disabled = true;
    });
  foldHelp(pg);
  bindPage();
  if (fk) {
    const e = pg.querySelector(fk);
    e?.focus({preventScroll: true});
    if (caret && e?.setSelectionRange) e.setSelectionRange(...caret);
  }
  if (S.step === 'verify' && S.hlRv) {
    pg.querySelector(`[data-rvgo="${S.hlRv}"]`)?.closest('.chk')?.classList.add('flash');
    S.hlRv = null;
  }
}
function render() {
  renderChrome();
  renderPage();
  requestAnimationFrame(drawPane);
}

function setPath(path, val) {
  const ks = path.split('.');
  let o = D();
  for (const k of ks.slice(0, -1)) o = o[k];
  o[ks.at(-1)] = val;
}
const toNum = (v, unit = '') => parseQty(v, unit);
/** Текст поля без переводов строк: в основной надписи и на схеме строка одна. */
const oneLine = e => (e.matches('textarea') ? e.value.replace(/\s*\n\s*/g, ' ').trim() : e.value);
const OPTIONAL = new Set(['gvs.hcwMax', 'uute.boundaryM']); // поле можно очистить: значение не задано
function bad(e) {
  e.classList.add('inv');
  toast(`Не понял значение «${e.value}». Можно число, выражение (2×180+40) или число с единицей (7 кгс/см²).`, 5000);
  e.value = e._orig ?? '';
  setTimeout(() => e.classList.remove('inv'), 1500);
}
function markCircuitRow() {
  $('#page')
    .querySelectorAll('tr[data-circ]')
    .forEach(t => t.classList.toggle('on', t.dataset.circ === S.circuit));
}
function bindPage() {
  const pg = $('#page');
  pg.querySelectorAll('[data-p]').forEach(e => {
    e.onchange = () => {
      const v = toNum(e.value, unitOf(e));
      if (v === null && !e.value.trim() && OPTIONAL.has(e.dataset.p)) {
        setPath(e.dataset.p, null);
        touch();
        return;
      }
      if (v === null) {
        bad(e);
        return;
      }
      setPath(e.dataset.p, v);
      e.value = plain(v);
      touch(true);
    };
  });
  pg.querySelectorAll('[data-s]').forEach(e => {
    e.onchange = () => {
      setPath(e.dataset.s, oneLine(e));
      touch(e.dataset.s.startsWith('gvs.'));
    };
  });
  pg.querySelectorAll('[data-b]').forEach(e => {
    e.onchange = () => {
      setPath(e.dataset.b, !!e.value);
      touch(e.dataset.b === 'gvs.on');
    };
  });
  pg.querySelectorAll('[data-n]').forEach(e => {
    e.onchange = () => {
      setPath(e.dataset.n, +e.value);
      touch(true);
    };
  });
  pg.querySelectorAll('[data-pp]').forEach(e => {
    e.onchange = () => {
      const [k, i] = e.dataset.pp.split('.'),
        v = toNum(e.value, punit);
      if (v === null) {
        bad(e);
        return;
      }
      D().tu[k][+i] = v / PK[punit];
      touch(true);
    };
  });
  pg.querySelectorAll('[data-pq]').forEach(e => {
    e.onchange = () => {
      const v = toNum(e.value, punit);
      if (v === null) {
        bad(e);
        return;
      }
      D().tu[e.dataset.pq] = v / PK[punit];
      touch(true);
    };
  });
  pg.querySelectorAll('[data-tb]').forEach(e => {
    e.onchange = () => {
      const [i, j] = e.dataset.tb.split('.'),
        v = toNum(e.value, '°C');
      if (v === null) {
        bad(e);
        return;
      }
      D().tu.table[+i][+j] = v;
      touch();
    };
  });
  pg.querySelectorAll('[data-c]').forEach(e => {
    e.onchange = () => {
      const [i, k] = e.dataset.c.split('.'),
        c = D().circuits[+i];
      if (k === 'pa' && !e.value.trim()) c.pa = null;
      else if (k in COLU) {
        const v = toNum(e.value, unitOf(e));
        if (v === null) {
          bad(e);
          return;
        }
        c[k] = v;
      } else c[k] = oneLine(e);
      touch(true);
    };
  });
  for (const [p, iss] of Object.entries(S.fi)) {
    const m = /^circuits\.(\d+)\.(\w+)$/.exec(p);
    const el = m && pg.querySelector(`[data-c="${m[1]}.${m[2]}"]`);
    if (el) {
      el.classList.add(iss.some(x => x[0] === 'e') ? 'ie' : 'iw');
      el.title = iss.map(x => x[1]).join('\n');
    }
  }
  pg.querySelectorAll('[data-eq]').forEach(e => {
    e.onchange = () => {
      const [code, k0] = e.dataset.eq.split('|'),
        r = rowByKey(k0);
      if (!r) return;
      const v = eqValue(code, e.value);
      if (v === null) {
        bad(e);
        return;
      }
      setEquipment(r.keys, code, v);
      S.pickOpen = k0;
      touch(true, `Подбор поз. ${r.pos}`);
    };
  });
  pg.querySelectorAll('tr[data-pk]').forEach(tr => {
    tr.onclick = () => {
      const k = tr.dataset.pk;
      S.pickOpen = S.pickOpen && rowByKey(k)?.keys.includes(S.pickOpen) ? null : k;
      renderPage();
      if (S.pickOpen) {
        $('#page').querySelector('tr.pe')?.scrollIntoView({block: 'nearest', behavior: 'smooth'});
        selectPos(rowByKey(k)?.pos);
      }
    };
  });
  pg.querySelectorAll('[data-pkf]').forEach(b => {
    b.onclick = () => {
      S.pickFilter = b.dataset.pkf;
      renderPage();
    };
  });
  pg.querySelectorAll('[data-pkshow]').forEach(b => {
    b.onclick = () => selectPos(b.dataset.pkshow);
  });
  pg.querySelectorAll('[data-pkclr]').forEach(b => {
    b.onclick = () => {
      const r = rowByKey(b.dataset.pkclr);
      if (!r) return;
      for (const k of r.keys) delete D().equipment[k];
      touch(true, `Подбор поз. ${r.pos} очищен`);
    };
  });
  pg.querySelectorAll('[data-ans]').forEach(b => {
    b.onclick = importAnswers;
  });
  const ol2 = $('#bOl2');
  if (ol2) ol2.onclick = doQuestionnaires;
  pg.querySelectorAll('[data-gof]').forEach(b => {
    b.onclick = () => goPath(b.dataset.gof);
  });
  pg.querySelectorAll('[data-rvf]').forEach(b => {
    b.onclick = () => {
      const f = b.closest('.f');
      addReview({
        type: 'field',
        path: b.dataset.rvf,
        label: `Поле: ${f.querySelector('label').firstChild.textContent.trim()} · ${STEP_NAME[S.step]}`,
      });
    };
  });
  pg.querySelectorAll('[data-rvs]').forEach(b => {
    b.onclick = () => {
      const [id, st] = b.dataset.rvs.split(':');
      setReview(id, st);
    };
  });
  pg.querySelectorAll('[data-rvgo]').forEach(b => {
    b.onclick = () => {
      const r = D().review.find(x => x.id === b.dataset.rvgo);
      if (r) goReview(r);
    };
  });
  pg.querySelectorAll('[data-cmpok]').forEach(b => {
    b.onclick = () => {
      const v = S.cmp.vs[+b.dataset.cmpok];
      v.accept();
      S.cmp = null;
      touch(true, `Принят вариант: ${v.label}`);
    };
  });
  const cb = $('#bCmp');
  if (cb) cb.onclick = runCompare;
  const cw = $('#cmpWhat');
  if (cw)
    cw.onchange = () => {
      S.cmp = null;
      renderPage();
    };
  pg.querySelectorAll('tr[data-circ]').forEach(tr => {
    tr.onclick = e => {
      if (e.target.closest('input,select,textarea,button')) return;
      S.circuit = tr.dataset.circ;
      markCircuitRow();
      overlays();
      focusModule(S.circuit);
    };
  });
  pg.querySelectorAll('[data-cmore]').forEach(e => {
    e.onclick = () => circMenu(+e.dataset.cmore, e);
  });
  pg.querySelectorAll('[data-cview]').forEach(e => {
    e.onclick = () => {
      UI.circ = e.dataset.cview;
      saveUi();
      renderPage();
    };
  });
  bindAsks(pg);
  bindPickBar(pg);
  bindDocView(pg);
  if (S.step === 'calc' && S.wi) bindWi(pg);
  bindPage08(pg);
  const add = $('#addC');
  if (add)
    add.onclick = () => {
      const ids = new Set(D().circuits.map(c => c.id));
      let k = 1;
      while (ids.has('C' + k)) k++;
      D().circuits.push({
        id: 'C' + k,
        type: 'Вентиляция',
        name: 'Вентиляция',
        pipes: `Т1${k}/Т2${k}`,
        q: 100,
        t1: 80,
        t2: 60,
        conn: 'авто',
        dp: 20,
        h: 10,
        v: 500,
        pa: 0.6,
        hx: '1×100 %',
        pump: '1 раб. + 1 рез.',
      });
      touch(true);
    };
  const pu = $('#punit');
  if (pu)
    pu.onchange = e => {
      punit = e.target.value;
      renderPage();
    };
  bindCalc(pg);
  bindDocs(pg);
  pg.querySelectorAll('[data-reg]').forEach(b => {
    b.onclick = () => {
      S.regime = b.dataset.reg;
      $('#drawer').classList.remove('open');
      renderPage();
    };
  });
  pg.querySelectorAll('[data-ov]').forEach(b => {
    b.onclick = () => {
      S.editDec = b.dataset.ov;
      renderPage();
    };
  });
  pg.querySelectorAll('[data-ovx]').forEach(b => {
    b.onclick = () => {
      S.editDec = null;
      renderPage();
    };
  });
  pg.querySelectorAll('[data-ovr]').forEach(b => {
    b.onclick = () => {
      delete D().dec[b.dataset.ovr];
      S.editDec = null;
      touch(true);
    };
  });
  pg.querySelectorAll('[data-ovs]').forEach(b => {
    b.onclick = () => {
      const c = $('#ovC').value.trim();
      if (!c) {
        $('#ovC').placeholder = 'Без комментария переопределение не сохраняется';
        $('#ovC').style.borderColor = 'var(--err)';
        $('#ovC').focus();
        return;
      }
      D().dec[b.dataset.ovs] = {v: $('#ovV').value, c, at: new Date().toLocaleString('ru-RU')};
      S.editDec = null;
      touch(true);
    };
  });
  pg.querySelectorAll('[data-win]').forEach(b => {
    b.onclick = openSchemeWindow;
  });
}
