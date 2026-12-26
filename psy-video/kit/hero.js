// Герой каналу та його знайомі. Обличчя малюється просто на поверхні голови, тому емоції видно з будь-якої відстані.
import * as T from 'three';

const A = .62, B = .6, C = .56, JAW = .43;
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const mix = (a, b, k) => a + (b - a) * k;

// висота поверхні обличчя; щелепа опускається, коли рот відкрито
const face = (x, y, o) => {
  const h = 1 - (x / A) ** 2 - (y / B) ** 2, jy = y + .17 + .27 * o, j = JAW * JAW - x * x - jy * jy;
  return Math.max(h > 0 ? C * Math.sqrt(h) : 0, j > 0 ? .1 + Math.sqrt(j) : 0);
};
const flat = (color, opacity = 1) => new T.MeshBasicMaterial({ color, transparent: opacity < 1, opacity, side: T.DoubleSide });

function spot(head, m) { // заповнений овал на обличчі
  const R = 7, S = 44, g = new T.BufferGeometry(), v = new Float32Array((R * S + 1) * 3), ix = [];
  for (let s = 0; s < S; s++) { ix.push(0, 1 + s, 1 + (s + 1) % S); for (let r = 1; r < R; r++) { const a = 1 + (r - 1) * S + s, b = 1 + (r - 1) * S + (s + 1) % S; ix.push(a, a + S, b, b, a + S, b + S); } }
  g.setAttribute('position', new T.BufferAttribute(v, 3)); g.setIndex(ix);
  const o = new T.Mesh(g, m); o.frustumCulled = false; o.userData.noBounds = true; head.add(o);
  o.put = (cx, cy, rx, ry, open, lift = .012, cut) => {
    o.visible = rx > .002 && ry > .002; let k = 0; const w = (x, y) => { if (cut !== undefined) y = Math.min(y, cut); v[k++] = x; v[k++] = y; v[k++] = face(x, y, open) + lift; };
    w(cx, cy); for (let r = 1; r <= R; r++) for (let s = 0; s < S; s++) { const a = s / S * Math.PI * 2; w(cx + rx * r / R * Math.cos(a), cy + ry * r / R * Math.sin(a)); }
    g.attributes.position.needsUpdate = true;
  };
  return o;
}
function line(head, m) { // дуга: усмішка, заплющене око, брова
  const N = 22, g = new T.BufferGeometry(), v = new Float32Array((N + 1) * 6), ix = [];
  for (let i = 0; i < N; i++) ix.push(i * 2, i * 2 + 1, i * 2 + 2, i * 2 + 1, i * 2 + 3, i * 2 + 2);
  g.setAttribute('position', new T.BufferAttribute(v, 3)); g.setIndex(ix);
  const o = new T.Mesh(g, m); o.frustumCulled = false; o.userData.noBounds = true; head.add(o);
  o.put = (cx, cy, w, bend, slope, th, open, wave = 0) => {
    let k = 0; for (let i = 0; i <= N; i++) { const u = i / N * 2 - 1, x = cx + w * u, y = cy + bend * (1 - u * u) + slope * u + wave * Math.sin(u * 8), h = th * Math.sqrt(1 - .8 * u ** 4); for (const s of [-1, 1]) { v[k++] = x; v[k++] = y + s * h; v[k++] = face(x, y, open) + .02; } }
    g.attributes.position.needsUpdate = true;
  };
  return o;
}

