/* Модели 3D-вида: оборудование, арматура, трубы с отводами, опоры. Размеры — из сцены, форма деталей — типовая. */
'use strict';
const V3_PAINT = {
  steel: [0xb9bdc2, {metal: 0.75, rough: 0.38}],
  plate: [0xd3d6d9, {metal: 0.7, rough: 0.3}],
  zinc: [0xa5abb1, {metal: 0.65, rough: 0.5}],
  dark: [0x3a3f45, {rough: 0.6}],
  rubber: [0x1d1f22, {rough: 0.9}],
  cast: [0x4c5560, {metal: 0.25, rough: 0.6}],
  brass: [0xb08d4a, {metal: 0.7, rough: 0.35}],
  red: [0xb5342a, {}],
  blue: [0x2f5fa8, {}],
  white: [0xe9ebed, {}],
  stone: [0xa7a297, {rough: 0.95}],
  glass: [0x10242c, {rough: 0.15}],
  warn: [0xc0392b, {}],
};
/** Материал по имени или цвету; одинаковые — общие на всю сцену. */
function v3Paint(name, see = 1) {
  const [color, o] = V3_PAINT[name] || [name, {}],
    key = `${color}|${see}|${JSON.stringify(o)}`;
  if (!V3.mats.has(key)) {
    const m = v3Mat(color, {opacity: see, metal: o.metal ?? 0.1});
    m.roughness = o.rough ?? 0.5;
    m.userData.shared = true; // общий материал живёт до закрытия программы
    V3.mats.set(key, m);
  }
  return V3.mats.get(key);
}
/** Сборка из простых деталей: в сцену уходит по одной сетке на материал — иначе видеокарта захлебнётся мелочью. */
function v3Kit(to) {
  const T = V3.T,
    parts = new Map(),
    Y = new T.Vector3(0, 1, 0),
    one = new T.Vector3(1, 1, 1);
  const put = (geo, mat, at, q = new T.Quaternion(), scale = one) => {
    geo.applyMatrix4(new T.Matrix4().compose(at, q, scale));
    if (!parts.has(mat)) parts.set(mat, []);
    parts.get(mat).push(geo.index ? geo.toNonIndexed() : geo);
  };
  const turn = v => new T.Quaternion().setFromUnitVectors(Y, v.clone().normalize());
  const k = {
    /** Цилиндр или конус от a до b. */
    rod(a, b, r, mat, r2 = r, n = 20) {
      const d = b.clone().sub(a),
        L = d.length();
      if (L > 1e-5) put(new T.CylinderGeometry(r2, r, L, n), mat, a.clone().add(b).multiplyScalar(0.5), turn(d));
    },
    box(l, h, b, at, mat, q) {
      put(new T.BoxGeometry(l, h, b), mat, at, q);
    },
    ball(at, r, mat, scale) {
      put(new T.SphereGeometry(r, 18, 12), mat, at, undefined, scale);
    },
    ring(at, axis, R, r, mat, arc = Math.PI * 2) {
      const q = new T.Quaternion().setFromUnitVectors(new T.Vector3(0, 0, 1), axis.clone().normalize());
      put(new T.TorusGeometry(R, r, 8, 28, arc), mat, at, q);
    },
    /** Тело вращения: точки [радиус, вдоль оси]. */
    lathe(pts, at, axis, mat, n = 28) {
      put(
        new T.LatheGeometry(
          pts.map(p => new T.Vector2(Math.max(p[0], 1e-4), p[1])),
          n,
        ),
        mat,
        at,
        turn(axis),
      );
    },
    /** Болты с гайками по окружности R; ось — axis, длина — len. */
    bolts(at, axis, R, n, len, r, mat = v3Paint('zinc')) {
      const a = axis.clone().normalize(),
        x = Math.abs(a.y) > 0.9 ? new T.Vector3(1, 0, 0) : new T.Vector3().crossVectors(Y, a).normalize(),
        y = new T.Vector3().crossVectors(a, x);
      for (let i = 0; i < n; i++) {
        const t = ((i + 0.5) * 2 * Math.PI) / n,
          c = at
            .clone()
            .addScaledVector(x, Math.cos(t) * R)
            .addScaledVector(y, Math.sin(t) * R);
        k.rod(c.clone().addScaledVector(a, -len / 2), c.clone().addScaledVector(a, len / 2), r, mat, r, 6);
        for (const s of [-1, 1])
          k.rod(
            c.clone().addScaledVector(a, (s * len) / 2 - (s > 0 ? r * 1.6 : 0)),
            c.clone().addScaledVector(a, (s * len) / 2 + (s < 0 ? r * 1.6 : 0)),
            r * 1.8,
            mat,
            r * 1.8,
            6,
          );
      }
    },
    geo: put,
    done() {
      for (const [mat, list] of parts) {
        const n = list.reduce((s, g) => s + g.attributes.position.count, 0),
          pos = new Float32Array(n * 3),
          nor = new Float32Array(n * 3);
        let i = 0;
        for (const g of list) {
          pos.set(g.attributes.position.array, i);
          nor.set(g.attributes.normal.array, i);
          i += g.attributes.position.count * 3;
        }
        const geo = new T.BufferGeometry();
        geo.setAttribute('position', new T.BufferAttribute(pos, 3));
        geo.setAttribute('normal', new T.BufferAttribute(nor, 3));
        const m = new T.Mesh(geo, mat);
        m.castShadow = !mat.transparent;
        m.receiveShadow = true;
        to.add(m);
      }
    },
  };
  return k;
}

