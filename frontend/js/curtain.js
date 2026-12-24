/* The hero's velvet curtain, in plain WebGL.
   Each film still is printed on a curtain. To change film, the pleats gather
   towards the wings and the next still is standing behind them. */
const VERTEX = 'attribute vec2 p; void main(){ gl_Position = vec4(p, 0., 1.); }';
const FRAGMENT = `
precision highp float;
uniform sampler2D front, back;
uniform vec4 frontFit, backFit;         // xy offset, zw scale: how each still covers the screen
uniform vec2 size, pointer;
uniform float open, time, velvet;       // velvet = 1: plain cloth instead of a still
const float PI = 3.14159265;

vec3 cloth(vec2 uv, float gather) {
  vec3 base = mix(vec3(.022, .150, .128), vec3(.050, .270, .225), .5 + .5 * sin(uv.x * 9. + uv.y * 2.));
  return mix(texture2D(front, frontFit.xy + uv * frontFit.zw).rgb, base, velvet);
}
void main() {
  vec2 uv = gl_FragCoord.xy / size;
  bool left = uv.x < .5;
  float x = left ? uv.x : 1. - uv.x;                     // distance from the wing
  float k = clamp(open * 1.22 - (1. - uv.y) * .22, 0., 1.);     // the hem trails behind the rail
  k = k * k * (3. - 2. * k);
  float edge = .5 * (1. - k) * 1.0001 + sin(uv.y * 5. - time * 3.) * .010 * sin(k * PI);
  vec2 lean = pointer * vec2(.010, .007);

  vec3 colour = texture2D(back, backFit.xy + (uv + lean) * backFit.zw).rgb;
  colour *= 1. - .75 * exp(-max(x - edge, 0.) * 16.) * step(.001, open) * (1. - k * .4);    // shadow the cloth throws

  if (open < .999 && x < edge) {
    float gather = max(1. - 2. * edge, velvet * .55);
    float u = x / max(edge, .001) * .5;
    float phase = u * 2. * PI * 22. + sin(uv.y * 2.6 + time * .8) * .5 * gather;
    float fold = sin(phase);
    vec2 at = vec2(u + fold * .006 * gather, uv.y + cos(phase) * .008 * gather);
    if (!left) at.x = 1. - at.x;
    vec3 c = cloth(at + lean, gather);
    float depth = smoothstep(0., .5, gather);
    c *= mix(1., .30 + .80 * smoothstep(-1., .9, fold), depth);            // valleys fall into shadow
    c += vec3(1., .82, .55) * pow(max(fold, 0.), 9.) * .10 * depth;           // warm light along each ridge
    c *= mix(1., smoothstep(0., .05, edge - x) * .5 + .5, depth);
    colour = c;
  }
  float grain = fract(sin(dot(gl_FragCoord.xy + fract(time) * 61., vec2(12.9898, 78.233))) * 43758.5453);
  gl_FragColor = vec4(colour + (grain - .5) * .035, 1.);
}`;

const ease = t => t < .5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2;

