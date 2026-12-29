/**
 * Fire: embers and a low glow from beats[0]; on beats[1] a wall of flame surges
 * up past the head on both sides. Three depths of flame, embers between them.
 */
import { clamp01, noise1, prog, springAt } from "../motion/motion";
import { ShaderFrame } from "./gl";
import type { SceneComponent } from "./shared";

const FRAG = `
uniform float uT,uPhase,uLow,uRise,uFlash,uPulse;

/** Flame density: over 0 is burning, higher is hotter. y runs up from the bottom, in frame widths. */
float flame(vec2 p,float scale,float speed,float height,float seed){
  float h=p.y/max(height,.001);
  vec2 q=vec2(p.x*scale+seed*17.3,p.y*scale*.36-uPhase*speed);
  // The gas swings more the higher it gets, so tongues bend and curl.
  vec2 w=vec2(fbm(q*vec2(.9,1.5)+3.1),fbm(q*vec2(1.1,1.3)+vec2(9.7,uPhase*.2)))-.5;
  q+=w*vec2(1.2,.7)*(.35+sat(h));
  // Ridges give pointed tongues; the finer one frays their edges.
  float r1=1.-abs(vn(q*vec2(1.5,.8))*2.-1.);
  float r2=1.-abs(vn(q*vec2(3.4,1.7)+5.)*2.-1.);
  float n=.36*fbm(q*vec2(1.6,1.))+.42*r1*r1+.27*r2;
  // Low in the flame the noise alone decides, so dark gaps and hot tongues stay visible.
  return min((1.-h)*1.05,.27)+(n-.52)*(1.35+.55*sat(h));
}
vec3 heat(float d,vec3 edge,vec3 body,vec3 hot,vec3 core){
  vec3 c=mix(edge,body,smoothstep(.04,.17,d));
  // Yellow only in the narrow heart of a tongue
  c=mix(c,hot,smoothstep(.27,.42,d));
  return mix(c,core,smoothstep(.47,.64,d));
}
/** Rising sparks: one per grid cell, streaked along its path. */
float embers(vec2 p,float cells,float speed,float size,float seed,float amount){
  vec2 q=p*cells;q.y-=uPhase*speed;
  q.x+=sin(q.y*.9+seed)*.35;
  float s=0.;vec2 id=floor(q);
  for(int j=-1;j<=1;j++)for(int i=-1;i<=1;i++){
    vec2 c=id+vec2(i,j);vec2 r=h22(c+seed*31.7);
    if(h21(c*1.7+seed)>amount)continue;
    vec2 d=q-c-.15-.7*r;d.x+=.13*sin(uT*.35+r.x*40.);
    d.y*=.5;
    float rad=size*(.45+.75*r.y);
    float tw=.65+.35*sin(uT*(.5+r.x)+r.y*50.);
    float l=length(d);
    s+=tw*(smoothstep(rad,rad*.35,l)+.32*exp(-l*l/(rad*rad*9.)));
  }
  return s;
}
void main(){
  vec2 p=gl_FragCoord.xy/uRes.x;
  float H=uRes.y/uRes.x;
  float side=smoothstep(.1,.5,abs(p.x-.48));
  float level=uLow+uRise;
  // Dark room lit from below
  float gl=exp(-p.y*mix(2.1,.85,sat(uRise)));
  vec3 col=mix(vec3(.028,.008,.012),vec3(.075,.010,.008),sat(uRise)*(1.-.45*p.y/H));
  col+=vec3(.95,.2,.02)*gl*(.8*uLow+.16*uRise)*uPulse;
  col+=vec3(.5,.12,.02)*(fbm(p*vec2(2.,1.4)-vec2(0.,uPhase*.35))-.35)*(.25+.3*uRise);

  // Far: wide, soft, deep red
  float d1=flame(p,2.6,.55,(1.45+.45*side)*level+.08,1.);
  d1-=.06*sat(uRise);
  float a1=smoothstep(-.14,.26,d1);
  col=mix(col,heat(d1,vec3(.17,.012,.010),vec3(.33,.030,.010),vec3(.50,.070,.012),vec3(.62,.12,.015)),a1*.95);
  col+=vec3(1.,.42,.08)*embers(p,7.,1.5,.055,2.,.3+.35*uRise)*(.5+.6*uRise);

  // Middle: main wall, crisp bold tongues
  float d2=flame(p,3.7,.95,(.92+.6*side)*level+.05,2.)-.10*sat(uRise);
  col+=vec3(1.,.28,.02)*.20*smoothstep(-.30,.05,d2)*uPulse;
  float a2=smoothstep(.0,.03,d2);
  col=mix(col,heat(d2,vec3(.52,.045,.008),vec3(.92,.18,.008),vec3(1.,.47,.015),vec3(1.,.80,.20)),a2);
  col+=vec3(1.,.62,.16)*embers(p+3.,5.,2.1,.05,5.,.25+.4*uRise)*(.75+.5*uRise);

  // Near: large tongues at the sides
  float d3=flame(p,2.3,1.25,(.3+.8*side)*level*level,3.)-.06-.09*sat(uRise);
  col+=vec3(1.,.4,.03)*.18*smoothstep(-.28,.05,d3);
  float a3=smoothstep(.0,.035,d3);
  col=mix(col,heat(d3,vec3(.74,.09,.008),vec3(1.,.32,.010),vec3(1.,.66,.04),vec3(1.,.95,.55)),a3);
  // Big out-of-focus sparks close to the lens
  col+=vec3(1.,.5,.1)*embers(p+7.,2.6,2.9,.05,8.,.22+.4*uRise)*.8;

  col+=vec3(1.,.3,.03)*uFlash*exp(-2.2*length((p-vec2(.48,.7))*vec2(1.,.7)));
  // Shade behind the speaker: head, then shoulders. Keeps his outline and the captions on top.
  float man=min(length((p-vec2(.49,1.28))/vec2(.27,.37)),length((p-vec2(.49,.45))/vec2(.58,.60)));
  col*=mix(vec3(1.),mix(vec3(.36,.24,.24),vec3(1.),smoothstep(.80,1.42,man)),sat(uRise));
  vec2 v=gl_FragCoord.xy/uRes-.5;
  col*=mix(vec3(1.),vec3(.42,.26,.20),smoothstep(.16,.52,dot(v,v)));
  col+=(h21(gl_FragCoord.xy+uT)-.5)/200.;
  outColor=vec4(clamp(col,0.,1.),1.);
}`;

