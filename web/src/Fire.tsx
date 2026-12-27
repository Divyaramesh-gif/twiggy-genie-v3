import { useEffect, useRef } from "react";

/** Flames that flare when a dish lands, then steam and embers. Drawn live on the GPU and added to the black behind the food. */
const FRAG = `
precision highp float;
uniform vec2 r; uniform float t, f; uniform vec2 c;
float h(vec2 p){ p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float n(vec2 p){ vec2 i = floor(p), u = fract(p); u = u*u*(3.-2.*u);
  return mix(mix(h(i), h(i+vec2(1,0)), u.x), mix(h(i+vec2(0,1)), h(i+vec2(1,1)), u.x), u.y); }
float fbm(vec2 p){ float a = .5, s = 0.; for (int i = 0; i < 5; i++){ s += a*n(p); p = p*2.03 + vec2(1.7, 9.2); a *= .5; } return s; }
void main(){
  vec2 uv = gl_FragCoord.xy / r; float asp = r.x / r.y;
  vec2 p = vec2((uv.x - c.x) * asp, uv.y - c.y);
  vec3 col = vec3(0.);
  if (f > .01) {
    float d = abs(p.x) / .66, y = p.y + .27;
    float rim = smoothstep(.2, .74, d);                          // burn around the food, not over it
    vec2 q = vec2(p.x * 5.2, y * 2.3 - t * 1.9);
    float big = fbm(q * .8), lick = fbm(q * 1.9 + vec2(big * 2.6, -t * 1.3));
    float body = 1.12 - y / (f * (.16 + .62 * rim) + .001);
    float c1 = clamp(body, 0., 1.) * (.25 + 1.5 * lick) * (.3 + 1.35 * big);
    c1 = smoothstep(.16, .92, c1) * smoothstep(1.1, .84, d) * smoothstep(.0, .12, y) * mix(.0, 1., rim);
    col += vec3(1.45 * c1, 1.05 * pow(c1, 1.9), .75 * pow(c1, 4.5)) * smoothstep(0., .12, c1);
  }
  vec2 s = vec2(p.x * 2.1 + .35 * sin(p.y * 4. + t * .5), p.y * 1.15 - t * .16);
  float st = fbm(s * 1.6 + fbm(s * 2.3 + t * .06));
  float win = smoothstep(.62, .05, abs(p.x + .05 * sin(p.y * 5. + t))) * smoothstep(-.02, .2, p.y) * smoothstep(.72, .2, p.y);
  col += vec3(.95, .88, .8) * smoothstep(.47, .8, st) * win * .34;
  for (int i = 0; i < 3; i++) {
    float k = float(i), sc = 9. + k * 5.;
    vec2 g = vec2(p.x + .05 * sin(t * .7 + p.y * 6. + k), p.y) * sc - vec2(0., t * (1.1 + k * .5));
    vec2 id = floor(g); float rnd = h(id + k * 17.);
    if (rnd > .955 - f * .1) {
      vec2 o = fract(g) - .5 - (vec2(h(id + 3.), h(id + 7.)) - .5) * .6;
      col += vec3(1., .5, .14) * smoothstep(.09, .0, length(o)) * (.4 + .6 * sin(t * 7. + rnd * 90.)) * smoothstep(.95, .1, abs(p.x)) * smoothstep(.85, .2, p.y);
    }
  }
  gl_FragColor = vec4(col, max(col.r, max(col.g, col.b)));
}`;

export default function Fire({ active, burst, x = 0.66, y = 0.3 }: { active: boolean; burst: number; x?: number; y?: number }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const lit = useRef(0);
  useEffect(() => { lit.current = performance.now(); }, [burst]);
  useEffect(() => {
    const cv = ref.current!;
    if (!active || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const gl = cv.getContext("webgl", { premultipliedAlpha: true, antialias: false });
    if (!gl) return;
    const shader = (type: number, src: string) => { const s = gl.createShader(type)!; gl.shaderSource(s, src); gl.compileShader(s); return s; };
    const prog = gl.createProgram()!;
    gl.attachShader(prog, shader(gl.VERTEX_SHADER, "attribute vec2 a; void main(){ gl_Position = vec4(a, 0., 1.); }"));
    gl.attachShader(prog, shader(gl.FRAGMENT_SHADER, FRAG));
    gl.linkProgram(prog); gl.useProgram(prog);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0); gl.bindAttribLocation(prog, 0, "a");
    const loc = gl.getAttribLocation(prog, "a"); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    const u = (k: string) => gl.getUniformLocation(prog, k);
    const [ur, ut, uf, uc] = ["r", "t", "f", "c"].map(u);
    let frame = 0;
    const draw = (now: number) => {
      const w = Math.round(cv.clientWidth * 0.6), hgt = Math.round(cv.clientHeight * 0.6);  // soft shapes: 60% size looks the same and runs on any laptop
      if (cv.width !== w || cv.height !== hgt) { cv.width = w; cv.height = hgt; gl.viewport(0, 0, w, hgt); }
      const age = (now - lit.current) / 1000;
      const f = Math.min(1, Math.max(0, (age - 0.35) / 0.35)) * Math.min(1, Math.max(0, (3 - age) / 1.5));
      gl.uniform2f(ur, w, hgt); gl.uniform1f(ut, now / 1000); gl.uniform1f(uf, f); gl.uniform2f(uc, x, y);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => { cancelAnimationFrame(frame); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); };
  }, [active, x, y]);
  return <canvas ref={ref} className="fire" aria-hidden="true" />;
}