export function makeHero(K, parent, { skin = '#f0c9a4', top = '#f2a71b', legs = '#27304f', hair = 'curl', hairColor = '#2b2140', coat = false, lid = false, glasses = false, beard = false, animal } = {}) {
  const g = K.group(parent), clay = c => K.mat({ color: c, metal: 0, rough: .78 });
  const sk = clay(skin), tp = clay(top), hr = clay(hairColor);
  // ноги, тулуб
  const leg = [-1, 1].map(s => { const q = K.group(g, [s * .19, .55, 0]); K.cyl(q, .13, .5, clay(legs), [0, -.25, 0]); K.sphere(q, .17, clay(animal ? skin : '#3b2b28'), [0, -.45, .07], { scale: [1, .62, 1.45] }); return q; });
  const body = K.group(g, [0, .5, 0]);
  K.lathe(body, [[0, 0], [.36, .01], [.43, .1], [.43, .3], [.36, .6], [.27, .8], [.2, .87], [0, .88]], tp);
  if (coat) { K.lathe(body, [[.45, -.18], [.465, .1], [.46, .3], [.385, .6], [.3, .81], [.24, .87]], clay('#f3f1ec'), [0, 0, 0], { arc: .86, start: .07 }); }
  K.torus(body, .2, .065, coat ? clay('#f3f1ec') : tp, [0, .87, 0], { axis: 'y' });
  // голова
  const neck = K.group(body, [0, .88, 0]), head = K.group(neck, [0, .56, 0]);
  const cutA = lid ? Math.PI * .36 : 0, skull = new T.Mesh(new T.SphereGeometry(1, 56, 40, 0, Math.PI * 2, cutA, Math.PI - cutA), sk); skull.scale.set(A, B, C); skull.castShadow = skull.receiveShadow = true; head.add(skull);
  if (lid) sk.side = T.DoubleSide;
  const jaw = K.sphere(head, JAW, sk, [0, -.17, .1]);
  if (!animal) for (const s of [-1, 1]) K.sphere(head, .12, sk, [s * .61, -.03, 0], { scale: [.6, 1, .8] });
  const nose = K.sphere(head, .075, animal ? clay('#c4475a') : sk, [0, -.07, .59]);
  // кришка голови: лише для сцени з мозком
  const hinge = K.group(head, [0, B * Math.cos(cutA || 1), -C * Math.sin(cutA || 1)]), hairOn = lid ? K.group(hinge, [0, -B * Math.cos(cutA), C * Math.sin(cutA)]) : head;
  if (lid) { const cap = new T.Mesh(new T.SphereGeometry(1, 56, 20, 0, Math.PI * 2, 0, cutA), sk); cap.scale.set(A, B, C); cap.castShadow = true; hairOn.add(cap); }
  const shell = (th, sc, tilt = -.35, m = hr) => { const o = new T.Mesh(new T.SphereGeometry(1, 56, 30, 0, Math.PI * 2, 0, th), m); m.side = T.DoubleSide; o.scale.set(A * sc, B * sc, C * sc); const q = K.group(hairOn, [0, 0, 0], [tilt, 0, 0]); q.add(o); o.castShadow = true; return q; };
  if (hair === 'curl') { shell(lid ? 1.02 : 1.28, 1.07, lid ? -.05 : -.38); for (const [x, y, z, r] of [[.05, .62, .22, .17], [-.17, .6, .16, .15], [.24, .57, .1, .15], [.02, .7, .02, .18], [-.26, .52, -.02, .16], [.14, .72, .13, .11]]) K.sphere(hairOn, r, hr, [x, y, z]); }
  if (hair === 'bob') { shell(1.35, 1.09, -.42); for (const s of [-1, 1]) K.sphere(head, .25, hr, [s * .56, -.15, -.12], { scale: [.62, 1.5, 1] }); }
  if (hair === 'bun') { shell(1.3, 1.06, -.42); K.sphere(head, .25, hr, [0, .72, -.18]); }
  if (hair === 'cap') { shell(1.22, 1.07, -.12); K.sphere(head, .3, hr, [0, .3, .5], { scale: [1.25, .16, 1] }); }
  if (hair === 'flat') { shell(1.2, 1.05, -.45); K.box(head, [.86, .26, .74], hr, [0, .54, -.06], { r: .1 }); }
  if (hair === 'bald') for (const s of [-1, 1]) K.sphere(head, .2, hr, [s * .55, .05, -.18], { scale: [.6, 1, 1.3] });
  if (beard) { K.sphere(head, .15, hr, [-.12, -.17, .52], { scale: [1.15, .55, .5] }); K.sphere(head, .15, hr, [.12, -.17, .52], { scale: [1.15, .55, .5] }); }
  if (animal) { // кіт або лев: ті самі емоції, інші вуха, вуса, хвіст
    const inner = clay('#ffb3b0'), cat = animal === 'cat';
    for (const s of [-1, 1]) {
      if (cat) { const e = K.cone(head, .24, .46, sk, [s * .37, .6, 0]); e.rotation.z = -s * .32; const f = K.cone(head, .15, .32, inner, [s * .365, .58, .09]); f.rotation.z = -s * .32; } else { K.sphere(head, .19, sk, [s * .5, .46, .08], { scale: [1, 1, .6] }); K.sphere(head, .11, inner, [s * .5, .46, .17], { scale: [1, 1, .5] }); }
      for (let i = 0; i < 3; i++) K.rod(head, [s * .3, -.13 - i * .05, .5], [s * .86, -.04 - i * .13, .5], .011, clay('#fff7ea'));
    }
    if (!cat) for (let i = 0; i < 18; i++) { const a = i / 18 * Math.PI * 2; K.sphere(head, .26, hr, [Math.cos(a) * .66, Math.sin(a) * .66 - .02, -.16], { scale: [1, 1, .8] }); }
    if (cat) for (const x of [-.13, 0, .13]) K.sphere(head, .05, hr, [x, .5 - Math.abs(x) * .3, .3 + (x ? -.01 : 0)], { scale: [.7, 2, 1] });
    K.sphere(body, .3, clay('#ffe7c4'), [0, .3, .2], { scale: [.9, 1.15, .85] });
    g.tail = K.ribbon(body, [[0, .1, -.3], [.5, .1, -.4], [.9, .6, -.4]], .075, sk);
  }
  if (glasses) { for (const s of [-1, 1]) K.torus(head, .15, .02, clay('#22283c'), [s * .21, .08, .57], { axis: 'z' }); K.rod(head, [-.07, .09, .6], [.07, .09, .6], .017, clay('#22283c')); }
  const ink = '#231a2e', eye = [-1, 1].map(s => ({ s, ball: spot(head, flat(ink)), spark: spot(head, flat('#ffffff')), shut: line(head, flat(ink)), brow: line(head, flat(hair === 'bald' ? ink : hairColor)), blush: spot(head, flat('#ff6a5c', .28)) }));
  const mouth = spot(head, flat('#5b1626')), tongue = spot(head, flat('#ee6f73')), teeth = spot(head, flat('#fff7ea')), lips = line(head, flat(ink));
  const tear = [-1, 1].map(s => K.sphere(head, .055, K.mat({ color: '#6cc4ff', metal: 0, rough: .15 }), [s * .3, 0, .5], { scale: [1, 1.35, .8] }));
  // руки: кисть ставиться в точку, лікоть рахується сам
  const L1 = .4, L2 = .4, arm = [-1, 1].map(s => ({ s, up: K.rod(body, [0, 0, 0], [0, 1, 0], .105, coat ? clay('#f3f1ec') : tp), low: K.rod(body, [0, 0, 0], [0, 1, 0], .1, coat ? clay('#f3f1ec') : tp), el: K.sphere(body, .105, coat ? clay('#f3f1ec') : tp), sh: K.sphere(body, .13, coat ? clay('#f3f1ec') : tp, [s * .33, .67, 0]), hand: K.sphere(body, .135, sk) }));
  const reach = (a, to) => {
    const S = new T.Vector3(a.s * .33, .67, 0), H = new T.Vector3(...to), d = H.clone().sub(S); let l = d.length(); if (l > L1 + L2 - .01) { d.multiplyScalar((L1 + L2 - .01) / l); H.copy(S).add(d); l = L1 + L2 - .01; }
    d.normalize(); const x = (L1 * L1 - L2 * L2 + l * l) / (2 * l), h = Math.sqrt(Math.max(0, L1 * L1 - x * x)), pole = new T.Vector3(a.s * 1, -.75, -.25); pole.addScaledVector(d, -pole.dot(d)).normalize();
    const E = S.clone().addScaledVector(d, x).addScaledVector(pole, h); a.up.set(S, E); a.low.set(E, H); a.el.position.copy(E); a.hand.position.copy(H);
  };
  g.hero = { head, hinge, neck, body, arm, tear };
  // yawn 0..1, shut 0..1, look [x,y], brow -1..1 (сум..подив), mad, smile -1..1, tilt, nod, turn, wob, handL/handR
  g.pose = ({ yawn = 0, shut = 0, look = [0, 0], brow = 0, mad = 0, smile = .3, tilt = 0, nod = 0, turn = 0, wob = 0, lean = 0, breath = 0, handL, handR, cry = 0, lidOpen = 0, round = 0, walk = 0, stride = 0, sit = 0 } = {}) => {
    const step = Math.sin(walk) * stride; leg.forEach((q, i) => { q.rotation.x = -1.5 * sit + (i ? -1 : 1) * step * .7; });
    const o = clamp(yawn), up = clamp(shut + o * 1.5);
    body.position.y = .5 + Math.abs(Math.cos(walk)) * stride * .05; body.rotation.set(lean - o * .1, 0, 0); body.scale.set(1 + .03 * breath + .05 * o, 1 + .015 * breath + .04 * o, 1 + .03 * breath + .06 * o);
    neck.rotation.set(nod - o * .3, turn, tilt); jaw.position.y = -.17 - .27 * o; nose.position.y = -.07 + .03 * o;
    for (const e of eye) {
      const x = e.s * .21 + look[0] * .06, y = .08 + look[1] * .05 + .03 * o, open = 1 - up;
      e.ball.put(x, y, .062, .092 * open, o); e.spark.put(x + .02, y + .034, .02, .024 * (open > .5 ? 1 : 0), o, .022);
      e.shut.visible = open < .2; e.shut.put(e.s * .21, y, .1, o > .25 ? .05 : -.045, 0, .017, o);
      e.brow.put(e.s * .22, .25 + .07 * brow + .06 * o - .03 * mad, .1, .03, e.s * (-.05 * (brow < 0 ? -brow : 0) + .06 * mad - .03 * o), .022, o);
      e.brow.visible = lidOpen < .05; // брови лежать на кришці, що відкривається
      e.blush.put(e.s * .36, -.1, .09, .06, o, .008);
    }
    const mo = Math.max(o, round * .28), my = -.26 - .16 * mo, ry = .33 * mo;
    mouth.put(0, my, .06 + .15 * Math.sqrt(mo), ry, o, .012); mouth.visible = mo > .03; tongue.put(0, my - ry * .55, .11 * Math.sqrt(mo), ry * .36, o, .017); tongue.visible = o > .15; teeth.put(0, my + ry * .86, .12 * Math.sqrt(mo), .055 * mo, o, .018, my + ry * .93); teeth.visible = o > .25;
    lips.visible = mo <= .03; lips.put(0, -.25, .14, -.09 * smile, 0, .017, o, .018 * wob);
    tear.forEach((q, i) => { const c = clamp(cry * 1.4 - i * .3); q.visible = c > 0; const y = .02 - .3 * c, x = (i ? 1 : -1) * (.3 + .04 * c); q.position.set(x, y, face(x, y, o) + .01); });
    hinge.rotation.x = -1.35 * lidOpen;
    reach(arm[0], handL || [-.56, .02, .14 - step * .45]); reach(arm[1], handR || [.56, .02, .14 + step * .45]);
  };
  g.pose(); return g;
}

