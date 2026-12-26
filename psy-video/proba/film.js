// Пробна хвилина: ¿Por qué bostezamos?
export default ({ K, T, root, hero, g, W, H, U, image, tl }) => {
  const cl = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), mix = (a, b, k) => a + (b - a) * k, sm = (x, a, b) => { x = cl((x - a) / (b - a)); return x * x * (3 - 2 * x); };
  const mixv = (a, b, k) => a.map((x, i) => mix(x, b[i], k)), pop = (x, a, d = .35) => { x = cl((x - a) / d); return x <= 0 ? 0 : 1 + 2.2 * (x - 1) ** 3 + 1.2 * (x - 1) ** 2; };
  const yawn = (t, a, d = 2.4) => sm(t, a, a + d * .38) * (1 - sm(t, a + d * .7, a + d)); // повільно відкрився, потримав, закрив
  const blink = (t, s = 0) => { const x = (t + s * 1.37) % 3.3; return x < .16 ? Math.sin(x / .16 * Math.PI) : 0; };
  const idle = (t, s = 0) => ({ breath: Math.sin(t * 1.9 + s), tilt: .03 * Math.sin(t * .8 + s * 2), shut: blink(t, s) });
  const COVER = [.1, 1.12, .8];
  const sets = {}, set = (n, wall, floor, z = -3.2) => { const q = K.group(root); sets[n] = q; const f = new T.Mesh(new T.PlaneGeometry(60, 40), K.mat({ color: floor, metal: 0, rough: 1 })); f.rotation.x = -Math.PI / 2; f.receiveShadow = true; q.add(f); if (wall) { const w = new T.Mesh(new T.PlaneGeometry(60, 30), K.mat({ color: wall, metal: 0, rough: 1 })); w.position.set(0, 14, z); w.receiveShadow = true; q.add(w); } return q; };
  const clay = c => K.mat({ color: c, metal: 0, rough: .8 });
  const NICO = { skin: '#f3cda9', top: '#ffb52e', hair: 'curl', hairColor: '#3a2a63' };
  const CAST = [{ skin: '#8d5a3c', top: '#ff6f59', hair: 'bun', hairColor: '#231815', legs: '#3f3a5a' }, { skin: '#f0c3a0', top: '#7bc8a4', hair: 'bald', hairColor: '#d9d4cc', beard: true }, { skin: '#d79a6c', top: '#b98cf0', hair: 'bob', hairColor: '#5b2c22', glasses: true }, { skin: '#6d4430', top: '#5aa9e6', hair: 'flat', hairColor: '#17131a' }, { skin: '#f5d3b6', top: '#ff9fb2', hair: 'bob', hairColor: '#d9822b' }, { skin: '#c98d63', top: '#e8e2d3', hair: 'cap', hairColor: '#e4572e' }];

  // ---- нарада
  const M = set('meet', '#2f7f86', '#24666f'), chair = (x, z, s = 1) => { K.box(M, [1, 1.1, .16], clay('#1d4d57'), [x, 1.15, z - .5 * s], { r: .14 }); };
  K.box(M, [8.6, .16, 2], clay('#f1d9b5'), [0, .98, 1.1], { r: .08 }); for (const x of [-3.6, 3.6]) K.box(M, [.3, .9, 1.4], clay('#d6b88c'), [x, .45, 1.1], { r: .06 });
  const seats = [-3, -1.5, 0, 1.5, 3].map((x, i) => { chair(x, 0); const h = hero(M, i === 2 ? NICO : CAST[[0, 1, 0, 2, 3][i]]); h.position.set(x, .22, 0); return h; });
  for (const [i, x] of [-3, -1.5, 0, 1.5, 3].entries()) { K.box(M, [.62, .02, .44], clay('#fffaf0'), [x + .1, 1.075, 1.05], { r: .01 }); K.cyl(M, .11, .24, clay(['#ff6f59', '#ffb52e', '#fffaf0', '#b98cf0', '#7bc8a4'][i]), [x + .58, 1.18, 1.0]); }
  const board = K.group(M, [0, 3.75, -3.1]); K.box(board, [4.6, 2, .1], clay('#fffaf0'), [0, 0, 0], { r: .05 }); for (let i = 0; i < 7; i++) K.box(board, [.36, .25 + .13 * ((i * 5) % 7), .06], clay(i % 2 ? '#2f7f86' : '#ff6f59'), [-1.6 + i * .53, -.75 + (.25 + .13 * ((i * 5) % 7)) / 2, .08], { r: .02 });
  const clock = K.group(M, [-4.4, 3.9, -3.05]); K.cyl(clock, .62, .12, clay('#fffaf0'), [0, 0, 0], { axis: 'z' }); K.torus(clock, .62, .07, clay('#1d4d57'), [0, 0, .05]); const hm = K.group(clock, [0, 0, .1]), hh = K.group(clock, [0, 0, .1]); K.box(hm, [.05, .46, .03], clay('#27304f'), [0, .2, 0], { r: .01 }); K.box(hh, [.07, .3, .03], clay('#ff6f59'), [0, .13, 0], { r: .01 });
  const HANDS = { handL: [-.36, .52, .72], handR: [.36, .52, .72] }; // лежать на столі
  const meet = (T_, f) => { seats.forEach((h, i) => h.pose({ ...idle(T_, i), ...HANDS, smile: 0, ...(f(i) || {}) })); hm.rotation.z = -T_ * .5; hh.rotation.z = -1 - T_ * .04; };

  // ---- порожня студія з одним героєм
  const O = set('solo', '#ff7a5c', '#f0654a'), nico = hero(O, NICO);

  // ---- звірі
  const pets = { cat: hero(set('cat', '#8f7be0', '#7a66cc'), { animal: 'cat', skin: '#f39a3d', top: '#f39a3d', legs: '#f39a3d', hair: 'none', hairColor: '#c96f1c' }), lion: hero(set('lion', '#19a7a0', '#128d87'), { animal: 'lion', skin: '#f2b94f', top: '#f2b94f', legs: '#f2b94f', hair: 'none', hairColor: '#a8501f' }) };

  // ---- кисень
  const X = set('oxy', '#4a5fc1', '#3b4da6'), xn = hero(X, NICO); xn.position.set(-1.35, 0, 0);
  const tank = K.group(X, [1.35, 0, 0]); K.cyl(tank, .95, .22, clay('#27304f'), [0, .11, 0]); K.cyl(tank, .95, .22, clay('#27304f'), [0, 3.1, 0]); K.cyl(tank, .86, 2.8, { color: '#dff3ff', metal: 0, rough: .08, opacity: .22 }, [0, 1.6, 0]); K.sphere(tank, .3, clay('#ffb52e'), [0, 3.3, 0], { scale: [1, .6, 1] });
  const balls = Array.from({ length: 46 }, (_, i) => { const a = i * 2.4, q = .62 * Math.sqrt(((i * 7) % 11) / 11); return K.sphere(tank, .15, K.mat({ color: '#7fd4ff', metal: 0, rough: .3 }), [Math.cos(a) * q, .4 + i / 46 * 2.45, Math.sin(a) * q]); });
  const base = balls.map(b => b.position.clone());
  const pipe = K.ribbon(X, [[0, 0, 0], [0, 1, 0], [1, 1, 0]], .07, clay('#fffaf0'));

  // ---- лабораторія
  const L = set('lab', '#8f7be0', '#7a66cc'), lab = [-2.5, 0, 2.5].map((x, i) => {
    const h = hero(L, [CAST[4], CAST[3], CAST[5]][i]); h.position.set(x, .22, 0); K.box(L, [1.1, .5, 1], clay('#54429f'), [x, .3, -.1], { r: .1 });
    const t = K.group(L, [x + 1.15, 0, -.35]); K.cyl(t, .3, 1.7, clay('#fffaf0'), [0, .9, 0]); K.sphere(t, .3, clay('#fffaf0'), [0, 1.75, 0]); K.cyl(t, .1, .3, clay('#27304f'), [0, 2.1, 0]); K.sign(t, 'O₂', { w: .5, h: .34, bg: '#3fa7ff', color: '#ffffff', size: .75 }, [0, 1.15, .31]);
    // прозора маска тримається на щелепі, тому крізь неї видно позіхання
    const m = K.group(h.hero.head, [0, -.3, .5]); K.sphere(m, .3, { color: '#c9f0ff', metal: 0, rough: .1, opacity: .38 }, [0, 0, .02], { scale: [1, 1.05, .62] }); K.torus(m, .29, .03, clay('#3fa7ff'), [0, 0, -.03]);
    return { h, m, x, hose: K.ribbon(L, [[0, 0, 0], [0, 1, 0], [1, 1, 0]], .05, clay('#3fa7ff')) };
  });
  const doc = hero(L, { skin: '#f0c3a0', top: '#ff6f59', hair: 'bald', hairColor: '#e8e2d9', coat: true, glasses: true, beard: true }); doc.position.set(-5, 0, .9);
  const pad = K.group(L); K.box(pad, [.6, .8, .05], clay('#8a5a34'), [0, 0, 0], { r: .03 }); K.box(pad, [.5, .66, .03], clay('#fffaf0'), [0, -.02, .03], { r: .01 });

  // ---- мозок
  const B = set('brain', '#19a7a0', '#128d87'), bn = hero(B, { ...NICO, lid: true }); bn.scale.setScalar(1.5);
  const mind = K.group(bn.hero.head, [0, .1, 0]), pink = K.mat({ color: '#ff8fa3', metal: 0, rough: .6 }); for (const x of [-1, 1]) { K.sphere(mind, .33, pink, [x * .2, .02, 0], { scale: [.72, .95, 1.28] }); for (let i = 0; i < 26; i++) { const a = i * 2.4, u = 1 - i / 26, q = Math.sqrt(1 - u * u); const px = Math.cos(a) * q; if (px * x > -.45) { const o = K.torus(mind, .075, .046, pink, [x * .215 + px * .225, .03 + u * .3, Math.sin(a) * q * .41], { arc: .62 }); o.lookAt(o.getWorldPosition(new T.Vector3()).multiplyScalar(2).sub(mind.getWorldPosition(new T.Vector3()))); o.rotateZ(i * 1.9); } } }
  const fan = K.group(B, [2.5, 3.55, .3]); fan.rotation.y = -1.15; K.torus(fan, .72, .06, clay('#fffaf0')); const blades = K.group(fan); for (let i = 0; i < 4; i++) { const q = K.group(blades, [0, 0, 0], [0, 0, i * Math.PI / 2]); K.sphere(q, .3, clay('#ffb52e'), [0, .34, 0], { scale: [.62, 1.05, .16] }); } K.sphere(fan, .13, clay('#ff6f59'), [0, 0, .06]); K.rod(B, [2.55, 2.85, .3], [2.7, 0, .3], .08, clay('#fffaf0')); K.cyl(B, .55, .14, clay('#fffaf0'), [2.7, .07, .3]);
  const steam = K.particles(B, 'steam', [-.35, 4.9, -.1], [1.5, 1.9, 1.2], { count: 34, color: '#ffffff' });
  const wind = Array.from({ length: 5 }, () => K.rod(B, [0, 0, 0], [1, 0, 0], .025, { color: '#ffffff', opacity: .75, glow: .3 }));

  // ---- батарейка
  const E = set('bat', '#e2568c', '#cc4479'), gang = [-3.3, -1.75, 0, 1.75, 3.3].map((x, i) => { const h = hero(E, i === 2 ? NICO : CAST[[3, 0, 0, 4, 1][i]]); h.position.set(x, 0, Math.abs(x) * .22 - .3); const b = K.group(E, [x, 3.2, Math.abs(x) * .22 - .3]); K.box(b, [.94, .48, .3], clay('#fffaf0'), [0, 0, 0], { r: .1 }); K.box(b, [.1, .22, .2], clay('#fffaf0'), [.51, 0, 0], { r: .03 }); K.box(b, [.8, .34, .02], clay('#3a2a4a'), [0, 0, .15], { r: .01 }); const cells = [0, 1, 2, 3].map(n => K.box(b, [.16, .26, .04], K.mat({ color: '#52d273', metal: 0, rough: .5 }), [-.285 + n * .19, 0, .17], { r: .02 })); const red = K.box(b, [.16, .26, .04], K.mat({ color: '#ff3b30', glow: .8 }), [-.285, 0, .172], { r: .02 }); return { h, b, cells, red, x }; });

  // ---- хвиля
  const V = set('wave', '#ffb52e', '#f2a11a'), row = Array.from({ length: 11 }, (_, i) => { const h = hero(V, i === 5 ? NICO.top && { ...NICO, top: '#2f7f86' } : CAST[(i * 5) % 6]); h.position.set((i - 5) * 1.35, 0, 0); return h; });

  // ---- учені
  const D = set('duel', '#3f8f5f', '#357a50'), d1 = hero(D, { skin: '#8d5a3c', top: '#5aa9e6', hair: 'bun', hairColor: '#231815', coat: true }), d2 = hero(D, { skin: '#f0c3a0', top: '#ff6f59', hair: 'flat', hairColor: '#b5532a', coat: true, glasses: true }); d1.position.set(-2.1, 0, 0); d2.position.set(2.1, 0, 0);
  const s = new T.Shape(); s.moveTo(0, -.75); s.bezierCurveTo(-1.35, .1, -.85, 1.05, 0, .45); s.bezierCurveTo(.85, 1.05, 1.35, .1, 0, -.75); const hg = new T.ExtrudeGeometry(s, { depth: .3, bevelEnabled: true, bevelSize: .1, bevelThickness: .1, bevelSegments: 5, curveSegments: 30 }); hg.translate(0, 0, -.15);
  const heart = new T.Mesh(hg, K.mat({ color: '#ff4f5e', metal: 0, rough: .45 })); heart.castShadow = true; const hb = K.group(D, [0, 2.3, 0]); hb.add(heart);

  // ---- написи
  const word = (text, x, y, size, { k = 1, color = '#fff', bg, rot = 0, max = W * .9 } = {}) => {
    if (k <= 0) return; g.save(); g.translate(x, y); g.rotate(rot); g.scale(k, k); g.globalAlpha = cl(k * 2); g.textAlign = 'center'; g.textBaseline = 'middle'; g.letterSpacing = `${-size * .025}px`; g.font = `800 ${size}px Inter`; let w = g.measureText(text).width; if (w > max) { size *= max / w; g.font = `800 ${size}px Inter`; w = max; }
    if (bg) { g.fillStyle = bg; g.beginPath(); g.roundRect(-w / 2 - size * .3, -size * .66, w + size * .6, size * 1.28, size * .2); g.fill(); g.fillStyle = color; } else { g.shadowColor = 'rgba(25,12,45,.45)'; g.shadowBlur = size * .22; g.shadowOffsetY = size * .06; g.fillStyle = color; }
    g.fillText(text, 0, size * .03); g.restore();
  };
  const photo = async (src, q, { zoom = [1.04, 1.14], cx = .5, cy = .5, box = [0, 0, 1, 1] }) => { const im = await image(src), sx = box[0] * im.width, sy = box[1] * im.height, sw = box[2] * im.width, sh = box[3] * im.height, k = Math.max(W / sw, H / sh) * mix(...zoom, sm(q.p, 0, 1)), w = W / k, h = H / k; g.drawImage(im, sx + (sw - w) * cx, sy + (sh - h) * cy, w, h, 0, 0, W, H); };
  const tag = (t, q) => { const k = pop(q.t, .15); word(t, W / 2, H - 120 * U, 54 * U, { k, bg: '#ffb52e', color: '#231a2e' }); };
  const Y = '#ffd54a', INK = '#231a2e';

  const shots = [
    { scene: 'meet', bg: '#2f7f86', run: q => { meet(q.T, i => i === 2 ? { look: [Math.sin(q.t * .9) * .8, .2], brow: -.2 } : { look: [(2 - i) * .25, .5] }); const k = sm(q.p, 0, 1); return { from: mixv([1.5, 3.5, 10.2], [0, 2.7, 6.4], k), at: mixv([0, 2.2, 0], [0, 2, 0], k), fov: 34, reach: 6 }; } },
    { scene: 'meet', bg: '#2f7f86', run: q => { meet(q.T, i => i === 1 ? { yawn: yawn(q.t, .35, 2.9), tilt: .06 } : i === 2 ? { look: [-1.3, .1], turn: -.35 * sm(q.t, 1.2, 1.8), brow: .7 * sm(q.t, 1.2, 1.7) } : {}); const k = sm(q.p, 0, 1); return { from: mixv([-1.1, 2.6, 5.0], [-1.0, 2.5, 4.3], k), at: [-.95, 2.02, 0], fov: 32, reach: 5 }; } },
    { scene: 'meet', bg: '#2f7f86', run: q => { const x = sm(q.p, .1, .8); meet(q.T, i => i === 2 ? { look: [Math.sin(q.t * 5) * .7, .1], brow: .8, wob: x, smile: -.35 * x, round: .0, tilt: .05 * Math.sin(q.t * 17) * x, cry: x * .8, yawn: .13 * x * (1 + Math.sin(q.t * 9)) / 2, breath: Math.sin(q.t * 7) } : { look: [1, 0] }); return { from: mixv([.35, 2.5, 3.7], [.1, 2.35, 2.75], sm(q.p, 0, 1)), at: [0, 2.05, .1], fov: 30, reach: 4 }; },
      draw: q => { word('NO...', W / 2, H * .87, 140 * U, { k: pop(q.t, 1.25) * (1 - sm(q.t, 2, 2.1)), bg: INK }); word('AHORA NO', W / 2, H * .87, 150 * U, { k: pop(q.t, 2.15), bg: INK, color: Y }); } },
    // камера влітає в рот і звідти починається наступна сцена
    { scene: 'meet', bg: '#2f7f86', run: q => { const y = sm(q.t, 0, .55), z = sm(q.p, .72, 1) ** 2; meet(q.T, i => i === 2 ? { yawn: y, cry: 1 } : { yawn: yawn(q.t, .4 + Math.abs(i - 2) * .2, 2.4) }); return { from: mixv([0, 2.2, 4.4], [0, 1.62, 1.0], z), at: mixv([0, 1.95, 0], [0, 1.6, 0], z), fov: 30, reach: 4 }; },
      draw: q => { word('DEMASIADO TARDE', W / 2, H * .86, 150 * U, { k: pop(q.t, .15) * (1 - sm(q.p, .75, .85)), bg: '#ff4f5e' }); const z = sm(q.p, .88, 1); if (z) { g.globalAlpha = z; g.fillStyle = '#5b1626'; g.fillRect(0, 0, W, H); g.globalAlpha = 1; } } },
    { scene: 'solo', bg: '#ff7a5c', run: q => { nico.position.set(0, 0, 0); nico.pose({ ...idle(q.T), yawn: yawn(q.t, 3.3, 2.6), brow: .5, smile: .7, look: [0, .1], handR: q.t < 3 ? [.42, .95 + .05 * Math.sin(q.t * 9), .72] : COVER, lean: .06 }); return { from: mixv([0, 1.9, 6.4], [0, 1.9, 5.7], sm(q.p, 0, 1)), at: [0, 2.35, 0], fov: 34, reach: 4 }; },
      draw: q => { // літера О позіхає
        const a = sm(q.t, 2.7, 3.05), S = 250 * U, text = 'BOSTEZO'; if (q.t < 2.7) return word('¿TE ESTÁ PASANDO?', W / 2, H * .15, 130 * U, { k: pop(q.t, .5) }); const o = .5 + .5 * Math.sin((q.t - 2.7) * 3.2 - 1.2); g.save(); g.globalAlpha = a; g.font = `800 ${S}px Inter`; g.textBaseline = 'alphabetic'; g.textAlign = 'left'; g.fillStyle = '#fff'; g.shadowColor = 'rgba(25,12,45,.4)'; g.shadowBlur = 40 * U;
        const ws = [...text].map(c => g.measureText(c).width), tot = ws.reduce((x, y) => x + y, 0); let x = (W - tot) / 2; const y = H * .27; [...text].forEach((c, i) => { g.save(); g.translate(x, y); if (c === 'O') { const cx = ws[i] / 2, ry = S * (.36 + .1 * o); g.translate(cx, -S * .363 + .1 * S * o); g.beginPath(); g.ellipse(0, 0, ws[i] * .46, ry, 0, 0, 7); g.fillStyle = '#fff'; g.fill(); g.shadowBlur = 0; g.beginPath(); g.ellipse(0, 0, ws[i] * .27, ry * .68, 0, 0, 7); g.fillStyle = '#5b1626'; g.fill(); g.clip(); g.beginPath(); g.ellipse(0, ry * .62, ws[i] * .22, ry * .36, 0, 0, 7); g.fillStyle = '#ee6f73'; g.fill(); } else g.fillText(c, 0, 0); g.restore(); x += ws[i]; }); g.restore(); } },
    ...[['cat', '#8f7be0', 'TU GATO'], ['lion', '#19a7a0', 'UN LEÓN']].map(([n, bg, text]) => ({ scene: n, bg, run: q => { const h = pets[n], y = .12 + .88 * sm(q.t, .02, .5) * (1 - .8 * sm(q.p, .86, 1)); h.pose({ ...idle(q.T), yawn: y, brow: .3 }); h.tail.set([[0, .1, -.3], [.5, .08, -.4], [.85, .45 + .1 * Math.sin(q.T * 4), -.4], [.8 + .15 * Math.sin(q.T * 4), .95, -.4]]); return { from: mixv([.5, 1.9, 5.6], [.2, 1.9, 4.5], sm(q.p, 0, 1)), at: [0, 1.62, 0], fov: 34, reach: 3.5 }; }, draw: q => word(text, W / 2, H * .88, 130 * U, { k: pop(q.t, .15), bg: Y, color: INK }) })),
    { draw: async q => { await photo(`/media/feto/${String(1 + Math.min(tl.feto - 1, Math.floor(q.t * 25))).padStart(3, '0')}.jpg`, q, { zoom: [1, 1.12], cx: .5, cy: .45 }); tag('ANTES DE NACER', q); } },
    { scene: 'solo', bg: '#ff7a5c', run: q => { nico.position.set(-2.3, 0, 0); nico.pose({ ...idle(q.T), turn: .5, nod: -.12, look: [.9, .7], brow: .8, smile: -.1, handR: [.3, .98, .5] }); return { from: mixv([.2, 2.1, 8.4], [0, 2.1, 7.4], sm(q.p, 0, 1)), at: [0, 1.95, 0], fov: 32, reach: 5 }; },
      draw: q => { word('?', W * .64, H * .43 + Math.sin(q.t * 2) * 8 * U, 820 * U, { k: pop(q.t, .15, .5), color: '#fff', rot: .06 * Math.sin(q.t * 1.6) }); word('NADIE LO SABE', W * .64, H * .87, 130 * U, { k: pop(q.t, 1.75), bg: INK, color: Y }); } },
    { scene: 'oxy', bg: '#4a5fc1', run: q => { const y = yawn(q.t, 1.35, 2.2), n = mix(mix(40, 5, sm(q.t, 0, 1.3)), 46, sm(q.t, 1.6, 2.7)); balls.forEach((b, i) => { const v = cl(n - i); b.visible = v > .02; b.scale.setScalar(Math.max(.01, v)); b.position.copy(base[i]); b.position.y += .04 * Math.sin(q.T * 3 + i); }); xn.pose({ ...idle(q.T), yawn: y, brow: -.4, smile: -.5, turn: .22, look: [.5, 0] }); pipe.set([[-1.35, .98, .4], [-.8, .62, .85], [0, .4, .8], [.55, .42, .4], [.8, .5, .1]]); return { from: mixv([.4, 2.5, 9.2], [.1, 2.4, 8.4], sm(q.p, 0, 1)), at: [0, 2.1, 0], fov: 32, reach: 5 }; },
      draw: q => { word('¿FALTA DE OXÍGENO?', W / 2, H * .1, 112 * U, { k: pop(q.t, .9) }); } },
    { scene: 'lab', bg: '#8f7be0', run: q => { const late = q.p > .62, y0 = q.d * .66; doc.position.x = mix(-6.4, -4.15, sm(q.t, .4, 1.8)); doc.rotation.y = .55; doc.pose({ ...idle(q.T, 3), look: [.7, 0], brow: late ? 1 : .1, round: late ? .4 : 0, smile: .1, handL: [-.22, .42, .55], handR: [.2, .5 + (late ? 0 : .05 * Math.sin(q.t * 14)), .62] }); pad.position.set(doc.position.x + .33, 1.02, 1.42); pad.rotation.set(-.35, .55, 0);
      lab.forEach((a, i) => { const y = yawn(q.t, y0 + i * .35, 2.6); a.h.pose({ ...idle(q.T, i), yawn: y, smile: 0, handL: [-.3, .1, .5], handR: [.3, .1, .5], brow: late ? 0 : .2, look: [late ? 0 : -.6, 0] }); a.m.position.y = -.28 - .16 * y; a.m.scale.set(1 + .1 * y, 1 + .45 * y, 1); a.hose.set([[a.x + .02, 1.55, .85], [a.x + .35, 1.1, 1.05], [a.x + .85, 1.2, .5], [a.x + 1.15, 2.1, -.3]]); });
      const k = sm(q.t, .1, y0 - .4), z = sm(q.p, .6, .72); return { from: mixv(mixv([-2, 2.7, 9.2], [-.6, 2.5, 8.8], k), [.4, 2.2, 7.2], z), at: mixv([-.9, 1.85, 0], [.4, 1.75, 0], z), fov: 34, reach: 6.5 }; },
      draw: q => { word('1987', W / 2, H * .13, 190 * U, { k: pop(q.t, .5) * (1 - sm(q.p, .33, .37)), color: Y }); word('100 % OXÍGENO', W / 2, H * .13, 130 * U, { k: pop(q.t, q.d * .39) * (1 - sm(q.p, .67, .7)) }); word('NO BOSTEZARON MENOS', W / 2, H * .13, 118 * U, { k: pop(q.t, q.d * .75), bg: '#ff4f5e' }); } },
    { scene: 'brain', bg: '#19a7a0', run: q => { const o = sm(q.t, .15, .8), cool = sm(q.t, 1.1, 2.7), h = pinkMeshes; h.forEach(m => m.material.color.set('#ff4a36').lerp(new T.Color('#8fd0ff'), cool)); bn.pose({ ...idle(q.T), lidOpen: o, yawn: .8 * yawn(q.t, .5, 3), nod: .1 + .42 * yawn(q.t, .5, 3), brow: .3, smile: .8 }); mind.position.y = .1 + .16 * o; blades.rotation.z = -q.T * 17; mind.scale.setScalar(1 + .03 * Math.sin(q.T * 9) * (1 - cool)); steam.set(q.T, o * (1 - .7 * cool)); wind.forEach((w, i) => { const u = (q.T * 1.5 + i * .2) % 1, x = 2.1 - u * 2, y = 3.3 + (i - 2) * .17; w.visible = o > .5; w.set([x, y, .3], [x - .42, y, .28]); }); return { from: mixv([1.2, 5, 8.8], [.8, 5.9, 7.2], sm(q.p, 0, 1)), at: mixv([.6, 2.8, 0], [.6, 3, 0], sm(q.p, 0, 1)), fov: 32, reach: 6 }; },
      draw: q => { word('¿ENFRÍA EL CEREBRO?', W / 2, H * .9, 112 * U, { k: pop(q.t, .9), bg: INK, color: Y }); } },
    { scene: 'bat', bg: '#e2568c', run: q => { const low = sm(q.t, .5, 1.9), t2 = 2.1; gang.forEach((a, i) => { const me = i === 2, left = me ? 4 * (1 - low) : 4, on = Math.abs(i - 2); a.cells.forEach((c, n) => { c.visible = n < Math.round(left); }); a.red.visible = me && low > .95 && Math.sin(q.t * 11) > -.3; a.b.position.y = 3.25 + .05 * Math.sin(q.T * 2 + i) + (me ? .1 * pop(q.t, 1.9) : 0); a.b.scale.setScalar(me ? 1.25 : .9); a.h.pose({ ...idle(q.T, i), ...(me ? { yawn: yawn(q.t, t2, 2.5), brow: -.7 * low, smile: -.5 * low, lean: .1 * low } : { turn: (i < 2 ? .75 : -.75) * sm(q.t, t2 + .5 + on * .12, t2 + .9 + on * .12), look: [i < 2 ? .8 : -.8, 0], brow: sm(q.t, t2 + .5, t2 + 1), round: .5 * sm(q.t, t2 + .7, t2 + 1), smile: .3 }) }); }); return { from: mixv([0, 2.6, 10.6], [0, 2.6, 9.2], sm(q.p, 0, 1)), at: [0, 2.25, 0], fov: 32, reach: 6 }; },
      draw: q => { word('¿UN AVISO PARA EL GRUPO?', W / 2, H * .11, 112 * U, { k: pop(q.t, .8) }); } },
    { scene: 'wave', bg: '#ffb52e', run: q => { row.forEach((h, i) => { const y = yawn(q.t, .25 + i * .24, 2.1); h.pose({ ...idle(q.T, i), yawn: y, turn: -.35 * (1 - sm(q.t, .1 + i * .24, .4 + i * .24)), look: [-.7 * (y < .1), 0], brow: .4 }); }); const k = sm(q.p, 0, 1); return { from: mixv([-6, 2.3, 7.6], [4.2, 2.3, 7.6], k), at: mixv([-4.6, 1.75, 0], [3.4, 1.75, 0], k), fov: 32, reach: 7.5 }; },
      draw: q => { word('¿POR QUÉ SE CONTAGIA?', W / 2, H * .13, 124 * U, { k: pop(q.t, 1.9), bg: INK, color: Y }); } },
    { scene: 'duel', bg: '#3f8f5f', run: q => { const beat = Math.abs(Math.sin(q.t * 3.4)) * .06, tug = Math.sin(q.t * 4.2) * sm(q.t, 1.5, 2); hb.position.set(tug * .2, 1.75, .42); hb.rotation.z = -tug * .18; hb.scale.setScalar((.8 + beat) * pop(q.t, .1, .5)); const p1 = [.8, 1.2, .4]; d1.rotation.y = .95; d2.rotation.y = -.95; d1.position.x = -1.6 + tug * .12; d2.position.x = 1.6 + tug * .12; d1.pose({ ...idle(q.T), mad: 1 * sm(q.t, 1.5, 2), look: [.8, .2], smile: -.4, nod: .1 * Math.sin(q.t * 8) * sm(q.t, 1.6, 2), handL: [-.16, .9, .76], handR: [.3, .72, .74], round: .5 * (Math.sin(q.t * 12) > 0) * sm(q.t, 1.6, 1.8) }); d2.pose({ ...idle(q.T, 2), mad: 1 * sm(q.t, 1.5, 2), look: [-.8, .2], smile: -.4, turn: .22 * Math.sin(q.t * 8) * sm(q.t, 1.6, 2), handL: [-.3, .72, .74], handR: [.16, .9, .76], round: .5 * (Math.sin(q.t * 11 + 2) > 0) * sm(q.t, 1.6, 1.8) }); return { from: mixv([0, 2.2, 8.2], [0, 2.2, 7.4], sm(q.p, 0, 1)), at: [0, 1.75, 0], fov: 32, reach: 5 }; },
      draw: q => { word('¿EMPATÍA?', W / 2, H * .12, 130 * U, { k: pop(q.t, .4) * (1 - sm(q.p, .5, .55)) }); word('NO SE PONEN DE ACUERDO', W / 2, H * .12, 108 * U, { k: pop(q.t, q.d * .6), bg: '#ff4f5e' }); } },
    { scene: 'meet', bg: '#2f7f86', run: q => { meet(q.T, i => i === 2 ? { yawn: yawn(q.t, 1.1, 3), smile: .9, brow: .5, handL: [-.72, 1.42 * sm(q.t, .9, 1.7) + .4, .3], handR: [.72, 1.42 * sm(q.t, .9, 1.7) + .4, .3] } : { look: [(2 - i) * .7, .1], turn: (2 - i) * .22, brow: 1, round: .35 }); return { from: mixv([0, 2.5, 6.9], [0, 2.4, 5.8], sm(q.p, 0, 1)), at: [0, 2.1, 0], fov: 34, reach: 6 }; },
      draw: q => { word('NO PIDAS PERDÓN', W / 2, H * .88, 140 * U, { k: pop(q.t, q.d * .66), bg: Y, color: INK }); } },
    { scene: 'meet', bg: '#2f7f86', run: q => { meet(q.T, i => ({ yawn: yawn(q.t, .15 + Math.abs(i - 2) * .22, 3.1), handL: [-.36, .52, .72] })); return { from: mixv([0, 2.6, 6.2], [0, 3.6, 11.5], sm(q.p, 0, 1)), at: mixv([0, 2, 0], [0, 2.4, 0], sm(q.p, 0, 1)), fov: 34, reach: 7 }; },
      draw: q => { word('¿TÚ TAMBIÉN HAS BOSTEZADO?', W / 2, H * .88, 104 * U, { k: pop(q.t, q.d * .5) }); } },
  ];
  const pinkMeshes = []; mind.traverse(o => o.isMesh && pinkMeshes.push(o));
  const film = { sets, shots };
  return film;
};
