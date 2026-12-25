// Lines: 1 The rope is cut and the lift does not fall. 2 The rope keeps a flat spring bent. 3 Cut it, the spring straightens.
// 4 Its ends catch the teeth of the rails. 5 In 1854 Elisha Otis showed it above a crowd.
export default function create(K) {
  const { root, smooth, mix } = K, TOP = 9.4;
  K.ground('wood', 0); K.wall('#3a2c26', -7);
  const tower = K.group(root), railL = K.group(root), railR = K.group(root);
  for (const [g, s] of [[railL, -1], [railR, 1]]) {
    K.box(g, [.26, 9.4, .34], 'darkwood', [s * 1.83, 4.7, 0]);
    // saw teeth: flat on top, so a pawl can rest on them
    for (let y = .4; y < 9.2; y += .36) K.plate(g, [[0, 0], [-s * .2, .3], [0, .3]], .26, 'iron', [s * 1.7, y, 0], { bevel: .01 });
  }
  K.box(tower, [4.4, .3, .5], 'darkwood', [0, 9.55, 0]);
  const drum = K.group(tower, [0, TOP - .15, 0]); K.cyl(drum, .3, .3, 'iron', [0, 0, 0], { axis: 'z' }); for (let k = 0; k < 4; k++) K.box(drum, [.5, .07, .34], 'brass', [0, 0, 0], { rot: [0, 0, k * .785] });

  const car = K.group(root), floor = K.box(car, [2.7, .16, 2], 'wood', [0, .08, 0]);
  for (const x of [-1.25, 1.25]) for (const z of [-.85, .85]) K.box(car, [.12, 2.5, .12], 'darkwood', [x, 1.35, z]);
  K.box(car, [2.7, .16, .3], 'darkwood', [0, 2.62, 0]); K.box(car, [2.6, .1, .1], 'brass', [0, 1, -.85]);
  const otis = K.person(car, '#8fa1bd', [0, .16, 0], { hat: 'top' });
  const crate = K.box(car, [.6, .6, .6], 'wood', [.85, .46, -.4]);
  const spring = K.ribbon(car, [[-1.2, 0, 0], [0, .5, 0], [1.2, 0, 0]], .05, 'steel', { flat: 3 });
  const pawlL = K.group(car), pawlR = K.group(car);
  K.plate(pawlL, [[.1, -.1], [.1, .1], [-.2, .02], [-.2, -.1]], .3, 'brass'); K.plate(pawlR, [[-.1, -.1], [-.1, .1], [.2, .02], [.2, -.1]], .3, 'brass');
  const rope = K.rod(root, [0, 5, 0], [0, TOP, 0], .05, 'fabric'), stub = K.ribbon(root, [[0, 3, 0], [0, 3.4, 0], [0, 3.8, 0]], .05, 'fabric');
  const crowd = K.group(root); for (let k = 0; k < 16; k++) K.person(crowd, ['#6d7a90', '#7b6a5c', '#58667c'][k % 3], [(k % 8 - 3.5) * 1.15 + K.rnd(-.2, .2), 0, 4.4 + (k > 7 ? 1.3 : 0)], { hat: k % 2 ? 'bowler' : 'top', turn: Math.PI + K.rnd(-.3, .3) });

  return {
    look: 'warm',
    parts: { tower, railL, railR, car, floor, otis, crate, spring, pawlL, pawlR, rope, stub, crowd, drum },
    vars: { y: 4.2, cut: 0, bend: 1 },
    apply(v, t) {
      const a = mix(1.5, 1.24, v.bend), h = mix(.1, .52, v.bend), y = v.y + 2.86;
      car.position.y = v.y; spring.set([[-a, 0, 0], [-a * .5, h * .75, 0], [0, h, 0], [a * .5, h * .75, 0], [a, 0, 0]].map(q => [q[0], q[1] + 2.86, 0]));
      pawlL.position.set(-a, 2.86, 0); pawlR.position.set(a, 2.86, 0); drum.rotation.z = v.y * 2;
      rope.set([0, mix(y + h, TOP - 1, smooth(v.cut, 0, .4)), 0], [0, TOP - .3, 0]);
      stub.visible = v.cut > .02; const f = smooth(v.cut, .1, 1); stub.set([[0, y + h, 0], [.1 + f * .3, y + h + mix(1, .25, f), .1], [f * .9, y + h + mix(2, -.05, f), .25]]);
    },
    shots: [
      { view: { on: ['tower', 'railL', 'railR'], dir: [.35, .1, 1], fill: .9 }, to: { on: ['car'], dir: [.1, .12, 1] }, set: { cut: [1, .45, .7], bend: [0, .45, .55], y: [4.05, .45, .52] }, alarm: .45, title: 'NO ROPE', sub: 'and no fall', sound: [{ kind: 'spring', at: .45 }, { kind: 'thunk', at: .5 }] },
      { view: { on: ['spring', 'pawlL', 'pawlR'], dir: [-.5, .3, 1], fill: .85 }, start: { cut: 0, bend: 1, y: 2.4 }, set: { y: [4.2, 0, 1] }, glow: ['spring'], title: 'THE SPRING', labels: [{ part: 'spring', text: 'Bent by the rope', at: .4 }], sound: [{ kind: 'ratchet', at: .2 }] },
      { view: { on: ['spring', 'pawlL', 'pawlR'], dir: [.45, .15, 1], fill: .9 }, set: { cut: [1, .3, .6], bend: [0, .32, .42], y: [4.05, .32, .4] }, glow: ['spring'], glowAt: 0, sound: [{ kind: 'spring', at: .32 }] },
      { view: { on: ['pawlR'], dir: [-.5, .35, 1], fill: .35 }, start: { cut: 0, bend: 1, y: 4.2 }, set: { cut: [1, .2, .5], bend: [0, .22, .32], y: [4.05, .24, .34] }, glow: ['pawlR'], labels: [{ part: 'pawlR', text: 'Pawl', at: .35, side: 'left' }, { part: 'railR', text: 'Toothed rail', at: .5 }], sound: [{ kind: 'thunk', at: .32 }] },
      { view: { on: ['crowd', 'car'], dir: [.5, .12, 1], fill: .85 }, to: { on: ['car', 'tower'], dir: [-.2, .05, 1] }, big: '1854', bigAt: .2, sound: [{ kind: 'boom', at: .2 }] },
    ],
  };
}
