/**
 * HeatIce: rings of heat pulse out from behind the head and swell on beats[0];
 * on beats[1] a cold front freezes the picture cell by cell, then snow crystals
 * grow at the sides. The top stays calm for the giant word.
 */
import { noise1, prog, springAt } from "../motion/motion";
import { ShaderFrame } from "./gl";
import type { SceneComponent } from "./shared";

const FLAKES = 9;

const FRAG = `
uniform float uT,uPhase,uHeat,uFront,uCold,uFlash;
uniform vec4 uFlake[${FLAKES}]; // x, y (frame widths, up), radius, turn
uniform vec4 uLook[${FLAKES}];  // growth, blur, brightness, shape

vec3 hot(vec2 p){
  vec2 c=vec2(.48,1.12);
  // Hot air bends everything seen through it, sideways and rising
  float air=.3+.7*uHeat;
  p.x+=air*(.016*sin(p.y*15.-uT*.5+2.*sin(p.x*3.))+.009*sin(p.y*34.-uT*.95)+.05*(fbm(vec2(p.x*2.2,p.y*2.6-uPhase*.8))-.5));
  vec2 q=p-c;float r=length(q);
  float sun=.36+.05*uHeat;
  // Discs of heat leave the sun, each one a flat sheet with a lit rim
  float f=(r-sun)*4.4-uPhase,k=fract(f),id=floor(f);
  float fall=exp(-max(r-sun,0.)*mix(3.4,1.55,uHeat));
  float tone=fall*(.80+.26*k)*(.42+.32*uHeat);
  vec3 col=mix(vec3(.075,.004,.012),vec3(.60,.03,.012),smoothstep(.05,.32,tone));
  col=mix(col,vec3(.90,.13,.008),smoothstep(.34,.62,tone));
  col=mix(col,vec3(1.,.36,.012),smoothstep(.64,.98,tone));
  col*=.50+.58*smoothstep(0.,1.,k);
  col+=vec3(1.,.36,.03)*smoothstep(.72,1.,k)*fall*.42;
  // Streams of haze climbing past the shoulders
  float hz=fbm(vec2(p.x*5.5,p.y*1.5-uPhase*1.5));
  col+=vec3(1.,.27,.01)*smoothstep(.52,.78,hz)*.42*air*smoothstep(1.75,.7,p.y);
  // The sun itself, with a hot core and a wide glow
  float disc=smoothstep(sun+.006,sun-.006,r);
  vec3 body=mix(vec3(1.,.40,.03),vec3(.88,.15,.008),smoothstep(.17,sun,r+.05*(hz-.5)));
  col=mix(col,body*(.80+.30*uHeat),disc);
  col+=vec3(1.,.50,.05)*(exp(-abs(r-sun)*60.)*.75+exp(-max(r-sun,0.)*9.)*(1.-disc)*.24)*uHeat;
  // Rising sparks
  vec2 s=p*8.;s.y-=uPhase*2.4;vec2 i=floor(s);vec2 h=h22(i+5.);
  vec2 d=(s-i-.25-.5*h)*vec2(1.,.55);
  col+=vec3(1.,.75,.3)*step(h21(i),.3)*smoothstep(.07,.02,length(d));
  return col;
}
/** Nearest cell: distance to its edge, and its number. rel = way to its centre. */
vec3 cells(vec2 p,out vec2 rel){
  vec2 n=floor(p),f=p-n,mg,mr;float md=8.;
  for(int j=-1;j<=1;j++)for(int i=-1;i<=1;i++){
    vec2 g=vec2(i,j),r=g+.04+.92*h22(n+g)-f;float d=dot(r,r);if(d<md){md=d;mr=r;mg=g;}}
  md=8.;
  for(int j=-2;j<=2;j++)for(int i=-2;i<=2;i++){
    vec2 g=mg+vec2(i,j),r=g+.04+.92*h22(n+g)-f;
    if(dot(mr-r,mr-r)>1e-5)md=min(md,dot(.5*(mr+r),normalize(r-mr)));}
  rel=mr;return vec3(md,n+mg);
}
/** Six-armed snow crystal. x = distance to its lines, y = distance along the arm. */
vec2 crystal(vec2 p,float shape){
  float a=atan(p.y,p.x),s=1.0471976;
  a=abs(mod(a+s*.5,s)-s*.5);
  float r=length(p);vec2 q=r*vec2(cos(a),sin(a));
  float d=max(abs(q.y),q.x-1.);
  vec2 u=vec2(.5,.8660254);
  for(int i=0;i<5;i++){
    float x=.2+.165*float(i);
    float len=(i==0?.12:.36-.055*float(i))*(.75+.5*h11(shape*7.+float(i)));
    vec2 w=q-vec2(x,0.);float t=clamp(dot(w,u),0.,len);
    d=min(d,length(w-u*t));
  }
  // Plate in the middle
  float hex=abs(r*cos(a-.5235988)-.115);
  return vec2(min(d,hex),r);
}
vec3 cold(vec2 p,out float frozen){
  vec2 w=p+vec2(.03,.02)*(fbm(p*3.)-.5);
  vec2 r1,r2;vec3 c1=cells(w*vec2(3.3,2.3)+1.7,r1);
  vec2 at=(c1.yz+.5-1.7)/vec2(3.3,2.3);
  // Whole shards freeze at once, in the order the front reaches them
  float age=uFront-(at.x+.22*at.y)-.16*h21(c1.yz+3.);
  frozen=smoothstep(-.01,.05,age);
  float calm=smoothstep(1.22,1.45,p.y);
  float mid=exp(-3.2*length((p-vec2(.48,1.05))*vec2(1.,.62)));
  vec3 col=mix(vec3(.004,.022,.075),vec3(.02,.20,.46),mid*1.1+.10*(1.-p.y/1.78));
  // Facets: each shard catches the light at its own angle
  float n=h21(c1.yz),tilt=dot(normalize(h22(c1.yz+9.)-.5),r1);
  float facet=(n*.75+tilt*.55);
  col+=vec3(.02,.20,.46)*sat(facet)*(.95-.72*calm);
  col+=vec3(.35,.75,1.)*pow(sat(facet),5.)*.55*(1.-calm);
  vec3 c2=cells(w*vec2(7.5,5.2)+20.+c1.yz*3.,r2);
  col+=vec3(.05,.24,.42)*(h21(c2.yz)-.5+dot(normalize(h22(c2.yz)-.5),r2)*.8)*.5*(1.-.75*calm);
  col+=vec3(.45,.82,1.)*smoothstep(.022,.0,c2.x)*.13*(1.-.8*calm);
  float crack=smoothstep(.022,.004,c1.x);
  col+=vec3(.55,.9,1.)*(crack*.62+.22*exp(-c1.x*16.))*(1.-.8*calm);
  // Frost creeping in from both sides
  float rim=min(p.x,1.-p.x);
  float fr=fbm(p*vec2(9.,7.))*.6+fbm(p*vec2(27.,21.))*.4;
  float frost=smoothstep(0.,.16,uCold*.21*(1.-.45*calm)+(fr-.55)*.30-rim);
  col=mix(col,vec3(.42,.80,1.)*(.35+1.15*fr),frost*.85);
  // The front itself burns white
  col+=vec3(.45,.9,1.35)*exp(-sat(age*2.6)*6.)*1.5;
  return col;
}
void main(){
  vec2 p=gl_FragCoord.xy/uRes.x;
  vec3 col=hot(p);
  if(uFront>-.4){
    float fz;vec3 ice=cold(p,fz);
    // Air ahead of the front already loses its heat
    float near=smoothstep(-.42,0.,uFront-(p.x+.22*p.y));
    col=mix(col,col*vec3(.48,.26,.42),near*.8);
    col=mix(col,ice,fz);
    // Crystals: a dark copy behind for depth, then the glowing one
    for(int i=0;i<${FLAKES};i++){
      vec4 f=uFlake[i];vec4 l=uLook[i];if(l.x<=0.)continue;
      vec2 d=p-f.xy;if(dot(d,d)>f.z*f.z*1.9)continue;
      float c=cos(f.w),s=sin(f.w);
      vec2 k=crystal(mat2(c,s,-s,c)*d/f.z,l.w);
      float show=smoothstep(l.x+.02,l.x-.06,k.y);
      float wd=.021,bl=.010+l.y;
      float line=smoothstep(wd+bl,wd-bl*.4,k.x)*show;
      col+=vec3(.12,.55,1.)*exp(-k.x*13.)*show*.42*l.z;
      col=mix(col,vec3(.86,.975,1.),line*l.z);
    }
    // Mist rolling through, and snow in two depths
    float mist=fbm(vec2(p.x*1.6-uT*.022,p.y*2.6+uT*.006)+3.*fbm(p*1.3+uT*.008));
    col+=vec3(.42,.72,.95)*smoothstep(.45,.85,mist)*.42*uCold*(1.-smoothstep(1.,1.5,p.y)*.85);
    for(int j=0;j<2;j++){
      float z=float(j);vec2 s=p*(11.-5.5*z)+vec2(uT*(.05+.05*z)+.3*sin(p.y*4.+uT*.05),uT*(.11+.09*z));
      vec2 id=floor(s),h=h22(id+40.*z);
      float r=length(s-id-.25-.5*h);
      col+=vec3(.85,.96,1.)*step(h21(id+z*9.),.34)*smoothstep(.075+.05*z,.02,r)*(.75-.35*z)*uCold;
    }
    col+=vec3(.5,.85,1.)*uFlash*(.15+.85*fz);
  }
  // Shade behind the speaker, so his outline and the captions stay on top
  float man=min(length((p-vec2(.49,1.28))/vec2(.27,.37)),length((p-vec2(.49,.45))/vec2(.58,.60)));
  col*=mix(mix(vec3(.62,.36,.30),vec3(.42,.42,.48),smoothstep(0.,1.2,uFront)),vec3(1.),smoothstep(.80,1.42,man));
  vec2 v=gl_FragCoord.xy/uRes-.5;
  col*=1.-.55*smoothstep(.12,.5,dot(v,v));
  col+=(h21(gl_FragCoord.xy+uT)-.5)/200.;
  outColor=vec4(clamp(col,0.,1.),1.);
}`;

