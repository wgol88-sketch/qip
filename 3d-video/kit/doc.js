// Кадри документального режиму: фото з рухом камери або кадр відео, зверху інфографіка й субтитри.
const PAPER = '#f1ece0', INK = '#1c222c', RED = '#d4362a', GOLD = '#ffb52e';
const COLORS = { yellow: '#f2b61f', blue: '#2f6fd0', green: '#2f9e52', purple: '#8447c4', red: '#d4362a', brown: '#8a5a34', white: '#e9ebee' };
const cl = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), ez = x => { x = cl(x); return 1 - (1 - x) ** 3; }, io = x => { x = cl(x); return x * x * (3 - 2 * x); }, mix = (a, b, k) => a + (b - a) * k;
let W, H, U, tall, out, g, S, pic, back;
const image = src => new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => no(new Error('Не відкривається зображення ' + src)); i.src = src; });
const font = (size, mono) => { g.font = mono ? `500 ${size}px Mono` : `800 ${size}px Inter`; };
const fit = (text, size, max, mono) => { font(size, mono); const w = g.measureText(text).width; if (w > max) font(size = size * max / w, mono); return size; };
const wrap = (text, size, max, most = 3) => { for (; ; size *= .92) { font(size); const lines = ['']; for (const w of text.split(/\s+/)) { const t = (lines.at(-1) + ' ' + w).trim(); if (g.measureText(t).width > max && lines.at(-1)) lines.push(w); else lines[lines.length - 1] = t; } if ((lines.length <= most && lines.every(l => g.measureText(l).width <= max)) || size < 16 * U) return [lines, size]; } };
const count = (v, k, plain) => { const x = v * k, d = v % 1 ? 1 : 0; return plain ? String(Math.round(x)) : x.toLocaleString(({ en: 'en-US', de: 'de-DE', es: 'de-DE', it: 'de-DE', pt: 'de-DE' })[S.lang] || 'fr-FR', { minimumFractionDigits: d, maximumFractionDigits: d }).replace(/[\u202f\u00a0]/g, ' '); };

window.boot = async (w, h) => {
  W = w; H = h; U = Math.min(W, H) / 1080; tall = H > W; out = document.createElement('canvas'); out.width = W; out.height = H; g = out.getContext('2d', { alpha: false });
  await Promise.all(['800 40px Inter', '500 20px Mono', 'italic 400 40px Chart', '700 40px Chart'].map(f => document.fonts.load(f, 'AaЖїé')));
};
window.load = async s => {
  S = s; pic = back = null; if (s.wipe) { await wipe.load(s.wipe, W, H); return; } faces = s.graphic?.type === 'faces' ? await Promise.all(s.graphic.items.map(i => image('/media/' + i.file))) : []; if (s.map) await chart.load(s, W, H, U); if (!s.src) return; pic = await image(s.src); if (s.map) return;
  if (s.video) return;
  const r = (pic.width / pic.height) / (W / H);
  if (Math.min(r, 1 / r) < .62) { back = document.createElement('canvas'); back.width = W / 8; back.height = H / 8; const b = back.getContext('2d'); b.filter = `blur(${10 * U}px) brightness(.45)`; const k = Math.max(back.width / pic.width, back.height / pic.height) * 1.15; b.drawImage(pic, (back.width - pic.width * k) / 2, (back.height - pic.height * k) / 2, pic.width * k, pic.height * k); }
};

