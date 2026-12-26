// Двигун: кожен кадр рахується незалежно, тому рендер іде паралельно.
import * as T from 'three';
import { RoomEnvironment } from './vendor/RoomEnvironment.js';
import { makeKit, reseed } from './kit.js';
import { makeHero } from './hero.js';

window.boot = async (url, tl) => {
  const W = tl.width, H = tl.height, U = H / 1080;
  await document.fonts.load('800 40px Inter', 'Añ¿');
  const r = new T.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
  r.setSize(W, H); r.shadowMap.enabled = true; r.shadowMap.type = T.PCFSoftShadowMap; r.toneMapping = T.NeutralToneMapping; r.toneMappingExposure = 1;
  const S = new T.Scene(), root = new T.Group(), cam = new T.PerspectiveCamera(30, W / H, .05, 300); S.add(root);
  S.environment = new T.PMREMGenerator(r).fromScene(new RoomEnvironment(), .04).texture; S.environmentIntensity = .42;
  const key = new T.DirectionalLight(0xfff0dc, 2.3), rim = new T.DirectionalLight(0xbcd4ff, 1.1), hemi = new T.HemisphereLight(0xffffff, 0xffd9b8, .5);
  key.castShadow = true; key.shadow.mapSize.set(2048, 2048); key.shadow.bias = -.0005; key.shadow.normalBias = .03; key.shadow.radius = 6; S.add(key, key.target, rim, rim.target, hemi);
  reseed(); const K = makeKit(root, { ground: null });
  const out = document.createElement('canvas'); out.width = W; out.height = H; const g = out.getContext('2d');
  const images = {}; const image = async src => images[src] || (images[src] = await new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => no(new Error('немає ' + src)); i.src = src; }));
  const film = (await import(url)).default({ K, T, S, root, hero: (p, o) => makeHero(K, p, o), g, W, H, U, image, tl });
  const at = t => { let i = 0; while (i + 1 < tl.lines.length && t >= tl.lines[i + 1].start) i++; const a = i ? tl.lines[i].start : 0, b = i + 1 < tl.lines.length ? tl.lines[i + 1].start : tl.duration; return { i, t: t - a, d: b - a, p: (t - a) / (b - a), T: t }; };
  window.renderAt = async (t, quality = .93) => {
    const q = at(t), s = film.shots[q.i]; g.setTransform(1, 0, 0, 1, 0, 0); g.globalAlpha = 1; g.filter = 'none';
    if (s.scene) {
      for (const n in film.sets) film.sets[n].visible = n === s.scene;
      const v = s.run(q); cam.position.set(...v.from); cam.fov = v.fov || 30; cam.updateProjectionMatrix(); cam.up.set(v.roll || 0, 1, 0); cam.lookAt(...v.at);
      const c = new T.Vector3(...v.at), R = v.reach || 5; key.target.position.copy(c); key.position.copy(c).add(new T.Vector3(-3.4, 6.5, 6)); rim.target.position.copy(c); rim.position.copy(c).add(new T.Vector3(5, 4, -5)); key.target.updateMatrixWorld(); rim.target.updateMatrixWorld();
      const k = key.shadow.camera; k.left = k.bottom = -R; k.right = k.top = R; k.near = .1; k.far = 26; k.updateProjectionMatrix();
      S.background = new T.Color(s.bg); r.render(S, cam); g.drawImage(r.domElement, 0, 0);
      const V = g.createRadialGradient(W / 2, H * .45, H * .5, W / 2, H / 2, H * 1.15); V.addColorStop(0, 'rgba(20,10,40,0)'); V.addColorStop(1, 'rgba(20,10,40,.3)'); g.fillStyle = V; g.fillRect(0, 0, W, H);
    }
    if (s.draw) await s.draw(q);
    const f = Math.max(0, (t - (tl.duration - .5)) / .45); if (f) { g.globalAlpha = Math.min(1, f); g.fillStyle = '#17122a'; g.fillRect(0, 0, W, H); g.globalAlpha = 1; }
    return out.toDataURL('image/jpeg', quality);
  };
};
