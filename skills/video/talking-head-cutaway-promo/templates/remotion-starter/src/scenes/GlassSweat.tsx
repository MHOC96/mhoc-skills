/**
 * GlassSweat: beads of water on the lens. They pop up, a few let go and run
 * down in stops and starts, leaving a wet trail with small beads. Transparent.
 */
import React from "react";
import { clamp01, EASE, noise1, prog } from "../motion/motion";
import { ShaderFrame } from "./gl";

const MAX = 80;
const TRAILS = 8;

const FRAG = `
uniform vec4 uDrop[${MAX}];   // x, y (px, down), radius, stretch
uniform vec4 uTrail[${TRAILS}]; // x, top, bottom, half width
uniform float uFade;

/** Height of the water, 0..1 per drop: a flattened dome. */
float water(vec2 p){
  float h=0.;
  for(int i=0;i<${TRAILS};i++){
    vec4 t=uTrail[i];if(t.w<=0.)continue;
    if(p.y<t.y-20.||p.y>t.z+20.||abs(p.x-t.x)>90.)continue;
    float k=sat((p.y-t.y)/max(t.z-t.y,1.));
    float cx=t.x+9.*(vn(vec2(p.y*.011,float(i)*7.))-.5)*2.*(1.-k);
    float w=t.w*(.35+.65*k)*(.8+.4*vn(vec2(p.y*.03,float(i)*3.+4.)));
    float e=1.-pow(abs(p.x-cx)/w,2.);
    h=max(h,.42*sqrt(max(e,0.))*smoothstep(0.,.25,k)*step(p.y,t.z));
  }
  for(int i=0;i<${MAX};i++){
    vec4 d=uDrop[i];if(d.z<=0.)continue;
    vec2 q=p-d.xy;
    if(abs(q.x)>d.z*1.4||abs(q.y)>d.z*3.)continue;
    // Uneven outline, narrower at the top when it stretches
    float s=d.w;
    q.y/=q.y<0.?s*s:mix(1.,s,.35);
    q.x*=1.+(s-1.)*.42*sat(-q.y/d.z+.25);
    float a=atan(q.y,q.x);
    float r=d.z*(1.+.075*sin(a*2.+d.x)+.05*sin(a*3.+d.y*.13+float(i)));
    float e=1.-dot(q,q)/(r*r);
    if(e>0.)h=max(h,pow(e,.42));
  }
  return h;
}
void main(){
  vec2 p=vec2(gl_FragCoord.x,uRes.y-gl_FragCoord.y);
  float h=water(p);
  float sh=water(p-vec2(-3.,9.));
  vec4 o=vec4(0.);
  // Soft contact shadow
  o.a=.34*smoothstep(0.,.55,sh)*(1.-smoothstep(0.,.25,h));
  if(h>0.){
    float e=1.6;
    vec2 g=vec2(water(p+vec2(e,0.))-water(p-vec2(e,0.)),water(p+vec2(0.,e))-water(p-vec2(0.,e)))/(2.*e);
    vec3 n=normalize(vec3(-g*40.,1.));
    float edge=1.-n.z;
    // A drop is a small lens: the room appears upside down, so light sits low and dark sits high.
    float flip=n.y;
    float dark=sat(.10+.62*sat(-flip)*edge*1.5+.5*smoothstep(.5,.95,edge));
    vec3 warm=vec3(1.,.90,.78),cold=vec3(.80,.90,1.);
    float glow=pow(sat(flip*.95+.12),1.7)*(1.-.75*smoothstep(.72,.98,edge));
    float body=.07+.05*vn(p*.02);
    vec3 light=mix(cold,warm,sat(n.x*.8+.5))*(glow*.85+body);
    // Window light: a hard spot at the upper left and a faint one opposite
    float s1=smoothstep(.955,.985,dot(n,normalize(vec3(-.42,-.62,.66))));
    float s2=smoothstep(.975,.995,dot(n,normalize(vec3(.55,.42,.72))));
    light+=vec3(1.)*(s1+.45*s2);
    float al=sat(dark+max(light.r,light.b));
    float aa=smoothstep(0.,.22,h);
    o=mix(o,vec4(min(light,vec3(al)),al),aa);
  }
  outColor=o*uFade;
}`;

type Bead = { x: number; y: number; r: number; at: number };

const rand = (name: string, i: number): number => noise1(name, i) * 0.5 + 0.5;
/** Eyes, nose and mouth. Only outside this box do drops of any size sit. */
const FACE = { x0: 350, x1: 800, y0: 330, y1: 880 };
const clear = (x: number, y: number, pad: number): boolean =>
  x < FACE.x0 - pad || x > FACE.x1 + pad || y < FACE.y0 - pad || y > FACE.y1 + pad;

