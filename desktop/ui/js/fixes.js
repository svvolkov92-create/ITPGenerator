/* Варианты решения для проверок гидравлики: список, проверка пересчётом, применение. */
'use strict';
/* ---------- варианты решения ---------- */
const DN_ROW = [15, 20, 25, 32, 40, 50, 65, 80, 100, 125, 150, 200, 250, 300, 350, 400];
// результат проверки варианта: ключ — сборка схемы, замечание и номер варианта
const FIX = {at: 0, res: new Map(), busy: false};
const fixId = (c, i) => `${c.id}#${i}`;

function fixList(c) {
  if (c.level === 'o' || !c.fixes.length) return '';
  if (FIX.at !== S.gen.at) Object.assign(FIX, {at: S.gen.at, res: new Map()});
  return `<div class="fxs"><div class="fxh">Что можно сделать</div>${c.fixes
    .map((x, i) => {
      const id = fixId(c, i),
        has = Object.keys(x.patch).length > 0;
      return `<div class="fxr"><div><b>${esc(x.title)}</b><p>${esc(x.text)}</p>${has ? `<div data-fxres="${esc(id)}">${fixResult(FIX.res.get(id))}</div>` : ''}</div>
        ${has ? `<button class="btn sm" data-fxdo="${esc(id)}"${approved() ? ' disabled' : ''}>Применить</button>` : `<button class="btn sm" data-fxgo="${esc(x.go)}">${STEP_NAME[x.go] ? 'Открыть' : 'К полю'}</button>`}</div>`;
    })
    .join('')}</div>`;
}
function fixResult(r) {
  if (!r) return '<span class="sub">проверяется пересчётом…</span>';
  if (r.error) return `<span class="fxt bad">Схема с этой правкой не собирается: ${esc(r.error)}</span>`;
  const f = r.facts.length ? `<div class="sub">Изменится: ${esc(r.facts.join('; '))}.</div>` : '';
  return `${
    r.solved
      ? `<span class="fxt ok">Проверено пересчётом: замечание уходит${r.new.length ? '' : ', новых нет'}</span>`
      : `<span class="fxt bad">Одного этого мало: ${esc(r.left)}</span>`
  }${r.new.length ? `<div class="fxt bad">Появится: ${esc(r.new.join('; '))}</div>` : ''}${f}`;
}
/** Проверить все варианты по одному: между ними модуль свободен для правок инженера. */
async function fixRun() {
  if (FIX.busy) return;
  FIX.busy = true;
  try {
    for (;;) {
      if (S.step !== 'pipes' || hy().tab !== 'c' || S.gen.state !== 'ok' || genBusy || genTimer) return;
      const at = S.gen.at;
      let next = null;
      for (const c of S.gen.press?.checks || [])
        c.fixes.forEach((x, i) => {
          if (c.level !== 'o' && !next && Object.keys(x.patch).length && !FIX.res.has(fixId(c, i))) next = [c, x, fixId(c, i)];
        });
      if (!next) return;
      const [c, x, id] = next;
      let r;
      try {
        r = await call('try_fix', {model: toModel(), patch: x.patch, check: c.id});
      } catch (e) {
        r = {error: e.message};
      }
      if (S.gen.at !== at) continue; // пока считали, схему пересобрали
      FIX.res.set(id, r);
      const el = document.querySelector(`[data-fxres="${CSS.escape(id)}"]`);
      if (el) el.innerHTML = fixResult(r);
    }
  } finally {
    FIX.busy = false;
  }
}
/** Правка варианта — в данные проекта: имена полей модели отличаются от имён на экране. */
function fixApply(x) {
  const d = D(),
    p = x.patch;
  for (const k of p.clear || []) delete d.equipment[k];
  for (const [k, v] of Object.entries(p.equipment || {})) Object.assign((d.equipment[k] ||= {}), v);
  if (p.calc?.dp_hx_kpa) d.cfg.dpHx = p.calc.dp_hx_kpa;
  if (p.tech_conditions?.rdd_place) d.tu.rddPlace = p.tech_conditions.rdd_place;
  if (p.pipe_dn) Object.assign((d.pipeDn ||= {}), p.pipe_dn);
  touch(true, `Решение: ${x.title}`);
  toast(`Применено: ${x.title}. Вернуть — Ctrl+Z`, 5000);
}
function bindFixes(pg) {
  const find = id => {
    for (const c of S.gen.press?.checks || []) for (let i = 0; i < c.fixes.length; i++) if (fixId(c, i) === id) return c.fixes[i];
    return null;
  };
  pg.querySelectorAll('[data-fxdo]').forEach(b => {
    b.onclick = () => {
      const x = find(b.dataset.fxdo);
      if (x) fixApply(x);
    };
  });
  pg.querySelectorAll('[data-fxgo]').forEach(b => {
    b.onclick = () => (STEP_NAME[b.dataset.fxgo] ? go(b.dataset.fxgo) : goPath(b.dataset.fxgo));
  });
  fixRun();
}
