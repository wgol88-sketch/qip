// Набір деталей, з яких Claude складає 3D-сцени. Опис для Claude: API.md
import * as T from 'three';
import { RoundedBoxGeometry } from './vendor/RoundedBoxGeometry.js';

let seed = 7;
export const reseed = () => { seed = 7; };
const rnd = (a = 0, b = 1) => { seed = (seed * 16807) % 2147483647; return a + (b - a) * seed / 2147483647; };
const canvas = (w, h, draw, srgb = true) => {
  const c = document.createElement('canvas'); c.width = w; c.height = h; draw(c.getContext('2d'), w, h);
  const t = new T.CanvasTexture(c); if (srgb) t.colorSpace = T.SRGBColorSpace; t.anisotropy = 8; return t;
};
const wrap = (t, x, y) => { t.wrapS = t.wrapT = T.RepeatWrapping; t.repeat.set(x, y); return t; };
const brushed = wrap(canvas(512, 512, g => {
  g.fillStyle = '#9a9a9a'; g.fillRect(0, 0, 512, 512);
  for (let i = 0; i < 5000; i++) { const v = rnd() > .5 ? 255 : 40; g.fillStyle = `rgba(${v},${v},${v},${rnd() * .12})`; g.fillRect(rnd() * 512, rnd() * 512, 20 + rnd() * 140, 1); }
}, false), 1, 1);
const speck = wrap(canvas(512, 512, g => {
  g.fillStyle = '#fff'; g.fillRect(0, 0, 512, 512);
  for (let i = 0; i < 9000; i++) { const v = 150 + rnd() * 105; g.fillStyle = `rgba(${v},${v},${v},.5)`; g.fillRect(rnd() * 512, rnd() * 512, 1 + rnd() * 3, 1 + rnd() * 3); }
}), 1, 1);
const planks = wrap(canvas(512, 512, g => {
  for (let i = 0; i < 8; i++) { const v = 190 + rnd() * 60; g.fillStyle = `rgb(${v},${v},${v})`; g.fillRect(i * 64, 0, 64, 512); g.fillStyle = '#5558'; g.fillRect(i * 64, 0, 2, 512); }
  for (let i = 0; i < 1500; i++) { g.fillStyle = `rgba(40,30,20,${rnd() * .16})`; g.fillRect(rnd() * 512, rnd() * 512, 1, 20 + rnd() * 120); }
}), 1, 1);

