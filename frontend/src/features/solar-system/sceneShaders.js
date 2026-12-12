
import { AdditiveBlending, DoubleSide, ShaderMaterial } from "three";

const uvVertex =
  "varying vec2 vUv;\n" +
  "void main(){vUv=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0);}";

const bodyVertex =
  "varying vec2 vUv; varying vec3 vNormal; varying vec3 vWorld;\n" +
  "void main(){vUv=uv;vec4 p=modelMatrix*vec4(position,1.0);vWorld=p.xyz;\n" +
  "vNormal=normalize(mat3(modelMatrix)*normal);gl_Position=projectionMatrix*viewMatrix*p;}";

export function sunMaterial(uniforms) {
  return new ShaderMaterial({
    uniforms, transparent: true, depthWrite: false, blending: AdditiveBlending,
    vertexShader: uvVertex,
    fragmentShader: [
      "varying vec2 vUv;",
      "uniform float uOpacity, uSimTime, uHasSurface, uFlash, uActiveRegion;",
      "uniform vec2 uFlareSite;",
      "uniform sampler2D uSurface;",
      "float hash(vec2 p) {",
      "  vec3 q = fract(vec3(p.xyx) * vec3(.1031, .1030, .0973));",
      "  q += dot(q, q.yzx + 33.33);",
      "  return fract((q.x + q.y) * q.z);",
      "}",
      "float noise(vec2 p) {",
      "  vec2 i=floor(p), f=fract(p); f=f*f*(3.0-2.0*f);",
      "  return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),",
      "    mix(hash(i+vec2(0,1)),hash(i+1.0),f.x),f.y);",
      "}",
      "float spot(vec2 p,vec2 center,float radius) {",
      "  vec2 d=(p-center)*vec2(1.12,.90);",
      "  float r=length(d)+.018*noise(d*75.0);",
      "  return .62*(1.0-smoothstep(radius*.36,radius*.65,r))",
      "       + .22*(1.0-smoothstep(radius*.50,radius,r));",
      "}",
      "void main(){",
      "  vec2 p=(vUv-.5)*4.15;",
      "  float r=length(p);",
      "  float t=uSimTime;",
      "  if(r<1.008){",
      "    float z=sqrt(max(0.0,1.0-dot(p,p)));",
      "    vec2 surface=p*(1.0+.22*(1.0-z));",
      "    vec2 flow=vec2(sin(t*.15),cos(t*.13))*.25;",
      "    float turbulence=noise(surface*8.0+flow);",
      "    float cells=noise(surface*34.0+vec2(t*.08,-t*.04)+turbulence*1.9);",
      "    float detail=noise(surface*78.0+flow);",
      "    float heat=smoothstep(.16,.83,cells*.61+turbulence*.31+detail*.08);",
      "    vec3 ember=vec3(.49,.040,.025), orange=vec3(1.0,.38,.085), hot=vec3(1.0,.92,.68);",
      "    vec3 color=mix(ember,orange,heat);",
      "    color=mix(color,hot,smoothstep(.52,.96,heat)*.86);",
      "    if(uHasSurface>.5){",
      "      vec2 uv=vec2(fract(.5+atan(p.x,max(.001,z))/6.283185+t*.0025),.5+asin(clamp(p.y,-1.0,1.0))/3.14159);",
      "      vec3 photo=texture2D(uSurface,uv).rgb;",
      "      color=mix(color,min(vec3(1.0),photo*vec3(1.09,.91,.78)),.51);",
      "    }",
      "    color*=.58+.42*z;",
      "    vec2 drift=vec2(.30*sin(t*.046),.20);",
      "    float umbra=spot(p,drift,.105)+spot(p,drift+vec2(.12,-.055),.067)",
      "      +spot(p,vec2(-.48,-.29)+vec2(.12*sin(t*.031),0),.056);",
      "    umbra+=uActiveRegion*(spot(p,uFlareSite,.086)+.55*spot(p,uFlareSite+vec2(.080,-.038),.046));",
      "    color*=1.0-min(.87,umbra);",
      "    color+=vec3(.46,.14,.025)*smoothstep(.91,1.0,r);",
      "    vec2 flareDelta=(p-uFlareSite)*vec2(1.0,1.5);",
      "    float flareDistance=dot(flareDelta,flareDelta);",
      "    float flash=exp(-flareDistance*40.0)*.42 + exp(-flareDistance*245.0)*.73;",
      "    color+=vec3(1.0,.66,.35)*flash*uFlash;",
      "    gl_FragColor=vec4(color,uOpacity*(1.0-smoothstep(.991,1.008,r)));",
      "  }else{",
      "    vec2 direction=p/r; float d=r-1.0;",
      "    vec2 bend=vec2(-direction.y,direction.x)*d*(.23+.09*sin(direction.x*6.0+t*.11));",
      "    vec2 flowDirection=direction+bend;",
      "    float strands=noise(flowDirection*11.0+vec2(d*.65,t*.046));",
      "    float streams=strands*strands;",
      "    float plume=noise(direction*5.0+vec2(d*1.8,0));",
      "    float chromosphere=(.39+.16*strands)*exp(-d*22.0);",
      "    float corona=(.034+streams*.22+plume*.13)*exp(-d*(4.0-plume*1.55));",
      "    float edge=1.0-smoothstep(.57,1.0,d);",
      "    gl_FragColor=vec4(mix(vec3(1.0,.24,.055),vec3(1.0,.61,.32),clamp(d*2.1,0.0,1.0)),",
      "      (chromosphere+corona)*edge*uOpacity);",
      "  }",
      "}",
    ].join("\n"),
  });
}