export const Fire: SceneComponent = ({ scene, frame }) => {
  const fat = scene.beats[0] ?? scene.startFrame;
  const burn = scene.beats[1] ?? fat + 20;
  const t = frame - scene.startFrame;
  // Embers glow up on the first beat, duck just before the second.
  const wake = prog(frame, fat - 3, 7);
  const duck = Math.sin((Math.PI / 2) * prog(frame, burn - 5, 5)) * (1 - prog(frame, burn, 3));
  const low = 0.27 + 0.18 * wake + 0.02 * noise1("low", frame * 0.3) - 0.14 * duck;
  const rise = springAt(frame + 2, burn, { damping: 13, stiffness: 120, mass: 1 });
  // The gas rushes up during the surge, then calms down to its normal speed.
  const phase = t * 0.05 + 1.15 * (1 - Math.exp(-Math.max(0, frame - burn) / 8)) + 0.022 * Math.max(0, frame - burn);
  return (
    <ShaderFrame
      frag={FRAG}
      uniforms={{
        uT: t,
        uPhase: phase,
        uLow: low * (1 - 0.35 * clamp01(rise)),
        uRise: rise,
        uFlash: frame >= burn ? 0.5 * Math.exp(-(frame - burn) / 2.6) : 0,
        uPulse: 1 + 0.13 * noise1("pulse", frame * 0.45),
      }}
    />
  );
};
