// Перехід між новинами: смуги закривають попередній кадр, заставка з картою або смугами, смуги відкривають наступний.
const wipe = (() => {
  const NAVY = '#0a1730', BLUE = '#1b3768', GOLD = '#ffb52e', RED = '#d4202c', WHITE = '#f3f5f8', CLOSE = .4, OPEN = .45;
  const cl = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), out3 = x => 1 - (1 - cl(x)) ** 3, io = x => { x = cl(x); return x * x * (3 - 2 * x); }, mix = (a, b, k) => a + (b - a) * k;
  const X = lon => lon / 360, Y = lat => -Math.log(Math.tan(Math.PI / 4 + cl(lat, -80, 83) * Math.PI / 360)) / (2 * Math.PI);
  let land = null, path = null;
  async function load(c, W, H) {
    path = null; if (c.style !== 'map' || c.lon == null) return;
    if (!land) land = (await (await fetch('land.json')).json()).map(r => { const p = []; let x = 0, y = 0; for (let i = 0; i < r.length; i += 2) { x += r[i]; y += r[i + 1]; p.push(X(x / 400), Y(y / 400)); } return p; });
    const s = scale(W, H, 1), px = X(c.lon), py = Y(c.lat), far = 1.1 * Math.max(W, H) / scale(W, H, 0), tiny = .8 / s; path = new Path2D();
    for (const o of [-1, 0, 1]) for (const p of land) {
      let x0 = 9, x1 = -9, y0 = 9, y1 = -9; for (let i = 0; i < p.length; i += 2) { x0 = Math.min(x0, p[i]); x1 = Math.max(x1, p[i]); y0 = Math.min(y0, p[i + 1]); y1 = Math.max(y1, p[i + 1]); }
      if (x1 + o < px - far || x0 + o > px + far || y1 < py - far || y0 > py + far || Math.max(x1 - x0, y1 - y0) < tiny * 4) continue;
      let lx = 9, ly = 9, open = false; for (let i = 0; i < p.length; i += 2) { const x = p[i] + o, y = p[i + 1]; if (open && Math.abs(x - lx) + Math.abs(y - ly) < tiny) continue; open ? path.lineTo(x, y) : path.moveTo(x, y); open = true; lx = x; ly = y; } path.closePath();
    }
  }
  const scale = (W, H, k) => Math.max(W, H) / (mix(120, 56, k) / 360);
  // смуга на всю висоту з косими краями
  const bar = (g, W, H, a, b, color) => { const k = H * .28; g.fillStyle = color; g.beginPath(); g.moveTo(a + k, 0); g.lineTo(b + k, 0); g.lineTo(b - k, H); g.lineTo(a - k, H); g.fill(); };
  function ground(g, W, H) { const q = g.createLinearGradient(0, 0, W, H); q.addColorStop(0, '#0d1f42'); q.addColorStop(1, '#060d1d'); g.fillStyle = q; }
  // t: секунд до стику (від'ємне) для close, секунд після відкриття для open
  function close(g, t, W, H) {
    const k = cl(1 + t / CLOSE), span = W + H * .56, x = d => -H * .28 + span * io(k * 1.45 - d); if (k <= 0) return; g.save(); g.globalAlpha = 1; const far = -W;
    bar(g, W, H, far, x(0), RED); bar(g, W, H, far, x(.13), GOLD); bar(g, W, H, far, x(.16), BLUE); ground(g, W, H); const f = g.fillStyle; bar(g, W, H, far, x(.4), f); g.restore();
  }
  function open(g, t, W, H) {
    const k = t / OPEN; if (k >= 1) return; const span = W + H * .56, x = d => -H * .28 + span * io(k * 1.45 - d), far = 2 * W; g.save(); g.globalAlpha = 1;
    bar(g, W, H, x(.4), far, RED); bar(g, W, H, x(.27), far, GOLD); bar(g, W, H, x(.24), far, BLUE); ground(g, W, H); const f = g.fillStyle; bar(g, W, H, x(0), far, f); g.restore();
  }
  function card(g, c, t, d, W, H, U, tools) {
    const tall = H > W; g.save(); g.globalAlpha = 1; ground(g, W, H); g.fillRect(0, 0, W, H); if (c.style === 'fast') { g.restore(); return; }
    if (path) {
      const z = scale(W, H, out3(t / (d + .4))), cx = W * (tall ? .5 : .73), cy = H * (tall ? .3 : .5), a = out3(t / .35); g.save(); g.globalAlpha = a; g.translate(cx, cy); g.scale(z, z); g.translate(-X(c.lon), -Y(c.lat));
      g.fillStyle = '#1c3a72'; g.fill(path); g.strokeStyle = '#4d7cc9'; g.lineWidth = 1.6 * U / z; g.stroke(path); g.restore();
      const q = tall ? g.createLinearGradient(0, H * .42, 0, H * .6) : g.createLinearGradient(W * .38, 0, W * .66, 0); q.addColorStop(tall ? 1 : 0, 'rgba(7,15,33,.96)'); q.addColorStop(tall ? 0 : 1, 'rgba(7,15,33,0)'); g.fillStyle = q; g.fillRect(0, 0, W, H);
      for (const o of [0, .5]) { const w = ((t * 1.1 + o) % 1); g.globalAlpha = a * (1 - w); g.strokeStyle = RED; g.lineWidth = 5 * U; g.beginPath(); g.arc(cx, cy, (16 + 95 * w) * U, 0, 7); g.stroke(); }
      g.globalAlpha = a; g.fillStyle = RED; g.beginPath(); g.arc(cx, cy, 16 * U, 0, 7); g.fill(); g.fillStyle = WHITE; g.beginPath(); g.arc(cx, cy, 6 * U, 0, 7); g.fill();
    } else for (let i = 0; i < 7; i++) { const w = [90, 26, 170, 14, 60, 120, 34][i] * U, x = ((i * .19 + t * (.05 + .03 * (i % 3))) % 1.3) * W; g.globalAlpha = .16 + .06 * (i % 3); bar(g, W, H, x, x + w, [BLUE, GOLD, BLUE, RED, BLUE, '#17346d', RED][i]); }
    const x = 110 * U, max = tall ? W - 2 * x : W * (path ? .5 : .74), k = out3((t - .08) / .4), [L, s] = tools.wrap(c.title, (tall ? 104 : 118) * U, max, 3), y = H * (tall ? .66 : .52) - (L.length - 1) * s * .54; g.translate((1 - k) * -90 * U, 0); g.globalAlpha = k;
    g.fillStyle = '#ffb52e'; tools.font(34 * U, true); const no = `${c.n} / ${c.of}`; g.fillText(no, x, y - s * 1.1); const nw = g.measureText(no).width;
    if (c.place) { tools.font(32 * U); g.letterSpacing = `${3 * U}px`; const w = g.measureText(c.place.toUpperCase()).width; g.fillStyle = RED; g.fillRect(x + nw + 26 * U, y - s * 1.1 - 38 * U, w + 34 * U, 52 * U); g.fillStyle = WHITE; g.fillText(c.place.toUpperCase(), x + nw + 43 * U, y - s * 1.1); g.letterSpacing = '0px'; }
    g.fillStyle = WHITE; tools.font(s); g.letterSpacing = `${-2 * U}px`; L.forEach((l, i) => g.fillText(l, x, y + i * s * 1.08)); g.letterSpacing = '0px';
    g.fillStyle = RED; g.fillRect(x, y + (L.length - 1) * s * 1.08 + 44 * U, 260 * U * out3((t - .25) / .6), 9 * U); g.restore();
  }
  // плашка з темою внизу, коли новина вже пішла
  function lower(g, c, t, d, W, H, U, raised, tools) {
    const from = OPEN + .15, until = Math.min(d, 5), k = out3((t - from) / .4) * (1 - io((t - until + .35) / .35)); if (k <= 0) return; const tall = H > W; g.save();
    let size = (tall ? 46 : 42) * U; size = tools.fit(c.title, size, W * (tall ? .8 : .6)); const w = g.measureText(c.title).width + 64 * U, h = 84 * U, x = (tall ? 54 : 70) * U, y = H - (raised ? (tall ? 620 : 300) : 150) * U; g.beginPath(); g.rect(x, y - 60 * U, (w + 16 * U) * k, h + 60 * U); g.clip();
    if (c.place) { tools.font(24 * U); const p = c.place.toUpperCase(), pw = g.measureText(p).width; g.fillStyle = RED; g.fillRect(x, y - 42 * U, pw + 36 * U, 42 * U); g.fillStyle = WHITE; g.fillText(p, x + 18 * U, y - 12 * U); }
    g.fillStyle = RED; g.fillRect(x, y, 14 * U, h); g.fillStyle = 'rgba(8,18,40,.93)'; g.fillRect(x + 14 * U, y, w, h); g.fillStyle = WHITE; tools.font(size); g.fillText(c.title, x + 44 * U, y + h / 2 + size * .36); g.restore();
  }
  return { load, close, open, card, lower };
})();