export const clock = { t: 0 }; // час кадру ставить двигун
const MOODS = {
  calm: { smile: .3 }, happy: { smile: 1, brow: .5 }, laugh: { smile: 1, yawn: .42, shut: 1, nod: -.1 }, proud: { smile: .8, nod: -.14, brow: .3, handL: [-.5, .28, .2], handR: [.5, .28, .2] },
  sad: { smile: -.9, brow: -1, nod: .16, look: [0, -.6] }, cry: { smile: -1, brow: -1, nod: .1, cry: 1, shut: .45 }, scared: { round: .55, brow: 1, wob: .6, lean: -.1, handL: [-.3, .92, .5], handR: [.3, .92, .5] },
  angry: { mad: 1, smile: -.7, lean: .08, handL: [-.55, .2, .25], handR: [.55, .2, .25] }, surprised: { round: .9, brow: 1.3, lean: -.06 }, thinking: { look: [.7, .8], brow: .4, smile: -.1, tilt: .1, handR: [.24, 1.02, .52] },
  confused: { tilt: .24, brow: .6, mad: .25, smile: -.3, look: [-.4, .3] }, nervous: { wob: 1, brow: -.6, smile: -.2, cry: .35, look: [.6, 0] }, tired: { shut: .5, brow: -.6, smile: -.3, nod: .16, lean: .08 },
  sleep: { shut: 1, smile: .15, nod: .22, tilt: .12 }, yawn: { yawn: 1 }, shy: { look: [-.6, -.6], smile: .4, turn: -.35, nod: .12 }, love: { smile: 1, shut: .25, tilt: .12, handL: [-.12, .62, .5], handR: [.12, .62, .5] }, shout: { round: 1, mad: 1, lean: .14, handL: [-.3, 1.0, .55], handR: [.3, 1.0, .55] },
};
export const MOOD_NAMES = Object.keys(MOODS);
export function mood(name, k = 1, t = 0, seed = 0) {
  const m = MOODS[name]; if (!m) throw new Error(`немає настрою ${name}. Є: ${MOOD_NAMES.join(', ')}`); k = clamp(k);
  const x = (t + seed * 1.37) % 3.3, out = { smile: mix(.3, m.smile ?? .3, k), breath: Math.sin(t * 1.9 + seed), tilt: .03 * Math.sin(t * .8 + seed * 2), shut: x < .16 ? Math.sin(x / .16 * Math.PI) : 0 };
  for (const [n, v] of Object.entries(m)) { if (n === 'smile') continue; if (n === 'handL' || n === 'handR') { const r = [n === 'handL' ? -.56 : .56, .02, .14]; if (k > .01) out[n] = v.map((a, i) => mix(r[i], a, k)); } else if (Array.isArray(v)) out[n] = v.map(a => a * k); else out[n] = n === 'shut' ? Math.max(out.shut, v * k) : (n === 'tilt' ? out.tilt : 0) + v * k; }
  return out;
}