const PRESET = {
  steel: [0xaeb9c9, .92, .48, brushed], dark: [0x46536b, .8, .6, brushed], navy: [0x34425a, .75, .65, brushed], iron: [0x3b3f47, .7, .7, brushed],
  brass: [0xc99a4b, .95, .38], copper: [0xc0693f, .95, .36], gold: [0xffc24a, 1, .28], black: [0x141a24, .5, .5], white: [0xcfd3d8, .05, .6],
  red: [0xb5341f, .2, .5], green: [0x4d7a4b, .1, .7], blue: [0x3f6fae, .2, .5], yellow: [0xd9a227, .2, .5], orange: [0xff7a1c, .3, .4],
  rubber: [0x1c1d20, 0, .9], fabric: [0xb9a27a, 0, .95], skin: [0xc48f6c, 0, .7], ivory: [0xcfc6b2, .05, .5],
  wood: [0x8a5a34, 0, .75, null, planks], darkwood: [0x4a2f1f, 0, .7, null, planks], stone: [0x8b8d90, 0, .95, null, speck],
  concrete: [0x9b9a96, 0, .95, null, speck], brick: [0x8f4a34, 0, .95, null, speck], grass: [0x5b7a43, 0, 1, null, speck],
  sand: [0xc2a878, 0, 1, null, speck], snow: [0xd6dee8, 0, .9, null, speck], asphalt: [0x3a3c41, 0, .95, null, speck],
};
function mat(m = 'steel') {
  if (m && m.isMaterial) return m;
  if (typeof m === 'number' || (typeof m === 'string' && m[0] === '#')) m = { color: m };
  if (m === 'glass') m = { color: 0xbfe0ff, metal: .1, rough: .08, opacity: .22 };
  if (m === 'water') m = { color: 0x2f7fb5, metal: .2, rough: .15, opacity: .72 };
  if (m === 'fire') m = { color: 0xff7a1c, glow: 1.6, rough: 1 };
  if (m === 'light') m = { color: 0xffe2a8, glow: 2, rough: 1 };
  if (typeof m === 'string') { const p = PRESET[m] || PRESET.steel; return new T.MeshStandardMaterial({ color: p[0], metalness: p[1], roughness: p[2], roughnessMap: p[3] || null, map: p[4] || null }); }
  const base = m.base ? mat(m.base) : new T.MeshStandardMaterial({ metalness: .2, roughness: .6 });
  if (m.color !== undefined) base.color.set(m.color);
  if (m.metal !== undefined) base.metalness = m.metal;
  if (m.rough !== undefined) base.roughness = m.rough;
  if (m.glow) { base.emissive.set(m.color ?? 0xff7a1c); base.emissiveIntensity = m.glow; }
  if (m.opacity !== undefined && m.opacity < 1) { base.transparent = true; base.opacity = m.opacity; base.depthWrite = false; }
  if (m.double) base.side = T.DoubleSide;
  return base;
}
const place = (o, pos = [0, 0, 0], rot) => { o.position.set(...pos); if (rot) o.rotation.set(...rot); return o; };
const add = (parent, geo, m, pos, rot) => {
  const o = place(new T.Mesh(geo, mat(m)), pos, rot); o.castShadow = !o.material.transparent; o.receiveShadow = true; parent.add(o); return o;
};
const alongAxis = (geo, axis) => { if (axis === 'x') geo.rotateZ(-Math.PI / 2); if (axis === 'z') geo.rotateX(Math.PI / 2); return geo; };
const v3 = p => p.isVector3 ? p : new T.Vector3(...p);
const curve = (pts, closed = false, straight = false) => {
  pts = pts.map(v3); if (!straight) return new T.CatmullRomCurve3(pts, closed, 'catmullrom', .5);
  const c = new T.CurvePath(); for (let i = 1; i < pts.length; i++) c.add(new T.LineCurve3(pts[i - 1], pts[i])); return c;
};
const shape = (pts, holes = []) => {
  const s = new T.Shape(pts.map(p => new T.Vector2(...p)));
  for (const h of holes) { const p = new T.Path(); if (Array.isArray(h)) p.setFromPoints(h.map(q => new T.Vector2(...q))); else p.absarc(h.x || 0, h.y || 0, h.r, 0, Math.PI * 2, true); s.holes.push(p); }
  return s;
};
const extrude = (s, depth, bevel = .02) => { const b = Math.min(bevel, depth * .3); const g = new T.ExtrudeGeometry(s, { depth: depth - 2 * b, bevelEnabled: b > 0, bevelSize: b, bevelThickness: b, bevelSegments: 2, curveSegments: 40 }); g.translate(0, 0, -(depth - 2 * b) / 2); return g; };
const hidden = o => { o.traverse(x => { x.userData.noBounds = true; }); return o; };

