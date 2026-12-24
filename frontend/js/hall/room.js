/* The building around the seats. Its shape and light come from models/hall-<rows>x<seats>.glb (made by tools/hall);
   an unusual size borrows the nearest hall, stretched to fit, with its own steps. */
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { light, painted } from './materials.js';

export const loadModel = url => new GLTFLoader().loadAsync(url);
const SIZES = [[10, 12], [8, 10], [12, 16]];                        // the halls that have been built and lit

/** Adds light and leaves the canvas's alpha alone, so the trailer behind the screen is never covered. */
const GLOW = { blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor, blendSrcAlpha: THREE.ZeroFactor, blendDstAlpha: THREE.OneFactor };

export class Room {
  constructor(hall, mats) {
    const r = hall.room; Object.assign(this, { hall, r, mats, W: r.width, D: hall.depth, top: hall.top, group: new THREE.Group(), lamps: [] }); hall.scene.add(this.group);
  }
  static nearest(r) { return SIZES.reduce((a, b) => Math.hypot(b[0] - r.rows, b[1] - r.seats_per_row) < Math.hypot(a[0] - r.rows, a[1] - r.seats_per_row) ? b : a); }

  async build() {
    const { r, mats, group } = this, size = Room.nearest(r), exact = size[0] === r.rows && size[1] === r.seats_per_row, { scene } = await loadModel(`models/hall-${size.join('x')}.glb`);
    const box = new THREE.Box3().setFromObject(scene.getObjectByName('floor_carpet') || scene), fit = exact ? [1, 1, 1] : [this.W / (box.max.x - box.min.x), 1, this.D / box.max.z];
    for (const m of [...scene.children]) {
      const kind = m.material?.name; if (!kind || kind === 'film' || m.name.startsWith('floor') && !exact) continue;
      m.material = kind === 'steel' ? mats.roomsteel : mats[kind]; m.scale.set(...fit); group.add(m);
    }
    if (!exact) { group.scale.y = this.top / box.max.y > 0 ? this.top / Math.max(...group.children.map(m => { m.geometry.computeBoundingBox(); return m.geometry.boundingBox.max.y; })) : 1; this.steps(); }
    for (const [kind, dim] of [['cove', .93], ['spot', 1], ['step', 0], ['exit', 0], ['booth', 0]]) this.lamps.push({ material: mats[kind], colour: mats[kind].color.clone(), dim });
    this.screen(); this.signs(); this.letters(); this.projector();
  }
  steps() {                                                         // plain steps for a hall that has not been lit in Blender
    const { r, W, D, mats } = this, front = r.first_row_z - r.row_pitch / 2, list = [[0, front, 0]];
    for (let i = 0; i < r.rows; i++) list.push([front + i * r.row_pitch, i === r.rows - 1 ? D : front + (i + 1) * r.row_pitch, i * r.row_rise]);
    const g = mergeGeometries(list.map(([a, b, y]) => new THREE.BoxGeometry(W, y + .2, b - a).translate(0, y / 2 - .1, (a + b) / 2))), p = g.attributes.position, l = new Float32Array(p.count * 4), uv = g.attributes.uv;
    for (let i = 0; i < p.count; i++) { l.set([.42, .36, .29, .2], i * 4); uv.setXY(i, p.getX(i) * .9, (p.getZ(i) + p.getY(i)) * .9); }
    const m = new THREE.Mesh(g.setAttribute('_light', new THREE.BufferAttribute(l, 4)), mats.carpet); m.scale.y = 1 / this.group.scale.y; this.group.add(m);
  }

