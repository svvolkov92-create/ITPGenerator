/* Связь с модулем схемы, данные проекта, модель для расчёта. */
'use strict';
const $ = s => document.querySelector(s);
const esc = SchemeView.esc;
const fmt = (x, d = 1) => (Number.isFinite(x) ? x.toLocaleString('ru-RU', {minimumFractionDigits: d, maximumFractionDigits: d}) : '—');
const TAURI = window.__TAURI__;
const STATUS = SchemeView.STATUS,
  chip = SchemeView.srcChip;

/* ---------- связь с модулем схемы ---------- */
let rid = 0;
async function call(cmd, args = {}) {
  const req = JSON.stringify({id: ++rid, cmd, args});
  let raw;
  if (TAURI) raw = await TAURI.core.invoke('engine', {req});
  else raw = await (await fetch('/rpc', {method: 'POST', body: req})).text(); // режим разработки в браузере
  const resp = JSON.parse(raw);
  if (!resp.ok) {
    const e = new Error(resp.error);
    e.kind = resp.kind;
    throw e;
  }
  return resp.result;
}

/* ---------- данные проекта ---------- */
/* вторая зона ГВС: повысительные насосы ХВС — в составе ИТП (подбираются) или в насосной водоснабжения (давление и расход — ИД) */
const Z2 = () => ({
  name: 'ГВС, 2-я зона',
  qmax: 180,
  qavg: 70,
  circ: 14,
  hreq: 62,
  pipes: 'Т3.2/Т4.2/В1.2',
  booster: 'itp',
  bstPump: '1 раб. + 1 рез.',
  circPump: '1 раб. + 1 рез.',
  extP: 0.7,
  extG: 3.5,
});
const CFG = () => ({
  k: 5000,
  z: 20,
  dmin: 5,
  auth: 0.5,
  pmarg: 10,
  dpHx: 20,
  dpItp: 15,
  tol: 5,
  v: 1.2,
  dpValve: 25,
  tGvsRet: 30,
  portV: 3,
  cavZ: 0.5,
  metV: 10,
  metD: 150,
  fillH: 5,
  ke: 0.5,
  pipeRes: 5,
  isoL: 0.045,
  isoK: 0.96,
});
const EXAMPLE = () => ({
  ver: 1,
  status: 'draft',
  approvedBy: '',
  project: {
    code: '00.00.00-ИТП',
    name: 'Жилой дом со встроенными помещениями',
    addr: 'г. Хабаровск',
    city: 'Хабаровск',
    tout: -29,
    stage: 'Р',
    customer: '',
    tso: 'АО «ДГК»',
    tuNo: 'ТУ-1234 от 02.12.2026',
  },
  tu: {
    p1: [0.7, 0.65, 0.75],
    p2: [0.35, 0.3, 0.4],
    pst: 0.45,
    tau1: 130,
    tau2: 70,
    cut: 110,
    brk: 70,
    brkT: 8,
    table: [
      [-29, 110, 59],
      [0, 82, 46],
      [8, 70, 41],
    ],
    sumTau1: 70,
    sumP1: 0.6,
    sumP2: 0.4,
    reqHeat: 'independent',
    reqGvs: '',
    qHeat: 610,
    qGvs: 380,
    meter: 'электромагнитные, класс 1',
    rdd: true,
    rddPlace: 'return',
  },
  uute: {contract: '', boundary: '', boundaryM: null, tIn: 20, tCold: 0, remote: ''},
  circuits: [
    {
      id: 'C1',
      type: 'Отопление',
      name: 'Отопление жилой части',
      pipes: 'Т11/Т21',
      q: 450,
      t1: 80,
      t2: 60,
      conn: 'авто',
      dp: 25,
      h: 48,
      v: 4500,
      pa: 1.0,
      hx: '2×100 %',
      pump: '1 раб. + 1 рез.',
    },
    {
      id: 'C2',
      type: 'Отопление',
      name: 'Отопление встроенных помещений',
      pipes: 'Т12/Т22',
      q: 120,
      t1: 80,
      t2: 60,
      conn: 'авто',
      dp: 20,
      h: 6,
      v: 900,
      pa: 0.6,
      hx: '1×100 %',
      pump: '1 раб. + 1 рез.',
    },
  ],
  gvs: {
    on: true,
    qmax: 380,
    qavg: 140,
    th: 65,
    tcw: 5,
    tcs: 15,
    circ: 30,
    inclCirc: '1',
    hcw: 35,
    hcwMax: 45,
    hreq: 28,
    dpCirc: null,
    zones: 1,
    dis: '1',
    circPump: '1 раб. + 1 рез.',
    z2: Z2(),
  },
  cfg: CFG(),
  dec: {},
  equipmentDefaults: {
    ITP_KRAN_SHAR: {PN: '16'},
    ITP_ZADVIZHKA: {PN: '16'},
    ITP_FILTR: {PN: '16'},
    ITP_GRYAZEVIK: {PN: '16'},
    ITP_KLAPAN_OBR: {PN: '16'},
    ITP_VSTAVKA: {PN: '16'},
    ITP_KLAPAN_REG_M: {PN: '16'},
    ITP_KLAPAN_EM: {PN: '16'},
  },
  equipment: {},
  meters: [], // расходомеры по паспортам: {dn, gmin, gmax, name}
  checked: {}, // отметки «проверено»: параметр → значение, при котором она поставлена
  shifts: {}, // ручная правка положения на схеме, мм
  edits: [], // арматура, правленная на схеме: {op, at, side, kind, id}
  pipeDn: {}, // DN участков, выбранные вручную
  pipeLen: {}, // длины участков труб, заданные вручную, м: имя участка → длина
  room: null, // помещение ИТП: размеры, двери, ввод, препятствия, правка расстановки
  ownReg: [], // свои проверочные режимы: {name, tn, tau1, p1, p2, off}
  revisions: [], // изменения после выпуска: облака на схеме и графы основной надписи
  tasks: {}, // выданные задания смежникам: раздел → {no, at, rows}
  sheet: {
    format: 'авто',
    rows: 'auto',
    album: true,
    signals: 'numbers',
    crossings: 'gap',
    reducers: 'show',
    org: 'ООО ПМ «Тандем»',
    dev: '',
    chk: '',
    nk: '',
    gip: '',
  },
  review: [], // замечания ГИП: к полю или элементу схемы, статусы open / fixed / accepted
  log: [], // журнал правок версии
  asks: [], // вопросы смежникам: пути полей, ещё не заполненных
  agreed: {}, // возврат в сеть выше графика, согласованный с ТСО: контур → {max, doc}
  versions: [], // утверждённые версии: данные на момент утверждения — для сравнения
});
const ROWS = {auto: 'Авто по формату', compact: 'Компактная', 1: 'В один ряд', 2: 'В два ряда (ГВС снизу)'};
// оформление линий схемы: ключ модели → заголовок и варианты
const LINE_STYLES = {
  signals: ['Линии автоматики', {numbers: 'С разрывом, по номерам (ГОСТ 21.408)', lines: 'Сплошные до щита'}],
  crossings: ['Пересечения труб', {gap: 'Разрыв', arc: 'Дуга', cross: 'Крест, без изменений'}],
  reducers: ['Переходы диаметров', {show: 'Показывать', hide: 'Не показывать'}],
};
const lineStyle = (k, sh = D().sheet) => (LINE_STYLES[k][1][sh[k]] ? sh[k] : Object.keys(LINE_STYLES[k][1])[0]);
const rowsKey = r => (r === 3 ? 'compact' : String(r || 1)); // раскладка собранного листа → ключ ROWS
const rowsName = r => ({compact: 'компактная раскладка', 1: 'в один ряд', 2: 'в два ряда'})[rowsKey(r)];
const FORMATS = ['авто', 'А3', 'А2', 'А1', 'А0', 'А3×3', 'А3×4', 'А2×3', 'А2×4', 'А1×3'];
/* у каждого шага свой режим окна по умолчанию; выбор инженера запоминается для шага */
const MODE_DEF = {
  home: 'data',
  object: 'split',
  circuits: 'split',
  gvs: 'split',
  verify: 'data',
  scheme: 'split',
  calc: 'split',
  regimes: 'data',
  pick: 'split',
  room: 'data',
  pipes: 'split',
  docs: 'data',
  eqdocs: 'data',
};

