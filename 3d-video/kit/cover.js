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
window.cover = async s => {
  const W = s.width, H = s.height, tall = H > W, cv = document.createElement('canvas'), g = cv.getContext('2d'); cv.width = W; cv.height = H;
  const crowd = s.people?.length, im = await open(s.src); await document.fonts.load('100px Head', s.text + ' ' + (s.tag || '') + ' AБ');
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v)), left = s.side !== 'right', words = s.text.trim().split(/\s+/).filter(Boolean);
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
