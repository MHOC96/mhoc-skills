/**
 * Full-frame fragment shader that is redrawn once per video frame. The picture
 * depends only on the uniforms, so every frame can be rendered on its own.
 */
import React, { useLayoutEffect, useRef } from "react";

export type Uniforms = Record<string, number | number[] | Float32Array>;

/** Noise helpers and the frame coordinates shared by all shaders. */
const HEAD = `#version 300 es
precision highp float;
out vec4 outColor;
uniform vec2 uRes;
float h11(float p){p=fract(p*.1031);p*=p+33.33;p*=p+p;return fract(p);}
float h21(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}
vec2 h22(vec2 p){vec3 q=fract(vec3(p.xyx)*vec3(.1031,.1030,.0973));q+=dot(q,q.yzx+33.33);return fract((q.xx+q.yz)*q.zy);}
float vn(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*f*(f*(f*6.-15.)+10.);
  return mix(mix(h21(i),h21(i+vec2(1,0)),f.x),mix(h21(i+vec2(0,1)),h21(i+vec2(1,1)),f.x),f.y);}
float fbm(vec2 p){float a=.5,s=0.;for(int i=0;i<4;i++){s+=a*vn(p);p=mat2(1.6,1.2,-1.2,1.6)*p+7.3;a*=.5;}return s/.9375;}
float sat(float x){return clamp(x,0.,1.);}
`;

const compile = (gl: WebGL2RenderingContext, frag: string): WebGLProgram => {
  const program = gl.createProgram()!;
  const parts: [number, string][] = [
    [gl.VERTEX_SHADER, `#version 300 es\nvoid main(){vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(p*2.-1.,0,1);}`],
    [gl.FRAGMENT_SHADER, HEAD + frag],
  ];
  for (const [type, src] of parts) {
    const shader = gl.createShader(type)!;
    gl.shaderSource(shader, src);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(`Shader: ${gl.getShaderInfoLog(shader)}`);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(`Shader link: ${gl.getProgramInfoLog(program)}`);
  return program;
};

/** Number -> float; array of 2 -> vec2; "v4:name" -> vec4 array. Colours leave the shader premultiplied. */
export const ShaderFrame: React.FC<{ frag: string; uniforms: Uniforms; width?: number; height?: number }> = ({
  frag, uniforms, width = 1080, height = 1920,
}) => {
  const canvas = useRef<HTMLCanvasElement>(null);
  const state = useRef<{ gl: WebGL2RenderingContext; program: WebGLProgram } | null>(null);

  useLayoutEffect(() => {
    if (!state.current) {
      const gl = canvas.current!.getContext("webgl2", { alpha: true, premultipliedAlpha: true, preserveDrawingBuffer: true, antialias: false });
      if (!gl) throw new Error("WebGL2 is needed for the scenes. Render with --gl=angle.");
      state.current = { gl, program: compile(gl, frag) };
    }
    const { gl, program } = state.current;
    gl.viewport(0, 0, width, height);
    gl.useProgram(program);
    gl.uniform2f(gl.getUniformLocation(program, "uRes"), width, height);
    for (const [key, v] of Object.entries(uniforms)) {
      const isList = key.startsWith("v4:");
      const at = gl.getUniformLocation(program, isList ? key.slice(3) : key);
      if (typeof v === "number") gl.uniform1f(at, v);
      else if (isList) gl.uniform4fv(at, v);
      else gl.uniform2f(at, v[0], v[1]);
    }
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    gl.finish();
  });

  return <canvas ref={canvas} width={width} height={height} style={{ position: "absolute", inset: 0, width: "100%", height: "100%" }} />;
};
