# 3D scene kit

You write ONE JavaScript module. It builds a single small stage once, then a list of shots shows it. One shot belongs to one narration line, in order.
The engine handles lighting, the coloured room, camera distance, on-screen words, sound and rendering.

```js
// idea: worry is a radio nobody switched on        <- first line: the visual metaphor of this scene in up to 12 words
export default function create(K) {
  // build people and props here, once
  return { look: 'coral', parts, vars, apply(v, t, p, i) {}, shots };
}
```

- `parts`: named objects the shots refer to. `vars`: numbers that shots animate.
- `apply(v, t, p, i)`: called for every frame. Pose everything from `v` (current values), `t` (seconds, for looping motion), `p` (0..1 inside the shot), `i` (shot index).
  Transforms, scale and visibility are reset to their built values before each call: assign absolute values, never accumulate.
  Frames are rendered in random order: no state between calls, no Math.random, no Date. Use `K.rnd(a,b)` only while building.
- The room (floor at y = 0 and a back wall at z = -4, coloured by `look`) already exists. Do not build floors, walls or skies. `wall: -8` in the returned object moves the wall back, `room: false` removes it.
- Do not create cameras, renderers, lights (except `K.lamp`), DOM elements or network requests. No imports; three.js is `K.T`.

## People: the heart of every scene

`const nico = K.person(K.root, 'nico', [x, 0, z], { turn, scale })` builds a clay person about 2.6 units tall, feet at pos, facing +Z (the camera). `turn` in radians, positive = towards +X.
Nico (purple curls, yellow jumper) is the channel's hero and stands for the viewer: he appears in every scene. Others: ana, leo, marta, omar, lucia, pau, doctor, scientist, cat, lion.

In `apply` pose each person with one call: `nico.feel(mood, k, extra)`. `mood` fades in from calm with `k` 0..1.
Moods: calm happy laugh proud sad cry scared angry surprised thinking confused nervous tired sleep yawn shy love shout.
`extra` overrides anything: `{ look:[x,y] -1..1, turn: head turn, tilt, nod: + is down, lean: + is forward, brow -1..1.3, mad 0..1, smile -1..1, shut 0..1, round 0..1 (open round mouth), yawn 0..1, cry 0..1, wob 0..1 (trembling mouth),`
` handL:[x,y,z], handR:[x,y,z], walk: phase in radians, stride: 0..1, sit: 0..1 }`. Pass `k` as a var so the feeling changes when the word is spoken.
- Hands are points in body space: chest [±.2,.6,.5], hips [±.5,.28,.2], chin [.24,1.02,.52], stretched forward [±.3,.7,.8], up [±.6,1.35,.2]. Reach from the shoulder is .8.
- Walking: move `nico.position.x` with a var and pass `{ walk: nico.position.x * 5, stride: 1 }`; set `nico.rotation.y` to ±1.2 to walk sideways.
- Sitting: put the person at seat height minus .5 (`[x, .1, z]` for the chair and sofa) with `sit: 1`.
- `nico.hero.head` is a group for things worn or held to the head (centre of the head, radius .6), `nico.hero.body` for the body. The head may be named in `parts` for close-ups.
- Never put two people closer than 1.3 units.

## Props

`K.prop(parent, name, [x,y,z], { scale, turn, color, ... })`. Bottom at y = 0. Names: table chair sofa bed door window mirror phone clock heart brain battery thought speech scales cage stairs mask cloud weight box fire wall book mug plant question.
Moving parts: door`.leaf` (rotation.y -1.6 = open), phone`.screen` `.icon`, clock`.minute` `.hour` (rotation.z), battery`.set(0..1)`, scales`.tilt(-1..1)` `.left` `.right` (put things there), thought`.inside` and speech`.inside` (small things, scale .4), cloud`.rain(t, 0..1)` (hang it at y 3.6), box`.lid` (rotation.x -1.9 = open), wall`.bricks` (array), bed`.blanket`, weight takes `{text}`, mask takes `{sad:true}`.
`K.tint(object, '#hex', k)` in apply recolours an object by strength k. `K.clay('#hex')` is the house material: use it for everything you build yourself.

## Shot

```js
{ view: { on: ['nico','phone'], dir: [.1,.1,1], fill: .9, fov: 32, shift: [0,0,0] },  // required
  to:   { on: ['face'], fill: 1.05 },     // optional: the camera travels from view to here (missing fields come from view)
  glide: true,                            // optional: start from where the previous shot ended instead of cutting
  start: { y: 2 },                        // optional: instant jump of vars at the start of this shot
  set:   { fear: [1, .3, .5], y: 4 },     // vars change to a value: [value, from p, until p]; plain number = [value, .15, .85]
  look: 'violet',                         // optional: coral teal sea violet mustard pink green blue cream night dark
  title: 'TU ALARMA', titleAt: .06, titleUntil: .5,             // big white words at the top
  plate: 'SUENA IGUAL', plateAt: .5, plateColor: 'red',         // words on a plate at the bottom: ink red yellow white
  big: '?', bigAt: .2, bigUntil: .8,                            // one gigantic number or sign over the picture, rarely
  labels: [{ part: 'brain', text: 'Amígdala', at: .35, side: 'right', until: .9 }],
  glow: ['heart'], glowAt: .2, ghost: ['wall'], hide: ['bed'], alarm: .5,   // highlight, see-through, remove, red flash
  sound: [{ kind: 'pop', at: .5 }] }      // pop whoosh click thunk boom chime heart alarm spring slide splash hum ratchet
```

