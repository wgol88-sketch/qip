// Двигун: грає модуль сцени кадр за кадром. Будь-який кадр рахується незалежно, тому рендер іде паралельно.
import * as T from 'three';
import { RoomEnvironment } from './vendor/RoomEnvironment.js';
import { makeKit, reseed } from './kit.js';

const fail = (where, e) => { throw new Error(`${where}: ${e && e.message || e}` + (e && e.stack ? '\n' + e.stack.split('\n').filter(l => /scene\.js|hero\.js/.test(l)).slice(0, 3).join('\n') : '')); };
const cl = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), ss = (x, a, b) => { x = cl((x - a) / Math.max(1e-6, b - a)); return x * x * x * (x * (x * 6 - 15) + 10); }, mix = (a, b, k) => a + (b - a) * k;
const LOOKS = {
  studio: { bg: ['#22314d', '#111b30', '#070b15'], key: 2.5, fill: .7, rim: 1.2, env: .45, keyC: 0xfff0dc, exp: 1.05 },
  night: { bg: ['#17223c', '#0a1122', '#04070f'], key: 1.5, fill: .6, rim: 1.6, env: .32, keyC: 0xbcd0ff, exp: 1.05 },
  day: { bg: ['#cfe3f3', '#a4c6e2', '#7fa9cc'], key: 2.7, fill: .9, rim: .4, env: .6, keyC: 0xfff4e0, exp: .95, light: true },
  paper: { bg: ['#f3efe6', '#e9e2d4', '#d8cfbd'], key: 2.2, fill: 1, rim: .3, env: .65, keyC: 0xffffff, exp: .95, light: true },
  warm: { bg: ['#4a3323', '#2a1c14', '#120b08'], key: 2.7, fill: .7, rim: 1, env: .5, keyC: 0xffd9a8, exp: 1.05 },
};