export function litPlanetMaterial(map, ring = false) {
  return new ShaderMaterial({
    uniforms: { uMap: { value: map }, uOpacity: { value: 0 } },
    transparent: true,
    depthWrite: !ring,
    ...(ring ? { side: DoubleSide } : {}),
    vertexShader: bodyVertex,
    fragmentShader: [
      "varying vec2 vUv; varying vec3 vNormal; varying vec3 vWorld;",
      "uniform sampler2D uMap; uniform float uOpacity;",
      "void main(){",
      "  vec4 texel=texture2D(uMap,vUv);",
      "  vec3 n=normalize(vNormal), view=normalize(cameraPosition-vWorld);",
      "  float sun=dot(n,normalize(-vWorld));",
      ring ? "  float light=.32+.57*abs(sun)+.11*max(sun,0.0);" : "  float light=mix(.32,1.0,smoothstep(-.16,.82,sun));",
      "  float rim=pow(1.0-clamp(abs(dot(n,view)),0.0,1.0),3.0);",
      "  vec3 color=texel.rgb*light+vec3(.16,.24,.39)*rim*(.20+.41*(1.0-max(sun,0.0)));",
      "  gl_FragColor=vec4(color,texel.a*uOpacity);",
      "}",
    ].join("\n"),
  });
}


export function asteroidMaterial() {
  return new ShaderMaterial({
    uniforms: { uTime: { value: 0 }, uOpacity: { value: 0 }, uPixels: { value: 1 } },
    transparent: true, depthWrite: false,
    vertexShader: [
      "uniform float uTime, uPixels; varying float vTone; varying vec2 vInward;",
      "void main(){",
      "  float r=position.x, a=position.y+(.036+.12/r)*uTime;",
      "  vec4 mv=modelViewMatrix*vec4(cos(a)*r,position.z,sin(a)*r,1.0);",
      "  gl_Position=projectionMatrix*mv;",
      "  float seed=fract(position.y*7.7);",
      "  gl_PointSize=max(1.15, clamp((44.0+62.0*seed)/-mv.z,1.1,3.5)*uPixels);",
      "  vec3 inward=mat3(viewMatrix)*vec3(-cos(a),0.0,-sin(a));",
      "  vInward=normalize(inward.xy+vec2(.001));",
      "  float glint=pow(max(0.0,sin(a*5.0+position.z*17.0+uTime*.13)),9.0);",
      "  vTone=(.36+.42*seed)+glint*(.32+.51*seed);",
      "}",
    ].join("\n"),
    fragmentShader: [
      "uniform float uOpacity; varying float vTone; varying vec2 vInward;",
      "void main(){",
      "  vec2 point=vec2(gl_PointCoord.x,1.0-gl_PointCoord.y)-.5;",
      "  float edge=1.0-smoothstep(.12,.5,length(point));",
      "  float lit=.32+.68*smoothstep(-.12,.23,dot(point,vInward));",
      "  vec3 color=mix(vec3(.37,.40,.46),vec3(1.0,.74,.39),lit);",
      "  gl_FragColor=vec4(color,vTone*edge*uOpacity);",
      "}",
    ].join("\n"),
  });
}

export function zodiacalMaterial() {
  return new ShaderMaterial({
    uniforms: { uOpacity: { value: 0 } },
    transparent: true, depthWrite: false, side: DoubleSide,
    blending: AdditiveBlending,
    vertexShader: uvVertex,
    fragmentShader: [
      "uniform float uOpacity; varying vec2 vUv;",
      "void main(){",
      "  vec2 p=(vUv-.5)*2.0;",
      "  float r=length(p*vec2(1.0,1.3));",
      "  float disk=exp(-2.9*r*r)*(1.0-smoothstep(.65,1.0,r));",
      "  float scatter=exp(-6.4*r*r)*.47;",
      "  float drift=.83+.17*cos(p.x*19.0+p.y*8.0);",
      "  vec3 color=mix(vec3(.89,.36,.13),vec3(1.0,.72,.39),exp(-r*3.6));",
      "  gl_FragColor=vec4(color,(disk*.51+scatter)*drift*uOpacity);",
      "}",
    ].join("\n"),
  });
}