- `view.on`: the camera fits the bounding box of these parts. `view.dir`: from the subject towards the camera; stay near [0,.1,1], faces must be seen from the front. `fill`: .9 normal, .6 wide, 1.1 close.
- Var values persist into the following shots until changed.
- On-screen words: in the narration language, 1-4 words, taken from what is being said, shown when it is said. Use `title` or `plate` in about two shots out of three, never both saying the same.

## Building blocks

Every maker takes the parent first (`K.root` or a group) and returns a three.js object. `pos` is `[x,y,z]` of the centre. `rot` is radians.

- `K.group(parent, pos, rot)`: use groups for pivots: put the group at the hinge and the geometry offset inside it.
- `K.box(p,[w,h,d],m,pos,{r,rot})`, `K.cyl(p,radius,length,m,pos,{axis:'x|y|z',top,open,sides,rot})`, `K.cone(p,r,h,m,pos,{axis})`,
  `K.sphere(p,r,m,pos,{scale:[x,y,z]})`, `K.torus(p,R,r,m,pos,{axis,arc})`: `axis` is the hole direction, `arc` a 0..1 share.
- `K.pipe(p,outerR,innerR,length,m,pos,{arc:.75,start:0,axis})`: hollow wall; `arc < 1` cuts it open. `K.lathe(p,[[radius,y],...],m,pos,{arc,start,axis})`: vases, domes, nozzles, bottles.
- `K.plate(p,[[x,y],...],depth,m,pos,{holes:[{x,y,r}|[[x,y],...]],rot})`: any flat outline extruded along Z. `K.disc(p,r,depth,m,pos,{holes:[{x,y,r}],axis})`.
- `K.gear(p,r,depth,m,pos,{teeth,holes,axis})`: for metaphors with machines.
- `K.spring(p,r,length,m,pos,{coils})`: along +Y from pos; call `.setLength(L)` in apply.
- `K.rod(p,a,b,r,m)`: straight link, rope or cable; `.set(a,b)` in apply. `K.ribbon(p,points,r,m,{flat})`: bendable strip, hose or sagging rope; `.set(points)` in apply.
- `K.tube(p,points,r,m,{closed,straight})`: static pipe or cable. `K.flow(p,points,{count,size,color,speed})`: moving dots (current, heat, water, blood); `.set(t, amount 0..1)`.
- `K.particles(p,'smoke|steam|sparks|rain|snow|bubbles',pos,[w,h,d],{count,color})`: `.set(t, amount)`. `K.sea(p,[w,d],pos,{wave,color})`: `.set(t, k)`.
- `K.sign(p,text,{w,h,bg,color},pos,rot)`, `K.dial(p,r,pos,{from,to,step,minor,sweep,start})`: face towards +Z, 0 at the top, clockwise; add your own hand.
- `K.arrow(p,a,b,m,r)`, `K.lamp(p,pos,{color,power,reach})`, `K.building(p,[w,h,d],pos,{m,floors,cols,lit})`, `K.tree(p,pos,scale,'round|pine')`.
- `K.noBounds(o)`: ignore the object in automatic framing. `K.smooth(x,a,b)`, `K.mix(a,b,k)`, `K.clamp(x,a,b)`, `K.T` for anything else (custom geometry, `new K.T.Mesh(geometry, K.mat('steel'))`).

Materials: always `K.clay('#hex')` in the palette #ff7a5c #ffb52e #ffd54a #ff4f5e #ff8fa3 #e2568c #b98cf0 #5aa9e6 #19a7a0 #7bc8a4 #fff7ea #f1d9b5 #27304f, or `K.mat({color, glow, opacity})` for screens, light and glass.

## What makes it good

- **A feeling, seen.** Every scene turns an inner state into one physical thing: a battery over the head, a door that will not close, a cloud that follows, scales, a weight, a crowd of the same face. One metaphor per scene, developed from shot to shot.
- Understood with the sound off: first the person and the ordinary situation, then what happens to them, then the change in their face. Cause before effect. One action per shot.
- Faces matter most. Fill the frame with one to three people. In every shot somebody's expression or pose changes at the moment the word is spoken.
- Motion is never zero: people breathe by themselves, but add the action too. Snappy moves: 0.2-0.4 of a shot, then hold.
- Change `look` when the thought changes, not in every shot. Neighbouring shots differ in distance: whole figure, face, wide.
- Keep props beside or above people, never in front of faces. Leave the top fifth free when there is a `title`, the bottom fifth when there is a `plate`.
- Bodies touch the floor, seats and tables; nothing floats unless it is a symbol over the head.
- Gentle with hard subjects: no violence, blood, self-harm, nudity or ridicule of illness. Show pain through colour, weather, weight and distance.