const S = {
  d: EXAMPLE(),
  step: 'object',
  role: 'eng',
  regime: 'P1',
  path: null,
  dirty: false,
  editDec: null,
  mode: 'split',
  modeBy: {},
  zoom: 1,
  circuit: null,
  gen: {
    state: 'start',
    svg: '',
    msg: '',
    ms: 0,
    at: 0,
    checks: [],
    checksOk: true,
    spec: [],
    template: '',
    warnings: [],
    questionnaires: 0,
  },
  exportRes: null,
  olRes: null,
  pickFilter: 'all',
  pickOpen: null,
  statusMap: false,
  modOn: null,
  flash: null,
  cmp: null,
  undo: [],
  redo: [],
  moments: [],
  cur: null,
  prevGen: null,
  fi: {},
  hidden: [],
  spot: false,
  hx: null,
  hxRes: null,
  catM: null,
  relRes: null,
  repRes: null,
  chg: null,
  nav: {},
  help: {},
  relSel: null,
};
const D = () => S.d;
const approved = () => D().status === 'ok';

const STEPS = [
  ['home', 'Проект'],
  ['g', 'Исходные данные'],
  ['object', 'Объект и ТУ'],
  ['circuits', 'Контуры'],
  ['gvs', 'ГВС и ХВС'],
  ['g', 'Решения и расчёт'],
  ['scheme', 'Схема'],
  ['calc', 'Расчёт'],
  ['regimes', 'Режимы'],
  ['pick', 'Подбор'],
  ['room', 'Помещение'],
  ['pipes', 'Гидравлика'],
  ['eqdocs', 'Документы'],
  ['g', 'Проверка и выпуск'],
  ['verify', 'Проверки'],
  ['docs', 'Выпуск'],
];

