// idea: anxiety is a smoke alarm that rings for toast
// Lines: 1 You hear your phone and your heart jumps. 2 Your brain keeps an alarm, and its job is to be early. 3 It cannot tell a fire from a slice of toast. 4 So it rings for both. 5 Nobody knows why some alarms never learn.
export default function create(K) {
  const { root, smooth, mix } = K;
  const home = K.group(root), nico = K.person(root, 'nico', [0, 0, 0]);
  K.prop(home, 'table', [1.9, 0, .1], { w: 1.8 }); const phone = K.prop(home, 'phone', [1.9, 1.06, .1], { scale: .55 }), heart = K.prop(root, 'heart', [0, .55, .62], { scale: .28 });
  // той самий сигнал тривоги повертається в кожному кадрі
  const alarm = K.group(root, [-2.3, 3.1, 0]); K.cyl(alarm, .7, .34, K.clay('#cfd6ee'), [0, 0, 0], { axis: 'z' }); const lamp = K.sphere(alarm, .3, K.clay('#a83a48'), [0, 0, .22]), waves = [.95, 1.25, 1.55].map(r => K.torus(alarm, r, .045, K.clay('#fff7ea'), [0, 0, .1]));
  const danger = K.group(root, [-2.3, 0, .1]), fire = K.prop(danger, 'fire', [0, .1, 0], { scale: 1.2 }), toast = K.group(danger, [0, .5, 0]); K.box(toast, [1, 1, .22], K.clay('#c98a4b'), [0, .3, 0], { r: .2 }); K.box(toast, [.8, .8, .24], K.clay('#f2cf94'), [0, .3, 0], { r: .14 });
  const ask = K.prop(root, 'question', [2.1, .2, 0]);
  return {
    look: 'blue',
    parts: { nico, face: nico.hero.head, home, phone, heart, alarm, danger, ask },
    vars: { fear: 0, ring: 0, buzz: 0, toast: 0, calm: 0, ask: 0 },
    apply(v, t, p, i) {
      home.visible = i === 0; heart.visible = i === 0; danger.visible = i === 2 || i === 3; alarm.visible = i > 0; ask.visible = v.ask > .01; ask.scale.setScalar(Math.max(.01, v.ask));
      nico.feel(v.calm > .5 ? 'thinking' : 'scared', v.calm > .5 ? v.calm : v.fear, { look: i === 0 ? [v.buzz, -.2] : [-.8, .5], turn: i === 0 ? .35 * v.buzz : -.35 });
      phone.rotation.z = Math.sin(t * 60) * .05 * v.buzz; phone.position.y = 1.06 + Math.abs(Math.sin(t * 30)) * .05 * v.buzz;
      heart.position.z = .62 + .45 * v.fear; heart.scale.setScalar(.28 + .12 * v.fear * Math.abs(Math.sin(t * 9)));
      alarm.rotation.z = Math.sin(t * 40) * .09 * v.ring; K.tint(lamp, '#ff2f3a', v.ring * (Math.sin(t * 14) > 0 ? 1 : .35));
      waves.forEach((w, n) => { w.visible = v.ring > .1; w.scale.setScalar(1 + .12 * Math.sin(t * 12 - n)); });
      fire.visible = v.toast < .5; toast.visible = !fire.visible; toast.scale.setScalar(smooth(v.toast, .5, .9) + .01); fire.scale.y = 1.2 + .15 * Math.sin(t * 11);
      nico.position.x = mix(0, .5, i ? 1 : 0);
    },
    shots: [
      { view: { on: ['nico', 'home'], dir: [.1, .12, 1], fill: .95 }, to: { on: ['face', 'heart'], fill: 1.05 }, set: { buzz: [1, .1, .15], fear: [1, .4, .6] }, plate: '¡BZZZ!', plateAt: .12, plateColor: 'red', sound: [{ kind: 'alarm', at: .1 }, { kind: 'heart', at: .5 }] },
      { view: { on: ['alarm', 'nico'], dir: [.1, .05, 1], fill: 1.1 }, start: { fear: 0, ring: 0, buzz: 0 }, set: { ring: [1, .55, .62], fear: [.8, .6, .7] }, title: 'TU ALARMA', look: 'violet', sound: [{ kind: 'pop', at: .06 }, { kind: 'alarm', at: .55 }] },
      { view: { on: ['danger', 'alarm', 'nico'], dir: [0, .1, 1], fill: .95 }, start: { ring: 0, fear: 0, toast: 0 }, set: { toast: [1, .5, .65] }, look: 'violet', plate: '¿FUEGO O TOSTADA?', plateAt: .6, sound: [{ kind: 'pop', at: .58 }] },
      { view: { on: ['danger', 'alarm', 'nico'], dir: [-.2, .1, 1], fill: 1 }, start: { ring: 0, fear: 0 }, set: { ring: [1, .1, .2], fear: [1, .2, .35] }, look: 'coral', plate: 'SUENA IGUAL', plateColor: 'red', sound: [{ kind: 'alarm', at: .12 }] },
      { view: { on: ['nico', 'ask', 'alarm'], dir: [0, .06, 1], fill: .92 }, start: { ring: 0, fear: 0 }, set: { calm: [1, 0, .15], ask: [1, .15, .3] }, look: 'coral', plate: 'NADIE LO SABE', plateAt: .5, sound: [{ kind: 'chime', at: .2 }] },
    ],
  };
}
