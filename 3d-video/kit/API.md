# 3D scene kit

You write ONE JavaScript module. It builds a single 3D world once, then a list of shots shows it from different sides.
One shot belongs to one narration line, in order. The engine handles lighting, camera distance, titles, captions, sound and rendering.

```js
export default function create(K) {
  // build the world here, once
  return { look: 'studio', parts, vars, apply(v, t, p, i) {}, shots };
}
```

- `parts`: named objects (`{ car, spring }`). Shots refer to these names. Name every object a shot needs to frame, label, glow or hide.
- `vars`: start values of everything that moves, e.g. `{ y: 0, taut: 1 }`. Numbers only.
- `apply(v, t, p, i)`: called for every frame. Pose the world from `v` (current values), `t` (seconds, for looping motion), `p` (0..1 inside the shot), `i` (shot index).
  Every transform, scale and visibility is reset to its built value before each call, so assign absolute values and never accumulate (`o.rotation.z = v.turn`, not `+=`).
  Frames are rendered in random order: no state between calls, no Math.random, no Date. Use `K.rnd(a,b)` only while building.
- Do not create cameras, renderers, lights (except `K.lamp`), DOM elements or network requests. No imports; three.js is `K.T`.

## Shot

```js
{ view: { on: ['spring','pawlL'], dir: [.3,.2,1], fill: .8, fov: 32, shift: [0,0,0] },  // required
  to:   { on: ['car'], dir: [1,.4,1] },   // optional: the camera travels from view to here (missing fields come from view)
  glide: true,                            // optional: start from where the previous shot ended instead of cutting
  start: { y: 2 },                        // optional: instant jump of vars at the start of this shot
  set:   { taut: [0, .3, .5], y: 4 },     // vars change to a value: [value, from p, until p]; plain number = [value, .15, .85]
  look: 'night',                          // optional override: studio | night | day | paper | warm
  glow: ['spring'], glowAt: .2,           // key part turns orange
  ghost: ['wall'],                        // becomes a faint x-ray shell; use it to show what is inside
  hide: ['roof'],                         // removed for this shot
  title: 'THE SPRING', sub: 'steel, bent',// short words on screen in the narration language
  labels: [{ part: 'spring', text: 'Leaf spring', at: .35, side: 'right', until: .9 }],
  big: '1854', bigAt: .4,                 // one huge number or word, rarely
  alarm: .5,                              // red flash at p = .5
  sound: [{ kind: 'thunk', at: .5 }] }    // thunk click ratchet slide whoosh spring hum steam splash alarm chime boom
```

- `view.on`: the camera fits the bounding box of these parts, so it can never miss them. `[]` = everything except ground/walls/particles.
- `view.dir`: from the subject towards the camera. +Z is the front, +X right, +Y up. `[0,.1,1]` is a straight front view, `[1,.6,1]` three-quarter from above.
- `fill`: how much of the frame the parts take: .75 normal, .5 wide with surroundings, 1.1+ tight close-up.
- Var values persist into the following shots until changed.

## Building blocks

Every maker takes the parent first (`K.root` or a group) and returns a three.js object. `pos` is `[x,y,z]` of the centre. `rot` is radians.

- `K.group(parent, pos, rot)`: use groups for pivots: put the group at the hinge and the geometry offset inside it.
- `K.box(p,[w,h,d],m,pos,{r,rot})`, `K.cyl(p,radius,length,m,pos,{axis:'x|y|z',top,open,sides,rot})`, `K.cone(p,r,h,m,pos,{axis})`,
  `K.sphere(p,r,m,pos,{scale:[x,y,z]})`, `K.torus(p,R,r,m,pos,{axis,arc})`: `axis` is the hole direction, `arc` a 0..1 share.