/* ---------- оборудование: X вдоль длины, Y вверх, Z поперёк; начало — середина основания ---------- */
/** Разборный пластинчатый теплообменник: плиты, пакет с прокладками, направляющие, стяжки, патрубки. */
function v3Hx(k, it, m, see) {
  const T = V3.T,
    P = (x, y, z) => new T.Vector3(x, y, z),
    {l, b, h} = it,
    f = it.front ? 1 : -1,
    t = Math.min(0.03, l * 0.08),
    pack = l * 0.55,
    steel = v3Paint('steel', see),
    bolt = v3Paint('zinc', see),
    face = f * (l / 2 - t), // тыльная сторона неподвижной плиты
    X = P(1, 0, 0);
  const plate = (x, hh) => {
    k.box(t, hh, b, P(x, hh / 2 + 0.02, 0), m);
    for (const s of [-1, 1]) k.box(t * 0.4, hh * 0.9, 0.012, P(x, hh / 2 + 0.02, s * (b / 2 - 0.006)), m);
  };
  plate(f * (l / 2 - t / 2), h - 0.02);
  const back = face - f * (pack + t / 2);
  plate(back, h * 0.95);
  const n = Math.max(8, Math.min(46, Math.round(pack / 0.007))),
    step = pack / n;
  for (let i = 0; i < n; i++) {
    const x = face - f * step * (i + 0.5);
    k.box(step * 0.5, h * 0.84, b * 0.84, P(x, h * 0.49, 0), v3Paint('plate', see));
    k.box(step * 0.5, h * 0.8, b * 0.8, P(x + step * 0.5, h * 0.49, 0), v3Paint('rubber', see));
  }
  // верхняя направляющая — двутавр, нижняя — полоса, задняя стойка
  for (const [y, w, d] of [
    [h - 0.012, 0.05, 0.008],
    [h - 0.03, 0.008, 0.036],
    [h - 0.048, 0.05, 0.008],
  ])
    k.box(l - t, d, w, P(-f * t * 0.5, y, 0), steel);
  k.box(l - t, 0.02, 0.035, P(-f * t * 0.5, 0.05, 0), steel);
  const col = -f * (l / 2 - 0.025);
  k.box(0.05, h, 0.06, P(col, h / 2, 0), m);
  k.box(0.07, 0.012, Math.min(b, 0.2), P(col, 0.006, 0), m);
  for (const s of [-1, 1]) k.box(t * 2.2, 0.02, 0.07, P(f * (l / 2 - t * 1.1), 0.01, s * (b / 2 - 0.035)), m);
  // стяжные шпильки
  const rows = h > 1 ? 5 : h > 0.6 ? 4 : 3,
    r = Math.min(0.012, b * 0.03),
    out = Math.min(0.1, l * 0.16);
  for (const s of [-1, 1])
    for (let i = 0; i < rows; i++) {
      const y = h * (0.12 + (0.76 * i) / (rows - 1)),
        z = s * (b / 2 - r * 1.2);
      k.rod(P(face + f * (t + 0.02), y, z), P(back - f * out, y, z), r, bolt, r, 10);
      for (const x of [face + f * (t + r), back - f * (t / 2 + r)]) k.rod(P(x - r, y, z), P(x + r, y, z), r * 2, bolt, r * 2, 6);
    }
  const across = it.rot ? 1 : -1; // доля ширины в сцене 3D отсчитывается по плану
  for (const [a, up] of Object.values(V3.data.ports)) {
    const at = P(f * (l / 2), h * up, across * (a - 0.5) * b),
      R = Math.min(0.075, b * 0.12);
    k.rod(at, at.clone().add(P(f * 0.035, 0, 0)), R * 0.62, steel);
    k.rod(at.clone().add(P(f * 0.002, 0, 0)), at.clone().add(P(f * 0.012, 0, 0)), R, steel);
    k.bolts(at.clone().add(P(f * 0.012, 0, 0)), X, R * 0.82, 4, 0.02, R * 0.08, bolt);
  }
  k.box(0.004, Math.min(0.1, h * 0.1), b * 0.3, P(f * (l / 2 + 0.002), h * 0.5, 0), v3Paint('plate', see)); // табличка
  for (const s of [-1, 1]) k.ring(P(f * (l / 2 - t / 2), h, s * b * 0.3), X, 0.018, 0.005, steel);
}