  screen() {
    const { r } = this, sw = r.screen_width, sh = r.screen_height, y = r.screen_y; this.picture = new THREE.MeshBasicMaterial({ color: 0x0a0d10 });
    this.hall.scene.add(new THREE.Mesh(new THREE.PlaneGeometry(sw, sh).translate(0, y, .16), this.picture));
    // Light spilling off the bright picture into the dark around it
    const halo = new THREE.Mesh(new THREE.PlaneGeometry(sw * 1.7, sh * 2.1).translate(0, y, .24), new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, ...GLOW, uniforms: { picture: light.picture, crop: light.crop, glow: light.glow, extent: { value: new THREE.Vector2(sw / 2, sh / 2) }, mid: { value: y } },
      vertexShader: 'varying vec2 p; void main() { p = position.xy; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }',
      fragmentShader: `uniform sampler2D picture; uniform vec4 crop; uniform vec2 extent; uniform float glow, mid; varying vec2 p;
        void main() { vec2 q = p - vec2(0., mid); float d = length(max(abs(q) - extent, 0.));
          gl_FragColor = vec4(textureLod(picture, clamp(q / extent * .5 + .5, .04, .96) * crop.xy + crop.zw, 5.).rgb * glow * .05 * exp(-d * 1.7) * step(.0001, d), 0.); }`,
    })); this.hall.scene.add(halo);
  }
  signs() {
    const { r, W, D } = this, last = (r.rows - 1) * r.row_rise, door = W / 2 - 2.2, sign = painted(256, 86, (g, w, h) => {
      g.fillStyle = '#0a7a43'; g.fillRect(0, 0, w, h); g.fillStyle = g.strokeStyle = '#eafff3'; g.font = '750 56px Anek, Arial'; g.textAlign = 'center'; g.fillText('EXIT', 154, 63);
      g.lineWidth = 9; g.lineCap = g.lineJoin = 'round'; g.beginPath(); g.moveTo(64, 43); g.lineTo(24, 43); g.moveTo(40, 27); g.lineTo(24, 43); g.lineTo(40, 59); g.stroke();
    }), at = (ry, x, y, z) => new THREE.PlaneGeometry(.70, .23).rotateY(ry).translate(x, y, z);
    this.hall.scene.add(new THREE.Mesh(mergeGeometries([at(Math.PI / 2, -W / 2 + .082, 2.62, 2.31), at(-Math.PI / 2, W / 2 - .082, 2.62, 2.31), at(Math.PI, door + .82, last + 2.62, D - .125)]), new THREE.MeshBasicMaterial({ map: sign })));
  }
  letters() {                                                       // row letters woven into the aisle carpet
    const rows = [...new Map(this.hall.seats.map(s => [s.row, s])).values()], n = Math.ceil(Math.sqrt(rows.length)), flat = [];
    const atlas = painted(n * 96, n * 96, g => { g.font = '700 70px Anek, Arial'; g.textAlign = 'center'; g.fillStyle = '#e9b469'; rows.forEach((s, i) => g.fillText(s.label[0], (i % n + .5) * 96, (Math.floor(i / n) + .5) * 96 + 26)); });
    rows.forEach((s, i) => this.hall.aisleBands().forEach(([a, b]) => {
      const g = new THREE.PlaneGeometry(.3, .3).rotateX(-Math.PI / 2).translate((a + b) / 2, s.y + .008, s.z - .3), uv = g.attributes.uv;
      for (let k = 0; k < 4; k++) uv.setXY(k, (i % n + uv.getX(k)) / n, 1 - (Math.floor(i / n) + 1 - uv.getY(k)) / n); flat.push(g);
    }));
    this.hall.scene.add(new THREE.Mesh(mergeGeometries(flat), new THREE.MeshBasicMaterial({ map: atlas, transparent: true, opacity: .8, depthWrite: false })));
  }
  projector() {                                                     // the beam: soft sheets of lit dust from the booth to the screen
    const { r, D, top } = this, from = new THREE.Vector3(0, Math.min(top - 1.3, (r.rows - 1) * r.row_rise + 3.3), D - .22), w = r.screen_width / 2, h = r.screen_height / 2, pos = [];
    const points = [[-w, h], [w, h], [w, -h], [-w, -h]].map(([x, y]) => new THREE.Vector3(x, r.screen_y + y, .3)); for (let i = 0; i < 4; i++) pos.push(from, points[i], points[(i + 1) % 4]);
    const g = new THREE.BufferGeometry().setFromPoints(pos); g.computeVertexNormals();
    this.beam = new THREE.Mesh(g, new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, side: THREE.DoubleSide, ...GLOW, uniforms: { t: { value: 0 }, power: { value: 0 }, far: { value: D } },
      vertexShader: 'varying vec3 w; varying vec3 n; void main() { w = position; n = normal; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }',
      fragmentShader: `uniform float t, power, far; varying vec3 w, n;
        float h(vec3 p) { return fract(sin(dot(p, vec3(12.99, 78.23, 37.7))) * 43758.5); }
        float s(vec3 p) { vec3 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f); return mix(mix(mix(h(i), h(i + vec3(1, 0, 0)), f.x), mix(h(i + vec3(0, 1, 0)), h(i + vec3(1, 1, 0)), f.x), f.y), mix(mix(h(i + vec3(0, 0, 1)), h(i + vec3(1, 0, 1)), f.x), mix(h(i + vec3(0, 1, 1)), h(i + vec3(1, 1, 1)), f.x), f.y), f.z); }
        void main() { float smoke = s(w * vec3(1.1, 1.6, .7) + vec3(0., -t * .12, t * .2)) * .6 + s(w * 3.1 + vec3(t * .1)) * .4, face = abs(dot(normalize(n), normalize(w - cameraPosition)));
          gl_FragColor = vec4(vec3(.72, .84, 1.) * power * smoothstep(.0, .55, face) * (.25 + smoke) * pow(w.z / far, 1.6), 1.); }`,
    })); this.beam.frustumCulled = false; this.hall.scene.add(this.beam);
  }

  /** house: 1 = lights up, 0 = film running. */
  setHouse(house) {
    this.hall.chairs?.plates.material.color.setScalar(.12 + .7 * house);
    for (const l of this.lamps) l.material.color.copy(l.colour).multiplyScalar(1 - l.dim * (1 - house));
    this.beam.material.uniforms.power.value = (1 - house) * .06; light.house.value = .045 + .955 * house;
  }
  tick(t) { this.beam.visible = this.beam.material.uniforms.power.value > .002; this.beam.material.uniforms.t.value = t / 1000; }
}