export function makeKit(root, state) {
  const K = {
    T, mat, rnd, root,
    clamp: (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)),
    mix: (a, b, k) => a + (b - a) * k,
    smooth: (x, a = 0, b = 1) => { x = K.clamp((x - a) / (b - a)); return x * x * x * (x * (x * 6 - 15) + 10); },
    group: (parent = root, pos, rot) => { const g = place(new T.Group(), pos, rot); parent.add(g); return g; },
    box: (p, [w, h, d], m, pos, { r = .03, rot } = {}) => add(p, new RoundedBoxGeometry(w, h, d, 3, Math.min(r, w / 2.1, h / 2.1, d / 2.1)), m, pos, rot),
    cyl: (p, r, h, m, pos, { axis = 'y', top = r, open = false, sides = 48, rot } = {}) => add(p, alongAxis(new T.CylinderGeometry(top, r, h, sides, 1, open), axis), open ? Object.assign(mat(m), { side: T.DoubleSide }) : m, pos, rot),
    cone: (p, r, h, m, pos, { axis = 'y', rot } = {}) => add(p, alongAxis(new T.ConeGeometry(r, h, 48), axis), m, pos, rot),
    sphere: (p, r, m, pos, { scale } = {}) => { const o = add(p, new T.SphereGeometry(r, 40, 28), m, pos); if (scale) o.scale.set(...scale); return o; },
    torus: (p, R, r, m, pos, { axis = 'z', arc = 1, rot } = {}) => { const g = new T.TorusGeometry(R, r, 20, 72, arc * Math.PI * 2); if (axis === 'y') g.rotateX(Math.PI / 2); if (axis === 'x') g.rotateY(Math.PI / 2); return add(p, g, m, pos, rot); },
    tube: (p, pts, r, m, { closed = false, straight = false } = {}) => add(p, new T.TubeGeometry(curve(pts, closed, straight), Math.max(32, pts.length * 14), r, 14, closed), m),
    lathe: (p, profile, m, pos, { arc = 1, start = 0, axis = 'y', rot } = {}) => { const mm = mat(m); mm.side = T.DoubleSide; return add(p, alongAxis(new T.LatheGeometry(profile.map(q => new T.Vector2(...q)), 72, start * Math.PI * 2, arc * Math.PI * 2), axis), mm, pos, rot); },
    // Труба зі стінкою; arc < 1 дає розріз
    pipe: (p, outer, inner, length, m, pos, { arc = 1, start = 0, axis = 'y', rot } = {}) => {
      const h = length / 2; return K.lathe(p, [[inner, -h], [outer, -h], [outer, h], [inner, h], [inner, -h]], m, pos, { arc, start, axis, rot });
    },
    plate: (p, pts, depth, m, pos, { holes = [], bevel = .02, rot } = {}) => add(p, extrude(shape(pts, holes), depth, bevel), m, pos, rot),
    disc: (p, r, depth, m, pos, { holes = [], axis = 'z', rot } = {}) => {
      const s = new T.Shape(); s.absarc(0, 0, r, 0, Math.PI * 2); shape([[0, 0]], holes).holes.forEach(h => s.holes.push(h));
      const g = extrude(s, depth); if (axis === 'y') g.rotateX(-Math.PI / 2); if (axis === 'x') g.rotateY(Math.PI / 2); return add(p, g, m, pos, rot);
    },
    gear: (p, r, depth, m, pos, { teeth = 20, bore = r * .18, holes = 0, axis = 'z', tooth = r * .14, rot } = {}) => {
      const pts = []; for (let i = 0; i < teeth; i++) for (const [o, q] of [[-.27, r - tooth], [-.15, r], [.15, r], [.27, r - tooth]]) { const a = (i + o) / teeth * Math.PI * 2; pts.push([Math.cos(a) * q, Math.sin(a) * q]); }
      const hs = [{ r: bore }]; for (let i = 0; i < holes; i++) { const a = i / holes * Math.PI * 2; hs.push({ x: Math.cos(a) * r * .52, y: Math.sin(a) * r * .52, r: r * .13 }); }
      const g = extrude(shape(pts, hs), depth, .01); if (axis === 'y') g.rotateX(-Math.PI / 2); if (axis === 'x') g.rotateY(Math.PI / 2); return add(p, g, m, pos, rot);
    },
    // Пружина вздовж +Y від точки pos; o.setLength(L) стискає її
    spring: (p, r, length, m, pos, { coils = 7, wire = r * .16, rot } = {}) => {
      const pts = []; for (let i = 0; i <= coils * 16; i++) { const a = i / 16 * Math.PI * 2; pts.push([Math.cos(a) * r, i / (coils * 16), Math.sin(a) * r]); }
      const o = add(p, new T.TubeGeometry(curve(pts), coils * 26, wire, 8), m, pos, rot); o.scale.y = length;
      // товщина дроту не сплющується разом із довжиною
      const g = o.geometry, nor = g.attributes.normal, ps = g.attributes.position, base = Float32Array.from(ps.array), w = wire;
      for (let i = 0; i < ps.count; i++) base[i * 3 + 1] = base[i * 3 + 1] - nor.getY(i) * w;
      o.setLength = L => { L = Math.max(.02, L); o.scale.y = L; for (let i = 0; i < ps.count; i++) ps.setY(i, base[i * 3 + 1] + nor.getY(i) * w / L); ps.needsUpdate = true; g.computeBoundingBox(); g.computeBoundingSphere(); };
      o.setLength(length); return o;
    },
    // Пряма тяга чи трос між двома точками; o.set(a, b)
    rod: (p, a, b, r, m) => {
      const o = add(p, new T.CylinderGeometry(r, r, 1, 20), m); const up = new T.Vector3(0, 1, 0);
      o.set = (a, b) => { a = v3(a); b = v3(b); const d = b.clone().sub(a), l = Math.max(1e-4, d.length()); o.position.copy(a).addScaledVector(d, .5); o.quaternion.setFromUnitVectors(up, d.divideScalar(l)); o.scale.set(1, l, 1); }; o.set(a, b); return o;
    },
    // Гнучка стрічка, трос чи пластина, форму якої змінюють щокадру; o.set(points)
    ribbon: (p, pts, r, m, { flat = 1 } = {}) => {
      const n = 60, make = pts => { const g = new T.TubeGeometry(curve(pts), n, r, 10); if (flat !== 1) { const q = g.attributes.position; for (let i = 0; i < q.count; i++) q.setZ(i, q.getZ(i) * flat); g.computeVertexNormals(); } return g; };
      const o = add(p, make(pts), m); o.set = pts => { o.geometry.dispose(); o.geometry = make(pts); }; return o;
    },
    sign: (p, text, m = {}, pos, rot) => {
      const { w = 2, h = .6, color = '#f4f1ea', bg = '#1d2738', size = .55 } = m;
      const t = canvas(1024, Math.round(1024 * h / w), (g, W, H) => { if (bg) { g.fillStyle = bg; g.fillRect(0, 0, W, H); } g.fillStyle = color; g.textAlign = 'center'; g.textBaseline = 'middle'; let s = H * size; do { g.font = `800 ${s}px Inter`; s *= .94; } while (g.measureText(text).width > W * .92); g.fillText(text, W / 2, H / 2); });
      return add(p, new T.PlaneGeometry(w, h), new T.MeshStandardMaterial({ map: t, transparent: !bg, roughness: .6, side: T.DoubleSide }), pos, rot);
    },
    // Циферблат обличчям до +Z. from..to: числа шкали, sweep: частка кола
    dial: (p, r, pos, { from = 0, to = 12, step = 1, minor = 5, sweep = 1, start = 0, bg = '#cfc6b2', color = '#1a2233', rot } = {}) => {
      const f = canvas(1024, 1024, g => {
        g.translate(512, 512); g.fillStyle = bg; g.beginPath(); g.arc(0, 0, 510, 0, 7); g.fill(); g.fillStyle = color; g.textAlign = 'center';
        const n = Math.round((to - from) / step), full = sweep >= .999;
        for (let i = 0; i <= n * minor; i++) { if (full && i === n * minor) break; const big = i % minor === 0; g.save(); g.rotate((start + i / (n * minor) * sweep) * Math.PI * 2); g.fillRect(big ? -6 : -2.5, -480, big ? 12 : 5, big ? 64 : 34); if (big) { g.font = '800 92px Inter'; g.fillText(String(+(from + i / minor * step).toFixed(2)), 0, -315); } g.restore(); }
      });
      const o = K.group(p, pos, rot); add(o, alongAxis(new T.CylinderGeometry(r * 1.07, r * 1.07, r * .12, 72), 'z'), 'steel', [0, 0, -r * .07]);
      add(o, new T.CircleGeometry(r, 72), new T.MeshStandardMaterial({ map: f, roughness: .5 }), [0, 0, .004]); return o;
    },
    // Фігурка заввишки ~1.75 * scale, ноги на pos, обличчям до +Z
    person: (p, m = '#b9c3d0', pos, { hat, pose = 'stand', scale = 1, turn = 0 } = {}) => {
      const g = K.group(p, pos, [0, turn, 0]); g.scale.setScalar(scale * .5); const b = mat(m);
      const cap = (r, l, x, y, z, rx = 0, rz = 0) => add(g, new T.CapsuleGeometry(r, l, 6, 18), b, [x, y, z], [rx, 0, rz]);
      const sit = pose === 'sit', dy = sit ? -.75 : 0;
      for (const s of [-1, 1]) {
        if (sit) { cap(.17, .6, s * .22, .85, .38, 1.57); cap(.15, .6, s * .22, .42, .78); } else cap(.17, 1.2, s * .22, .8, 0);
        const up = pose === 'handsup', pt = (pose === 'point' && s > 0) || pose === 'reach';
        if (up) cap(.12, 1.05, s * .52, 3.15, .1, 0, -s * .25); else if (pt) cap(.12, 1.05, s * .45, 2.45 + dy, .62, 1.45); else cap(.12, 1.05, s * .52, 2.05 + dy, 0, 0, s * .12);
      }
      cap(.38, .95, 0, 2.05 + dy, 0).scale.z = .7; add(g, new T.SphereGeometry(.31, 28, 20), b, [0, 3.2 + dy, 0]);
      if (hat) { const h = mat('black'); if (hat === 'helmet') add(g, new T.SphereGeometry(.36, 28, 14, 0, 7, 0, 1.6), mat('yellow'), [0, 3.25 + dy, 0]); else { add(g, new T.CylinderGeometry(.54, .54, .05, 36), h, [0, 3.38 + dy, 0]); add(g, new T.CylinderGeometry(.27, .31, hat === 'top' ? .6 : .32, 28), h, [0, (hat === 'top' ? 3.68 : 3.55) + dy, 0]); } }
      return g;
    },
    // Потік кульок уздовж шляху; виклич o.set(t, amount) в apply
    flow: (p, pts, { count = 24, size = .06, color = 0xffa030, speed = .25, glow = .9, straight = false } = {}) => {
      const c = curve(pts, false, straight), o = new T.InstancedMesh(new T.SphereGeometry(size, 14, 10), mat({ color, glow }), count), M = new T.Matrix4(); p.add(o); hidden(o);
      o.frustumCulled = false; o.set = (t, amount = 1) => { for (let i = 0; i < count; i++) { const u = (((i / count + t * speed) % 1) + 1) % 1, q = c.getPointAt(u), s = i / count < amount ? Math.min(1, u * 12, (1 - u) * 12) : 0; M.makeScale(s, s, s).setPosition(q); o.setMatrixAt(i, M); } o.instanceMatrix.needsUpdate = true; }; o.set(0); return o;
    },
    // smoke | steam | sparks | rain | snow | bubbles у коробці size навколо pos; o.set(t, amount)
    particles: (p, kind, pos, size = [2, 2, 2], { count = 60, color } = {}) => {
      const D = { smoke: [.28, 0x6b7280, .25, .5, 1], steam: [.24, 0xe8eef5, .25, .7, 1], sparks: [.03, 0xffb040, 1, 1.6, 0], rain: [.02, 0x9fc4ea, .55, -3, 0], snow: [.035, 0xffffff, .9, -.35, 0], bubbles: [.06, 0xbfe6ff, .5, .6, 0] }[kind] || [.05, 0xffffff, 1, .5, 0];
      const geo = new T.SphereGeometry(D[0], 12, 9); if (kind === 'rain') geo.scale(.5, 9, .5);
      const o = new T.InstancedMesh(geo, mat({ color: color ?? D[1], opacity: D[2], rough: 1, glow: kind === 'sparks' ? 2 : 0 }), count), M = new T.Matrix4(); place(o, pos); p.add(o); hidden(o); o.frustumCulled = false;
      const s = Array.from({ length: count }, () => [rnd(-.5, .5), rnd(), rnd(-.5, .5), rnd(.7, 1.3), rnd(0, 6)]);
      o.set = (t, amount = 1) => { s.forEach((q, i) => { const u = (((q[1] + t * D[3] * q[3] / size[1]) % 1) + 1) % 1, grow = D[4] ? .4 + u * 1.5 : 1, on = i / count < amount ? grow * Math.min(1, u * 6, (1 - u) * 6) : 0; M.makeScale(on, on, on).setPosition(q[0] * size[0] * (D[4] ? .4 + u : 1) + (kind === 'rain' ? 0 : Math.sin(t + q[4]) * .08), (u - .5) * size[1], q[2] * size[2] * (D[4] ? .4 + u : 1)); o.setMatrixAt(i, M); }); o.instanceMatrix.needsUpdate = true; }; o.set(0); return o;
    },
    // Поверхня води з хвилями; o.set(t, height)
    sea: (p, [w, d], pos, { color = 0x1f5f8f, wave = .12 } = {}) => {
      const g = new T.PlaneGeometry(w, d, 110, 110).rotateX(-Math.PI / 2), o = add(p, g, { color, metal: .35, rough: .22, opacity: .88 }, pos), q = g.attributes.position, b = Float32Array.from(q.array); hidden(o); o.castShadow = false;
      o.set = (t, k = 1) => { for (let i = 0; i < q.count; i++) { const x = b[i * 3], z = b[i * 3 + 2]; q.setY(i, k * wave * (Math.sin(x * .9 + t * 1.3) + .6 * Math.sin(z * 1.4 - t * 1.1 + x * .4) + .3 * Math.sin((x + z) * 2.7 + t * 2))); } q.needsUpdate = true; g.computeVertexNormals(); }; o.set(0); return o;
    },
    ground: (m = 'concrete', y = 0, size = 120) => { const k = mat(m); if (k.map) { k.map = k.map.clone(); wrap(k.map, size / 5, size / 5); } const o = add(root, new T.PlaneGeometry(size, size), k, [0, y, 0], [-Math.PI / 2, 0, 0]); o.castShadow = false; state.ground = y; return hidden(o); },
    wall: (m = 'navy', z = -8, y = 0, { w = 80, h = 24 } = {}) => { const o = add(root, new T.PlaneGeometry(w, h), m, [0, y + h / 2, z]); o.castShadow = false; return hidden(o); },
    tree: (p, pos, scale = 1, kind = 'round') => { const g = K.group(p, pos); g.scale.setScalar(scale); K.cyl(g, .12, 1, 'darkwood', [0, .5, 0], { top: .08 }); if (kind === 'pine') for (let i = 0; i < 3; i++) K.cone(g, .75 - i * .18, 1, 'green', [0, 1.2 + i * .55, 0]); else for (let i = 0; i < 5; i++) K.sphere(g, rnd(.4, .6), 'green', [rnd(-.4, .4), 1.4 + rnd(0, .6), rnd(-.4, .4)]); return g; },
    building: (p, [w, h, d], pos, { m = 'brick', floors = 4, cols = 4, lit = .3 } = {}) => { const g = K.group(p, pos); K.box(g, [w, h, d], m, [0, h / 2, 0], { r: .02 }); const on = mat({ color: 0xffd48a, glow: .8 }), off = mat('black'); for (let i = 0; i < floors; i++) for (let j = 0; j < cols; j++) K.box(g, [w / cols * .5, h / floors * .5, .06], rnd() < lit ? on : off, [(j + .5) / cols * w - w / 2, (i + .55) / floors * h, d / 2], { r: .01 }); return g; },
    arrow: (p, a, b, m = { color: 0xff4a22, glow: .5 }, r = .05) => { const g = K.group(p), A = v3(a), B = v3(b), d = B.clone().sub(A), l = d.length(); add(g, new T.CylinderGeometry(r, r, l - r * 5, 20), m, [0, (l - r * 5) / 2, 0]); add(g, new T.ConeGeometry(r * 2.6, r * 6, 28), m, [0, l - r * 3, 0]); g.position.copy(A); g.quaternion.setFromUnitVectors(new T.Vector3(0, 1, 0), d.normalize()); return g; },
    lamp: (p, pos, { color = 0xffc070, power = 30, reach = 14 } = {}) => { const o = new T.PointLight(color, power, reach, 1.7); o.position.set(...pos); p.add(o); return o; },
    noBounds: hidden,
  };
  return K;
}