/** Насос «в линию» с вертикальным электродвигателем. */
function v3Pump(k, it, z, m, see, out = 1) {
  const T = V3.T,
    P = (x, y, dz = 0) => new T.Vector3(x, y, z + dz),
    {l, h} = it,
    ax = it.z + it.axis,
    top = it.z + h,
    R = Math.min(it.one / 2, l * 0.42),
    X = new T.Vector3(1, 0, 0),
    Y = new T.Vector3(0, 1, 0),
    steel = v3Paint('steel', see),
    motor = see < 1 ? m : v3Paint(it.bad ? 'warn' : 'blue'),
    span = top - ax,
    pipe = R * 0.42;
  // фундамент с рамой и анкерами
  k.box(l * 0.72, it.z - 0.012, it.one * 0.84, P(0, (it.z - 0.012) / 2), v3Paint('stone'));
  k.box(l * 0.5, 0.012, it.one * 0.6, P(0, it.z - 0.006), v3Paint('dark'));
  for (const a of [-1, 1])
    for (const b of [-1, 1])
      k.rod(P(a * l * 0.22, it.z, b * it.one * 0.25), P(a * l * 0.22, it.z + 0.018, b * it.one * 0.25), 0.007, v3Paint('zinc'), 0.007, 6);
  // корпус: патрубки с фланцами, улитка, лапа
  for (const s of [-1, 1]) {
    k.rod(P(s * (l / 2 - 0.02), ax), P(s * R * 0.35, ax), pipe, m, pipe * 1.18);
    k.rod(P((s * l) / 2, ax), P(s * (l / 2 - 0.02), ax), pipe * 1.75, m, pipe * 1.75, 28);
    k.bolts(P(s * (l / 2 - 0.01), ax), X, pipe * 1.42, pipe > 0.05 ? 8 : 4, 0.045, pipe * 0.11);
    k.rod(P(s * l * 0.33, ax + pipe * 0.9), P(s * l * 0.33, ax + pipe * 0.9 + 0.03), 0.008, v3Paint('brass'), 0.008, 6); // пробка манометра
  }
  const v = Math.min(it.axis * 0.8, R * 0.7);
  k.lathe(
    [
      [0, -v],
      [R * 0.55, -v],
      [R * 0.8, -v * 0.6],
      [R * 0.92, 0],
      [R * 0.82, v * 0.55],
      [R * 0.7, span * 0.14],
      [0, span * 0.14],
    ],
    P(0, ax),
    Y,
    m,
  );
  k.rod(P(0, it.z), P(0, ax - v), R * 0.42, m, R * 0.5);
  // фонарь с муфтой
  const f0 = ax + span * 0.14,
    f1 = ax + span * 0.32;
  k.rod(P(0, f0), P(0, f0 + 0.014), R * 0.86, m, R * 0.86, 28);
  k.bolts(P(0, f0 + 0.007), Y, R * 0.76, 8, 0.04, R * 0.05);
  k.rod(P(0, f0), P(0, f1), R * 0.2, steel);
  k.rod(P(0, f0 + (f1 - f0) * 0.3), P(0, f0 + (f1 - f0) * 0.75), R * 0.32, v3Paint('zinc'));
  for (let i = 0; i < 4; i++) {
    const a = Math.PI / 4 + (i * Math.PI) / 2;
    k.box(
      R * 0.2,
      f1 - f0,
      R * 0.12,
      P(Math.cos(a) * R * 0.56, (f0 + f1) / 2, Math.sin(a) * R * 0.56),
      m,
      new T.Quaternion().setFromAxisAngle(Y, -a),
    );
  }
  // двигатель: фланец, рёбра, кожух вентилятора, клеммная коробка
  k.rod(P(0, f1), P(0, f1 + 0.014), R * 0.78, motor, R * 0.78, 28);
  const m0 = f1 + 0.014,
    m1 = top - span * 0.13,
    rm = R * 0.56;
  k.rod(P(0, m0), P(0, m1), rm, motor, rm, 28);
  for (let i = 0; i < 28; i++) {
    const a = (i * 2 * Math.PI) / 28;
    k.box(
      R * 0.09,
      (m1 - m0) * 0.9,
      R * 0.022,
      P(Math.cos(a) * rm * 1.06, (m0 + m1) / 2, Math.sin(a) * rm * 1.06),
      motor,
      new T.Quaternion().setFromAxisAngle(Y, -a),
    );
  }
  k.lathe(
    [
      [rm * 1.14, 0],
      [rm * 1.14, (top - m1) * 0.7],
      [rm * 0.95, top - m1],
      [0, top - m1],
    ],
    P(0, m1),
    Y,
    motor,
  );
  for (const q of [0.35, 0.6, 0.85]) k.ring(P(0, top), Y, rm * 0.9 * q, 0.002, v3Paint('dark'));
  // клеммная коробка и табличка — к месту обслуживания
  k.box(R * 0.75, (m1 - m0) * 0.42, R * 0.42, P(0, m0 + (m1 - m0) * 0.62, out * rm * 1.3), v3Paint('dark'));
  k.rod(
    P(R * 0.2, m0 + (m1 - m0) * 0.42, out * rm * 1.3),
    P(R * 0.2, m0 + (m1 - m0) * 0.3, out * rm * 1.3),
    R * 0.07,
    v3Paint('rubber'),
    R * 0.07,
    8,
  );
  k.box(R * 0.5, (m1 - m0) * 0.2, 0.003, P(0, m0 + (m1 - m0) * 0.16, out * rm * 1.18), v3Paint('plate'));
}

/** Мембранный бак: эллиптические днища, опоры с пятами, фланец мембраны, манометр. */
function v3Tank(k, it, m, see, look) {
  const T = V3.T,
    P = (x, y, z) => new T.Vector3(x, y, z),
    {l, h} = it,
    R = l / 2,
    Y = P(0, 1, 0),
    foot = h > 0.6 ? 0.1 : 0.03,
    top = h - 0.045,
    cap = Math.min(R * 0.5, (top - foot) * 0.25),
    steel = v3Paint('steel', see),
    body = [];
  for (let i = 0; i <= 10; i++) {
    const a = (i * Math.PI) / 20;
    body.push([R * Math.sin(a), foot + cap * (1 - Math.cos(a))]);
  }
  for (let i = 10; i >= 0; i--) {
    const a = (i * Math.PI) / 20;
    body.push([R * Math.sin(a), top - cap * (1 - Math.cos(a))]);
  }
  k.lathe(body, P(0, 0, 0), Y, m, 40);
  for (const y of [foot + cap, top - cap]) k.ring(P(0, y, 0), Y, R, 0.004, m); // сварные швы
  k.rod(P(0, top - 0.01, 0), P(0, h - 0.012, 0), R * 0.24, steel, R * 0.24, 24);
  k.bolts(P(0, h - 0.028, 0), Y, R * 0.2, 6, 0.03, 0.005);
  k.rod(P(0, h - 0.015, 0), P(0, h, 0), 0.02, steel);
  for (let i = 0; i < 3; i++) {
    const a = (i * 2 * Math.PI) / 3 + 0.5,
      x = Math.cos(a) * R * 0.82,
      z = Math.sin(a) * R * 0.82;
    k.box(0.05, foot + cap, 0.012, P(x, (foot + cap) / 2, z), m, new T.Quaternion().setFromAxisAngle(Y, -a));
    k.box(0.09, 0.008, 0.09, P(x, 0.004, z), steel, new T.Quaternion().setFromAxisAngle(Y, -a));
    k.rod(
      P(x + Math.cos(a) * 0.03, 0.008, z + Math.sin(a) * 0.03),
      P(x + Math.cos(a) * 0.03, 0.024, z + Math.sin(a) * 0.03),
      0.007,
      v3Paint('zinc'),
      0.007,
      6,
    );
  }
  k.box(
    Math.min(0.16, R),
    Math.min(0.1, h * 0.12),
    0.003,
    look
      .clone()
      .multiplyScalar(R + 0.001)
      .setY(h * 0.55),
    v3Paint('white', see),
    new T.Quaternion().setFromAxisAngle(Y, Math.atan2(look.x, look.z)),
  );
  v3Gauge(
    k,
    look
      .clone()
      .multiplyScalar(R * 0.45)
      .setY(top - cap * 0.35),
    look,
    0.035,
  );
}
/** Манометр на бобышке: at — низ штуцера, look — куда смотрит шкала. */
function v3Gauge(k, at, look, r) {
  const up = new V3.T.Vector3(0, 1, 0),
    c = at.clone().addScaledVector(up, r * 1.9);
  k.rod(at, c, r * 0.16, v3Paint('brass'), r * 0.16, 8);
  k.rod(c.clone().addScaledVector(look, -r * 0.35), c.clone().addScaledVector(look, r * 0.35), r, v3Paint('dark'), r, 24);
  k.rod(c.clone().addScaledVector(look, r * 0.35), c.clone().addScaledVector(look, r * 0.4), r * 0.88, v3Paint('white'), r * 0.88, 24);
  k.rod(
    c.clone().addScaledVector(look, r * 0.43),
    c
      .clone()
      .addScaledVector(look, r * 0.43)
      .addScaledVector(up, r * 0.6),
    r * 0.05,
    v3Paint('red'),
    r * 0.02,
    6,
  );
}