// портрет на темному тлі, поруч ім'я та роль
function portrait(p, t) {
  const q = S.graphic, bw = (tall ? .8 : .36) * W, bh = (tall ? .46 : .78) * H, f = Math.max(bw / pic.width, bh / pic.height) * (1 + .05 * p), x = tall ? W * .1 : W * .09, y = tall ? H * .1 : H * .11, w = pic.width * f, h = pic.height * f, k = ez(t / .6);
  const b = g.createRadialGradient(x + bw / 2, H / 2, 0, x + bw / 2, H / 2, W * .7); b.addColorStop(0, S.news ? '#1b3768' : '#4a3420'); b.addColorStop(1, S.news ? '#070f20' : '#14161b'); g.fillStyle = b; g.fillRect(0, 0, W, H);
  g.save(); g.globalAlpha = k; g.translate((1 - k) * -50 * U, 0); g.beginPath(); g.rect(x, y, bw, bh); g.clip(); g.drawImage(pic, x + cl(bw / 2 - (S.x ?? .5) * w, bw - w, 0), y + cl(bh * .42 - (S.y ?? .3) * h, bh - h, 0), w, h); g.restore();
  const X = tall ? x : x + bw + 80 * U, max = W - X - 80 * U, e = ez((t - .3) / .6), role = q.items[0]?.text || ''; g.save(); g.globalAlpha = e; g.translate((1 - e) * 40 * U, 0);
  const [L, s] = wrap(q.title, 92 * U, max, 3), Y = tall ? y + bh + 150 * U : H / 2 - (L.length - 1) * s * .55; if (role) { g.fillStyle = '#d9dee8'; g.letterSpacing = `${3 * U}px`; fit(role.toUpperCase(), 30 * U, max); g.fillText(role.toUpperCase(), X, Y - s * .95); g.letterSpacing = '0px'; }
  g.fillStyle = GOLD; font(s); L.forEach((l, i) => g.fillText(l, X, Y + i * s * 1.1)); g.restore();
}
// новини: портрет того, хто сказав, і його слова поруч
function quoted(p, t) {
  const q = S.graphic, name = q.items[0]?.text || '', bw = (tall ? .8 : .33) * W, bh = (tall ? .4 : .66) * H, f = Math.max(bw / pic.width, bh / pic.height) * (1 + .05 * p), x = W * (tall ? .1 : .07), y = H * .12, w = pic.width * f, h = pic.height * f, k = ez(t / .5);
  const b = g.createLinearGradient(0, 0, W, H); b.addColorStop(0, '#12295a'); b.addColorStop(1, '#070f20'); g.fillStyle = b; g.fillRect(0, 0, W, H); g.save(); g.globalAlpha = k; g.translate((1 - k) * -50 * U, 0); g.fillStyle = RED; g.fillRect(x - 10 * U, y, 10 * U, bh); g.beginPath(); g.rect(x, y, bw, bh); g.clip(); g.drawImage(pic, x + cl(bw / 2 - (S.x ?? .5) * w, bw - w, 0), y + cl(bh * .42 - (S.y ?? .3) * h, bh - h, 0), w, h); g.restore();
  const X = tall ? x : x + bw + 80 * U, max = W - X - 90 * U, e = ez((t - .25) / .5), text = q.title.replace(/^[«"“„]|[»"”“]$/g, ''), [L, s] = wrap(text, 66 * U, max, tall ? 6 : 5), Y = tall ? y + bh + 190 * U : y + 190 * U; g.save(); g.globalAlpha = e; g.translate((1 - e) * 40 * U, 0);
  g.fillStyle = RED; font(150 * U); g.fillText('“', X - 6 * U, Y - s * .55); g.fillStyle = '#fff'; font(s); L.forEach((l, i) => g.fillText(l, X, Y + i * s * 1.2)); g.fillStyle = GOLD; fit(name, 36 * U, max); g.fillText(name, X, Y + L.length * s * 1.2 + 24 * U); g.restore();
}
// новини: люди поруч, хто на якому боці
let faces = [];
function crowd(t) {
  const q = S.graphic, n = faces.length, b = g.createLinearGradient(0, 0, W, H); b.addColorStop(0, '#12295a'); b.addColorStop(1, '#070f20'); g.fillStyle = b; g.fillRect(0, 0, W, H);
  const cols = tall ? Math.min(2, n) : n, rows = Math.ceil(n / cols), gap = 44 * U, w = Math.min((W - 200 * U - gap * (cols - 1)) / cols, (n < 3 ? 430 : 380) * U), h = Math.min(w * 1.2, (tall ? .3 : .47) * H), foot = 112 * U, x0 = (W - w * cols - gap * (cols - 1)) / 2, y0 = (tall ? .16 : .2) * H;
  if (q.title) { g.save(); g.globalAlpha = S.prev ? 1 : ez(t / .4); g.textAlign = 'center'; g.fillStyle = GOLD; fit(q.title, 50 * U, W * .8); g.fillText(q.title, W / 2, y0 - 44 * U); g.restore(); }
  faces.forEach((im, i) => {
    const it = q.items[i], e = S.prev ? 1 : ez((t - .15 - i * .22) / .45); if (e <= 0) return; const on = q.active < 0 || q.active === i, x = x0 + (i % cols) * (w + gap), y = y0 + Math.floor(i / cols) * (h + foot + 60 * U);
    g.save(); g.globalAlpha = e * (on ? 1 : .5); g.translate(x + w / 2, y + (h + foot) / 2 + (1 - e) * 70 * U); g.rotate((i % 2 ? 1 : -1) * .014); g.translate(-w / 2, -(h + foot) / 2); g.shadowColor = '#0009'; g.shadowBlur = 36 * U; g.shadowOffsetY = 14 * U; g.fillStyle = '#f7f4ec'; g.fillRect(-14 * U, -14 * U, w + 28 * U, h + foot + 14 * U); g.shadowColor = 'transparent';
    g.save(); g.beginPath(); g.rect(0, 0, w, h); g.clip(); const low = Math.max(w / im.width, h / im.height), f = low * cl(it.head > .03 ? h * .42 / (it.head * im.height * low) : im.width > im.height ? 1.25 : 1.02, 1.02, 3.6), // обличчя на всіх картках однаково велике
      iw = im.width * f, ih = im.height * f; g.drawImage(im, cl(w / 2 - it.x * iw, w - iw, 0), cl(h * .42 - it.y * ih, h - ih, 0), iw, ih); g.restore();
    if (q.active === i) { g.strokeStyle = GOLD; g.lineWidth = 8 * U; g.strokeRect(-14 * U, -14 * U, w + 28 * U, h + foot + 14 * U); }
    g.textAlign = 'center'; g.fillStyle = INK; fit(it.text, 38 * U, w - 10 * U); g.fillText(it.text, w / 2, h + 48 * U); if (it.sub) { g.fillStyle = '#5a6272'; fit(it.sub, 27 * U, w - 10 * U); g.fillText(it.sub, w / 2, h + 86 * U); } g.restore();
  });
}
function photo(p, t) {
  if (S.graphic?.type === 'faces') { crowd(t); return; }
  if (S.map) { chart.draw(g, t, pic); return; }
  if (S.news && S.graphic?.type === 'quote' && pic && !S.video) { quoted(p, t); return; }
  if (S.graphic?.type === 'person' && pic && !S.video) { portrait(p, t); return; }
  if (!pic) { const q = g.createRadialGradient(W / 2, H * .4, 0, W / 2, H / 2, Math.hypot(W, H) / 2); q.addColorStop(0, '#2b3547'); q.addColorStop(1, '#0c1119'); g.fillStyle = q; g.fillRect(0, 0, W, H); return; }
  if (S.video) { g.drawImage(pic, 0, 0, W, H); return; }
  const e = p, move = S.move % 4;
  if (back) {
    g.drawImage(back, 0, 0, W, H); const k = Math.min(W * .8 / pic.width, H * .84 / pic.height) * (1 + .05 * e), w = pic.width * k, h = pic.height * k, b = 14 * U;
    g.save(); g.translate(W / 2, H / 2); g.rotate((S.move % 2 ? 1 : -1) * .012); g.shadowColor = '#000a'; g.shadowBlur = 50 * U; g.shadowOffsetY = 18 * U; g.fillStyle = '#f7f4ec'; g.fillRect(-w / 2 - b, -h / 2 - b, w + 2 * b, h + 2 * b); g.shadowColor = 'transparent'; g.drawImage(pic, -w / 2, -h / 2, w, h); g.restore(); return;
  }
  // рух завжди тримає головне в кадрі: наближення до нього, віддалення або проїзд
  const z = [mix(1.02, 1.13, e), mix(1.13, 1.02, e), 1.1, 1.1][move], k = Math.max(W / pic.width, H / pic.height) * z, w = pic.width * k, h = pic.height * k;
  const fx = S.x ?? .5, fy = S.y ?? .45, pan = move > 1 ? (move === 2 ? 1 : -1) * mix(-.045, .045, e) * W : 0;
  g.drawImage(pic, cl(W / 2 - fx * w + pan, W - w, 0), cl(H / 2 - fy * h, H - h, 0), w, h);
}
const shade = (from, a) => { const q = g.createLinearGradient(0, from ? 0 : H, 0, from ? H * .45 : H * .5); q.addColorStop(0, `rgba(8,11,17,${a})`); q.addColorStop(1, 'rgba(8,11,17,0)'); g.fillStyle = q; g.fillRect(0, 0, W, H); };
// паперова картка з клейкою стрічкою; повертає внутрішній прямокутник
function card(w, h, k, side = 'left') {
  const x = tall ? (W - w) / 2 : side === 'left' ? 90 * U : W - w - 90 * U, y = (tall ? 230 : 90) * U;
  g.translate(x + w / 2, y + h / 2 - (1 - k) * 60 * U); g.rotate(-.012 - (1 - k) * .04); g.globalAlpha = k; g.shadowColor = '#0009'; g.shadowBlur = 34 * U; g.shadowOffsetY = 12 * U; g.fillStyle = PAPER; g.fillRect(-w / 2, -h / 2, w, h); g.shadowColor = 'transparent';
  g.fillStyle = 'rgba(214,196,150,.85)'; g.save(); g.translate(-w / 2 + 40 * U, -h / 2); g.rotate(-.5); g.fillRect(-62 * U, -18 * U, 124 * U, 36 * U); g.restore(); g.translate(-w / 2, -h / 2);
}
const heading = (text, x, y, max) => { g.fillStyle = RED; g.letterSpacing = `${3 * U}px`; fit(text.toUpperCase(), 27 * U, max); g.fillText(text.toUpperCase(), x, y); g.letterSpacing = '0px'; };

