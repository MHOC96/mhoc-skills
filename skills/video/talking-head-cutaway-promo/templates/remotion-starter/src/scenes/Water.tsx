/**
 * Water: waves rise from beats[0], pile up at both sides, crash together behind
 * the head and swallow the camera; on beats[1] glowing + and - ions float up.
 */
import { clamp01, EASE, noise1, prog, springAt } from "../motion/motion";
import { ShaderFrame } from "./gl";
import type { SceneComponent } from "./shared";

const IONS = 9;
const DROPS = 46;

const FRAG = `
uniform float uT,uLevel,uSwell,uFoam,uSub,uFlash,uIons;
uniform vec4 uIon[${IONS}];  // x, y (frame widths, up), radius, charge (1 plus, -1 minus)
uniform float uIonGlow;
uniform vec4 uDrop[${DROPS}]; // x, y, radius, stretch angle

/** Height of the water surface of one wave sheet. */
float crest(float x,float i){
  float side=pow(abs(x-.48)*2.,1.7);
  float ph=uT*(.17+.045*i)*(mod(i,2.)<.5?1.:-1.)+i*2.3;
  float a=1.-abs(sin(x*(2.7+.45*i)+ph));      // sharp crests, round troughs
  float b=1.-abs(sin(x*(6.3+.8*i)-ph*1.4+i));
  return (a*a*.13+b*b*.05+.03*sin(x*14.+ph*2.))*(.35+uSwell)+uSwell*side*(.31-.05*i);
}
/** Network of light on and in the water. */
float caustic(vec2 p,float t){
  float s=0.;vec2 q=p;
  for(int i=0;i<3;i++){
    q+=vec2(sin(q.y*2.1+t+float(i)*1.7),cos(q.x*1.9-t*.8+float(i)))*.42;
    s+=1./(abs(sin(q.x*1.7+q.y*.6+float(i)))*9.+.32);
  }
  return s/3.;
}
vec3 deep(vec2 p){
  // Under water: light falls from the surface above the head
  float H=1.78;
  float d=length((p-vec2(.48,1.62))*vec2(1.,.62));
  vec3 c=mix(vec3(.02,.36,.66),vec3(.003,.035,.13),smoothstep(0.,1.05,d));
  float a=atan(p.x-.48,2.25-p.y);
  float ray=vn(vec2(a*13.+uT*.03,uT*.022))*.6+vn(vec2(a*29.-uT*.045,4.))*.4;
  c+=vec3(.16,.62,.85)*smoothstep(.48,.86,ray)*smoothstep(.1,1.7,p.y)*.62;
  c+=vec3(.10,.45,.60)*pow(caustic(p*vec2(3.2,2.6),uT*.075),2.)*(.12+.5*smoothstep(.9,1.78,p.y));
  // Bubbles in two depths
  for(int j=0;j<2;j++){
    float z=float(j);vec2 q=p*(9.-4.*z);q.y-=uT*(.16+.10*z);q.x+=.25*sin(q.y*1.3+z*3.);
    vec2 id=floor(q),h=h22(id+z*50.);vec2 g=q-id-.25-.5*h;float r=length(g),R=.06+.13*h.x*h.x+.04*z;
    if(h21(id+3.+z*8.)<.42){
      c+=vec3(.55,.92,1.)*(smoothstep(R,R-.02,r)*(.10+.75*smoothstep(R*.62,R,r))+smoothstep(R*.32,R*.1,length(g-vec2(-R,R)*.38)))*(.75-.25*z);
    }
  }
  return c;
}
void main(){
  vec2 p=gl_FragCoord.xy/uRes.x;
  // Dark stage with cold light behind the head
  float d=length((p-vec2(.48,1.12))*vec2(1.,.75));
  vec3 col=mix(vec3(.015,.16,.36),vec3(.003,.014,.05),smoothstep(0.,1.,d));
  col+=vec3(.05,.35,.6)*uFlash*exp(-d*2.2);
  if(uSub<1.){
    for(int k=0;k<4;k++){
      float i=float(k);
      float y=uLevel+(3.-i)*.14*(.4+.6*uSwell)-.10+crest(p.x+i*.37,i);
      float u=y-p.y;                              // depth below this crest
      // Glow of the crest on what is behind it
      col+=vec3(.03,.32,.55)*exp(-max(-u,0.)*13.)*.38;
      if(u<-.03)continue;
      float z=i/3.;
      vec3 top=mix(vec3(.02,.30,.62),vec3(.10,.74,1.),z);
      vec3 low=mix(vec3(.004,.045,.16),vec3(.008,.15,.42),z);
      vec3 w=mix(top,low,smoothstep(0.,.62,u));
      // Light shining through the thin lip, then bold lines that follow the wave
      w+=vec3(.20,.80,.85)*exp(-u*15.)*.55;
      float flow=u+.030*fbm(vec2(p.x*5.+uT*.06*(z+.4),u*5.+i*9.));
      float ln=abs(fract(flow*8.5-.25)-.5);
      w+=vec3(.12,.58,.85)*smoothstep(.10,.03,ln)*exp(-u*2.4)*.6;
      w+=vec3(.12,.45,.55)*caustic(vec2(p.x*4.+i,u*5.),uT*.09)*exp(-u*1.6)*.34;
      // Foam: solid on the edge, breaking into lace below
      float lace=fbm(vec2(p.x*15.+uT*.12,u*20.-uT*.10)+i*7.);
      float fo=smoothstep(.0,.06,lace*.13*uFoam+.012-u*(.62-.1*uFoam));
      w=mix(w,mix(vec3(.22,.62,.90),vec3(.94,.99,1.),smoothstep(.34,.62,lace)*(.55+.45*z)),fo);
      col=mix(col,w,smoothstep(-.0015,.0015,u));
    }
  }
  if(uSub>0.){
    // The surface runs up past the camera, foam first
    float y=mix(.45,2.1,uSub)+.10*sin(p.x*5.+uT*.3)+.07*(fbm(vec2(p.x*5.,uT*.2))-.5);
    float u=y-p.y;
    vec3 w=deep(p);
    float churn=fbm(p*vec2(8.,8.)+vec2(uT*.1,-uT*.35));
    float fo=smoothstep(.05,.30,churn*.55-u*.95)*(1.-smoothstep(.96,1.,uSub));
    w=mix(w,mix(vec3(.16,.60,.88),vec3(.86,.98,1.),smoothstep(.42,.66,churn)),fo);
    w+=vec3(.25,.55,.65)*exp(-max(u,0.)*5.)*(1.-smoothstep(.9,1.,uSub));
    col=mix(col,w,smoothstep(-.002,.002,u));
  }
  // Shade behind the speaker, so his outline and the captions stay on top
  float man=min(length((p-vec2(.49,1.28))/vec2(.27,.37)),length((p-vec2(.49,.45))/vec2(.58,.60)));
  col*=mix(vec3(.40,.46,.54),vec3(1.),smoothstep(.80,1.42,man));
  // Spray
  for(int i=0;i<${DROPS};i++){
    vec4 q=uDrop[i];if(q.z<=0.)continue;
    vec2 g=p-q.xy;if(dot(g,g)>q.z*q.z*16.)continue;
    float c=cos(q.w),s=sin(q.w);g=mat2(c,-s,s,c)*g;g.x*=g.x>0.?.62:.30;
    float r=length(g)/q.z;
    vec3 w=mix(vec3(.16,.66,.98),vec3(.80,.97,1.),smoothstep(.45,.95,r));
    w=mix(w,vec3(1.),smoothstep(.34,.2,length(g/q.z-vec2(-.25,.3))));
    col=mix(col,w,smoothstep(1.,.86,r));
  }
  // Ions
  if(uIons>0.)for(int i=0;i<${IONS};i++){
    vec4 q=uIon[i];if(q.z<=0.)continue;
    vec2 g=(p-q.xy)/q.z;float r=length(g);if(r>4.)continue;
    bool plus=q.w>0.;
    vec3 tint=plus?vec3(1.,.70,.06):vec3(.16,.86,1.);
    float soft=mix(.02,.16,smoothstep(.085,.13,q.z));
    col+=tint*exp(-max(r-1.,0.)*2.1)*.52*uIonGlow*smoothstep(4.,2.4,r);
    // Halo ring that keeps leaving the ion
    float ring=fract(uT*.045+float(i)*.37);
    col+=tint*smoothstep(.07,.0,abs(r-1.-ring*1.1))*(1.-ring)*.42;
    float in1=smoothstep(1.+soft,1.-soft,r);
    float nz=sqrt(max(1.-r*r,0.));
    vec3 body=mix(tint*.30,tint*1.02,pow(1.-nz,1.3))+tint*.32*sat(.6-g.y*.7);
    body+=vec3(1.)*smoothstep(.17,.06,length((g-vec2(-.46,.56))*vec2(1.,1.35)))*.85;
    float bar=max(abs(g.y)-.135,abs(g.x)-.52);
    if(plus)bar=min(bar,max(abs(g.x)-.135,abs(g.y)-.52));
    body=mix(body,vec3(1.),smoothstep(.03+soft*.5,-.02-soft*.4,bar));
    body+=tint*exp(-max(bar,0.)*9.)*.38;
    col=mix(col,body,in1*.95);
  }
  col+=vec3(.45,.85,1.)*uFlash*.22;
  vec2 v=gl_FragCoord.xy/uRes-.5;
  col*=1.-.5*smoothstep(.12,.5,dot(v,v));
  col+=(h21(gl_FragCoord.xy+uT)-.5)/200.;
  outColor=vec4(clamp(col,0.,1.),1.);
}`;

