// Стара морська карта: берегова лінія Natural Earth (суспільне надбання), місця, маршрут і фото, покладене зверху.
const chart = (() => {
  const SEA = '#ebe4d2', LAND = '#dbc696', EDGE = '#80683c', INKY = '#33291a', BLUE = '#2c5670', ROUTE = '#b3261c';
  const cl = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), io = x => { x = cl(x); return x * x * (3 - 2 * x); }, ez = x => 1 - (1 - cl(x)) ** 3, mix = (a, b, k) => a + (b - a) * k;
  const X = lon => lon / 360, Y = lat => -Math.log(Math.tan(Math.PI / 4 + cl(lat, -80, 83) * Math.PI / 360)) / (2 * Math.PI);
  let rings = null, W, H, U, tall, S, path, A, B, grain, old, routePts, routeLen;

  async function coast() {
    if (rings) return; const raw = await (await fetch('land.json')).json();
    rings = raw.map(r => { const p = new Float64Array(r.length); let x = 0, y = 0, b = [9, 9, -9, -9]; for (let i = 0; i < r.length; i += 2) { x += r[i]; y += r[i + 1]; const u = p[i] = X(x / 400), v = p[i + 1] = Y(y / 400); b = [Math.min(b[0], u), Math.min(b[1], v), Math.max(b[2], u), Math.max(b[3], v)]; } return { p, b }; });
  }
  // вигляд, у якому всі місця видно на вільній від фото частині карти
  function fit(m, photo) {
    const pts = [...m.places, ...m.route].map(q => [X(q.lon), Y(q.lat)]), xs = pts.map(q => q[0]), ys = pts.map(q => q[1]);
    const R = photo ? (tall ? [.12, .1, .88, .42] : [.07, .16, .5, .84]) : (tall ? [.12, .2, .88, .66] : [.18, .2, .82, .78]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys), w = (R[2] - R[0]) * W, h = (R[3] - R[1]) * H;
    const s = Math.min(w / Math.max(x1 - x0, 2.2 / 360), h / Math.max(y1 - y0, 1.4 / 360), Math.min(W, H) / (1.6 / 360));
    const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2; return { x: cx + (W / 2 - (R[0] + R[2]) / 2 * W) / s, y: cy + (H / 2 - (R[1] + R[3]) / 2 * H) / s, s };
  }
  const near = (m, all) => { const l = all.map(q => q.lon); if (Math.max(...l) - Math.min(...l) <= 180) return m; const f = q => ({ ...q, lon: q.lon < 0 ? q.lon + 360 : q.lon }); return { places: m.places.map(f), route: m.route.map(f) }; };

  async function load(s, w, h, u) {
    W = w; H = h; U = u; tall = H > W; S = s; await coast();
    const now = s.map, was = now.from, all = [...now.places, ...now.route, ...(was ? [...was.places, ...was.route] : [])];
    const M = near(now, all), P = was && near(was, all); S.M = M; B = fit(M, !!s.src); A = P ? fit(P, was.photo) : { ...B, s: B.s * .86 };
    old = new Set((P ? P.places : []).map(q => q.name));
    let q = [9, 9, -9, -9]; for (const v of [A, B]) { const a = W / v.s, b = H / v.s; q = [Math.min(q[0], v.x - a * 1.2), Math.min(q[1], v.y - b * 1.2), Math.max(q[2], v.x + a * 1.2), Math.max(q[3], v.y + b * 1.2)]; }
    path = new Path2D(); const tiny = .7 / Math.max(A.s, B.s);
    for (const o of [-1, 0, 1]) for (const { p, b } of rings) {
      if (b[2] + o < q[0] || b[0] + o > q[2] || b[3] < q[1] || b[1] > q[3] || Math.max(b[2] - b[0], b[3] - b[1]) < tiny * 4) continue;
      let lx = 9, ly = 9, open = false;
      for (let i = 0; i < p.length; i += 2) { const x = p[i] + o, y = p[i + 1], out = x < q[0] || x > q[2] || y < q[1] || y > q[3]; if (i && (out ? i % 60 : Math.abs(x - lx) + Math.abs(y - ly) < tiny)) continue; open ? path.lineTo(x, y) : path.moveTo(x, y); open = true; lx = x; ly = y; }
      path.closePath();
    }
    // плавний маршрут через задані точки
    routePts = []; const r = M.route.map(q => [X(q.lon), Y(q.lat)]);
    for (let i = 0; i + 1 < r.length; i++) { const a = r[i - 1] || r[i], b = r[i], c = r[i + 1], d = r[i + 2] || c; for (let n = 0; n < 24; n++) { const t = n / 24, f = j => .5 * (2 * b[j] + (c[j] - a[j]) * t + (2 * a[j] - 5 * b[j] + 4 * c[j] - d[j]) * t * t + (3 * b[j] - a[j] - 3 * c[j] + d[j]) * t ** 3); routePts.push([f(0), f(1)]); } }
    if (r.length > 1) routePts.push(r.at(-1)); routeLen = [0]; for (let i = 1; i < routePts.length; i++) routeLen.push(routeLen[i - 1] + Math.hypot(routePts[i][0] - routePts[i - 1][0], routePts[i][1] - routePts[i - 1][1]));
    if (!grain) { grain = document.createElement('canvas'); grain.width = grain.height = 256; const c = grain.getContext('2d'), d = c.createImageData(256, 256); let z = 7; for (let i = 0; i < d.data.length; i += 4) { z = (z * 16807) % 2147483647; const v = 205 + z % 50; d.data[i] = v; d.data[i + 1] = v - 4; d.data[i + 2] = v - 12; d.data[i + 3] = 46; } c.putImageData(d, 0, 0); }
  }

  function place(g, q, at, k, taken) {
    const [x, y] = at, area = q.kind === 'sea' || q.kind === 'country', size = (area ? 40 : 38) * U; g.save(); g.globalAlpha = k; g.textBaseline = 'middle';
    if (area) { g.textAlign = 'center'; g.fillStyle = q.kind === 'sea' ? BLUE : INKY; g.font = `${q.kind === 'sea' ? 'italic 400' : '700'} ${size}px Chart`; g.letterSpacing = `${10 * U}px`; const t = q.name.toUpperCase(), w = g.measureText(t).width; const p = pic && !tall ? Math.min(x, W * .51 - w / 2) : x; g.globalAlpha = k * .75; g.fillText(t, p, y); taken.push([x - w / 2, y - size / 2, w, size]); g.restore(); return; }
    const hot = q.kind === 'event'; g.fillStyle = hot ? ROUTE : INKY; g.beginPath(); g.arc(x, y, (hot ? 9 : 7) * U, 0, 7); g.fill(); g.strokeStyle = hot ? ROUTE : INKY; g.lineWidth = 2.5 * U; g.beginPath(); g.arc(x, y, (hot ? 24 - 6 * (1 - k) : 13) * U, 0, 7); g.stroke();
    g.font = `${hot ? '700' : 'italic 400'} ${size}px Chart`; const w = g.measureText(q.name).width, d = 28 * U, spots = [[x + d, y], [x - d - w, y], [x - w / 2, y - d - size * .4], [x - w / 2, y + d + size * .4]];
    const bad = ([a, b]) => (a < 20 * U || a + w > W - 20 * U ? 2 : 0) + taken.filter(r => a < r[0] + r[2] && a + w > r[0] && b - size / 2 < r[1] + r[3] && b + size / 2 > r[1]).length, [a, b] = spots.reduce((m, s) => bad(s) < bad(m) ? s : m);
    taken.push([a, b - size / 2, w, size]); g.textAlign = 'left'; g.lineJoin = 'round'; g.strokeStyle = 'rgba(238,231,214,.9)'; g.lineWidth = 8 * U; g.strokeText(q.name, a, b); g.fillText(q.name, a, b); g.restore();
  }
  function compass(g, x, y, r) {
    g.save(); g.translate(x, y); g.globalAlpha = .5; g.strokeStyle = g.fillStyle = EDGE; g.lineWidth = 1.5 * U; for (const q of [1, .86]) { g.beginPath(); g.arc(0, 0, r * q, 0, 7); g.stroke(); }
    for (let i = 0; i < 8; i++) { g.save(); g.rotate(i * Math.PI / 4); const L = r * (i % 2 ? .62 : 1.18); g.beginPath(); g.moveTo(0, -L); g.lineTo(r * .11, -r * .16); g.lineTo(0, 0); g.closePath(); g.fill(); g.beginPath(); g.moveTo(0, -L); g.lineTo(-r * .11, -r * .16); g.lineTo(0, 0); g.closePath(); g.stroke(); g.restore(); }
    g.font = `700 ${r * .42}px Chart`; g.textAlign = 'center'; g.fillText('N', 0, -r * 1.3); g.restore();
  }
  function draw(g, t, pic) {
    const M = S.M, still = S.map.from, d = S.frames / S.fps, m = io(t / (still ? 1.3 : 2.2)), v = { x: mix(A.x, B.x, m), y: mix(A.y, B.y, m), s: Math.exp(mix(Math.log(A.s), Math.log(B.s), m)) * (1 + .03 * t / d) };
    const at = (x, y) => [(x - v.x) * v.s + W / 2, (y - v.y) * v.s + H / 2];
    g.save(); g.fillStyle = SEA; g.fillRect(0, 0, W, H);
    // сітка координат
    const span = W / v.s * 360, step = [.25, .5, 1, 2, 5, 10, 20, 30].find(q => span / q < 9) || 45; g.strokeStyle = 'rgba(110,95,60,.24)'; g.lineWidth = 1.2 * U;
    const lon0 = Math.floor((v.x * 360 - span / 2) / step) * step; for (let l = lon0; l < lon0 + span + 2 * step; l += step) { const x = at(X(l), 0)[0]; g.beginPath(); g.moveTo(x, 0); g.lineTo(x, H); g.stroke(); }
    for (let l = -80; l <= 80; l += step) { const y = at(0, Y(l))[1]; if (y < 0 || y > H) continue; g.beginPath(); g.moveTo(0, y); g.lineTo(W, y); g.stroke(); }
    g.save(); g.translate(W / 2, H / 2); g.scale(v.s, v.s); g.translate(-v.x, -v.y); g.lineJoin = 'round';
    for (const [w, a] of [[34, .14], [20, .18], [9, .28]]) { g.strokeStyle = `rgba(120,160,165,${a})`; g.lineWidth = w * U / v.s; g.stroke(path); }
    g.fillStyle = LAND; g.fill(path); g.strokeStyle = EDGE; g.lineWidth = 2 * U / v.s; g.stroke(path); g.restore();
    const seen = q => old.has(q.name) ? 1 : ez((t - .7 - M.places.indexOf(q) * .25) / .5), taken = pic ? [tall ? [W * .08, H * .46, W * .84, H * .4] : [W * .53, H * .1, W * .47, H * .76]] : [];
    if (routePts.length > 1) {
      const same = still && JSON.stringify(still.route) === JSON.stringify(S.map.route), k = same ? 1 : io((t - .8) / Math.max(1, d - 1.6)), L = routeLen.at(-1) * k; let p = at(...routePts[0]), last = p;
      if (k > 0) { g.strokeStyle = ROUTE; g.lineWidth = 6 * U; g.lineCap = 'round'; g.setLineDash([18 * U, 13 * U]); g.beginPath(); g.moveTo(...p); for (let i = 1; i < routePts.length; i++) { last = p; if (routeLen[i] > L) { const f = (L - routeLen[i - 1]) / (routeLen[i] - routeLen[i - 1] || 1); p = at(mix(routePts[i - 1][0], routePts[i][0], f), mix(routePts[i - 1][1], routePts[i][1], f)); g.lineTo(...p); break; } p = at(...routePts[i]); g.lineTo(...p); } g.stroke(); g.setLineDash([]);
        g.save(); g.translate(...p); g.rotate(Math.atan2(p[1] - last[1], p[0] - last[0])); g.fillStyle = ROUTE; g.beginPath(); g.moveTo(22 * U, 0); g.lineTo(-13 * U, 12 * U); g.lineTo(-7 * U, 0); g.lineTo(-13 * U, -12 * U); g.closePath(); g.fill(); g.restore(); }
    }
    if (B.s < W / (1.2 / 360)) compass(g, tall ? W - 130 * U : pic ? W * .5 : W - 150 * U, H - (S.captions?.length ? (tall ? 640 : 330) : 150) * U, 62 * U);
    for (const q of [...M.places].sort((a, b) => (a.kind === 'sea' || a.kind === 'country' ? 1 : 0) - (b.kind === 'sea' || b.kind === 'country' ? 1 : 0))) { const k = seen(q); if (k > 0) place(g, q, at(X(q.lon), Y(q.lat)), k, taken); }
    g.globalCompositeOperation = 'multiply'; g.fillStyle = g.createPattern(grain, 'repeat'); g.fillRect(0, 0, W, H); g.globalCompositeOperation = 'source-over';
    const D = Math.hypot(W, H) / 2, q = g.createRadialGradient(W / 2, H / 2, D * .45, W / 2, H / 2, D * 1.05); q.addColorStop(0, 'rgba(70,45,10,0)'); q.addColorStop(1, 'rgba(60,38,10,.5)'); g.fillStyle = q; g.fillRect(0, 0, W, H);
    if (pic) {
      const k = ez((t - .25) / .6); if (k > 0) {
        const bw = (tall ? .84 : .42) * W, bh = (tall ? .4 : .74) * H, f = Math.min(bw / pic.width, bh / pic.height) * (1 + .025 * t / d), w = pic.width * f, h = pic.height * f, b = 16 * U, cx = tall ? W / 2 : W * .745, cy = tall ? H * .66 : H * .48;
        g.globalAlpha = k; g.translate(cx, cy + (1 - k) * 90 * U); g.rotate((S.move % 2 ? 1 : -1) * .02 + (1 - k) * .05); g.shadowColor = 'rgba(40,25,5,.55)'; g.shadowBlur = 40 * U; g.shadowOffsetY = 14 * U; g.fillStyle = '#f6f1e4'; g.fillRect(-w / 2 - b, -h / 2 - b, w + 2 * b, h + 2 * b); g.shadowColor = 'transparent'; g.filter = 'sepia(.22)'; g.drawImage(pic, -w / 2, -h / 2, w, h); g.filter = 'none';
      }
    }
    g.restore();
  }
  return { load, draw };
})();