/** Щит автоматики: дверь с ручками, панель оператора, лампы, кабельные вводы. Дверь — от ближней стены. */
function v3Panel(k, it, m, see, out) {
  const T = V3.T,
    P = (x, y, z) => new T.Vector3(x, y, out * z),
    {l, b, h} = it,
    y0 = it.z,
    f = b / 2;
  k.box(l, h, b - 0.02, P(0, y0 + h / 2, -0.01), m);
  k.box(l - 0.03, h - 0.03, 0.018, P(0, y0 + h / 2, f - 0.009), v3Paint('white', see));
  k.box(l * 0.3, h * 0.14, 0.006, P(0, y0 + h * 0.78, f + 0.002), v3Paint('dark'));
  k.box(l * 0.27, h * 0.115, 0.004, P(0, y0 + h * 0.78, f + 0.005), v3Paint('glass'));
  ['red', 'brass', 0x2f8f5b, 'white'].forEach((c, i) => {
    const x = (i - 1.5) * l * 0.1;
    k.rod(P(x, y0 + h * 0.62, f), P(x, y0 + h * 0.62, f + 0.006), 0.016, v3Paint('zinc'));
    k.rod(P(x, y0 + h * 0.62, f + 0.006), P(x, y0 + h * 0.62, f + 0.018), 0.011, v3Paint(c));
  });
  for (const y of [0.25, 0.75]) {
    k.box(0.022, 0.09, 0.012, P(l * 0.42, y0 + h * y, f + 0.005), v3Paint('dark'));
    k.rod(P(-l / 2 + 0.012, y0 + h * y - 0.035, f), P(-l / 2 + 0.012, y0 + h * y + 0.035, f), 0.007, v3Paint('zinc'), 0.007, 8);
  }
  for (let i = 0; i < 6; i++) k.box(l * 0.3, 0.005, 0.004, P(0, y0 + h * 0.12 + i * 0.014, f + 0.001), v3Paint('dark'));
  for (let i = 0; i < 7; i++) {
    const x = (i - 3) * l * 0.11;
    k.rod(P(x, y0, 0), P(x, y0 - 0.025, 0), 0.013, v3Paint('rubber'), 0.011, 8);
    k.rod(P(x, y0 - 0.02, 0), P(x, y0 - 0.12, 0), 0.006, v3Paint('dark'), 0.006, 6);
  }
  k.box(l * 0.86, 0.05, 0.05, P(0, y0 - 0.14, 0), v3Paint('zinc')); // кабельный лоток
  for (const s of [-1, 1]) k.box(0.04, y0, 0.04, P(s * (l / 2 - 0.04), y0 / 2, -f + 0.03), v3Paint('zinc'));
}

/** Рама узла ввода или подпитки: профиль 40×40, пяты, прозрачное тело — чтобы щёлкнуть по узлу. */
function v3Frame(k, it, m) {
  const T = V3.T,
    P = (x, y, z) => new T.Vector3(x, y, z),
    {l, b, h} = it,
    s = 0.04,
    x = (l - s) / 2,
    z = (b - s) / 2;
  for (const a of [-1, 1])
    for (const c of [-1, 1]) {
      k.box(s, h, s, P(a * x, h / 2, c * z), m);
      k.box(0.09, 0.008, 0.09, P(a * x, 0.004, c * z), v3Paint('zinc'));
    }
  for (const y of [0.12, h - s / 2]) {
    for (const c of [-1, 1]) k.box(l, s, s, P(0, y, c * z), m);
    for (const a of [-1, 1]) k.box(s, s, b, P(a * x, y, 0), m);
  }
  k.box(l, h, b, P(0, h / 2, 0), v3Paint(V3_KIND[it.kind], 0.06));
}

