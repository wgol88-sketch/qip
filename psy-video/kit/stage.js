// Двигун: грає модуль сцени кадр за кадром. Будь-який кадр рахується незалежно, тому рендер іде паралельно.
import * as T from 'three';
import { RoomEnvironment } from './vendor/RoomEnvironment.js';
import { makeKit, reseed } from './kit.js';
import { makeProps } from './props.js';
import { person, clock, MOOD_NAMES, FOLK_NAMES } from './hero.js';

const fail = (where, e) => { throw new Error(`${where}: ${e && e.message || e}` + (e && e.stack ? '\n' + e.stack.split('\n').filter(l => l.includes('scene.js')).slice(0, 3).join('\n') : '')); };
const cl = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), ss = (x, a, b) => { x = cl((x - a) / Math.max(1e-6, b - a)); return x * x * x * (x * (x * 6 - 15) + 10); }, mix = (a, b, k) => a + (b - a) * k;
// кімната: [стіна, підлога]. Колір кадру задає настрій сцени
const LOOKS = {
  coral: ['#ff7a5c', '#f0654a'], teal: ['#2f7f86', '#24666f'], sea: ['#19a7a0', '#128d87'], violet: ['#8f7be0', '#7a66cc'], mustard: ['#ffb52e', '#f2a11a'], pink: ['#e2568c', '#cc4479'],
  green: ['#3f8f5f', '#357a50'], blue: ['#4a5fc1', '#3b4da6'], cream: ['#f3dfc0', '#e8cfa8'], night: ['#2b3270', '#222859'], dark: ['#33284f', '#291f42'],
};
const DIM = { night: .62, dark: .55 };
const INK = '#231a2e', YELLOW = '#ffd54a', RED = '#ff4f5e';