/* ---------- модель для модуля схемы ---------- */
const MAP = {
  type: {Отопление: 'heating', Вентиляция: 'ventilation', 'Тёплые полы': 'floor', Прочее: 'other'},
  conn: {авто: 'auto', независимое: 'independent', 'насос смешения': 'dependent', прямое: 'direct'},
  hx: {'1×100 %': '1x100', '2×50 %': '2x50', '2×100 %': '2x100'},
  pump: {'1 раб. + 1 рез.': '1+1', сдвоенный: 'twin', '1 раб.': '1'},
};
const HOLD_MAX = 45; // м, как TANK_MAX_M в модуле схемы
const HOLD = {tank: 'Мембранный бак', unit: 'Установка поддержания давления'};
function decisions() {
  const d = D(),
    sumQ = d.circuits.reduce((a, c) => a + c.q, 0) || 1,
    rho = gvsQ() / sumQ;
  const gvsAuto = d.tu.reqGvs
    ? d.tu.reqGvs === 'M21'
      ? 'Двухступенчатая смешанная (M21)'
      : 'Одноступенчатая (M20)'
    : rho >= 0.2 && rho <= 1
      ? 'Двухступенчатая смешанная (M21)'
      : 'Одноступенчатая (M20)';
  const list = [
    {
      k: 'scheme.heating',
      r: 'R-TU-01',
      n: 'Схема присоединения отопления',
      cond: `tu.required_scheme.heating = «${d.tu.reqHeat === 'independent' ? 'независимая' : d.tu.reqHeat === 'dependent' ? 'зависимая' : 'не задана'}»`,
      res: d.tu.reqHeat === 'dependent' ? 'Зависимая, насос смешения (M11)' : 'Независимая (M10) для всех контуров',
      b: d.tu.reqHeat ? 'Требование ТУ' : 'Правило норм, пункт — указывает заказчик',
      src: d.tu.reqHeat ? 'tu' : 'ref',
      why: d.tu.reqHeat
        ? `Так требуют технические условия: присоединение ${d.tu.reqHeat === 'independent' ? 'независимое, через теплообменник' : 'зависимое, без теплообменника'}.`
        : 'В технических условиях схема не указана. Взята независимая: давление тепловой сети не попадает в систему здания.',
      alt: `Другая схема — если изменится требование ТУ (шаг «Объект и ТУ») или присоединение в самом контуре.`,
      opts: ['Независимая (M10) для всех контуров', 'Зависимая, насос смешения (M11)', 'Зависимая, прямое присоединение (M12)'],
    },
    {
      k: 'scheme.gvs',
      r: d.tu.reqGvs ? 'R-TU-02' : 'R-GVS-01',
      n: 'Схема ГВС',
      cond: d.tu.reqGvs
        ? 'Схема ГВС задана в ТУ'
        : `ρ = Qгвс.макс / Qот = ${fmt(gvsQ(), 0)} / ${fmt(sumQ, 0)} = ${fmt(rho, 2)}; рекомендуемый диапазон M21: 0,20…1,00`,
      res: gvsAuto,
      b: d.tu.reqGvs ? 'Требование ТУ' : 'СП 41-101-95 (справочно), пункт — указывает заказчик',
      src: d.tu.reqGvs ? 'tu' : 'calc',
      why: d.tu.reqGvs
        ? 'Схема ГВС указана в технических условиях.'
        : `Нагрузка ГВС — ${fmt(rho * 100, 0)} % от отопления. ${gvsAuto.includes('M21') ? 'При доле от 20 до 100 % холодную воду выгодно подогреть обратной водой отопления — это первая ступень.' : 'Две ступени оправданы при доле от 20 до 100 %.'}`,
      alt: `${gvsAuto.includes('M21') ? 'Одноступенчатая — при доле меньше 20 % или больше 100 %' : 'Двухступенчатая — при доле от 20 до 100 %'}, либо если схему задаст ТСО.`,
      opts: ['Двухступенчатая смешанная (M21)', 'Одноступенчатая (M20)'],
    },
    {
      k: 'redund',
      r: 'R-RES-01',
      n: 'Резерв теплообменников и насосов',
      cond: d.circuits.map(c => `${c.id}: ТО ${c.hx}, насосы ${c.pump}`).join('; '),
      res: 'По настройкам контуров',
      b: 'Настройки контура',
      src: 'in',
      why: `${d.circuits.map(c => `${c.id}: теплообменники ${c.hx}, насосы ${c.pump}`).join('; ')}`,
      alt: 'Меняется в каждом контуре: шаг «Контуры», вид «Оборудование».',
      go: 'circuits',
      opts: null,
    },
  ];
  for (const c of d.circuits) {
    const heat = d.dec['scheme.heating']?.v || list[0].res; // не connOf: она сама спрашивает решения
    if (c.conn === 'авто' ? !heat.includes('M10') : MAP.conn[c.conn] !== 'independent') continue;
    const h = c.h || 0;
    list.push({
      k: `hold.${c.id}`,
      r: 'R-HOLD-01',
      n: `Чем держать давление, ${c.id}`,
      cond: `Верхняя точка на ${fmt(h, 0)} м; мембранные баки — до ${HOLD_MAX} м`,
      res: h > HOLD_MAX ? HOLD.unit : HOLD.tank,
      b: 'СП 510.1325800.2022, п. 8.6.1',
      src: 'ref',
      why: `Верхняя точка системы — ${fmt(h, 0)} м над ИТП; мембранные баки применяют до ${HOLD_MAX} м.`,
      alt: h > HOLD_MAX ? `Мембранный бак — при отметке до ${HOLD_MAX} м.` : `Установка — при отметке выше ${HOLD_MAX} м.`,
      opts: Object.values(HOLD),
    });
  }
  return hasGvs() ? list : list.filter(x => x.k !== 'scheme.gvs');
}
const decided = k => {
  const x = decisions().find(z => z.k === k);
  return D().dec[k]?.v || x.res;
};
/** Присоединение контура: своё или, при «авто», по решению о схеме отопления. */
function connOf(c) {
  if (c.conn !== 'авто') return MAP.conn[c.conn] || 'independent';
  const v = decided('scheme.heating');
  return v.includes('M11') ? 'dependent' : v.includes('M12') ? 'direct' : 'independent';
}
function templateId() {
  if (!hasGvs()) return 'IND_HEAT';
  return decided('scheme.gvs').includes('M21') ? 'IND_GVS2M' : 'IND_GVS1';
}
function toModel() {
  const d = D(),
    cf = d.cfg;
  return {
    project: {
      code: d.project.code || 'без шифра',
      object: d.project.name || 'объект',
      city: d.project.city,
      stage: d.project.stage,
      address: d.project.addr,
      tu_no: d.project.tuNo || '',
      tso: d.project.tso || '',
      organization: d.sheet.org || '',
      signatures: {'Разраб.': d.sheet.dev, 'Пров.': d.sheet.chk, 'Н.контр.': d.sheet.nk, ГИП: d.sheet.gip},
    },
    version: `версия ${d.ver}`,
    tech_conditions: {
      network_curve: {
        t_out_design: d.project.tout,
        tau1: d.tu.tau1,
        tau2: d.tu.tau2,
        cutoff: d.tu.cut,
        break_point: d.tu.brk,
        break_t_out: d.tu.brkT,
        table: d.tu.table,
      },
      required_scheme: {heating: d.tu.reqHeat || null, gvs: (hasGvs() && d.tu.reqGvs) || null},
      rdd: !!d.tu.rdd,
      p1: d.tu.p1[0],
      p2: d.tu.p2[0],
      pst: d.tu.pst,
      p1_min: d.tu.p1[1],
      p1_max: d.tu.p1[2],
      p2_min: d.tu.p2[1],
      p2_max: d.tu.p2[2],
      rdd_place: d.tu.rddPlace || 'return',
      tau1_summer: d.tu.sumTau1 || null,
      p1_summer: d.tu.sumP1 || null,
      p2_summer: d.tu.sumP2 || null,
    },
    circuits: d.circuits.map(c => ({
      id: c.id,
      type: MAP.type[c.type],
      name: c.name,
      pipes: String(c.pipes)
        .split('/')
        .map(s => s.trim()),
      q_kw: c.q,
      t_supply: c.t1,
      t_return: c.t2,
      connection: connOf(c),
      hx_redundancy: MAP.hx[c.hx],
      pump_redundancy: MAP.pump[c.pump],
      dp_system_kpa: c.dp,
      h_top_m: c.h,
      volume_l: c.v,
      p_allow_mpa: c.pa || null,
      hold: Object.keys(HOLD).find(k => HOLD[k] === d.dec[`hold.${c.id}`]?.v) || 'auto',
      return_max: d.agreed?.[c.id]?.max ?? null,
      return_doc: d.agreed?.[c.id]?.doc || '',
    })),
    gvs: !hasGvs()
      ? null
      : {
          q_max_kw: d.gvs.qmax,
          q_avg_kw: d.gvs.qavg,
          t_hot: d.gvs.th,
          t_cold_winter: d.gvs.tcw,
          t_cold_summer: d.gvs.tcs,
          circ_pump_redundancy: MAP.pump[d.gvs.circPump],
          q_circ_kw: d.gvs.circ,
          q_includes_circ: !!d.gvs.inclCirc,
          h_cold_m: d.gvs.hcw,
          h_cold_max_m: d.gvs.hcwMax || null,
          h_required_m: d.gvs.hreq,
          dp_circ_kpa: d.gvs.dpCirc ?? null,
          zone2: d.gvs.zones === 2 ? zone2Model(d.gvs.z2) : null,
        },
    scheme: {
      template: templateId(),
      sheet_format: d.sheet.format === 'авто' ? 'auto' : d.sheet.format,
      rows: d.sheet.rows || 'auto',
      signals: lineStyle('signals', d.sheet),
      crossings: lineStyle('crossings', d.sheet),
      reducers: lineStyle('reducers', d.sheet),
      album: d.sheet.album !== false,
      shifts: d.shifts || {},
      edits: d.edits || [],
    },
    meters: d.meters || [],
    metering: {
      contract: d.uute.contract,
      boundary: d.uute.boundary,
      boundary_m: d.uute.boundaryM ?? null,
      t_in: d.uute.tIn,
      t_cold: d.uute.tCold,
      remote: d.uute.remote,
      demands: d.tu.meter || '',
    },
    room: d.room || null,
    pipe_len: d.pipeLen || {},
    pipe_dn: d.pipeDn || {},
    check_regimes: (d.ownReg || []).map(({name, tn, tau1, p1, p2, off}) => ({
      name: name || 'Без названия',
      tn: tn ?? null,
      tau1: tau1 ?? null,
      p1: p1 ?? null,
      p2: p2 ?? null,
      off: off || [],
    })),
    revisions: (d.revisions || []).map(({no, doc, date, keys, text}) => ({
      no,
      doc: doc || '',
      date: date || '',
      keys: keys || [],
      text: text || '',
    })),
    calc: {
      v_max: cf.v,
      dp_valve_kpa: cf.dpValve,
      dp_hx_kpa: cf.dpHx,
      dp_itp_kpa: cf.dpItp,
      auth_min: cf.auth,
      hx_k: cf.k,
      hx_reserve_pct: cf.z,
      hx_port_v: cf.portV,
      dt_min: cf.dmin,
      pump_margin_pct: cf.pmarg,
      t_gvs_return: cf.tGvsRet,
      cav_z: cf.cavZ,
      meter_v_max: cf.metV,
      meter_range: cf.metD,
      fill_h: cf.fillH,
      pipe_ke: cf.ke,
      pipe_reserve_pct: cf.pipeRes,
      iso_lambda: cf.isoL,
      iso_k: cf.isoK,
    },
    equipment_defaults: d.equipmentDefaults,
    equipment: d.equipment,
    results: {},
  };
}

function zone2Model(z) {
  const [hot, circ, cold] = String(z.pipes)
    .split('/')
    .map(x => x.trim());
  return {
    name: z.name,
    q_max_kw: z.qmax,
    q_avg_kw: z.qavg,
    q_circ_kw: z.circ,
    h_required_m: z.hreq,
    dp_circ_kpa: z.dpCirc ?? null,
    pipes: {hot, circ, cold},
    circ_pump_redundancy: MAP.pump[z.circPump],
    booster: z.booster,
    booster_redundancy: MAP.pump[z.bstPump],
    ext_p_mpa: z.booster === 'external' ? z.extP : null,
    ext_g_m3h: z.booster === 'external' ? z.extG : null,
  };
}
/** Есть ли в ИТП горячее водоснабжение; в файлах до 0.30 признака нет — было всегда. */
const hasGvs = () => D().gvs.on !== false;
const gvsQ = () => (!hasGvs() ? 0 : D().gvs.qmax + (D().gvs.zones === 2 ? D().gvs.z2.qmax : 0));