const FOLK = {
  nico: { skin: '#f3cda9', top: '#ffb52e', hair: 'curl', hairColor: '#3a2a63' }, ana: { skin: '#8d5a3c', top: '#ff6f59', hair: 'bun', hairColor: '#231815' },
  leo: { skin: '#f0c3a0', top: '#7bc8a4', hair: 'bald', hairColor: '#d9d4cc', beard: true }, marta: { skin: '#d79a6c', top: '#b98cf0', hair: 'bob', hairColor: '#5b2c22', glasses: true },
  omar: { skin: '#6d4430', top: '#5aa9e6', hair: 'flat', hairColor: '#17131a' }, lucia: { skin: '#f5d3b6', top: '#ff9fb2', hair: 'bob', hairColor: '#d9822b' }, pau: { skin: '#c98d63', top: '#e8e2d3', hair: 'cap', hairColor: '#e4572e' },
  doctor: { skin: '#f0c3a0', top: '#ff6f59', hair: 'bald', hairColor: '#e8e2d9', coat: true, glasses: true, beard: true }, scientist: { skin: '#8d5a3c', top: '#5aa9e6', hair: 'bun', hairColor: '#231815', coat: true },
  cat: { animal: 'cat', skin: '#f39a3d', top: '#f39a3d', legs: '#f39a3d', hair: 'none', hairColor: '#c96f1c' }, lion: { animal: 'lion', skin: '#f2b94f', top: '#f2b94f', legs: '#f2b94f', hair: 'none', hairColor: '#a8501f' },
};
export const FOLK_NAMES = Object.keys(FOLK);
export function person(K, parent, name = 'nico', pos = [0, 0, 0], { turn = 0, scale = 1, ...look } = {}, seed = 0) {
  if (!FOLK[name]) throw new Error(`немає персонажа ${name}. Є: ${FOLK_NAMES.join(', ')}`);
  const g = makeHero(K, parent, { ...FOLK[name], ...look }); g.position.set(...pos); g.rotation.y = turn; g.scale.setScalar(scale);
  g.feel = (n = 'calm', k = 1, extra = {}) => g.pose({ ...mood(n, k, clock.t, seed), ...extra }); // настрій із силою k; extra перекриває будь-яке поле
  return g;
}
