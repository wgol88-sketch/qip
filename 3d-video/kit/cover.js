// Обкладинка для YouTube: чистий кадр, предмет з одного боку, кілька великих слів з іншого.
const COLORS = { yellow: '#ffd60a', red: '#ff3b2f', orange: '#ff9500', cyan: '#3fe0ff' };
const norm = w => w.toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
window.cover = async s => {
  const W = s.width, H = s.height, tall = H > W, cv = document.createElement('canvas'), g = cv.getContext('2d'); cv.width = W; cv.height = H;
  const im = new Image(); im.src = s.src; await im.decode(); await document.fonts.load('100px Head', s.text + ' AБ');
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v)), left = s.side !== 'right', words = s.text.trim().split(/\s+/).filter(Boolean);
  // предмет стає навпроти тексту; якщо для цього бракує картинки, її трохи збільшено
  const tx = !words.length ? W / 2 : tall ? W / 2 : W * (left ? .67 : .33), ty = tall && words.length ? H * .6 : H * .5, base = Math.max(W / im.width, H / im.height), fx = clamp(s.x, .05, .95), fy = clamp(s.y, .05, .95);
  const need = Math.max(tx / (fx * im.width), (W - tx) / ((1 - fx) * im.width)), k = Math.max(base * clamp(s.zoom || 1, 1, 2.2), Math.min(need, base * 1.6));
  const w = im.width * k, h = im.height * k, x = clamp(tx - fx * w, W - w, 0), y = clamp(ty - fy * h, H - h, 0);
  g.imageSmoothingQuality = 'high'; g.filter = 'contrast(1.14) saturate(1.28) brightness(1.08)'; g.drawImage(im, x, y, w, h); g.filter = 'none';
  // предмет світліший за краї, тому око йде до нього
  const px = x + fx * w, py = y + fy * h, D = Math.hypot(W, H);
  let q = g.createRadialGradient(px, py, 0, px, py, D * .3); q.addColorStop(0, 'rgba(255,244,220,.2)'); q.addColorStop(1, 'rgba(255,244,220,0)'); g.globalCompositeOperation = 'soft-light'; g.fillStyle = q; g.fillRect(0, 0, W, H); g.globalCompositeOperation = 'source-over';
  q = g.createRadialGradient(px, py, D * .22, px, py, D * .75); q.addColorStop(0, 'rgba(0,0,0,0)'); q.addColorStop(1, 'rgba(0,0,0,.6)'); g.fillStyle = q; g.fillRect(0, 0, W, H);
  if (s.mark && s.mark !== 'none') {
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
  if (words.length) {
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
  return cv.toDataURL('image/jpeg', .93);
};
window.boot = true;