/** Установка поддержания давления: рама с двумя насосами на общем коллекторе, стояк к подводке, шкаф управления. */
function v3Unit(k, it, m, see, out) {
  const T = V3.T,
    P = (x, y, z) => new T.Vector3(x, y, out * z),
    {l, b, h} = it,
    body = v3Paint(0x3f7d5a, see),
    steel = v3Paint('zinc'),
    r = Math.min(0.06, l * 0.09),
    zc = -b * 0.22,
    y0 = 0.12;
  v3Frame(k, it, m);
  k.box(l - 0.08, 0.01, b - 0.08, P(0, y0, 0), steel);
  k.rod(P(-l * 0.32, y0 + 0.08, zc), P(l * 0.32, y0 + 0.08, zc), 0.022, steel);
  for (const x of [-l * 0.24, l * 0.24]) {
    k.box(r * 2.4, 0.05, r * 2.4, P(x, y0 + 0.03, b * 0.05), body);
    k.rod(P(x, y0 + 0.055, b * 0.05), P(x, h * 0.38, b * 0.05), r * 0.8, steel);
    k.rod(P(x, h * 0.38, b * 0.05), P(x, h * 0.6, b * 0.05), r, body);
    k.rod(P(x, h * 0.6, b * 0.05), P(x, h * 0.63, b * 0.05), r * 1.05, v3Paint('dark'));
    k.rod(P(x, y0 + 0.08, zc), P(x, y0 + 0.08, b * 0.05), 0.016, steel);
  }
  k.rod(P(0, y0 + 0.08, zc), P(0, h, zc), 0.016, steel);
  k.rod(P(0, h, zc), P(0, h, 0), 0.016, steel);
  k.box(l * 0.44, h * 0.26, 0.12, P(0, h * 0.82, b / 2 - 0.08), v3Paint('white', see));
  k.box(l * 0.16, h * 0.06, 0.006, P(0, h * 0.87, b / 2 - 0.017), v3Paint('dark'));
}

/* ---------- трубы ---------- */
/** Прямые куски отрезка a–b между арматурой: [от, до], м. */
function v3Gaps(a, b, fits, cut) {
  const L = a.distanceTo(b),
    u = b.clone().sub(a).divideScalar(L),
    out = [];
  let s = 0;
  const busy = fits
    .map(f => {
      const d = v3p(...f.at).sub(a),
        t = d.dot(u);
      return d.addScaledVector(u, -t).length() < 0.02 && t > -0.01 && t < L + 0.01
        ? [t - f.len / 2 - cut(f), t + f.len / 2 + cut(f)]
        : null;
    })
    .filter(Boolean)
    .sort((p, q) => p[0] - q[0]);
  for (const [p, q] of [...busy, [L, L]]) {
    if (p - s > 0.002) out.push([a.clone().addScaledVector(u, s), a.clone().addScaledVector(u, p)]);
    s = Math.max(s, q);
  }
  return out;
}
/** Труба радиусом r: прямые куски и крутоизогнутые отводы. fits — где труба прерывается арматурой. */
function v3Pipe(k, pts, r, mat, fits = [], cut = () => 0) {
  const T = V3.T,
    n = pts.length,
    trim = pts.map((p, i) => {
      if (!i || i === n - 1) return 0;
      const near = Math.min(pts[i - 1].distanceTo(p) / (i > 1 ? 2 : 1), pts[i + 1].distanceTo(p) / (i < n - 2 ? 2 : 1));
      return Math.min(r * 3, near * 0.98); // радиус отвода — 1,5 DN
    });
  for (let i = 0; i < n - 1; i++) {
    const u = pts[i + 1].clone().sub(pts[i]).normalize(),
      a = pts[i].clone().addScaledVector(u, trim[i]),
      b = pts[i + 1].clone().addScaledVector(u, -trim[i + 1]);
    if (a.distanceTo(b) > 1e-4) for (const [p, q] of v3Gaps(a, b, fits, cut)) k.rod(p, q, r, mat, r, 24);
  }
  for (let i = 1; i < n - 1; i++) {
    const R = trim[i],
      u = pts[i]
        .clone()
        .sub(pts[i - 1])
        .normalize(),
      v = pts[i + 1].clone().sub(pts[i]).normalize();
    if (R < r * 1.02 || Math.abs(u.dot(v)) > 0.5) {
      k.ball(pts[i], r, mat);
      for (const [d, s] of [
        [u, -1],
        [v, 1],
      ])
        k.rod(pts[i], pts[i].clone().addScaledVector(d, s * R), r, mat, r, 24);
      continue;
    }
    // четверть тора: центр — внутри угла
    const c = pts[i].clone().addScaledVector(u, -R).addScaledVector(v, R),
      x = v.clone().negate(),
      z = new T.Vector3().crossVectors(x, u),
      q = new T.Quaternion().setFromRotationMatrix(new T.Matrix4().makeBasis(x, u, z));
    k.geo(new T.TorusGeometry(R, r, 14, 10, Math.PI / 2), mat, c, q);
  }
}

/** Направление на плане → в сцене. */
const v3dir = ([x, y, z]) => new V3.T.Vector3(x, z, -y);