const RUNNERS = [
  { x: 118, y: 250, r: 56, at: 0, go: 8, run: 1120 },
  { x: 945, y: 170, r: 62, at: 1, go: 13, run: 1010 },
  { x: 262, y: 760, r: 42, at: 3, go: 17, run: 900 },
  { x: 858, y: 930, r: 50, at: 2, go: 10, run: 760 },
  { x: 560, y: 1010, r: 46, at: 4, go: 21, run: 640 },
  { x: 1010, y: 720, r: 40, at: 5, go: 24, run: 800 },
];

/** Still beads, spread out so that none overlap. */
const BEADS: Bead[] = (() => {
  const out: Bead[] = [];
  for (let i = 0; i < 400 && out.length < 40; i++) {
    const big = rand("size", i);
    const r = 9 + 42 * big * big * big;
    const x = 20 + 1040 * rand("x", i);
    const y = 40 + 1840 * rand("y", i);
    if (!clear(x, y, r)) continue;
    if (out.some((b) => Math.hypot(b.x - x, b.y - y) < (b.r + r) * 1.5 + 26)) continue;
    if (RUNNERS.some((q) => Math.hypot(q.x - x, q.y - y) < q.r + r + 18)) continue;
    out.push({ x, y, r, at: Math.floor(rand("at", i) * 9) });
  }
  return out;
})();

/** Stick and slip: share of the way after u of the time. */
const slip = (u: number): number => {
  const s = (a: number, b: number): number => {
    const k = clamp01((u - a) / (b - a));
    return k * k * (3 - 2 * k);
  };
  return 0.16 * s(0, 0.2) + 0.34 * s(0.3, 0.55) + 0.5 * s(0.64, 1);
};

export const GlassSweat: React.FC<{ startFrame: number; endFrame: number; frame: number }> = ({ startFrame, endFrame, frame }) => {
  if (frame < startFrame || frame >= endFrame) return null;
  const t = frame - startFrame + 1;
  const span = endFrame - startFrame;
  const out = prog(frame, endFrame - 8, 7);
  const drops: number[] = [];
  const trails: number[] = [];
  const pop = (at: number): number => prog(t, at, 6, EASE.overshoot);

  const runners = RUNNERS.map((q, i) => {
    const y = (f: number): number => q.y + q.run * slip(clamp01((f - q.go) / Math.max(20, span - q.go + 4)));
    const x = (f: number): number => q.x + 26 * noise1(`path${i}`, y(f) * 0.0052) + 7 * noise1(`fine${i}`, y(f) * 0.021);
    return { ...q, x, y };
  });
  runners.forEach((q, i) => {
    const v = q.y(t + 0.5) - q.y(t - 0.5);
    const r = q.r * pop(q.at);
    const stretch = 1.05 + Math.min(0.5, v * 0.011);
    drops.push(q.x(t), q.y(t), r / Math.sqrt(stretch), stretch);
    if (t > q.go + 1) {
      // The trail dries from the top.
      const top = Math.max(q.y(0), q.y(t - 17) - 30);
      if (q.y(t) - top > r) trails.push(q.x(t - 3), top, q.y(t), r * 0.5);
    }
    // Beads left in the trail
    for (let k = 1; k < 7; k++) {
      const by = q.y(0) + (q.run * (k + 0.5 * noise1(`gap${i}`, k * 3))) / 7;
      let f = q.go;
      while (f < t && q.y(f) < by + q.r) f++;
      const age = t - f;
      if (age > 0) drops.push(q.x(f) + 5 * noise1(`off${i}`, k), by, (7 + 8 * rand(`left${i}`, k)) * prog(age, 0, 4, EASE.snap), 1.12);
    }
  });
  for (const b of BEADS) {
    if (drops.length >= MAX * 4) break;
    // Runners swallow the beads in their way.
    const eaten = runners.some((q) => q.y(t) > b.y && t > q.go && Math.abs(q.x(t) - b.x) < q.r + b.r * 0.5 && q.y(0) < b.y);
    const r = b.r * pop(b.at);
    if (!eaten && r > 0.5) drops.push(b.x, b.y + 90 * out * out * (b.r / 30), r, 1.03 + 0.004 * b.r);
  }
  const pad = (list: number[], n: number): Float32Array => {
    const a = new Float32Array(n * 4);
    a.set(list.slice(0, n * 4));
    return a;
  };
  return (
    <ShaderFrame frag={FRAG} uniforms={{ "v4:uDrop": pad(drops, MAX), "v4:uTrail": pad(trails, TRAILS), uFade: 1 - out }} />
  );
};