export class Curtain {
  /** scenes: [{ url, top, bottom, x }], cropped as described in services/seed.py. */
  constructor(canvas, scenes) {
    const gl = this.gl = canvas.getContext('webgl', { antialias: false, alpha: false, powerPreference: 'low-power' });
    if (!gl) throw new Error('WebGL is not available');
    this.canvas = canvas; this.scenes = scenes; this.textures = []; this.pointer = [0, 0]; this.lean = [0, 0];
    this.now = null; this.next = 0; this.open = 0; this.born = []; this.visible = true; this.frame = 0;
    const program = this.program = gl.createProgram();
    for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, source); gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader));
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program); gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0); gl.bindAttribLocation(program, 0, 'p'); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    this.at = Object.fromEntries(['front', 'back', 'frontFit', 'backFit', 'size', 'pointer', 'open', 'time', 'velvet'].map(n => [n, gl.getUniformLocation(program, n)]));
    this.resize = () => { const d = Math.min(devicePixelRatio, 1.5); canvas.width = canvas.clientWidth * d; canvas.height = canvas.clientHeight * d; gl.viewport(0, 0, canvas.width, canvas.height); };
    this.watch = new ResizeObserver(this.resize); this.watch.observe(canvas); this.resize();
    this.sight = new IntersectionObserver(([e]) => { this.visible = e.isIntersecting; }); this.sight.observe(canvas);
    this.loop = t => { this.raf = requestAnimationFrame(this.loop); this.draw(t / 1000); };
    this.raf = requestAnimationFrame(this.loop);
  }

  load(i) {
    return this.textures[i] ||= new Promise((done, fail) => {
      const image = new Image();
      image.crossOrigin = 'anonymous'; image.onerror = () => fail(new Error('still not loaded')); image.src = this.scenes[i].url;
      image.onload = () => {
        const { gl } = this, texture = gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D, texture); gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, image);
        for (const [k, v] of [[gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
        done({ texture, ratio: image.width / image.height });
      };
    });
  }

  /** Part the curtain on scene i. The first call opens the plain velvet. */
  async show(i) {
    const turn = this.turn = (this.turn || 0) + 1, still = await this.load(i);
    if (turn !== this.turn || this.dead) return;
    if (this.back) { this.now = this.back; this.nowScene = this.next; }        // whatever is standing there now becomes the cloth
    this.back = still; this.next = i; this.born[i] = null; this.open = 0; this.started = null;
  }

  fit(still, scene, age) {
    const top = scene.top || 0, tall = 1 - top - (scene.bottom || 0), screen = this.canvas.width / this.canvas.height;
    const zoom = 1.03 + .10 * Math.exp(-age / 5), ratio = still.ratio / tall;             // settles slowly after the reveal
    let w = 1, h = tall;
    if (ratio > screen) w = screen / ratio; else h = tall * ratio / screen;
    w /= zoom; h /= zoom;
    const x = Math.min(.992 - w, Math.max(.008, (scene.x ?? .5) - w * (scene.at ?? .5)));
    return [x, 1 - top - tall + (tall - h) * .62, w, h];
  }

  draw(t) {
    if (!this.visible || document.hidden) return;
    if (!this.back) return this.closed(t);
    this.started ??= t;
    this.open = ease(Math.min(1, (t - this.started) / (this.now ? 1.7 : 2.3)));
    if (this.open === 1 && this.frame++ % 2) return;                      // a standing picture needs only 30 frames a second
    const { gl, at } = this, scene = this.scenes[this.next];
    this.born[this.next] ??= t;
    this.lean = this.lean.map((v, k) => v + (this.pointer[k] - v) * .06);
    gl.uniform2f(at.size, this.canvas.width, this.canvas.height); gl.uniform2f(at.pointer, ...this.lean);
    gl.uniform1f(at.open, this.open); gl.uniform1f(at.time, t % 600); gl.uniform1f(at.velvet, this.now ? 0 : 1);
    const front = this.now || this.back, frontScene = this.now ? this.nowScene : this.next;
    [[front, frontScene, at.front, at.frontFit], [this.back, this.next, at.back, at.backFit]].forEach(([still, k, sampler, fit], unit) => {
      gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, still.texture); gl.uniform1i(sampler, unit);
      gl.uniform4f(fit, ...this.fit(still, this.scenes[k], t - (this.born[k] ?? t)));
    });
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }

  closed(t) {                                    // plain velvet while the first still loads
    const { gl, at } = this;
    gl.uniform2f(at.size, this.canvas.width, this.canvas.height); gl.uniform1f(at.open, 0); gl.uniform1f(at.time, t % 600); gl.uniform1f(at.velvet, 1);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }

  dispose() {
    this.dead = true; cancelAnimationFrame(this.raf); this.watch.disconnect(); this.sight.disconnect();
    this.gl.getExtension('WEBGL_lose_context')?.loseContext();
  }
}