const DRAW = {
  person(q, k) { if (!pic || S.video || S.map) DRAW.place({ ...q, items: [{ sub: q.items[0]?.text }] }, k); },
  place(q, k) { shade(false, .7 * k); const y = H - (S.captions?.length ? (tall ? 560 : 250) : 130) * U, sub = q.items[0]?.sub || q.items[0]?.text || ''; g.globalAlpha = k; g.translate((1 - k) * -40 * U, 0); g.fillStyle = RED; g.fillRect(90 * U, y - 62 * U, 9 * U, (sub ? 118 : 78) * U); g.fillStyle = '#fff'; fit(q.title, 64 * U, W * .8); g.fillText(q.title, 122 * U, y); if (sub) { g.fillStyle = '#d9dee8'; fit(sub, 32 * U, W * .8); g.fillText(sub, 124 * U, y + 50 * U); } },
  stat(q, k, t) { shade(false, .85 * k); const y = H - (S.captions?.length ? (tall ? 600 : 290) : 170) * U, i = q.items[0] || { value: 0 }, year = /^(1[5-9]|20)\d\d$/.test(i.value) && !q.unit; const s = count(i.value, year ? 1 : ez(t / 1.1), year) + (q.unit ? (/^[%°]/.test(q.unit) ? '' : ' ') + q.unit : ''); g.globalAlpha = k; g.fillStyle = GOLD; g.letterSpacing = `${-4 * U}px`; fit(s, 190 * U, W * .84); g.fillText(s, 90 * U, y); g.letterSpacing = '0px'; g.fillStyle = '#fff'; fit(q.title, 46 * U, W * .84); g.fillText(q.title, 98 * U, y + 68 * U); },
  timeline(q, k, t) {
    const w = (tall ? 940 : 860) * U, h = 300 * U, a = q.start, b = q.end > q.start ? q.end : q.start + 1, hours = a === 0 && b === 24; card(w, h, k); heading(q.title, 44 * U, 62 * U, w - 90 * U);
    const X = v => mix(54 * U, w - 54 * U, cl((v - a) / (b - a))), y = 206 * U, items = q.items, act = q.active, now = items[act], prev = S.prev?.active >= 0 ? items[S.prev.active] : null;
    g.strokeStyle = INK; g.lineWidth = 3 * U; g.strokeRect(X(a), y, X(b) - X(a), 20 * U); const n = hours ? 24 : 20; g.lineWidth = 2 * U; for (let i = 0; i <= n; i++) { const x = mix(X(a), X(b), i / n); g.beginPath(); g.moveTo(x, y + 20 * U); g.lineTo(x, y + (i % (hours ? 6 : 5) ? 28 : 38) * U); g.stroke(); }
    g.fillStyle = INK; g.textAlign = 'center'; font(21 * U, true); for (let i = 0; i <= 4; i++) { const v = mix(a, b, i / 4); g.fillText(hours ? String(v).padStart(2, '0') : String(Math.round(v)), mix(X(a), X(b), i / 4), y + 66 * U); }
    items.forEach((it, i) => { if (i === act) return; g.fillStyle = i < act ? '#8b8f96' : '#c3bfb4'; g.fillRect(X(it.value) - 7 * U, y, 14 * U, 20 * U); });
    if (now) { const m = prev ? io(t / .7) : ez((t - .3) / .6), x = prev ? mix(X(prev.value), X(now.value), m) : mix(X(a), X(now.value), m); g.fillStyle = RED; g.fillRect(x - 12 * U, y, 24 * U, 20 * U); const s = fit(now.text.toUpperCase(), 34 * U, w * .8), tw = g.measureText(now.text.toUpperCase()).width; g.fillStyle = INK; g.globalAlpha = k * ez((t - .35) / .4); g.fillText(now.text.toUpperCase(), cl(x, 44 * U + tw / 2, w - 44 * U - tw / 2), y - 40 * U); g.fillRect(x - 1.5 * U, y - 28 * U, 3 * U, 20 * U); }
  },
  chips(q, k, t) {
    shade(false, .75 * k); const n = q.items.length || 1, cols = tall && n > 3 ? 3 : n, gap = 16 * U, w = Math.min(230 * U, (W - 140 * U - gap * (cols - 1)) / cols), x0 = (W - w * cols - gap * (cols - 1)) / 2, rows = Math.ceil(n / cols), y0 = H - (S.captions?.length ? (tall ? 560 : 270) : 170) * U - (rows - 1) * 150 * U; g.textAlign = 'center';
    q.items.forEach((it, i) => { const e = S.prev ? 1 : ez((t - i * .09) / .35), on = q.active < 0 || i === q.active, lift = i === q.active ? -16 * U * (S.prev?.active === i ? 1 : ez(t / .3)) : 0, x = x0 + (i % cols) * (w + gap), y = y0 + Math.floor(i / cols) * 150 * U + lift + (1 - e) * 60 * U; g.globalAlpha = k * e * (on ? 1 : .5); const c = COLORS[it.color] || COLORS[Object.keys(COLORS)[i % 7]]; g.fillStyle = c; g.fillRect(x, y, w, 62 * U); g.fillStyle = ['#f2b61f', '#e9ebee'].includes(c) ? INK : '#fff'; fit(it.text.toUpperCase(), 30 * U, w - 20 * U); g.fillText(it.text.toUpperCase(), x + w / 2, y + 42 * U); if (it.sub) { g.fillStyle = '#fff'; const [L, s] = wrap(it.sub, 22 * U, w, 2); L.forEach((l, j) => g.fillText(l, x + w / 2, y + 92 * U + j * s * 1.15)); } });
  },
  compare(q, k, t) {
    const n = Math.min(4, q.items.length), w = (tall ? 940 : 900) * U, h = (110 + n * 96) * U, top = Math.max(...q.items.map(i => i.value), 1e-9); card(w, h, k); heading(q.title, 44 * U, 62 * U, w - 90 * U);
    q.items.slice(0, n).forEach((it, i) => { const y = (100 + i * 96) * U, e = S.prev ? 1 : ez((t - .25 - i * .15) / .8), v = count(it.value, e) + (q.unit ? ' ' + q.unit : ''); g.fillStyle = INK; fit(it.text, 28 * U, w * .6); g.fillText(it.text, 44 * U, y + 24 * U); g.fillStyle = i === q.active || (q.active < 0 && it.value === top) ? RED : '#55606f'; g.fillRect(44 * U, y + 38 * U, Math.max(4 * U, (w * .64) * it.value / top * e), 30 * U); g.fillStyle = INK; fit(v, 30 * U, w * .25); g.fillText(v, 44 * U + w * .64 * it.value / top * e + 18 * U, y + 64 * U); });
  },
  list(q, k, t) {
    const n = Math.min(5, q.items.length), w = (tall ? 900 : 720) * U, h = (120 + n * 74) * U; card(w, h, k); heading(q.title, 44 * U, 62 * U, w - 90 * U);
    q.items.slice(0, n).forEach((it, i) => { const e = q.active >= 0 ? (i < q.active || (i === q.active && S.prev?.active === i) ? 1 : i === q.active ? ez((t - .15) / .4) : 0) : ez((t - .3 - i * .25) / .4), y = (128 + i * 74) * U; if (!e) return; g.globalAlpha = k * e * (q.active < 0 || i === q.active ? 1 : .55); g.fillStyle = RED; g.fillRect(46 * U, y - 22 * U, 16 * U, 16 * U); g.fillStyle = INK; const s = [it.text, it.sub].filter(Boolean).join(': '); fit(s, 36 * U, w - 140 * U); g.fillText(s, 86 * U + (1 - e) * 20 * U, y); });
  },
  quote(q, k) { if (S.news && pic && !S.video) return; g.globalAlpha = .72 * k; g.fillStyle = '#080b11'; g.fillRect(0, 0, W, H); g.globalAlpha = k; g.textAlign = 'center'; const [L, s] = wrap(q.title.replace(/^[«"“]|[»"”]$/g, ''), 76 * U, W * .78, 4), y = H * .47 - (L.length - 1) * s * .6; g.fillStyle = RED; font(170 * U); g.fillText('“', W / 2, y - s * .75); g.fillStyle = '#fff'; font(s); L.forEach((l, i) => g.fillText(l, W / 2, y + i * s * 1.2)); if (q.items[0]?.text) { g.fillStyle = GOLD; fit(q.items[0].text, 34 * U, W * .7); g.fillText(q.items[0].text, W / 2, y + L.length * s * 1.2 + 26 * U); } },
};
function chapter(c, t, d) {
  const until = Math.min(d, 3.4), k = ez(t / .5) * (1 - io((t - until + .45) / .45)); if (k <= 0) return; g.save(); g.globalAlpha = .6 * k; g.fillStyle = '#080b11'; g.fillRect(0, 0, W, H); g.globalAlpha = k; const x = 120 * U, y = H * .52, [L, s] = wrap(c.title, 124 * U, W - 2 * x, 3);
  g.fillStyle = RED; g.fillRect(x, y - 175 * U - (L.length - 1) * s * .5, 170 * U * ez((t - .15) / .5), 9 * U); g.fillStyle = GOLD; font(34 * U, true); g.fillText(String(c.n).padStart(2, '0'), x, y - 195 * U - (L.length - 1) * s * .5); g.fillStyle = '#fff'; font(s); g.letterSpacing = `${-3 * U}px`; L.forEach((l, i) => g.fillText(l, x + (1 - ez((t - .1 - i * .08) / .5)) * 70 * U, y + (i - (L.length - 1) / 2) * s * 1.08)); g.restore();
}
function captions(t) {
  if (S.subs) {
    const c = (S.captions || []).find(c => t >= c.s && t < c.e); if (!c) return; g.save(); const text = c.words.map(w => w.w).join(' '), max = tall ? W - 130 * U : Math.min(W - 200 * U, 1240 * U); let [L, s] = wrap(text, (tall ? 50 : 45) * U, max, tall ? 4 : 2); const line = s * 1.28;
    for (let m = max * .95, n = L.length; n > 1 && m > max * .5; m *= .95) { const [M, z] = wrap(text, s, m, 9); if (z !== s || M.length > n) break; L = M; } font(s); // рядки приблизно рівні
    const w = Math.max(...L.map(l => g.measureText(l).width)) + 56 * U, h = L.length * line + 26 * U, y = H - (tall ? 250 : 46) * U - h; g.globalAlpha = 1; g.fillStyle = 'rgba(6,12,26,.84)'; g.fillRect((W - w) / 2, y, w, h); g.fillStyle = '#fff'; g.textAlign = 'center'; L.forEach((l, i) => g.fillText(l, W / 2, y + 13 * U + line * (i + .74))); g.restore(); return;
  }
  const c = (S.captions || []).find(c => t >= c.s && t < c.e); if (!c) return; let size = (tall ? 76 : 56) * U, gap, ws, total; const y = H - (tall ? 400 : 100) * U, words = c.words.map(w => w.w); g.save();
  do { font(size); gap = size * .28; ws = words.map(w => g.measureText(w).width); total = ws.reduce((a, b) => a + b, 0) + gap * (ws.length - 1); size *= .95; } while (total > W - 100 * U);
  let x = (W - total) / 2; g.lineJoin = 'round'; g.lineWidth = 12 * U; g.strokeStyle = '#070b14'; c.words.forEach((w, k) => { g.strokeText(words[k], x, y); g.fillStyle = t >= w.s && t < (c.words[k + 1]?.s ?? c.e) ? GOLD : '#fff'; g.fillText(words[k], x, y); x += ws[k] + gap; }); g.restore();
}
window.frame = async (n, src) => {
  if (src) pic = await image(src);
  const t = n / S.fps, d = S.frames / S.fps; g.globalAlpha = 1; g.filter = 'none'; if (S.wipe) { wipe.card(g, S.wipe, t, d, W, H, U, { wrap, font, fit }); return out.toDataURL('image/jpeg', .93); } photo(t / d, t);
  const q = S.graphic; if (q && DRAW[q.type] && !((S.chapter || S.lower) && d < 5)) { const from = S.lower ? 5 : S.chapter ? 3.3 : S.prev ? -9 : .15, k = ez((t - from) / .45) * (S.next ? 1 : 1 - io((t - d + .3) / .3)); if (k > 0) { g.save(); DRAW[q.type](q, k, S.prev ? t : t - from); g.restore(); } }
  if (S.chapter) chapter(S.chapter, t, d);
  if (S.lower) wipe.lower(g, S.lower, t, d, W, H, U, S.captions?.length, { wrap, font, fit });
  if (S.tag) { g.save(); g.globalAlpha = 1; g.textAlign = 'right'; font(24 * U, true); const w = g.measureText(S.tag).width; g.fillStyle = 'rgba(8,11,17,.62)'; g.fillRect(W - w - 74 * U, 38 * U, w + 36 * U, 46 * U); g.fillStyle = '#fff'; g.fillText(S.tag, W - 56 * U, 69 * U); g.restore(); }
  if (S.brand) { g.save(); g.globalAlpha = .95; font(30 * U); const w = g.measureText(S.brand).width; g.fillStyle = RED; g.fillRect(44 * U, 38 * U, 10 * U, 50 * U); g.fillStyle = 'rgba(8,18,40,.8)'; g.fillRect(54 * U, 38 * U, w + 34 * U, 50 * U); g.fillStyle = '#fff'; g.fillText(S.brand, 71 * U, 74 * U); g.restore(); }
  captions(t); if (S.leave) wipe.close(g, t - d, W, H); if (S.lower) wipe.open(g, t, W, H); if (S.fade) { const f = io((t - d + .8) / .7); if (f > 0) { g.globalAlpha = f; g.fillStyle = '#05080f'; g.fillRect(0, 0, W, H); } }
  return out.toDataURL('image/jpeg', .93);
};