- `K.pipe(p,outerR,innerR,length,m,pos,{arc:.75,start:0,axis})`: hollow wall; `arc < 1` cuts it open. `K.lathe(p,[[radius,y],...],m,pos,{arc,start,axis})`: vases, domes, nozzles, bottles.
- `K.plate(p,[[x,y],...],depth,m,pos,{holes:[{x,y,r}|[[x,y],...]],rot})`: any flat outline extruded along Z. `K.disc(p,r,depth,m,pos,{holes:[{x,y,r}],axis})`.
- `K.gear(p,r,depth,m,pos,{teeth,holes,axis})`: spins around its axis. Meshing gears: distance = r1 + r2 - tooth (tooth = r*.14 unless given); equal tooth size; speed ratio = teeth ratio, opposite signs.
- `K.spring(p,r,length,m,pos,{coils})`: along +Y from pos; call `.setLength(L)` in apply.
- `K.rod(p,a,b,r,m)`: straight link, rope or cable; `.set(a,b)` in apply. `K.ribbon(p,points,r,m,{flat})`: bendable strip, hose or sagging rope; `.set(points)` in apply.
- `K.tube(p,points,r,m,{closed,straight})`: static pipe or cable. `K.flow(p,points,{count,size,color,speed})`: moving dots (current, heat, water, blood); `.set(t, amount 0..1)`.
- `K.particles(p,'smoke|steam|sparks|rain|snow|bubbles',pos,[w,h,d],{count,color})`: `.set(t, amount)`. `K.sea(p,[w,d],pos,{wave,color})`: `.set(t, k)`.
- `K.person(p,color,pos,{hat:'bowler|top|helmet',pose:'stand|handsup|point|reach|sit',scale,turn})`: plain mannequin 1.75 units tall at scale 1, feet at pos, faces +Z.
- `K.sign(p,text,{w,h,bg,color},pos,rot)`, `K.dial(p,r,pos,{from,to,step,minor,sweep,start})`: face towards +Z, 0 at the top, clockwise; add your own hand.
- `K.ground(material,y)`, `K.wall(material,z,y)`, `K.tree(p,pos,scale,'round|pine')`, `K.building(p,[w,h,d],pos,{m,floors,cols,lit})`, `K.arrow(p,a,b,m,r)`, `K.lamp(p,pos,{color,power,reach})`.
- `K.noBounds(o)`: ignore the object in automatic framing. `K.smooth(x,a,b)`, `K.mix(a,b,k)`, `K.clamp(x,a,b)`, `K.T` for anything else (custom geometry, `new K.T.Mesh(geometry, K.mat('steel'))`).

Materials: steel dark navy iron brass copper gold black white red green blue yellow orange rubber fabric skin ivory wood darkwood stone concrete brick
grass sand snow asphalt glass water fire light, or `'#hex'`, or `{color, metal, rough, opacity, glow}`.

## What makes it good

- One real, correct mechanism built from 25-80 pieces, readable at a glance. Get the geometry right first: parts touch, are supported, and move the way they do in reality.
- 1 unit = about 1 m for rooms and vehicles; scale small devices up to 2-6 units. Keep everything within about 60 units.
- **Understood at first sight.** One action per shot. The part that acts fills at least a third of the frame; for a huge object (ship, bridge, dam) build only the section that matters, cut open, instead of showing all of it from far away.
- Keep the viewer oriented: the same side of the object faces the camera through the explanation, and a new angle still shows something from the shot before. Exaggerate small bends, gaps and movements until they are obvious.
- Show the state before, the action, then hold the result for a moment. Forces and pressure are thick arrows or a visible push, never thin lines or abstract waves.
- Every shot shows what its line says, and something important moves in it. Cause before effect: start motion where the word is spoken.
- Vary the framing between cuts mainly by distance: whole object, the acting part up close, inside view, whole object again. Open sides, `ghost` or cut pipes for anything internal.
- Bright subject against a calm background. Orange belongs to the one part being explained. At most 2-3 labels per shot and a title in about half of the shots.
- For abstract ideas (psychology, economics) build a physical metaphor: people, doors, scales, paths, machines.