/** x and final y (px from the top), radius (px), charge, delay. */
const PLACES = [
  [112, 470, 78, 1, 0], [972, 400, 86, -1, 1], [968, 760, 72, 1, 3], [98, 780, 66, -1, 4],
  [300, 118, 50, -1, 5], [800, 128, 54, 1, 4], [548, 74, 34, -1, 8],
  [1060, 580, 34, 1, 7], [268, 262, 32, 1, 8],
] as const;

export const Water: SceneComponent = ({ scene, frame }) => {
  const rise = scene.beats[0] ?? scene.startFrame;
  const ions = scene.beats[1] ?? rise + 18;
  const t = frame - scene.startFrame;
  const n = frame - rise;
  /** The two sides meet here. */
  const crash = rise + Math.min(9, Math.max(5, (ions - rise) * 0.5));
  const up = springAt(frame + 3, rise, { damping: 14, stiffness: 95, mass: 1 });
  const swell = springAt(frame + 2, rise, { damping: 11, stiffness: 120, mass: 1 }) * (1 - 0.35 * prog(frame, crash, 8));
  const sub = prog(frame, ions - 8, 9, (k) => k * k * (3 - 2 * k));

  const spray = new Float32Array(DROPS * 4);
  for (let i = 0; i < DROPS; i++) {
    // Three bursts: left wall, right wall, then the collision above the head
    const group = i % 3;
    const a = noise1("sa", i * 2 + 1);
    const b = noise1("sb", i * 2 + 1) * 0.5 + 0.5;
    const c = noise1("sc", i * 2 + 1) * 0.5 + 0.5;
    const s = frame - (crash - (group === 2 ? 0 : 3)) - 2 * c;
    if (s <= 0) continue;
    const x0 = group === 0 ? 0.1 : group === 1 ? 0.88 : 0.48;
    const y0 = group === 2 ? 1.35 : 1.15;
    const vx = group === 2 ? a * 0.05 : (group === 0 ? -0.006 : 0.006) + a * 0.02;
    const vy = 0.05 + 0.065 * b;
    const g = 0.0058;
    const r = (0.005 + 0.013 * c * c) * clamp01(s / 2) * (1 - prog(s, 14, 6)) * (1 - prog(frame, ions - 2, 3));
    spray.set([x0 + a * 0.06 + vx * s, y0 + vy * s - (g * s * s) / 2, r, Math.atan2(vy - g * s, vx)], i * 4);
  }

  const ion = new Float32Array(IONS * 4);
  PLACES.forEach(([x, y, r, q, wait], i) => {
    const m = frame - ions - wait + 2;
    if (m <= 0) return;
    const k = springAt(m, 0, { damping: 15, stiffness: 120, mass: 1 });
    const size = prog(m, 0, 9, EASE.overshoot);
    const sway = 13 * noise1(`ion${i}`, frame * 0.06) * k;
    const from = y + 400;
    ion.set([(x + sway) / 1080, (1920 - (from + (y - from) * k) + Math.max(0, m - 8) * 1.3) / 1080, (r * size) / 1080, q], i * 4);
  });
  return (
    <ShaderFrame
      frag={FRAG}
      uniforms={{
        uT: t,
        uLevel: 0.1 + 0.62 * up,
        uSwell: swell,
        uFoam: 0.55 + 0.9 * Math.exp(-Math.abs(frame - crash) / 5) + 0.1 * clamp01(n / 8),
        uSub: sub,
        uFlash: frame >= crash ? Math.exp(-(frame - crash) / 3) : 0,
        uIons: frame >= ions - 2 ? 1 : 0,
        uIonGlow: 1 + 0.18 * Math.sin(frame * 0.5),
        "v4:uIon": ion,
        "v4:uDrop": spray,
      }}
    />
  );
};
