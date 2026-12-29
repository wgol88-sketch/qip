// Обкладинка для YouTube: чистий кадр, предмет з одного боку, кілька великих слів з іншого.
const COLORS = { yellow: '#ffd60a', red: '#ff3b2f', orange: '#ff9500', cyan: '#3fe0ff' };
const norm = w => w.toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
const open = async src => { const i = new Image(); i.src = src; await i.decode(); return i; };
// штамп у кутку
function stamp(g, text, x, y, size, right) {
  g.save(); g.font = `${size}px Head`; const t = text.toUpperCase(), w = g.measureText(t).width + size * .7, h = size * 1.45; g.translate(right ? x - w / 2 : x + w / 2, y + h / 2); g.rotate(-.05);
  g.fillStyle = '#c8102e'; g.shadowColor = '#000a'; g.shadowBlur = size * .3; g.fillRect(-w / 2, -h / 2, w, h); g.shadowColor = 'transparent'; g.strokeStyle = '#fff'; g.lineWidth = size * .07; g.strokeRect(-w / 2 + size * .13, -h / 2 + size * .13, w - size * .26, h - size * .26);
  g.fillStyle = '#fff'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(t, 0, size * .06); g.restore();
}
// вирізані люди перед розмитим місцем події: видно, що це колаж, а не спільне фото
async function people(s, g, W, H) {
  const tall = H > W, two = s.people.length > 1, left = s.side !== 'right', bg = await open(s.src), k = Math.max(W / bg.width, H / bg.height) * 1.08, bw = bg.width * k, bh = bg.height * k;
  g.imageSmoothingQuality = 'high'; g.filter = `blur(${H * .008}px) brightness(.85) saturate(1.2)`; g.drawImage(bg, (W - bw) / 2, (H - bh) / 2, bw, bh); g.filter = 'none';
  let q = g.createLinearGradient(0, 0, W, H); q.addColorStop(0, 'rgba(10,38,92,.62)'); q.addColorStop(1, two ? 'rgba(120,14,28,.55)' : 'rgba(6,16,40,.6)'); g.fillStyle = q; g.fillRect(0, 0, W, H);
  if (two) { g.save(); g.shadowColor = '#0009'; g.shadowBlur = H * .03; g.fillStyle = '#ffb000'; g.beginPath(); g.moveTo(W * .525, 0); g.lineTo(W * .55, 0); g.lineTo(W * .475, H); g.lineTo(W * .45, H); g.fill(); g.restore(); }
  for (const [i, p] of s.people.entries()) {
    const im = await open(p.src), floor = two ? H * .8 : H, want = H * (tall ? .24 : two ? .4 : .46), cx = tall && !two ? W / 2 : two ? W * (i ? .745 : .255) : W * (left ? .72 : .28); let z = want / p.hh, y = H * (tall ? .42 : two ? .33 : .36);
    if (y + (im.height - p.hy) * z < floor) { z = Math.min(z * 1.25, z * (floor - y) / ((im.height - p.hy) * z)); y += Math.min(H * .1, Math.max(0, floor - y - (im.height - p.hy) * z)); }
    const pen = Math.max(3, H * .007), w = Math.ceil(im.width * z), h = Math.ceil(im.height * z), m = Math.ceil(pen * 2), body = document.createElement('canvas'), c = body.getContext('2d'); body.width = w + m * 2; body.height = h + m * 2;
    c.imageSmoothingQuality = 'high'; c.drawImage(im, m, m, w, h); c.globalCompositeOperation = 'source-in'; c.fillStyle = '#fff'; c.fillRect(0, 0, body.width, body.height); // біла тінь силуету стане контуром
    const x0 = cx - p.hx * z - m, y0 = y - p.hy * z - m; g.save(); if (two) { g.beginPath(); i ? (g.moveTo(W * .55, 0), g.lineTo(W, 0), g.lineTo(W, H), g.lineTo(W * .475, H)) : (g.moveTo(0, 0), g.lineTo(W * .525, 0), g.lineTo(W * .45, H), g.lineTo(0, H)); g.clip(); }
    for (let a = 0; a < 24; a++) g.drawImage(body, x0 + Math.cos(a * Math.PI / 12) * pen, y0 + Math.sin(a * Math.PI / 12) * pen);
    g.filter = 'contrast(1.08) saturate(1.12) brightness(1.04)'; g.drawImage(im, x0 + m, y0 + m, w, h); g.filter = 'none'; g.restore();
  }
}
// картинка в межах прямокутника, предмет якнайближче до його середини
function put(g, im, x, y, w, h, fx, fy, zoom = 1, shift = 0) {
  const k = Math.max(w / im.width, h / im.height) * zoom, iw = im.width * k, ih = im.height * k, cl = (v, a, b) => Math.min(b, Math.max(a, v));
  g.imageSmoothingQuality = 'high'; g.filter = 'contrast(1.1) saturate(1.18) brightness(1.05)'; g.drawImage(im, x + cl(w / 2 - fx * iw + shift, w - iw, 0), y + cl(h * .45 - fy * ih, h - ih, 0), iw, ih); g.filter = 'none';
}
// кілька фото поруч за похилими лініями
function panels(g, W, H, all, line) {
  const n = all.length, tall = H > W, L = tall ? H : W, T = tall ? W : H, lean = tall ? T * .1 : T * .16, at = i => i <= 0 ? -L : i >= n ? 2 * L : L * i / n, pt = (a, b) => tall ? g.lineTo(b, a) : g.lineTo(a, b);
  all.forEach((p, i) => {
    const a = i ? at(i) - lean / 2 : 0, b = i < n - 1 ? at(i + 1) + lean / 2 : L; g.save(); g.beginPath(); pt(at(i) + (i ? lean / 2 : 0), 0); pt(at(i + 1) + (i < n - 1 ? lean / 2 : 0), 0); pt(at(i + 1) - (i < n - 1 ? lean / 2 : 0), T); pt(at(i) - (i ? lean / 2 : 0), T); g.closePath(); g.clip();
    tall ? put(g, p.im, 0, a, W, b - a, p.x, p.y, p.zoom || 1) : put(g, p.im, a, 0, b - a, H, p.x, p.y, p.zoom || 1); g.restore();
  });
  g.save(); g.strokeStyle = line; g.lineWidth = Math.min(W, H) * .013; g.shadowColor = '#0008'; g.shadowBlur = Math.min(W, H) * .02;
  for (let i = 1; i < n; i++) { g.beginPath(); pt(at(i) + lean / 2 * 1.1, -T * .05); pt(at(i) - lean / 2 * 1.1, T * 1.05); g.stroke(); } g.restore();
}
const RED = '#d5001c', sized = (g, text, size, wide) => { g.font = `${size}px Head`; const w = g.measureText(text).width; if (w > wide) { size *= wide / w; g.font = `${size}px Head`; } return size; };
// випуск дня: фото різних новин, головне слово, дата й червона смуга
function issue(s, g, W, H, all) {
  const u = Math.min(W, H), tall = H > W, bw = W * (tall ? .84 : .64), bh = u * .25, y = tall ? H * .86 - bh : H - bh, m = u * .045; panels(g, W, H, all, RED);
  let q = g.createLinearGradient(0, y - u * .5, 0, y); q.addColorStop(0, 'rgba(0,0,0,0)'); q.addColorStop(1, 'rgba(0,0,0,.72)'); g.fillStyle = q; g.fillRect(0, y - u * .5, W, H);
  q = g.createLinearGradient(0, y, 0, y + bh); q.addColorStop(0, '#ea1230'); q.addColorStop(1, '#a80016'); g.fillStyle = q; g.beginPath(); g.moveTo(0, y); g.lineTo(bw, y); g.lineTo(bw - bh * .22, y + bh); g.lineTo(0, y + bh); g.fill(); g.fillStyle = '#fff'; g.beginPath(); g.moveTo(0, y - u * .012); g.lineTo(bw + bh * .01, y - u * .012); g.lineTo(bw, y); g.lineTo(0, y); g.fill();
  g.textBaseline = 'alphabetic'; g.textAlign = 'left'; g.lineJoin = 'round'; let z = sized(g, s.band, bh * .86, bw - m * 2.6); g.fillText(s.band, m, y + bh / 2 + z * .43);
  const day = new Intl.DateTimeFormat(s.lang, { day: 'numeric', month: 'long' }).format(new Date(s.date + 'T12:00')).toUpperCase(); let up = y - u * .055; const say = (t, size) => { z = sized(g, t, size, W * (tall ? .9 : .6)); g.strokeStyle = '#000'; g.lineWidth = z * .1; g.strokeText(t, m, up); g.fillText(t, m, up); up -= z * 1.12; };
  say(day, u * .085); if (s.text.trim()) say(s.text.trim().toUpperCase(), u * .2);
}
// плашки: велике фото, друге в колі, біла й червона плашка зі словами
function plates(s, g, W, H, all) {
  const u = Math.min(W, H), tall = H > W, m = u * .04, w = s.text.trim().toUpperCase().split(/\s+/).filter(Boolean), hot = (s.accent || '').toUpperCase().split(/\s+/).filter(Boolean), ends = hot.length && hot.length < w.length && w.slice(-hot.length).map(norm).join() === hot.map(norm).join(), cut = ends ? w.length - hot.length : Math.ceil(w.length / 2), rows = [w.slice(0, cut).join(' '), w.slice(cut).join(' ')].filter(Boolean);
  const inset = tall ? null : all[1], right = s.x < .5; if (tall) panels(g, W, H, all.slice(0, 2), RED); else put(g, all[0].im, 0, 0, W, H, s.x, s.y, Math.max(s.zoom || 1, inset ? 1.12 : 1), inset ? (right ? -W * .16 : W * .16) : 0);
  if (inset) { const r = u * .3, cx = right ? W * .8 : W * .2, cy = u * .34; g.save(); g.shadowColor = '#000b'; g.shadowBlur = u * .04; g.fillStyle = RED; g.beginPath(); g.arc(cx, cy, r + u * .014, 0, 7); g.fill(); g.restore(); g.save(); g.beginPath(); g.arc(cx, cy, r, 0, 7); g.clip(); put(g, inset.im, cx - r, cy - r, r * 2, r * 2, inset.x, inset.y, inset.zoom || 1); g.restore(); }
  const q = g.createLinearGradient(0, H * .5, 0, H); q.addColorStop(0, 'rgba(0,0,0,0)'); q.addColorStop(1, 'rgba(0,0,0,.6)'); g.fillStyle = q; g.fillRect(0, H * .5, W, H);
  let y = tall ? H * .84 : H - m; g.textBaseline = 'alphabetic'; g.textAlign = 'left';
  rows.map((t, i) => [t, rows.length < 2 || i]).reverse().forEach(([t, red]) => { const z = sized(g, t, u * .165, W * (tall ? .84 : .74)), pad = z * .22, h = z * 1.32, wide = g.measureText(t).width + pad * 2; y -= h; g.save(); g.shadowColor = '#000a'; g.shadowBlur = u * .025; g.fillStyle = red ? RED : '#fff'; g.beginPath(); g.roundRect(m, y, wide, h, z * .1); g.fill(); g.restore(); g.fillStyle = red ? '#fff' : '#0b0b0d'; g.fillText(t, m + pad, y + h / 2 + z * .43); y -= u * .012; });
}
// чисте фото або двоє поруч, рамка й назва каналу
function clean(s, g, W, H, all) {
  const u = Math.min(W, H), pen = u * .028, tone = s.color === 'red' ? RED : COLORS[s.color] || RED; panels(g, W, H, all.slice(0, 2), '#fff');
  g.strokeStyle = tone; g.lineWidth = pen * 2; g.strokeRect(0, 0, W, H); const name = (s.brand || '').trim().toUpperCase(); if (!name) return;
  const z = sized(g, name, u * .082, W * .5), h = z * 1.5, w = g.measureText(name).width + z * .8; g.fillStyle = tone; g.fillRect(0, H - h - pen, w + pen, h + pen); g.fillStyle = s.color === 'red' ? '#fff' : '#0b0b0d'; g.textBaseline = 'alphabetic'; g.fillText(name, pen + z * .3, H - pen - h / 2 + z * .43);
}
// --- власний стиль: папір, розрив, щілина
const INK = '#141311', PAPER = '#ece5d6', TONE = { yellow: '#ffc800', red: '#f2402e', orange: '#ff8a1f', cyan: '#4fd0e6' };
const dice = n => () => (n = (n * 16807 + 11) % 2147483647) / 2147483647;
function grain(g, W, H, rnd, power) { for (let i = 0; i < W * H / 260; i++) { g.fillStyle = `rgba(${rnd() < .5 ? '0,0,0' : '255,255,255'},${rnd() * power})`; const z = 1 + rnd() * 2; g.fillRect(rnd() * W, rnd() * H, z, z); } }
const photo = (g, gray, draw) => { const c = document.createElement('canvas'); c.width = g.canvas.width; c.height = g.canvas.height; draw(c.getContext('2d')); g.filter = gray ? 'grayscale(1) contrast(1.22) brightness(1.06)' : 'none'; g.drawImage(c, 0, 0); g.filter = 'none'; };
// слова в межах місця: рядки діляться так, щоб літери були найбільші; слово-акцент лягає на смугу
function write(g, s, box, max, bar, ink, on) {
  const words = s.text.trim().toUpperCase().split(/\s+/).filter(Boolean), hot = new Set((s.accent || '').split(/\s+/).map(norm).filter(Boolean)); if (!words.length) return;
  g.font = '100px Head'; const pad = .12, room = .1, up = /[^\u0000-\u007f\u0400-\u0418\u041a-\u04ff]/u.test(words.join('')) ? 1.2 : .98, gap = up + .16, long = r => g.measureText(r.join(' ')).width + (r.length - 1) * room * parseFloat(g.font); let best = null;
  for (let m = 0; m < 1 << words.length - 1; m++) {
    const rows = [[words[0]]]; for (let i = 1; i < words.length; i++) m >> (i - 1) & 1 ? rows.push([words[i]]) : rows.at(-1).push(words[i]);
    const size = Math.min(box.w / (Math.max(...rows.map(long)) / 100 + pad * 2), box.h / (rows.length * gap), max); if (!best || size > best.size) best = { rows, size };
  }
  const { rows, size } = best; g.font = `${size}px Head`; g.textBaseline = 'alphabetic'; g.textAlign = 'left'; let y = box.y + (box.h - rows.length * size * gap) * (box.v ?? .5);
  for (const r of rows) {
    let x = box.x + (box.w - long(r)) * (box.a ?? 0) + size * pad * (1 - 2 * (box.a ?? 0));
    r.forEach((w, i) => { const h = hot.has(norm(w)), len = g.measureText(w).width + (h && hot.has(norm(r[i + 1] || '')) ? g.measureText(' ').width + size * room : 0); if (h) { g.fillStyle = bar; g.fillRect(x - size * pad, y, len + size * pad * 2, size * (up + .1)); } g.fillStyle = h ? on : ink; g.fillText(w, x, y + size * up); x += g.measureText(w + ' ').width + size * room; });
    y += size * gap;
  }
}
async function paper(s, g, W, H, all, rnd) {
  const u = Math.min(W, H), tall = H > W, left = s.side !== 'right', tone = TONE[s.color], cx = tall ? W / 2 : W * (left ? .7 : .3), cy = tall ? H * .62 : H * .52, bw = tall ? W * .92 : W * .56, bh = tall ? H * .42 : H * .84;
  g.fillStyle = PAPER; g.fillRect(0, 0, W, H); grain(g, W, H, rnd, .07);
  // закреслені рядки документа, без жодних літер
  g.save(); g.translate(cx, cy); g.rotate(-.05); g.fillStyle = INK; for (let y = -bh * .62, row = u * .062; y < bh * .62; y += row) { let x = -bw * .46; while (x < bw * .44) { const w = Math.min(u * (.06 + rnd() * .24), bw * .46 - x); g.globalAlpha = rnd() < .3 ? .85 : .13; if (rnd() < .86) g.fillRect(x, y, w, row * .52); x += w + u * .02; } } g.restore();
  g.save(); g.translate(cx, cy); g.rotate((rnd() - .5) * .3 + (left ? -.12 : .12)); g.fillStyle = tone; g.fillRect(-bw * .34, -bh * .4, bw * .68, bh * .8); g.restore();
  if (s.thing) {
    const im = await open(s.thing), k = Math.min((tall ? bw : W * .6) / im.width, bh / im.height), w = im.width * k, h = im.height * k, x = cx - w / 2, y = cy - h / 2;
    g.filter = `brightness(0) opacity(.3) blur(${u * .006}px)`; g.drawImage(im, x + u * .02, y + u * .028, w, h); g.filter = 'grayscale(1) contrast(1.25) brightness(1.12)'; g.imageSmoothingQuality = 'high'; g.drawImage(im, x, y, w, h); g.filter = 'none';
  } else { // предмет не вирізався: друкована фотографія
    const w = bw * .92, h = Math.min(bh * .8, w * .74), e = u * .022; g.save(); g.translate(cx, cy); g.rotate(left ? .045 : -.045); g.shadowColor = '#0008'; g.shadowBlur = u * .04; g.shadowOffsetY = u * .015; g.fillStyle = '#fbf8f1'; g.fillRect(-w / 2 - e, -h / 2 - e, w + e * 2, h + e * 2); g.shadowColor = 'transparent';
    const c = document.createElement('canvas'); c.width = w; c.height = h; put(c.getContext('2d'), all[0].im, 0, 0, w, h, s.x, s.y, s.zoom || 1); g.filter = 'grayscale(1) contrast(1.2)'; g.drawImage(c, -w / 2, -h / 2); g.restore();
  }
  write(g, s, tall ? { x: W * .06, y: H * .1, w: W * .88, h: H * .28, a: .5 } : { x: W * (left ? .035 : .59), y: H * (s.tag ? .17 : .08), w: W * .375, h: H * (s.tag ? .75 : .84) }, u * .36, INK, INK, PAPER);
}
// рваний край: ламана з дрібними зубцями
function edge(rnd, n, big) { const out = []; let v = 0; for (let i = 0; i <= n; i++) { v = v * .8 + (rnd() - .5) * big; out.push(v + (rnd() - .5) * big * .35); } return out; }
function torn(s, g, W, H, all, rnd) {
  const u = Math.min(W, H), tall = H > W, tone = TONE[s.color], n = 90, words = s.text.trim(), top = words ? H * (tall ? .68 : .7) : H * 1.1, second = all[1], cut = edge(rnd, n, u * .03), lean = u * .14 * (rnd() < .5 ? -1 : 1), at = i => W / 2 + lean * (.5 - i / n) + cut[i], side = off => { g.beginPath(); g.moveTo(W, 0); for (let i = 0; i <= n; i++) g.lineTo(at(i) + off * (1 + cut[(i * 7) % n] / u * 14), H * i / n); g.lineTo(W, H); g.closePath(); };
  if (!second) photo(g, false, c => put(c, all[0].im, 0, 0, W, top + u * .06, s.x, s.y, s.zoom || 1));
  else { // кольорове зліва, чорно-біле справа, між ними біла кромка паперу
    photo(g, false, c => put(c, all[0].im, 0, 0, W * .6, top + u * .06, s.x, s.y, s.zoom || 1)); g.save(); g.shadowColor = '#000c'; g.shadowBlur = u * .035; g.fillStyle = '#f6f1e6'; side(-u * .02); g.fill(); g.restore();
    g.save(); side(0); g.clip(); photo(g, true, c => put(c, second.im, W * .4, 0, W * .6, top + u * .06, second.x, second.y, second.zoom || 1)); g.restore();
  }
  if (!words) return; const low = edge(rnd, n, u * .022), strip = off => { g.beginPath(); g.moveTo(0, H); for (let i = 0; i <= n; i++) g.lineTo(W * i / n, top + low[i] + off * (1 + low[(i * 5) % n] / u * 14)); g.lineTo(W, H); g.closePath(); };
  g.save(); g.shadowColor = '#000c'; g.shadowBlur = u * .04; g.fillStyle = '#f6f1e6'; strip(-u * .018); g.fill(); g.restore(); g.fillStyle = tone; strip(0); g.fill();
  write(g, s, { x: W * .035, y: top + u * .035, w: W * (tall ? .93 : .83), h: (tall ? H * .22 : H - top - u * .05), v: .5 }, u * .3, INK, INK, tone);
}
function slit(s, g, W, H, all, rnd) {
  const u = Math.min(W, H), tall = H > W, tone = TONE[s.color], high = rnd() < .5 || tall, h = H * (tall ? .34 : .43), y = high ? H * (tall ? .16 : .09) : H * .48, lean = u * .035 * (rnd() < .5 ? -1 : 1), hole = () => { g.beginPath(); g.moveTo(0, y + lean); g.lineTo(W, y - lean); g.lineTo(W, y + h - lean * .4); g.lineTo(0, y + h + lean * .4); g.closePath(); };
  g.fillStyle = tone; g.fillRect(0, 0, W, H); grain(g, W, H, rnd, .05); g.save(); hole(); g.clip(); photo(g, true, c => put(c, all[0].im, 0, y - u * .04, W, h + u * .08, s.x, s.y, s.zoom || 1));
  g.shadowColor = '#000'; g.shadowBlur = u * .06; g.shadowOffsetY = u * .02; g.lineWidth = u * .02; g.strokeStyle = INK; hole(); g.stroke(); g.restore(); // тінь усередині: поверхня товста
  write(g, s, high ? { x: W * .035, y: y + h + u * .03, w: W * (tall ? .93 : .82), h: tall ? H * .3 : H - y - h - u * .05 } : { x: W * .035, y: H * .03, w: W * .93, h: y - H * .07 }, u * .42, INK, INK, tone);
}
window.cover = async s => {
  const W = s.width, H = s.height, tall = H > W, cv = document.createElement('canvas'), g = cv.getContext('2d'); cv.width = W; cv.height = H;
  const crowd = s.people?.length, im = await open(s.src); await document.fonts.load('100px Head', s.text + ' ' + (s.tag || '') + ' AБ');
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v)), left = s.side !== 'right', words = s.text.trim().split(/\s+/).filter(Boolean);
  if (s.look && s.look !== 'big') {
    await document.fonts.load('100px Head', s.band + (s.brand || '') + s.lang + 'ÄÖÜабвЯ'); const all = [{ im, x: s.x, y: s.y, zoom: s.zoom }]; for (const m of s.more || []) all.push({ ...m, im: await open(m.src) });
    await ({ issue, plates, clean, paper, torn, slit })[s.look](s, g, W, H, all, dice(1 + (s.seed || 0) * 7919)); if (s.tag && s.look === 'paper') stamp(g, s.tag, s.side === 'right' ? W * .965 : W * .035, H * .045, Math.min(W, H) * .06, s.side === 'right'); if (s.tag && s.look === 'torn') stamp(g, s.tag, W * .035, H * .045, Math.min(W, H) * .06); if (s.tag && s.look === 'plates') stamp(g, s.tag, all[1] && s.x >= .5 ? W * .965 : W * .035, H * .045, Math.min(W, H) * .06, !!(all[1] && s.x >= .5)); return cv.toDataURL('image/jpeg', .93);
  }
  if (crowd) await people(s, g, W, H);
  // предмет стає навпроти тексту; якщо для цього бракує картинки, її трохи збільшено
  const tx = !words.length ? W / 2 : tall ? W / 2 : W * (left ? .67 : .33), ty = tall && words.length ? H * .6 : H * .5, base = Math.max(W / im.width, H / im.height), fx = clamp(s.x, .05, .95), fy = clamp(s.y, .05, .95);
  const need = Math.max(tx / (fx * im.width), (W - tx) / ((1 - fx) * im.width)), k = Math.max(base * clamp(s.zoom || 1, 1, 2.2), Math.min(need, base * 1.6));
  const w = im.width * k, h = im.height * k, x = clamp(tx - fx * w, W - w, 0), y = clamp(ty - fy * h, H - h, 0);
  if (!crowd) { g.imageSmoothingQuality = 'high'; g.filter = 'contrast(1.14) saturate(1.28) brightness(1.08)'; g.drawImage(im, x, y, w, h); g.filter = 'none';
  // предмет світліший за краї, тому око йде до нього
  const px = x + fx * w, py = y + fy * h, D = Math.hypot(W, H);
  var q = g.createRadialGradient(px, py, 0, px, py, D * .3); q.addColorStop(0, 'rgba(255,244,220,.2)'); q.addColorStop(1, 'rgba(255,244,220,0)'); g.globalCompositeOperation = 'soft-light'; g.fillStyle = q; g.fillRect(0, 0, W, H); g.globalCompositeOperation = 'source-over';
  q = g.createRadialGradient(px, py, D * .22, px, py, D * .75); q.addColorStop(0, 'rgba(0,0,0,0)'); q.addColorStop(1, 'rgba(0,0,0,.6)'); g.fillStyle = q; g.fillRect(0, 0, W, H); }
  if (!crowd && s.mark && s.mark !== 'none') {
    const mx = x + clamp(s.mx, 0, 1) * w, my = y + clamp(s.my, 0, 1) * h, R = Math.min(W, H) * clamp(s.size || .16, .08, .3), pen = Math.min(W, H) * .017;
    if (mx > 0 && mx < W && my > 0 && my < H) {
      g.save(); g.lineCap = g.lineJoin = 'round'; g.shadowColor = '#000c'; g.shadowBlur = pen * 1.5; g.strokeStyle = g.fillStyle = '#ff2d1f';
      if (s.mark === 'circle') { g.lineWidth = pen; g.beginPath(); g.ellipse(mx, my, R * 1.12, R, -.12, 0, 7); g.stroke(); }
      else { // стрілка йде з боку тексту й зупиняється біля деталі
        const from = left ? -1 : 1, a = Math.atan2(R * .9, -from * R * 1.9), ex = mx + from * R * .18, ey = my - R * .1, bx = ex + from * R * 1.9, by = ey - R * .9, n = pen * 3.2;
        g.lineWidth = pen * 1.7; g.beginPath(); g.moveTo(bx, by); g.lineTo(ex - Math.cos(a) * n, ey - Math.sin(a) * n); g.stroke();
        g.translate(ex, ey); g.rotate(a); g.beginPath(); g.moveTo(0, 0); g.lineTo(-n * 1.7, -n); g.lineTo(-n * 1.7, n); g.closePath(); g.fill();
      }
      g.restore();
    }
  }
  if (crowd > 1 && words.length) { // двоє людей: слова одним рядком під ними
    const big = words.map(v => v.toUpperCase()), hot = new Set((s.accent || '').split(/\s+/).map(norm).filter(Boolean)); g.font = '100px Head'; const size = Math.min(W * .93 / g.measureText(big.join(' ')).width * 100, H * (tall ? .12 : .235)), h = size * 1.2, y = H - h; let x = (W - g.measureText(big.join(' ')).width * size / 100) / 2;
    q = g.createLinearGradient(0, y - H * .14, 0, y + h * .3); q.addColorStop(0, 'rgba(4,10,26,0)'); q.addColorStop(1, 'rgba(4,10,26,.94)'); g.fillStyle = q; g.fillRect(0, y - H * .14, W, H); g.font = `${size}px Head`; g.lineJoin = 'round'; g.lineWidth = size * .1; g.strokeStyle = '#000';
    big.forEach((v, i) => { g.strokeText(v, x, y + size * 1.0); g.fillStyle = hot.has(norm(words[i])) ? COLORS[s.color] || COLORS.yellow : '#fff'; g.fillText(v, x, y + size * 1.0); x += g.measureText(v + ' ').width; });
  } else if (words.length) {
    const box = tall ? { w: W * .86, h: H * .26 } : { w: W * .47, h: H * .8 }, big = words.map(v => v.toUpperCase());
    q = tall ? g.createLinearGradient(0, 0, 0, H * .5) : g.createLinearGradient(left ? 0 : W, 0, left ? W * .62 : W * .38, 0); q.addColorStop(0, 'rgba(0,0,0,.82)'); q.addColorStop(.55, 'rgba(0,0,0,.5)'); q.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = q; g.fillRect(0, 0, W, H);
    // з усіх способів поділити слова на рядки береться той, де літери найбільші
    g.font = '100px Head'; const gap = 1.13; let best = null;
    for (let m = 0; m < 1 << Math.max(0, big.length - 1); m++) {
      const rows = [[0]]; for (let i = 1; i < big.length; i++) m >> (i - 1) & 1 ? rows.push([i]) : rows.at(-1).push(i);
      const wide = Math.max(...rows.map(r => g.measureText(r.map(i => big[i]).join(' ')).width)), size = Math.min(box.w / wide * 100, box.h / (rows.length * gap), H * (tall ? .13 : .3));
      if (!best || size > best.size) best = { rows, size };
    }
    const { rows, size } = best, hot = new Set((s.accent || '').split(/\s+/).map(norm).filter(Boolean)), full = rows.length * size * gap;
    g.font = `${size}px Head`; g.textBaseline = 'alphabetic'; g.lineJoin = 'round';
    let ly = (tall ? H * .1 : (H - full) / 2) + size * .98;
    for (const r of rows) {
      const wide = g.measureText(r.map(i => big[i]).join(' ')).width; let lx = tall ? (W - wide) / 2 : left ? W * .045 : W * .955 - wide;
      for (const i of r) {
        g.lineWidth = size * .11; g.strokeStyle = '#000'; g.shadowColor = '#000d'; g.shadowBlur = size * .16; g.shadowOffsetY = size * .04; g.strokeText(big[i], lx, ly); g.shadowColor = 'transparent';
        g.fillStyle = hot.has(norm(words[i])) ? COLORS[s.color] || COLORS.yellow : '#fff'; g.fillText(big[i], lx, ly); lx += g.measureText(big[i] + ' ').width;
      }
      ly += size * gap;
    }
  }
  if (s.tag) stamp(g, s.tag, crowd > 1 || left ? W * .035 : W * .965, H * .045, H * (tall ? .03 : .06), !(crowd > 1 || left));
  return cv.toDataURL('image/jpeg', .93);
};
window.boot = true;
