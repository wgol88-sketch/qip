// Огляд спільної моделі: ззовні, у розрізі та за відсіками.
export default function create(K) {
  const h = K.hero(K.root), c = h.compartments, part = i => { const a = Math.floor(i * c.length / 4), b = Math.max(a + 1, Math.floor((i + 1) * c.length / 4)); return c.slice(a, b); };
  const seen = (on, dir, fill, open, more = {}) => ({ view: { on, dir, fill }, start: { open }, ...more });
  return { look: 'studio', parts: { ...h.parts, hero: h.group }, vars: { ...h.vars }, apply: (v, t) => h.apply(v, t), shots: [
    seen(['hero'], [0, .08, 1], .95, 0), seen(['hero'], [.8, .45, 1], .9, 0), seen([h.key], [.6, .3, 1], .6, 0), seen(['hero'], [0, .1, 1], .95, 1),
    ...[0, 1, 2, 3].map(i => seen(part(i), [.12, .15, 1], .95, 1))] };
}