window.boot = async (sceneUrl, tl) => {
  const W = tl.width, H = tl.height, U = Math.min(W, H) / 1080, tall = H > W;
  await Promise.all([`800 40px Inter`, `500 20px Mono`].map(f => document.fonts.load(f, 'AaЖї')));
  const r = new T.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true, powerPreference: 'high-performance' });
  r.setSize(W, H); r.shadowMap.enabled = true; r.shadowMap.type = T.PCFSoftShadowMap; r.toneMapping = T.ACESFilmicToneMapping;
  const S = new T.Scene(), root = new T.Group(), cam = new T.PerspectiveCamera(32, W / H, .05, 2000); S.add(root);
  S.environment = new T.PMREMGenerator(r).fromScene(new RoomEnvironment(), .04).texture;
  const bgs = {}; for (const [n, l] of Object.entries(LOOKS)) { const c = document.createElement('canvas'); c.width = 960; c.height = 540; const g = c.getContext('2d'), q = g.createRadialGradient(480, 240, 30, 480, 270, 640); l.bg.forEach((x, i) => q.addColorStop([0, .55, 1][i], x)); g.fillStyle = q; g.fillRect(0, 0, 960, 540); bgs[n] = new T.CanvasTexture(c); bgs[n].colorSpace = T.SRGBColorSpace; }
  const key = new T.DirectionalLight(0xffffff, 3), fill = new T.DirectionalLight(0x9db8ff, 1), rim = new T.DirectionalLight(0x9fb8e8, 1.2);
  key.castShadow = true; key.shadow.mapSize.set(2048, 2048); key.shadow.bias = -.0004; S.add(key, key.target, fill, fill.target, rim, rim.target);

  reseed(); const state = { ground: null }, K = makeKit(root, state);
  if (tl.hero) { // спільна модель фільму
    const make = (await import('/hero.js').catch(e => fail('hero', e))).default;
    K.hero = (parent = root) => {
      reseed(); let h; try { h = make(K, parent); } catch (e) { fail('hero', e); }
      if (!h?.group?.isObject3D || !h.parts || typeof h.apply !== 'function' || typeof h.vars?.open !== 'number') throw new Error('hero: модуль має повернути { group, parts, compartments, key, vars: { open }, apply }');
      if (!(h.compartments?.length >= 3)) throw new Error('hero: compartments має містити щонайменше 3 назви з parts');
      for (const n of [...h.compartments, h.key]) if (!h.parts[n]) throw new Error(`hero: немає parts.${n}`);
      return h;
    };
  }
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
  const meshes = []; root.traverse(o => { if (o.isMesh) { o.material = o.material.clone(); const m = o.material; if (!m.emissiveIntensity || m.emissive.getHex() === 0) { const lum = .21 * m.color.r + .72 * m.color.g + .07 * m.color.b, top = o.userData.noBounds ? .32 : .5; if (lum > top) m.color.multiplyScalar(top / lum); } meshes.push([o, { e: m.emissive.clone(), i: m.emissiveIntensity, o: m.opacity, t: m.transparent, d: m.depthWrite, c: m.color.clone(), s: o.castShadow }]); } });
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
    const v = valuesAt(i, p);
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
    const tv = Math.tan(fov * Math.PI / 360) * (tall ? .72 : .8), th = Math.tan(fov * Math.PI / 360) * W / H * .92, k = cl(view.fill || .75, .15, 3); let d = .3;
    for (let i = 0; i < 8; i++) { const q = new T.Vector3(i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z).sub(c); d = Math.max(d, q.dot(dir) * Math.min(1, k) + Math.max(Math.abs(q.dot(right)) / th, Math.abs(q.dot(up)) / tv) / k); }
    return { c, dir, d, fov, R: b.getSize(new T.Vector3()).length() / 2 };
  };
  const blend = (A, B, k) => { const dir = A.dir.clone().lerp(B.dir, k); if (dir.lengthSq() < 1e-3) dir.copy(B.dir); return { c: A.c.clone().lerp(B.c, k), dir: dir.normalize(), d: Math.exp(mix(Math.log(A.d), Math.log(B.d), k)), fov: mix(A.fov, B.fov, k), R: mix(A.R, B.R, k) }; };
  // камера веде рухому деталь: положення знімаються у дев'яти точках сцени й згладжуються
  const N = 8, track = (i, view) => { const q = []; for (let n = 0; n <= N; n++) { pose(i, n / N, mix(...span(i), n / N)); q.push(frame(view)); } const d = Math.max(...q.map(x => x.d)), at = n => q[cl(n, 0, N)].c; return q.map((x, n) => ({ ...x, d, c: at(n).clone().multiplyScalar(2).add(at(n - 1)).add(at(n + 1)).add(at(n - 2)).add(at(n + 2)).divideScalar(6) })); };
  const cams = shots.map((s, i) => [track(i, s.view), s.to && track(i, { ...s.view, ...s.to })]);
  const along = (q, p) => { const x = p * N, n = Math.min(N - 1, Math.floor(x)), k = x - n; return blend(q[n], q[n + 1], k * k * (3 - 2 * k)); };
  const camAt = (i, p) => { const [A, B] = cams[i]; let q = along(A, p); if (B) q = blend(q, along(B, p), ss(p, .05, .95)); else q.d *= 1.02 - .06 * p; if (shots[i].glide && i) { const [C, D] = cams[i - 1]; q = blend(along(D || C, 1), q, ss(p, 0, .35)); } return q; };
  // підпис тримається за точку на поверхні деталі, а не за порожній центр
  const anchors = new Map(), anchor = (i, name) => {
    const id = i + name; if (!anchors.has(id)) { const c = bounds([name]).getCenter(new T.Vector3()), v = new T.Vector3(); let best = null, bd = 1e9; parts[name].traverse(o => { const a = o.isMesh && !o.isInstancedMesh && o.geometry.attributes.position; if (!a) return; for (let n = 0; n < a.count; n += Math.ceil(a.count / 400)) { const d = v.fromBufferAttribute(a, n).applyMatrix4(o.matrixWorld).distanceTo(c) + .3 * v.distanceTo(cam.position); if (d < bd) { bd = d; best = [o, n]; } } }); anchors.set(id, best); }
    const b = anchors.get(id); return b && b[1] < b[0].geometry.attributes.position.count ? new T.Vector3().fromBufferAttribute(b[0].geometry.attributes.position, b[1]).applyMatrix4(b[0].matrixWorld) : bounds([name]).getCenter(new T.Vector3());
  };

  const out = document.createElement('canvas'); out.width = W; out.height = H; const g = out.getContext('2d', { willReadFrequently: true }), bl = document.createElement('canvas'); bl.width = W / 4; bl.height = H / 4; const gb = bl.getContext('2d');
  const inOut = (p, a, b) => ss(p, a, a + .1) * (1 - ss(p, b - .08, b)), M = 90 * U;
  const fitFont = (text, size, max) => { g.font = `800 ${size}px Inter`; const w = g.measureText(text).width; if (w > max) g.font = `800 ${size * max / w}px Inter`; };
  let light = false;
  const ink = () => light ? '#141b2a' : '#ffffff', soft = () => light ? '#4b566b' : '#b9c6dd', shade = () => { g.shadowColor = light ? '#fff9' : '#000b'; g.shadowBlur = 18 * U; };
  function overlay(i, p) {
    const s = shots[i], top = tall ? 190 * U : 128 * U;
    const big = s.big && inOut(p, s.bigAt ?? .3, 1.2);
    if (big) {
      const y = H - (tall ? 520 : tl.captions?.length ? 250 : 120) * U, q = g.createLinearGradient(0, y - 270 * U, 0, H), c = light ? '243,239,230' : '5,9,18';
      q.addColorStop(0, `rgba(${c},0)`); q.addColorStop(.55, `rgba(${c},${.86 * big})`); q.addColorStop(1, `rgba(${c},${.95 * big})`); g.fillStyle = q; g.fillRect(0, y - 270 * U, W, H);
      g.save(); g.globalAlpha = big; g.textAlign = 'center'; g.letterSpacing = `${-2 * U}px`; fitFont(s.big, 108 * U, W - 2 * M); g.fillStyle = light ? '#c8500a' : '#ffb52e'; g.fillText(s.big, W / 2, y + (1 - big) * 20); g.restore();
    }
    const a = s.title ? inOut(p, .05, 1.2) : 0;
    if (a) { g.save(); g.globalAlpha = a; g.translate((1 - a) * -24, 0); shade(); g.fillStyle = '#ff4a22'; g.fillRect(M, top - 50 * U, 7 * U, (s.sub ? 98 : 62) * U); g.fillStyle = ink(); g.letterSpacing = `${-1.5 * U}px`; fitFont(s.title, 60 * U, W - 2 * M - 40 * U); g.fillText(s.title, M + 30 * U, top); if (s.sub) { g.letterSpacing = `${2 * U}px`; g.font = `500 ${22 * U}px Mono`; g.fillStyle = soft(); g.fillText(s.sub.toUpperCase(), M + 32 * U, top + 42 * U); } g.restore(); }
    const boxes = [];
    for (const l of s.labels || []) {
      const k = inOut(p, l.at ?? .35, l.until ?? 1.2); if (k <= 0) continue;
      const c = anchor(i, l.part).project(cam); if (Math.abs(c.x) > .98 || Math.abs(c.y) > .98 || c.z > 1) continue;
      const x = (c.x + 1) / 2 * W, y = (1 - c.y) / 2 * H, side = l.side ? (l.side === 'left' ? -1 : 1) : (x > W / 2 ? 1 : -1);
      g.save(); g.font = `800 ${34 * U}px Inter`; const w = g.measureText(l.text).width + 34 * U, h = 58 * U; let X = side > 0 ? Math.max(x + 110 * U, 0) : x - 110 * U - w, Y = y - 110 * U; X = cl(X, M * .5, W - w - M * .5); const low = H - (s.big ? (tall ? 760 : 460) : tall ? 580 : 200) * U; Y = cl(Y, top + 70 * U, low);
      while (boxes.some(b => X < b[0] + b[2] && X + w > b[0] && Y < b[1] + h + 8 * U && Y + h + 8 * U > b[1]) && Y < low) Y += h + 12 * U; boxes.push([X, Y, w]);
      const ex = side > 0 ? X : X + w, ey = Y + h / 2; g.globalAlpha = k; g.strokeStyle = g.fillStyle = l.color || (light ? '#c8500a' : '#ffb52e'); g.lineWidth = 2.5 * U; g.beginPath(); g.moveTo(x, y); g.lineTo(mix(x, ex, k), mix(y, ey, k)); g.stroke(); g.beginPath(); g.arc(x, y, 6 * U, 0, 7); g.fill();
      g.fillStyle = light ? '#ffffffee' : '#0a1020e8'; g.fillRect(X, Y, w, h); g.fillStyle = '#ff6a1c'; g.fillRect(side > 0 ? X : X + w - 4 * U, Y, 4 * U, h); g.fillStyle = ink(); g.fillText(l.text, X + 17 * U, Y + 41 * U); g.restore();
    }
    if (s.fig !== false && !tl.captions?.length) { g.save(); g.font = `500 ${17 * U}px Mono`; g.letterSpacing = `${2 * U}px`; g.fillStyle = light ? '#5d6880' : '#8c9ab5'; g.fillText(`FIG. ${i + 1}${s.fig ? ' · ' + s.fig.toUpperCase() : ''}`, M, H - 52 * U); g.restore(); }
  }

  function captions(t) {
    const c = (tl.captions || []).find(c => t >= c.s && t < c.e); if (!c) return;
    const y = H - (tall ? 400 : 110) * U; let size = (tall ? 76 : 58) * U; g.save(); g.letterSpacing = '0px'; g.textBaseline = 'alphabetic';
    const words = c.words.map(w => w.w.toUpperCase()); let gap, ws, total; do { g.font = `800 ${size}px Inter`; gap = size * .28; ws = words.map(w => g.measureText(w).width); total = ws.reduce((a, b) => a + b, 0) + gap * (ws.length - 1); size *= .95; } while (total > W - 100 * U);
    let x = (W - total) / 2; g.lineJoin = 'round'; g.lineWidth = 14 * U; g.strokeStyle = '#070b14';
    c.words.forEach((w, k) => { g.strokeText(words[k], x, y); g.fillStyle = t >= w.s && t < (c.words[k + 1]?.s ?? c.e) ? '#ffb52e' : '#fff'; g.fillText(words[k], x, y); x += ws[k] + gap; }); g.restore();
  }

  function draw(t) {
    const [i, p] = at(t), s = shots[i], L = LOOKS[s.look || film.look || 'studio']; light = !!L.light;
    pose(i, p, t);
    const glow = new Set(), ghost = new Set(), rel = (n, set) => parts[n].traverse(o => set.add(o)); (s.glow || []).forEach(n => rel(n, glow)); (s.ghost || []).forEach(n => rel(n, ghost));
    const gk = ss(p, s.glowAt ?? .15, (s.glowAt ?? .15) + .15), red = s.alarm != null ? ss(p, s.alarm, s.alarm + .04) * (1 - .7 * ss(p, s.alarm + .05, 1)) : 0;
    for (const [o, b] of meshes) {
      const m = o.material; m.emissive.copy(b.e); m.emissiveIntensity = b.i; m.opacity = b.o; m.color.copy(b.c); m.depthWrite = b.d; o.castShadow = b.s; if (m.transparent !== b.t) { m.transparent = b.t; m.needsUpdate = true; }
      if (glow.has(o)) { const h = new T.Color(red ? 0xff2a08 : 0xff6a10); m.color.lerp(h, .7 * gk); m.emissive.lerp(h, gk); m.emissiveIntensity = mix(b.i, .45 + .5 * red, gk); }
      else if (ghost.has(o)) { m.opacity = Math.min(b.o, .13); m.depthWrite = false; o.castShadow = false; if (!m.transparent) { m.transparent = true; m.needsUpdate = true; } }
    }
    const q = camAt(i, p); cam.fov = q.fov; cam.position.copy(q.c).addScaledVector(q.dir, q.d); cam.position.x += Math.sin(t * .7) * q.d * .003; cam.position.y += Math.sin(t * .9 + 1) * q.d * .0025;
    if (state.ground !== null) cam.position.y = Math.max(cam.position.y, state.ground + .12 + q.d * .01); cam.near = Math.max(.01, q.d / 200); cam.far = q.d * 60 + 200; cam.lookAt(q.c);
    cam.setViewOffset(W, H, 0, -(s.title ? 34 : 0) * U + (s.big ? 60 : 0) * U, W, H); cam.updateProjectionMatrix(); cam.updateMatrixWorld();
    const R = Math.max(q.R, q.d * .35), side = new T.Vector3().crossVectors(new T.Vector3(0, 1, 0), q.dir).normalize(), put = (l, x, y, z) => { l.position.copy(q.c).addScaledVector(side, x * R * 3).addScaledVector(q.dir, z * R * 3); l.position.y = q.c.y + y * R * 3; l.target.position.copy(q.c); l.target.updateMatrixWorld(); };
    put(key, -.75, 1.25, .9); put(fill, 1, .1, .6); put(rim, .8, .7, -1); key.color.set(L.keyC); key.intensity = L.key; fill.intensity = L.fill; rim.intensity = L.rim; S.environmentIntensity = L.env; r.toneMappingExposure = L.exp;
    const sc = key.shadow.camera, e = R * 2.2; if (sc.right !== e) { sc.left = sc.bottom = -e; sc.right = sc.top = e; sc.near = .01; sc.far = R * 12; sc.updateProjectionMatrix(); } key.shadow.normalBias = R * .004;
    S.background = bgs[s.look || film.look || 'studio']; S.fog = new T.Fog(L.bg[1], q.d * 2.2, q.d * 7);
    r.render(S, cam);
    g.globalAlpha = 1; g.drawImage(r.domElement, 0, 0);
    if (!light) { gb.filter = `blur(${9 * U}px) brightness(.62) contrast(3)`; gb.drawImage(r.domElement, 0, 0, bl.width, bl.height); g.save(); g.globalCompositeOperation = 'lighter'; g.globalAlpha = .2; g.drawImage(bl, 0, 0, W, H); g.restore(); }
    const D = Math.hypot(W, H) / 2, vg = g.createRadialGradient(W / 2, H / 2, D * .5, W / 2, H / 2, D * 1.05); vg.addColorStop(0, 'rgba(3,6,14,0)'); vg.addColorStop(1, `rgba(3,6,14,${light ? .22 : .62})`); g.fillStyle = vg; g.fillRect(0, 0, W, H);
    if (red) { const a = g.createRadialGradient(W / 2, H / 2, D * .4, W / 2, H / 2, D); a.addColorStop(0, 'rgba(255,40,0,0)'); a.addColorStop(1, `rgba(255,40,0,${.32 * red})`); g.fillStyle = a; g.fillRect(0, 0, W, H); }
    return [i, p, q];
  }
  window.cleanAt = t => { draw(t); return out.toDataURL('image/jpeg', .95); };  // для обкладинки: без написів
  window.renderAt = (t, quality = .94) => { const [i, p] = draw(t); overlay(i, p); captions(t); const f = tl.insert ? 0 : ss(t, tl.duration - .5, tl.duration - .05); if (f) { g.fillStyle = `rgba(5,8,16,${f})`; g.fillRect(0, 0, W, H); } return out.toDataURL('image/jpeg', quality); };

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