window.boot = async (sceneUrl, tl) => {
  const W = tl.width, H = tl.height, U = Math.min(W, H) / 1080, tall = H > W;
  await Promise.all([`800 40px Inter`, `500 20px Mono`].map(f => document.fonts.load(f, 'AaЖї')));
  const r = new T.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true, powerPreference: 'high-performance' });
  r.setSize(W, H); r.shadowMap.enabled = true; r.shadowMap.type = T.PCFSoftShadowMap; r.toneMapping = T.ACESFilmicToneMapping;
  const S = new T.Scene(), root = new T.Group(), cam = new T.PerspectiveCamera(32, W / H, .05, 2000); S.add(root);
  r.toneMapping = T.NeutralToneMapping; S.environment = new T.PMREMGenerator(r).fromScene(new RoomEnvironment(), .04).texture;
  const key = new T.DirectionalLight(0xfff0dc, 2.3), rim = new T.DirectionalLight(0xbcd4ff, 1.1), hemi = new T.HemisphereLight(0xffffff, 0xffd9b8, .5);
  key.castShadow = true; key.shadow.mapSize.set(2048, 2048); key.shadow.bias = -.0005; key.shadow.radius = 6; S.add(key, key.target, rim, rim.target, hemi);
  const plain = () => new T.MeshStandardMaterial({ roughness: 1, metalness: 0, envMapIntensity: .8 }), floor = new T.Mesh(new T.PlaneGeometry(400, 200), plain()), back = new T.Mesh(new T.PlaneGeometry(400, 160), plain());
  floor.rotation.x = -Math.PI / 2; floor.receiveShadow = back.receiveShadow = true; S.add(floor, back);

  reseed(); const state = { ground: 0, tints: [], people: [] }, K = makeKit(root, state); makeProps(K, state); K.moods = MOOD_NAMES; K.people = FOLK_NAMES;
  K.person = (parent, name, pos, opts) => { const g = person(K, parent, name, pos, opts, state.people.length); state.people.push(g); return g; };
  let film; try { film = (await import(sceneUrl)).default(K); } catch (e) { fail('create', e); }
  if (!film || !Array.isArray(film.shots)) throw new Error('create: модуль має повернути { parts, vars, apply, shots }');
  const parts = film.parts || {}, vars = film.vars || {}, shots = film.shots;
  if (shots.length !== tl.lines.length) throw new Error(`shots: потрібно рівно ${tl.lines.length}, є ${shots.length}`);
  for (const [n, o] of Object.entries(parts)) if (!o || !o.isObject3D) throw new Error(`parts.${n} не є об'єктом сцени`);
  const need = (n, i) => parts[n] || fail(`shots[${i}]`, `немає parts.${n}. Є: ${Object.keys(parts).join(', ')}`);
  shots.forEach((s, i) => {
    if (!s.view) throw new Error(`shots[${i}]: немає view`);
    for (const n of [...(s.view.on || []), ...(s.to?.on || []), ...(s.glow || []), ...(s.ghost || []), ...(s.hide || []), ...(s.labels || []).map(l => l.part)]) need(n, i);
    for (const n of Object.keys({ ...s.set, ...s.start })) if (!(n in vars)) throw new Error(`shots[${i}]: змінної ${n} немає у vars`);
    if (s.look && !LOOKS[s.look]) throw new Error(`shots[${i}]: невідомий look ${s.look}`);
  });
  // власний матеріал для кожної деталі, щоб підсвітка й прозорість не зачіпали сусідів
  const meshes = []; root.traverse(o => { if (o.isMesh) { o.material = o.material.clone(); const m = o.material; meshes.push([o, { e: m.emissive?.clone(), i: m.emissiveIntensity, o: m.opacity, t: m.transparent, d: m.depthWrite, c: m.color.clone(), s: o.castShadow }]); } });
  floor.visible = back.visible = film.room !== false; back.position.set(0, 60, film.wall ?? -4);
  const base = []; root.traverse(o => base.push([o, o.position.clone(), o.quaternion.clone(), o.scale.clone(), o.visible]));

  const span = i => [tl.lines[i].start, i + 1 < tl.lines.length ? tl.lines[i + 1].start : tl.duration];
  const at = t => { let i = 0; while (i + 1 < tl.lines.length && t >= tl.lines[i + 1].start) i++; const [a, b] = span(i); return [i, i || t > a ? cl((t - a) / (b - a)) : 0]; };
  const valuesAt = (i, p) => {
    const v = { ...vars };
    for (let k = 0; k <= i; k++) { Object.assign(v, shots[k].start); for (const [n, a] of Object.entries(shots[k].set || {})) { const [to, f = .15, u = .85] = Array.isArray(a) ? a : [a]; v[n] = typeof to === 'number' ? mix(v[n], to, k < i ? 1 : ss(p, f, u)) : to; } }
    return v;
  };
  const pose = (i, p, t) => {
    for (const [o, a, q, s, vis] of base) { o.position.copy(a); o.quaternion.copy(q); o.scale.copy(s); o.visible = vis; }
    const v = valuesAt(i, p); clock.t = t; state.tints.length = 0;
    for (const g of state.people) g.feel(); // хто не названий в apply, той просто спокійно дихає
    try { film.apply && film.apply(v, t, p, i); } catch (e) { fail(`apply у shots[${i}]`, e); }
    for (const n of shots[i].hide || []) parts[n].visible = false;
    root.updateMatrixWorld(true); return v;
  };
  const bounds = names => {
    const b = new T.Box3(), one = new T.Box3();
    for (const n of names) parts[n].traverse(o => { if (!o.isMesh || (o.userData.noBounds && !names.length)) return; if (o.userData.noBounds && parts[n] !== o) return; let q = o; while (q) { if (!q.visible) return; q = q.parent; } if (o.isInstancedMesh) return; if (!o.geometry.boundingBox) o.geometry.computeBoundingBox(); one.copy(o.geometry.boundingBox).applyMatrix4(o.matrixWorld); b.union(one); });
    if (b.isEmpty()) b.set(new T.Vector3(-1, -1, -1), new T.Vector3(1, 1, 1)); return b;
  };
  // камера рахується з того, що треба показати, тому предмет завжди в кадрі
  const frame = view => {
    const b = bounds(view.on?.length ? view.on : Object.keys(parts)), c = b.getCenter(new T.Vector3()), dir = new T.Vector3(...(view.dir || [.6, .35, 1])).normalize(), fov = view.fov || 32;
    if (view.shift) c.add(new T.Vector3(...view.shift));
    const right = new T.Vector3().crossVectors(new T.Vector3(0, 1, 0), dir); if (right.lengthSq() < 1e-5) right.set(1, 0, 0); right.normalize(); const up = new T.Vector3().crossVectors(dir, right);
    const tv = Math.tan(fov * Math.PI / 360) * (tall ? .7 : view.words ? .76 : .92), th = Math.tan(fov * Math.PI / 360) * W / H * .92, k = cl(view.fill || .75, .15, 3); let d = .3;
    for (let i = 0; i < 8; i++) { const q = new T.Vector3(i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z).sub(c); d = Math.max(d, q.dot(dir) * Math.min(1, k) + Math.max(Math.abs(q.dot(right)) / th, Math.abs(q.dot(up)) / tv) / k); }
    return { c, dir, d, fov, R: b.getSize(new T.Vector3()).length() / 2 };
  };
  const blend = (A, B, k) => { const dir = A.dir.clone().lerp(B.dir, k); if (dir.lengthSq() < 1e-3) dir.copy(B.dir); return { c: A.c.clone().lerp(B.c, k), dir: dir.normalize(), d: Math.exp(mix(Math.log(A.d), Math.log(B.d), k)), fov: mix(A.fov, B.fov, k), R: mix(A.R, B.R, k) }; };
  // камера веде рухому деталь: положення знімаються у дев'яти точках сцени й згладжуються
  const N = 8, track = (i, view) => { const q = []; for (let n = 0; n <= N; n++) { pose(i, n / N, mix(...span(i), n / N)); q.push(frame({ words: shots[i].title || shots[i].plate, ...view })); } const d = Math.max(...q.map(x => x.d)), at = n => q[cl(n, 0, N)].c; return q.map((x, n) => ({ ...x, d, c: at(n).clone().multiplyScalar(2).add(at(n - 1)).add(at(n + 1)).add(at(n - 2)).add(at(n + 2)).divideScalar(6) })); };
  const cams = shots.map((s, i) => [track(i, s.view), s.to && track(i, { ...s.view, ...s.to })]);
  const along = (q, p) => { const x = p * N, n = Math.min(N - 1, Math.floor(x)), k = x - n; return blend(q[n], q[n + 1], k * k * (3 - 2 * k)); };
  const camAt = (i, p) => { const [A, B] = cams[i]; let q = along(A, p); if (B) q = blend(q, along(B, p), ss(p, .05, .95)); else q.d *= 1.02 - .06 * p; if (shots[i].glide && i) { const [C, D] = cams[i - 1]; q = blend(along(D || C, 1), q, ss(p, 0, .35)); } return q; };
  // підпис тримається за точку на поверхні деталі, а не за порожній центр
  const anchors = new Map(), anchor = (i, name) => {
    const id = i + name; if (!anchors.has(id)) { const c = bounds([name]).getCenter(new T.Vector3()), v = new T.Vector3(); let best = null, bd = 1e9; parts[name].traverse(o => { const a = o.isMesh && !o.isInstancedMesh && o.geometry.attributes.position; if (!a) return; for (let n = 0; n < a.count; n += Math.ceil(a.count / 400)) { const d = v.fromBufferAttribute(a, n).applyMatrix4(o.matrixWorld).distanceTo(c) + .3 * v.distanceTo(cam.position); if (d < bd) { bd = d; best = [o, n]; } } }); anchors.set(id, best); }
    const b = anchors.get(id); return b && b[1] < b[0].geometry.attributes.position.count ? new T.Vector3().fromBufferAttribute(b[0].geometry.attributes.position, b[1]).applyMatrix4(b[0].matrixWorld) : bounds([name]).getCenter(new T.Vector3());
  };

  const out = document.createElement('canvas'); out.width = W; out.height = H; const g = out.getContext('2d', { willReadFrequently: true });
  const pop = (x, a, d) => { x = cl((x - a) / d); return x <= 0 ? 0 : 1 + 2.2 * (x - 1) ** 3 + 1.2 * (x - 1) ** 2; };
  const word = (text, x, y, size, { k = 1, color = '#fff', bg, max = W * .9, align = 'center' } = {}) => {
    if (k <= 0) return; g.save(); g.translate(x, y); g.scale(k, k); g.globalAlpha = cl(k * 2); g.textAlign = align; g.textBaseline = 'middle'; g.letterSpacing = `${-size * .025}px`; g.font = `800 ${size}px Inter`; let w = g.measureText(text).width; if (w > max) { size *= max / w; g.font = `800 ${size}px Inter`; w = max; }
    if (bg) { g.fillStyle = bg; g.beginPath(); g.roundRect((align === 'left' ? 0 : -w / 2) - size * .3, -size * .66, w + size * .6, size * 1.28, size * .2); g.fill(); } else { g.shadowColor = 'rgba(25,12,45,.5)'; g.shadowBlur = size * .22; g.shadowOffsetY = size * .06; }
    g.fillStyle = color; g.fillText(text, 0, size * .03); g.restore();
  };
  const PLATES = { ink: [INK, YELLOW], red: [RED, '#fff'], yellow: [YELLOW, INK], white: ['#fff', INK] };
  function overlay(i, p) {
    const s = shots[i], len = span(i)[1] - span(i)[0], t = p * len, up = tl.captions?.length ? (tall ? 330 : 150) * U : 0, till = x => 1 - ss(p, x - .03, x);
    if (s.big) word(s.big, W / 2, H * (tall ? .3 : .42), (tall ? 300 : 380) * U, { k: pop(t, (s.bigAt ?? .15) * len, .5) * till(s.bigUntil ?? 1.2), color: s.bigColor || '#fff', max: W * .84 });
    if (s.title) word(s.title, W / 2, (tall ? 260 : 130) * U, (tall ? 104 : 124) * U, { k: pop(t, (s.titleAt ?? .06) * len, .35) * till(s.titleUntil ?? 1.2) });
    if (s.plate) { const [bg, color] = PLATES[s.plateColor] || PLATES.ink; word(s.plate, W / 2, H - (tall ? 420 : 135) * U - up, (tall ? 96 : 124) * U, { k: pop(t, (s.plateAt ?? .45) * len, .35) * till(s.plateUntil ?? 1.2), bg, color, max: W * .84 }); }
    const boxes = [];
    for (const l of s.labels || []) {
      const k = pop(p, l.at ?? .35, .06) * till(l.until ?? 1.2); if (k <= 0) continue;
      const c = anchor(i, l.part).project(cam); if (Math.abs(c.x) > .98 || Math.abs(c.y) > .98 || c.z > 1) continue;
      const x = (c.x + 1) / 2 * W, y = (1 - c.y) / 2 * H, side = l.side ? (l.side === 'left' ? -1 : 1) : (x > W / 2 ? 1 : -1);
      g.save(); g.font = `800 ${44 * U}px Inter`; const w = g.measureText(l.text).width + 48 * U, h = 76 * U, top = (s.title ? 230 : 60) * U, low = H - (s.plate ? 320 : 130) * U - up; let X = cl(side > 0 ? x + 110 * U : x - 110 * U - w, 45 * U, W - w - 45 * U), Y = cl(y - 120 * U, top, low);
      while (boxes.some(b => X < b[0] + b[2] && X + w > b[0] && Y < b[1] + h + 8 * U && Y + h + 8 * U > b[1]) && Y < low) Y += h + 12 * U; boxes.push([X, Y, w]);
      const ex = side > 0 ? X : X + w, ey = Y + h / 2; g.globalAlpha = cl(k); g.strokeStyle = g.fillStyle = '#fff'; g.lineWidth = 6 * U; g.beginPath(); g.moveTo(x, y); g.lineTo(ex, ey); g.stroke(); g.beginPath(); g.arc(x, y, 11 * U, 0, 7); g.fill();
      g.beginPath(); g.roundRect(X, Y, w, h, 16 * U); g.fill(); g.fillStyle = INK; g.fillText(l.text, X + 24 * U, Y + 54 * U); g.restore();
    }
    window.strip(g, W, U, tl.progress);
  }
  // обкладинка: герой ліворуч, два рядки праворуч
  const cover = c => { const x = W * .47, max = W * .5; word(c.a, x, H * .36, 150 * U, { align: 'left', max }); word(c.b, x + 45 * U, H * .6, 215 * U, { align: 'left', bg: YELLOW, color: INK, max: max - 90 * U }); };

  function captions(t) {
    const c = (tl.captions || []).find(c => t >= c.s && t < c.e); if (!c) return;
    const y = H - (tall ? 400 : 110) * U; let size = (tall ? 76 : 58) * U; g.save(); g.letterSpacing = '0px'; g.textBaseline = 'alphabetic';
    const words = c.words.map(w => w.w.toUpperCase()); let gap, ws, total; do { g.font = `800 ${size}px Inter`; gap = size * .28; ws = words.map(w => g.measureText(w).width); total = ws.reduce((a, b) => a + b, 0) + gap * (ws.length - 1); size *= .95; } while (total > W - 100 * U);
    let x = (W - total) / 2; g.lineJoin = 'round'; g.lineWidth = 14 * U; g.strokeStyle = '#070b14';
    c.words.forEach((w, k) => { g.strokeText(words[k], x, y); g.fillStyle = t >= w.s && t < (c.words[k + 1]?.s ?? c.e) ? YELLOW : '#fff'; g.fillText(words[k], x, y); x += ws[k] + gap; }); g.restore();
  }

  function draw(t) {
    const [i, p] = at(t), s = shots[i], look = s.look || film.look || 'coral', L = LOOKS[look], dim = DIM[look] || 1;
    pose(i, p, t);
    const glow = new Set(), ghost = new Set(), rel = (n, set) => parts[n].traverse(o => set.add(o)); (s.glow || []).forEach(n => rel(n, glow)); (s.ghost || []).forEach(n => rel(n, ghost));
    const gk = ss(p, s.glowAt ?? .15, (s.glowAt ?? .15) + .15), red = s.alarm != null ? ss(p, s.alarm, s.alarm + .04) * (1 - .7 * ss(p, s.alarm + .05, 1)) : 0, tint = new Map(state.tints.map(([o, c, k]) => [o, [c, k]]));
    for (const [o, b] of meshes) {
      const m = o.material; m.opacity = b.o; m.color.copy(b.c); m.depthWrite = b.d; o.castShadow = b.s; if (m.transparent !== b.t) { m.transparent = b.t; m.needsUpdate = true; }
      if (b.e) { m.emissive.copy(b.e); m.emissiveIntensity = b.i; }
      if (tint.has(o)) { const [c, k] = tint.get(o); m.color.lerp(new T.Color(c), k); if (b.e && b.e.getHex()) m.emissive.lerp(new T.Color(c), k); }
      if (glow.has(o) && b.e) { const h = new T.Color(red ? 0xff2a08 : 0xffd54a); m.color.lerp(h, .6 * gk); m.emissive.lerp(h, gk); m.emissiveIntensity = mix(b.i, .45 + .5 * red, gk); }
      else if (ghost.has(o)) { m.opacity = Math.min(b.o, .16); m.depthWrite = false; o.castShadow = false; if (!m.transparent) { m.transparent = true; m.needsUpdate = true; } }
    }
    const q = camAt(i, p); cam.fov = q.fov; cam.position.copy(q.c).addScaledVector(q.dir, q.d); cam.position.x += Math.sin(t * .7) * q.d * .003; cam.position.y += Math.sin(t * .9 + 1) * q.d * .0025;
    cam.position.y = Math.max(cam.position.y, .12 + q.d * .01); cam.near = Math.max(.01, q.d / 200); cam.far = q.d * 60 + 200; cam.lookAt(q.c);
    cam.setViewOffset(W, H, 0, ((s.title ? -62 : 0) + (s.plate ? 62 : 0) + (tl.captions?.length ? 40 : 0)) * U, W, H); cam.updateProjectionMatrix(); cam.updateMatrixWorld();
    const R = Math.max(q.R, q.d * .35), z = R / 5; key.position.copy(q.c).add(new T.Vector3(-3.4 * z, 6.5 * z, 6 * z)); rim.position.copy(q.c).add(new T.Vector3(5 * z, 4 * z, -5 * z));
    for (const l of [key, rim]) { l.target.position.copy(q.c); l.target.updateMatrixWorld(); }
    key.intensity = 2.3 * dim; rim.intensity = 1.1; hemi.intensity = .5 * dim; S.environmentIntensity = .42 * dim; key.color.set(dim < 1 ? 0xcfd6ff : 0xfff0dc);
    const sc = key.shadow.camera, e = R * 1.6; if (sc.right !== e) { sc.left = sc.bottom = -e; sc.right = sc.top = e; sc.near = .01; sc.far = R * 8; sc.updateProjectionMatrix(); } key.shadow.normalBias = R * .005;
    back.material.color.set(L[0]); floor.material.color.set(L[1]); S.background = new T.Color(L[0]);
    r.render(S, cam);
    g.globalAlpha = 1; g.drawImage(r.domElement, 0, 0);
    const D = Math.hypot(W, H) / 2, vg = g.createRadialGradient(W / 2, H * .46, D * .45, W / 2, H / 2, D * 1.1); vg.addColorStop(0, 'rgba(20,10,40,0)'); vg.addColorStop(1, 'rgba(20,10,40,.32)'); g.fillStyle = vg; g.fillRect(0, 0, W, H);
    if (red) { const a = g.createRadialGradient(W / 2, H / 2, D * .4, W / 2, H / 2, D); a.addColorStop(0, 'rgba(255,40,0,0)'); a.addColorStop(1, `rgba(255,40,0,${.32 * red})`); g.fillStyle = a; g.fillRect(0, 0, W, H); }
    return [i, p, q];
  }
  window.renderAt = (t, quality = .94) => { const [i, p] = draw(t); if (tl.cover) { cover(tl.cover); return out.toDataURL('image/jpeg', .95); } overlay(i, p); captions(t); const f = tl.insert ? 0 : ss(t, tl.duration - .5, tl.duration - .05); if (f) { g.fillStyle = `rgba(23,18,42,${f})`; g.fillRect(0, 0, W, H); } return out.toDataURL('image/jpeg', quality); };

  // Автоматична перевірка кадру: що не так і в якій сцені
  const ray = new T.Raycaster();
  window.inspect = t => {
    const [i, p, q] = draw(t), s = shots[i], issues = [], add = m => issues.push(`shots[${i}] p=${p.toFixed(2)}: ${m}`);
    const px = g.getImageData(0, 0, W, H).data; let sum = 0, hot = 0, n = 0; for (let k = 0; k < px.length; k += 4 * 97) { const y = .21 * px[k] + .72 * px[k + 1] + .07 * px[k + 2]; sum += y; hot += y > 250; n++; }
    if (sum / n < 14) add('кадр майже чорний'); if (hot / n > .12) add('велика частина кадру пересвічена');
    const ghost = new Set(); for (const x of s.ghost || []) parts[x].traverse(o => ghost.add(o));
    const targets = [...new Set([...(s.glow || []), ...(s.labels || []).map(l => l.part)])];
    for (const name of targets) {
      const b = bounds([name]), size = b.getSize(new T.Vector3()).length(), mine = new Set(); parts[name].traverse(o => mine.add(o)); const samples = [];
      parts[name].traverse(o => { if (!o.isMesh || o.isInstancedMesh || !o.geometry.attributes.position) return; const a = o.geometry.attributes.position; for (let k = 0; k < 7; k++) samples.push(new T.Vector3().fromBufferAttribute(a, Math.floor((k + .5) / 7 * a.count)).applyMatrix4(o.matrixWorld)); });
      let on = 0, seen = 0, by = {};
      for (const w of samples.slice(0, 120)) { const c = w.clone().project(cam); if (Math.abs(c.x) > 1 || Math.abs(c.y) > 1) continue; on++; const dir = w.clone().sub(cam.position), dist = dir.length(); ray.set(cam.position, dir.divideScalar(dist)); ray.near = cam.near; ray.far = dist - size * .02 - q.d * .002; ray.camera = cam; const hit = ray.intersectObject(root, true).find(h => { if (ghost.has(h.object) || mine.has(h.object) || h.object.isInstancedMesh || h.object.material.opacity < .5) return false; let o = h.object; while (o) { if (!o.visible) return false; o = o.parent; } return true; }); if (!hit) seen++; else { let nm = '?'; for (const [k, o] of Object.entries(parts)) o.traverse(x => { if (x === hit.object) nm = k; }); by[nm] = (by[nm] || 0) + 1; } }
      if (samples.length && !on) add(`деталь «${name}» поза кадром`); else if (samples.length && seen / on < .08) add(`деталі «${name}» не видно, її закриває «${Object.entries(by).sort((a, b) => b[1] - a[1])[0]?.[0]}»`);
      else if (samples.length) { const e = size / (2 * q.d * Math.tan(cam.fov * Math.PI / 360)); if (e < .03) add(`деталь «${name}» занадто дрібна в кадрі`); }
    }
    let inside = false; for (const [o] of meshes) { if (!o.visible || o.isInstancedMesh || o.userData.noBounds || ghost.has(o) || o.material.opacity < .5) continue; if (!o.geometry.boundingBox) o.geometry.computeBoundingBox(); let a = o, vis = true; while (a) { if (!a.visible) vis = false; a = a.parent; } if (vis && o.geometry.type !== 'LatheGeometry' && o.geometry.type !== 'TubeGeometry' && o.geometry.boundingBox.containsPoint(o.worldToLocal(cam.position.clone()))) inside = true; }
    if (inside) add('камера всередині деталі');
    return issues;
  };
  window.sounds = shots.flatMap((s, i) => (s.sound || []).map(q => ({ kind: String(q.kind), at: mix(...[i ? span(i)[0] : 0, span(i)[1]], cl(+q.at || 0)) })));
};
