/* Surfaces. Colour and weave come from photographs (img/hall, CC0). Light comes from Blender: every point of the
   models carries the light that really reaches it, `_light`, as (house r, g, b, screen). See tools/hall. */
import * as THREE from 'three';

const loader = new THREE.TextureLoader();
function photo(name, { data = false, repeat = 1 } = {}) {
  const t = loader.load(`img/hall/${name}.webp`); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.setScalar(repeat); t.anisotropy = 8; if (!data) t.colorSpace = THREE.SRGBColorSpace; return t;
}
export function painted(w, h, draw) {
  const c = Object.assign(document.createElement('canvas'), { width: w, height: h }); draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c); t.anisotropy = 8; t.colorSpace = THREE.SRGBColorSpace; return t;
}

/** Shared by every surface: how bright the house lights are, and the picture that lights the room. */
export const light = {
  house: { value: 1 }, glow: { value: 0 }, picture: { value: null }, crop: { value: new THREE.Vector4(1, 1, 0, 0) }, screen: { value: new THREE.Vector4(5, 2.3, 3.6, .16) },
};
const VERTEX = `
attribute vec4 _light;
#ifdef CHAIR
  attribute vec4 _open; attribute vec3 seat;                         // seat: how far open, house light here, screen light here
#endif
varying vec4 vGot; varying vec3 vRoom;`;
const FRAGMENT = `
uniform sampler2D picture; uniform vec4 crop, screen; uniform float house, glow, nap, shine, haze, gain; varying vec4 vGot; varying vec3 vRoom;
vec3 film(vec2 q, float lod) { return textureLod(picture, clamp(q * .5 + .5, .02, .98) * crop.xy + crop.zw, lod).rgb; }`;
const LIGHT = `
{ vec3 flat_ = inverseTransformDirection(nonPerturbedNormal, viewMatrix), bump = inverseTransformDirection(normal, viewMatrix), eye = normalize(vRoom - cameraPosition), front = normalize(vec3(vRoom.x * .4, screen.z, screen.w) - vRoom);
  float facing = 1. - abs(dot(eye, bump)), above = (.45 + .55 * max(bump.y, 0.)) / (.45 + .55 * max(flat_.y, 0.)), ahead = (.25 + max(dot(bump, front), 0.)) / (.25 + max(dot(flat_, front), 0.));
  vec3 spill = film((vRoom.xy - vec2(0., screen.z)) / screen.xy * .35, 8.); spill = mix(vec3(dot(spill, vec3(.3, .6, .1))), spill, .45);   // far from the picture its colours blend
  vec3 got = vGot.rgb * house * above + spill * vGot.a * glow * ahead;
  totalEmissiveRadiance += diffuseColor.rgb * (1. - metalnessFactor) * got * gain * (1. + nap * facing * facing * facing);
  vec3 bounce = reflect(eye, bump);
  if (bounce.z < -.01) {                                            // the picture mirrored in leather, steel and the stage
    vec2 q = (vRoom.xy + bounce.xy * (screen.w - vRoom.z) / bounce.z - vec2(0., screen.z)) / screen.xy, soft = smoothstep(1. + haze * .16, 1. - haze * .16, abs(q));
    totalEmissiveRadiance += film(q, haze) * soft.x * soft.y * shine * (.05 + .95 * pow(facing, 4.)) * glow * smoothstep(0., .03, vGot.a);
  }
}`;
/** nap: how much cloth brightens at a glancing angle. shine and haze: strength and blur of the screen's reflection. */
export function lit(material, { gain = 1, nap = 0, shine = 0, haze = 5, chair = false } = {}) {
  if (chair) material.defines = { ...material.defines, CHAIR: 1 };
  material.dithering = true;                                        // no bands in the dark
  material.onBeforeCompile = s => {
    Object.assign(s.uniforms, light, { gain: { value: gain }, nap: { value: nap }, shine: { value: shine }, haze: { value: haze } });
    s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\n' + VERTEX).replace('#include <project_vertex>', `#include <project_vertex>
      vec4 inRoom = vec4(transformed, 1.); vGot = _light;
      #ifdef USE_INSTANCING
        inRoom = instanceMatrix * inRoom;
      #endif
      #ifdef CHAIR
        vGot = mix(_light, _open, seat.x);
      #endif
      vGot *= vGot * 14.; vGot.rgb = pow(vGot.rgb, vec3(1.35));      // deeper shade between the pools of light
      #ifdef CHAIR
        vGot *= vec4(seat.yyy, seat.z);
      #endif
      vRoom = (modelMatrix * inRoom).xyz;`);
    s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\n' + FRAGMENT).replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\n' + LIGHT);
  };
  material.customProgramCacheKey = () => 'lit';
  return material;
}

export function makeMaterials() {
  const v = n => new THREE.Vector2(n, n), std = (o, l) => lit(new THREE.MeshStandardMaterial(o), l);
  const pair = (name, repeat = 1) => ({ map: photo(name, { repeat }), normalMap: photo(name + '_n', { data: true, repeat }) });
  const lamp = colour => new THREE.MeshBasicMaterial({ color: colour });
  const velvet = pair('velvet', 1.4), leather = pair('leather', 1), chair = true;
  return {
    // Seats: the photograph gives the texture, the seat's status gives the dye.
    cloth: std({ ...velvet, normalScale: v(1.3), roughness: .9, envMapIntensity: .25 }, { gain: 1.9, nap: 1.5, chair }),
    hide: std({ ...leather, normalScale: v(1.6), roughness: .46 }, { gain: .75, nap: .25, shine: .22, haze: 5, chair }),
    armhide: std({ ...leather, normalScale: v(1.6), color: 0x2a2523, roughness: .5 }, { shine: .2, haze: 5, chair }),
    vinyl: std({ color: 0x1a1b1c, normalMap: leather.normalMap, normalScale: v(1.2), roughness: .42 }, { gain: 1.8, shine: .3, haze: 4.5, chair }),
    plastic: std({ color: 0x131516, roughness: .5 }, { gain: 1.8, shine: .2, haze: 5, chair }), steel: std({ color: 0xaeb2b3, roughness: .26, metalness: 1 }, { shine: .9, haze: 3, chair }),
    // The room
    carpet: std({ ...pair('carpet'), color: 0xc4bcc0, normalScale: v(1.4), roughness: 1, envMapIntensity: .1 }, { gain: .95 }),
    fabric: std({ ...pair('fabric'), color: 0xb3a596, normalScale: v(1), roughness: 1, envMapIntensity: .1 }, { gain: .6, nap: .4 }), fabric2: std({ ...pair('fabric'), color: 0x7d7470, normalScale: v(1), roughness: 1, envMapIntensity: .1 }, { gain: .6, nap: .4 }),
    oak: std({ ...pair('oak'), color: 0xd8c3b0, normalScale: v(.7), roughness: .55, envMapIntensity: .4 }, { gain: .85, shine: .1, haze: 5 }),
    raft: std({ color: 0x56504d, roughness: .95, envMapIntensity: .1 }), soffit: std({ color: 0x484542, roughness: 1, envMapIntensity: 0 }), black: std({ color: 0x0a0a0b, roughness: .95, envMapIntensity: .1 }),
    metal: std({ color: 0x191b1c, roughness: .4 }, { shine: .5, haze: 3.2 }), roomsteel: std({ color: 0xaeb2b3, roughness: .3, metalness: 1 }, { shine: .8, haze: 3 }),
    cove: lamp(0xffc68c), spot: lamp(0xfff0dc), step: lamp(0xff9c4a), exit: lamp(0x0d8f4c), booth: lamp(0x24303a),
  };
}