/* ---------- арматура ---------- */
const V3_THREAD = 0.045; // до DN 32 — муфтовая, крупнее — фланцевая (наружный диаметр трубы, м)
/** Арматура на трубе с наружным радиусом pipe: корпус по типу, фланцы с болтами или муфты, переходы. */
function v3Fit(k, f, pipe) {
  const T = V3.T,
    R = f.od / 2000,
    L = f.len / 2,
    u = [new T.Vector3(1, 0, 0), new T.Vector3(0, 0, -1), new T.Vector3(0, 1, 0)][f.axis],
    c = v3p(...f.at),
    look = v3dir(f.look || [0, 1, 0]), // откуда обслуживают — туда обращены шкалы
    up = f.block === 'ITP_GRYAZEVIK' && f.axis !== 2 ? new T.Vector3(0, 1, 0) : v3dir(f.up || [0, 0, 1]); // шток, привод, рукоятка
  const side = new T.Vector3().crossVectors(u, up),
    face0 = Math.sign(side.dot(look)), // шкала сбоку от штока; 0 — шток сам направлен к человеку
    P = (a, b = 0, s = 0) => c.clone().addScaledVector(u, a).addScaledVector(up, b).addScaledVector(side, s),
    q = new T.Quaternion().setFromRotationMatrix(new T.Matrix4().makeBasis(u, up, side)),
    flanged = 2 * R > V3_THREAD,
    col = n => v3Paint(f.tight ? 'warn' : n),
    body = col(
      {valve: 0xd9742b, rdd: 0x8a5a00}[f.kind] ||
        {ITP_KRAN_SHAR: 'steel', ITP_VSTAVKA: 'rubber', ITP_KLAPAN_OBR: 'cast'}[f.block] ||
        'cast',
    ),
    zinc = v3Paint('zinc'),
    Rf = R * 1.25 + 0.038, // фланец: DN 50 — 0,074, DN 100 — 0,106 м
    t = Math.min(0.018, L * 0.3),
    big = Math.max(R, pipe);
  // концы: фланцы с ответными и болтами или шестигранник под ключ
  for (const s of [-1, 1]) {
    if (flanged) {
      k.rod(P(s * L), P(s * (L - t)), Rf, body, Rf, 28);
      k.rod(P(s * (L + 0.002)), P(s * (L + t)), Rf, zinc, Rf, 28);
      k.bolts(P(s * L), u, (R + Rf) / 2 + 0.006, R > 0.043 ? 8 : 4, 2 * t + 0.014, Math.max(0.005, R * 0.11));
    } else k.rod(P(s * L), P(s * L * 0.55), R * 1.55, body, R * 1.55, 6);
    if (Math.abs(R - pipe) > 1e-3) k.rod(P(s * (L + (flanged ? t : 0))), P(s * (L + v3Cone(f, pipe))), R, zinc, pipe); // переход
  }
  const mm = f.kind === 'valve' ? 'valve' : f.kind === 'rdd' ? 'rdd' : f.block;
  if (mm === 'ITP_VSTAVKA') {
    k.rod(P(-L + t), P(L - t), R * 1.05, body);
    for (const a of L > 0.045 ? [-0.36, 0.36] : [0]) k.ring(P(a * L), u, R * 1.12, Math.min(L * 0.3, R * 0.5), body);
  } else if (mm === 'ITP_KRAN_SHAR') {
    k.rod(P(-L), P(L), R * 1.12, body);
    k.ball(P(0), Math.min(R * 1.75, Math.max(R * 1.3, L * 0.8)), body);
    const y = R * 1.75 + 0.03;
    k.rod(P(0), P(0, y), 0.008 + R * 0.1, zinc, undefined, 10);
    const n = 0.07 + R * 2.6;
    k.box(n, 0.006, 0.014 + R * 0.12, P(n / 2 - 0.01, y), col('red'), q);
    k.box(n * 0.5, 0.012, 0.02 + R * 0.16, P(n * 0.72, y), col('red'), q);
  } else if (mm === 'ITP_ZADVIZHKA') {
    k.rod(P(-L), P(L), R * 1.12, body);
    k.box(Math.min(L * 1.1, R * 1.3), R * 3.4, R * 2.5, P(0, R * 0.5), body, q);
    const y = R * 2.3;
    k.box(Math.min(L * 1.5, R * 1.9), 0.018, R * 2.9, P(0, y), body, q);
    for (const s of [-1, 1]) k.box(0.014, R * 1.8, 0.02, P(0, y + R * 0.9, s * R * 0.7), body, q);
    const w = y + R * 1.8;
    k.rod(P(0, y), P(0, w + R * 1.4), R * 0.13, zinc, undefined, 10);
    k.ring(P(0, w), up, R * 1.5, 0.009, col('red'));
    for (const a of [0, 1, 2]) {
      const d = u
        .clone()
        .multiplyScalar(Math.cos((a * Math.PI) / 3))
        .addScaledVector(side, Math.sin((a * Math.PI) / 3))
        .multiplyScalar(R * 1.5);
      k.rod(P(0, w).add(d), P(0, w).sub(d), 0.005, col('red'), undefined, 6);
    }
  } else if (mm === 'ITP_FILTR') {
    k.rod(P(-L), P(L), R * 1.15, body);
    // сетка вынимается вниз, на стояке — вниз и к человеку
    const d = (f.axis === 2 ? up : u)
        .clone()
        .multiplyScalar(0.7071)
        .add(new T.Vector3(0, -0.7071, 0)),
      e = R * 2.2 + Math.min(L * 0.6, 0.12),
      at = n => P(-L * 0.1).addScaledVector(d, n);
    k.rod(at(0), at(e), R * 0.95, body);
    k.rod(at(e - 0.012), at(e + 0.008), R * 1.3, body, undefined, flanged ? 24 : 6);
    if (flanged) k.bolts(at(e), d, R * 1.12, 4, 0.03, 0.005);
    k.rod(at(e), at(e + 0.035), 0.008, v3Paint('brass'), undefined, 6);
  } else if (mm === 'ITP_KLAPAN_OBR') {
    k.rod(P(-L), P(L), R * 1.25, body);
    k.lathe(
      [
        [R * 1.2, -L * 0.6],
        [R * 1.6, 0],
        [R * 1.2, L * 0.6],
      ],
      P(0),
      u,
      body,
    );
    k.rod(P(0, 0, R), P(0, 0, R * 1.75), R * 0.3, body, undefined, 8); // ось диска
  } else if (mm === 'ITP_RASHODOMER') {
    k.rod(P(-L), P(L), R * 1.1, col('steel'));
    k.rod(P(-L * 0.55), P(L * 0.55), R * 1.55, col('blue'), undefined, 28);
    k.rod(P(0, R), P(0, R * 1.55 + 0.05), 0.018, zinc);
    k.box(0.1, 0.1, 0.075, P(0, R * 1.55 + 0.1), col('blue'), q);
    if (face0) k.box(0.07, 0.04, 0.004, P(0, R * 1.55 + 0.11, face0 * 0.039), v3Paint('glass'), q);
    else k.box(0.07, 0.004, 0.045, P(0, R * 1.55 + 0.151), v3Paint('glass'), q);
  } else if (mm === 'ITP_VODOSCHETCHIK') {
    k.rod(P(-L), P(L), R * 1.1, v3Paint(f.tight ? 'warn' : 'brass'));
    k.rod(P(0, -R * 1.1), P(0, R * 1.5), R * 1.9 + 0.01, v3Paint(f.tight ? 'warn' : 'brass'));
    k.rod(P(0, R * 1.5), P(0, R * 1.5 + 0.03), R * 1.8 + 0.01, col('blue'));
    k.rod(P(0, R * 1.5 + 0.03), P(0, R * 1.5 + 0.033), R * 1.5 + 0.008, v3Paint('white'));
  } else if (mm === 'ITP_GRYAZEVIK') {
    const b = Math.min(R * 2.4, L * 0.72);
    k.rod(P(-L), P(L), R * 1.05, body);
    k.rod(P(0, -R * 3), P(0, R * 1.9), b, body, undefined, 32);
    k.ball(P(0, -R * 3), b, body, new T.Vector3(1, 0.4, 1));
    k.rod(P(0, R * 1.9), P(0, R * 1.9 + 0.02), b * 1.22, body, undefined, 32);
    k.bolts(P(0, R * 1.9), up, b * 1.12, 8, 0.05, 0.007);
    k.rod(P(0, -R * 3 - b * 0.35), P(0, -R * 3 - b * 0.4 - 0.07), 0.016, v3Paint('brass'), undefined, 10);
  } else if (mm === 'valve' || mm === 'rdd') {
    k.rod(P(-L), P(L), R * 1.1, body);
    k.ball(P(0), Math.min(R * 1.7, L * 0.85), body);
    const y = R * 1.5 + 0.02;
    k.rod(P(0), P(0, y), R * 1.05, body);
    k.rod(P(0, y - 0.012), P(0, y), R * 1.4, body);
    if (mm === 'valve') {
      // электропривод: скоба и корпус со шкалой хода
      for (const s of [-1, 1]) k.rod(P(0, y, s * 0.022), P(0, y + 0.07, s * 0.022), 0.005, zinc, undefined, 8);
      k.rod(P(0, y), P(0, y + 0.07), 0.006, v3Paint('brass'), undefined, 8);
      k.box(0.1, 0.11, 0.09, P(0, y + 0.125), v3Paint(f.tight ? 'warn' : 'white'), q);
      k.box(0.104, 0.02, 0.094, P(0, y + 0.14), v3Paint('dark'), q);
      k.rod(P(0.03, y + 0.18), P(0.03, y + 0.195), 0.012, v3Paint('dark'), undefined, 8);
      k.rod(P(-0.05, y + 0.095), P(-0.08, y + 0.095), 0.008, v3Paint('rubber'), undefined, 8);
    } else {
      // задатчик с пружиной и мембранная коробка с импульсными трубками
      const s1 = y + 0.06 + R;
      for (const s of [-1, 1]) k.rod(P(0, y, s * 0.03), P(0, s1 + 0.05, s * 0.03), 0.005, zinc, undefined, 8);
      for (let i = 0; i < 7; i++) k.ring(P(0, y + 0.01 + (i * (s1 - y)) / 7), up, 0.02, 0.0035, v3Paint('zinc'));
      const w = Math.min(0.11, R * 1.6 + 0.05);
      k.lathe(
        [
          [0.02, 0],
          [w * 0.8, 0.014],
          [w, 0.026],
          [w, 0.034],
          [w * 0.8, 0.046],
          [0.02, 0.06],
        ],
        P(0, s1 + 0.03),
        up,
        body,
      );
      k.bolts(P(0, s1 + 0.06), up, w * 0.92, 8, 0.03, 0.004);
      for (const [s, a] of [
        [-1, 0.045],
        [1, 0.075],
      ]) {
        k.rod(P(0, s1 + a, s * w * 0.7), P(s * (L + 0.05), s1 + a, s * w * 0.7), 0.004, v3Paint('brass'), undefined, 8);
        k.rod(P(s * (L + 0.05), s1 + a, s * w * 0.7), P(s * (L + 0.05), 0, 0), 0.004, v3Paint('brass'), undefined, 8);
      }
    }
  } else if (mm === 'ITP_KLAPAN_EM') {
    k.rod(P(-L), P(L), R * 1.3, v3Paint(f.tight ? 'warn' : 'brass'));
    k.rod(P(0), P(0, R * 1.5 + 0.02), R * 1.2, v3Paint(f.tight ? 'warn' : 'brass'));
    k.box(0.045, 0.05, 0.04, P(0, R * 1.5 + 0.045), col('dark'), q);
  } else {
    k.rod(P(-L), P(L), R * 1.12, body);
    k.rod(P(-L * 0.45), P(L * 0.45), big * 1.4, body);
  }
}
/** Датчики узла учёта: гильза с термопреобразователем или отбор давления с краном и петлёй. */
function v3Sensor(k, x, r, meter) {
  const c = v3p(...x.at),
    u = x.axis === 2 ? v3dir(meter?.look || [0, 1, 0]) : new V3.T.Vector3(0, 1, 0),
    P = d => c.clone().addScaledVector(u, d),
    zinc = v3Paint('zinc'),
    dark = v3Paint('dark');
  k.rod(P(r * 0.9), P(r + 0.03), 0.014, v3Paint('steel'), undefined, 16);
  k.rod(P(r + 0.03), P(r + 0.1), x.kind === 'te' ? 0.006 : 0.008, zinc, undefined, 10);
  if (x.kind === 'te') k.rod(P(r + 0.1), P(r + 0.145), 0.024, dark, undefined, 20);
  else {
    k.ball(P(r + 0.05), 0.014, v3Paint('steel'));
    k.rod(P(r + 0.1), P(r + 0.18), 0.015, zinc, undefined, 16);
    k.rod(P(r + 0.18), P(r + 0.2), 0.01, dark, undefined, 12);
  }
}
/** Длина перехода за арматурой, м: труба другого диаметра. */
const v3Cone = (f, pipe) =>
  (Math.abs(f.od / 2000 - pipe) > 1e-3 ? Math.min(0.06, 0.02 + Math.abs(f.od / 1000 - 2 * pipe)) : 0) +
  (f.od / 1000 > V3_THREAD ? 0.018 : 0);