/** x, y (px from the top), radius (px), turn per frame, start delay, blur, brightness. */
const PLACES = [
  [118, 560, 172, 0.006, 5, 0.0, 1], [968, 690, 188, -0.005, 7, 0.0, 1],
  [962, 330, 96, 0.009, 9, 0.01, 0.75], [60, 262, 84, -0.01, 10, 0.012, 0.7],
  [196, 838, 92, 0.012, 9, 0.004, 0.9], [852, 902, 74, -0.013, 11, 0.004, 0.85],
  [1052, 480, 58, 0.015, 12, 0.02, 0.6], [22, 770, 110, -0.007, 8, 0.045, 0.45],
  [1040, 960, 150, 0.006, 8, 0.05, 0.4],
] as const;

export const HeatIce: SceneComponent = ({ scene, frame }) => {
  const heat = scene.beats[0] ?? scene.startFrame;
  const cool = scene.beats[1] ?? heat + 43;
  const t = frame - scene.startFrame;
  const h = 0.25 + 0.75 * springAt(frame + 1.5, heat, { damping: 12, stiffness: 130, mass: 1 });
  // Heartbeat of the heat, every 13 frames from the first beat
  const since = Math.max(0, frame - heat);
  const beat = Math.exp(-(since % 13) / 4) * (frame >= heat ? 1 : 0);
  const kicks = Math.floor(since / 13) + (frame >= heat ? 1 - Math.exp(-(since % 13) / 4) : 0);
  const front = -0.45 + 2.35 * prog(frame + 2.5, cool, 12, (k) => 1 - Math.pow(1 - k, 1.7));
  const c = frame - cool;
  const flake = new Float32Array(FLAKES * 4);
  const look = new Float32Array(FLAKES * 4);
  PLACES.forEach(([x, y, r, turn, wait, blur, bright], i) => {
    const grow = springAt(c, wait - 3, { damping: 15, stiffness: 120, mass: 1 });
    const settle = Math.exp(-Math.max(0, c - wait) / 7);
    flake.set([
      (x + 7 * noise1(`fx${i}`, frame * 0.05)) / 1080,
      (1920 - y - Math.max(0, c - wait) * (0.5 + blur * 30)) / 1080,
      r / 1080,
      i * 0.7 + turn * c + (turn > 0 ? -0.9 : 0.9) * settle,
    ], i * 4);
    look.set([c > wait - 3 ? grow * 1.06 : 0, blur, bright, i + 1], i * 4);
  });
  return (
    <ShaderFrame
      frag={FRAG}
      uniforms={{
        uT: t,
        uPhase: t * 0.05 + 0.42 * kicks,
        uHeat: h * (0.86 + 0.2 * beat),
        uFront: frame + 2.5 > cool ? front : -1,
        uCold: springAt(c, 1, { damping: 22, stiffness: 60, mass: 1 }),
        uFlash: c >= 0 ? 0.32 * Math.exp(-c / 2.5) : 0,
        "v4:uFlake": flake,
        "v4:uLook": look,
      }}
    />
  );
};