/* ---------- опоры ---------- */
const V3_HOLD = {hang: 'Подвес: хомут на тяге', yoke: 'Подвес: траверса на двух тягах', wall: 'Кронштейн к стене', floor: 'Стойка на пол'};
function v3Hold(k, h, r) {
  const T = V3.T,
    [x, y, z] = h.at,
    R = h.pipe / 2000,
    u = [new T.Vector3(1, 0, 0), new T.Vector3(0, 0, -1), new T.Vector3(0, 1, 0)][h.axis],
    zinc = v3Paint(h.tight ? 'warn' : 'zinc'),
    dark = v3Paint('dark'),
    up = new T.Vector3(0, 1, 0),
    c = v3p(x, y, z),
    [ax, ay] = h.axis === 0 ? [0, 1] : [1, 0]; // поперёк трубы
  const clamp = () => {
    for (const [rr, w, m] of [
      [R + 0.004, 0.018, v3Paint('rubber')],
      [R + 0.007, 0.014, zinc],
    ])
      k.rod(c.clone().addScaledVector(u, -w), c.clone().addScaledVector(u, w), rr, m, rr, 28);
    for (const s of [-1, 1]) {
      const p = v3p(x + ax * s * (R + 0.017), y + ay * s * (R + 0.017), z);
      k.box(h.axis === 0 ? 0.026 : 0.022, 0.02, h.axis === 0 ? 0.022 : 0.026, p, zinc);
      k.rod(p.clone().addScaledVector(up, -0.02), p.clone().addScaledVector(up, 0.02), 0.004, dark, undefined, 6);
    }
  };
  const rod = (px, py, z0) => {
    k.rod(v3p(px, py, z0), v3p(px, py, r.h), 0.006, zinc, undefined, 10);
    k.box(0.09, 0.008, 0.09, v3p(px, py, r.h - 0.004), zinc);
    for (const q of [z0 + 0.012, r.h - 0.018]) k.rod(v3p(px, py, q), v3p(px, py, q + 0.01), 0.012, dark, undefined, 6);
  };
  if (h.kind === 'hang') {
    clamp();
    rod(x, y, z + R);
  } else if (h.kind === 'yoke') {
    const w = R + 0.04;
    clamp();
    for (const s of [-1, 1]) rod(x + ax * s * w, y + ay * s * w, z - R - 0.05);
    k.box(h.axis === 0 ? 0.04 : 2 * w + 0.06, 0.03, h.axis === 0 ? 2 * w + 0.06 : 0.04, v3p(x, y, z - R - 0.022), zinc);
  } else if (h.kind === 'floor') {
    clamp();
    k.box(0.04, z - R - 0.02, 0.04, v3p(x, y, (z - R - 0.02) / 2), zinc);
    k.box(0.14, 0.008, 0.14, v3p(x, y, 0.004), zinc);
    for (const a of [-1, 1])
      for (const b of [-1, 1])
        k.rod(v3p(x + a * 0.05, y + b * 0.05, 0.008), v3p(x + a * 0.05, y + b * 0.05, 0.024), 0.007, dark, undefined, 6);
    k.box(h.axis === 0 ? 0.05 : 2 * R + 0.05, 0.016, h.axis === 0 ? 2 * R + 0.05 : 0.05, v3p(x, y, z - R - 0.014), zinc);
  } else {
    const [, [wx, wy]] = [
        [x, [0, y]],
        [y, [x, 0]],
        [r.l - x, [r.l, y]],
        [r.b - y, [x, r.b]],
      ].sort((a, b) => a[0] - b[0])[0],
      far = Math.hypot(wx - x, wy - y) || 1,
      e = R + 0.03, // вылет полки за ось трубы
      dx = (x - wx) / far,
      dy = (y - wy) / far,
      low = z - R - 0.022,
      len = far + e,
      drop = Math.min(0.3, low - 0.05, len * 0.8),
      mx = Math.abs(dx) > 0.5;
    clamp();
    k.box(mx ? len : 0.04, 0.03, mx ? 0.04 : len, v3p(wx + (dx * len) / 2, wy + (dy * len) / 2, low), zinc);
    k.box(mx ? 0.008 : 0.09, drop + 0.09, mx ? 0.09 : 0.008, v3p(wx + dx * 0.004, wy + dy * 0.004, low - drop / 2), zinc);
    k.rod(
      v3p(wx + dx * len * 0.85, wy + dy * len * 0.85, low - 0.015),
      v3p(wx + dx * 0.01, wy + dy * 0.01, low - drop),
      0.01,
      zinc,
      undefined,
      8,
    );
  }
}
