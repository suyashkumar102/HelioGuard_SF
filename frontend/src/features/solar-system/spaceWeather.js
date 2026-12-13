
import * as THREE from "three";

const TAU = Math.PI * 2;

export function createDeepStars(random, compact) {
  const bands = [
    { count: compact ? 165 : 380, radius: 85, parallax: .08, size: 3.1 },
    { count: compact ? 260 : 590, radius: 144, parallax: .43, size: 2.5 },
    { count: compact ? 390 : 840, radius: 220, parallax: .84, size: 1.7 },
  ];
  const position = [], photometry = [], colors = [], diffraction = [];
  const temperatureTints = [
    [.67, .81, 1], [.86, .93, 1], [1, .98, .92], [1, .79, .52], [1, .67, .45],
  ];
  for (const band of bands) {
    for (let i = 0; i < band.count; i++) {
      const radius = band.radius + random() * 20;
      const azimuth = random() * TAU;
      const y = random() * 2 - 1;
      const plane = Math.sqrt(1 - y * y);
      position.push(radius * Math.cos(azimuth) * plane, radius * y, radius * Math.sin(azimuth) * plane);
      const variation = random();
      const bright = (band.radius < 180 && variation > .986) ? (.57 + random() * .43) : 0;
      photometry.push(band.parallax, band.size * (.68 + variation * .55) + bright * 5.7, (.37 + variation * .60) * (1 - band.parallax * .28));
      colors.push(...temperatureTints[Math.floor(random() * temperatureTints.length)]);
      diffraction.push(bright);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(position, 3));
  geometry.setAttribute("aDepthLight", new THREE.Float32BufferAttribute(photometry, 3));
  geometry.setAttribute("aTint", new THREE.Float32BufferAttribute(colors, 3));
  geometry.setAttribute("aDiffraction", new THREE.Float32BufferAttribute(diffraction, 1));
  const material = new THREE.ShaderMaterial({
    uniforms: { uOpacity: { value: 0 }, uPixels: { value: 1 }, uTime: { value: 0 } },
    transparent: true, depthWrite: false,
    vertexShader: [
      "attribute vec3 aDepthLight, aTint; attribute float aDiffraction;",
      "uniform float uOpacity, uPixels, uTime;",
      "varying vec3 vTint; varying float vLight, vDiffraction;",
      "void main(){",
      "  vec3 p=position+cameraPosition*aDepthLight.x;",
      "  vec4 viewPosition=viewMatrix*vec4(p,1.0);",
      "  gl_Position=projectionMatrix*viewPosition;",
      "  gl_Position.z=gl_Position.w*.9996;",
      "  gl_PointSize=max(1.44,aDepthLight.y*uPixels);",
      "  float plane=smoothstep(.01,.31,abs(normalize(position).y));",
      "  float phase=position.x*.33+position.y*.19+position.z*.13;",
      "  float twinkle=.95+.028*sin(uTime*(.36+aDepthLight.z*.56)+phase)",
      "    +.022*sin(uTime*.19+phase*1.4);",
      "  vLight=uOpacity*aDepthLight.z*mix(.47,1.0,plane)*twinkle;",
      "  vTint=aTint; vDiffraction=aDiffraction;",
      "}",
    ].join("\n"),
    fragmentShader: [
      "varying vec3 vTint; varying float vLight, vDiffraction;",
      "void main(){",
      "  vec2 d=abs(gl_PointCoord-.5);",
      "  float r=length(d);",
      "  float core=1.0-smoothstep(.075,mix(.50,.24,vDiffraction),r);",
      "  float spikes=exp(-min(d.x,d.y)*36.0)*(1.0-smoothstep(.09,.49,max(d.x,d.y)));",
      "  gl_FragColor=vec4(vTint,(core+spikes*vDiffraction*.64)*vLight);",
      "}",
    ].join("\n"),
  });
  const points = new THREE.Points(geometry, material);
  points.frustumCulled = false;
  points.renderOrder = -4;
  return points;
}

// Both ribbons and particles evaluate the same event analytically at the current simulation time.
export function createSolarWeather(random, compact) {
  const group = new THREE.Group();
  const ribbons = [0.46, 0.64, 0.83].map((height, i) => {
    const geometry = new THREE.BufferGeometry();
    const samples = 30;
    const position = new Float32Array(samples * 2 * 3);
    const colors = new Float32Array(position.length);
    const index = [];
    for (let step = 0; step < samples - 1; step++) {
      const start = step * 2;
      index.push(start, start + 1, start + 2, start + 1, start + 3, start + 2);
    }
    geometry.setAttribute("position", new THREE.BufferAttribute(position, 3).setUsage(THREE.DynamicDrawUsage));
    geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3).setUsage(THREE.DynamicDrawUsage));
    geometry.setIndex(index);
    const material = new THREE.MeshBasicMaterial({
      vertexColors: true, transparent: true, depthWrite: false, side: THREE.DoubleSide,
      blending: THREE.AdditiveBlending,
    });
    const mesh = new THREE.Mesh(geometry, material);
    mesh.frustumCulled = false;
    mesh.rotation.y = i * .31;
    group.add(mesh);
    return { geometry, position, colors, samples, material, height, phase: i * 1.41 };
  });

  const seeds = [];
  for (let i = 0; i < (compact ? 55 : 104); i++) seeds.push(random(), random(), random());
  const particles = new THREE.BufferGeometry();
  particles.setAttribute("position", new THREE.Float32BufferAttribute(seeds, 3));
  const pulseMaterial = new THREE.ShaderMaterial({
    uniforms: { uRadius: { value: 0 }, uOpacity: { value: 0 }, uPixels: { value: 1 } },
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    vertexShader: [
      "uniform float uRadius, uOpacity, uPixels;",
      "varying float vLight;",
      "void main(){",
      "  float a=(position.x-.5)*1.47;",
      "  float spread=(position.y-.6)*.21*uRadius;",
      "  float radius=uRadius+spread;",
      "  vec3 p=vec3(radius*cos(a),(position.z-.5)*radius*.19,radius*sin(a));",
      "  vec4 mv=modelViewMatrix*vec4(p,1.0);",
      "  gl_Position=projectionMatrix*mv;",
      "  gl_PointSize=max(1.0,(1.75+position.z*1.65)*uPixels);",
      "  vLight=uOpacity*(.2+.8*position.z)*(1.0-abs(a)*.65);",
      "}",
    ].join("\n"),
    fragmentShader: [
      "varying float vLight;",
      "void main(){",
      "  float alpha=1.0-smoothstep(.07,.49,length(gl_PointCoord-.5));",
      "  gl_FragColor=vec4(1.0,.55,.28,alpha*vLight);",
      "}",
    ].join("\n"),
  });
  const pulse = new THREE.Points(particles, pulseMaterial);
  pulse.frustumCulled = false;
  group.add(pulse);

  let previousTime = -1;
  return {
    group,
    resize(pixelRatio) { pulseMaterial.uniforms.uPixels.value = pixelRatio; },
    update(time, event, opacity) {
      group.rotation.y = event.longitude;
      pulse.visible = event.waveOpacity > 0;
      pulseMaterial.uniforms.uRadius.value = event.radius;
      pulseMaterial.uniforms.uOpacity.value = event.waveOpacity * opacity * 1.18;
      ribbons.forEach(ribbon => {
        ribbon.material.opacity = opacity * event.loopFade * (.42 + event.opacity * .46);
        if (time === previousTime) return;
        const { geometry, position, colors, samples, height, phase } = ribbon;
        for (let step = 0; step < samples; step++) {
          const fraction = step / (samples - 1);
          const across = (fraction * 2 - 1) * .77;
          const arch = Math.sin(Math.PI * fraction);
          const sway = Math.sin(time * .83 + phase + fraction * 4.4);
          const radial = 4.04 + arch * (1.3 * height + .09 * sway + .53 * event.opacity);
          const offset = Math.sin(time * .62 + phase - fraction * 4) * .19 * arch;
          const energy = (.16 + .84 * arch) * (.81 + .19 * Math.sin(time * 1.76 - fraction * 9 + phase));
          for (let edge = 0; edge < 2; edge++) {
            const i = (step * 2 + edge) * 3;
            const width = .023 + .039 * arch + .032 * event.opacity;
            position[i] = radial + (edge === 0 ? -width : width);
            position[i + 1] = across;
            position[i + 2] = offset;
            colors[i] = energy;
            colors[i + 1] = energy * (.27 + .34 * event.opacity);
            colors[i + 2] = energy * (.10 + .25 * event.opacity);
          }
        }
        geometry.attributes.position.needsUpdate = true;
        geometry.attributes.color.needsUpdate = true;
      });
      previousTime = time;
    },
  };
}


export function createOrbitTrack(points, viewport) {
  const positions = [], tangents = [], sides = [], indices = [];
  const tangent = new THREE.Vector3();
  const segmentCount = points.length - 1;
  points.forEach((point, i) => {
    const prev = points[(i - 1 + segmentCount) % segmentCount];
    const next = points[(i + 1) % segmentCount];
    tangent.subVectors(next, prev).normalize();
    positions.push(point.x, point.y, point.z, point.x, point.y, point.z);
    tangents.push(tangent.x, tangent.y, tangent.z, tangent.x, tangent.y, tangent.z);
    sides.push(-1, 1);
    if (i < segmentCount) {
      const j = i * 2;
      indices.push(j, j + 1, j + 2, j + 1, j + 3, j + 2);
    }
  });
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute("aTangent", new THREE.Float32BufferAttribute(tangents, 3));
  geometry.setAttribute("aSide", new THREE.Float32BufferAttribute(sides, 1));
  geometry.setIndex(indices);
  geometry.setDrawRange(0, 0);
  const material = new THREE.ShaderMaterial({
    uniforms: { uOpacity: { value: .14 }, uViewport: { value: viewport } },
    transparent: true, depthWrite: false, side: THREE.DoubleSide,
    vertexShader: [
      "attribute vec3 aTangent; attribute float aSide;",
      "uniform vec2 uViewport;",
      "varying float vSide, vDepth;",
      "void main(){",
      "  vec4 view=modelViewMatrix*vec4(position,1.0);",
      "  vec4 clip=projectionMatrix*view;",
      "  vec4 along=projectionMatrix*modelViewMatrix*vec4(position+aTangent,1.0);",
      "  vec2 tangent=(along.xy*clip.w-clip.xy*along.w)*uViewport;",
      "  vec2 normal=vec2(-tangent.y,tangent.x)/max(.001,length(tangent));",
      "  clip.xy+=normal*aSide*3.0*clip.w/uViewport;",
      "  gl_Position=clip; vSide=aSide; vDepth=-view.z;",
      "}",
    ].join("\n"),
    fragmentShader: [
      "uniform float uOpacity; varying float vSide, vDepth;",
      "void main(){",
      "  float feather=1.0-smoothstep(.09,1.0,abs(vSide));",
      "  float fade=1.0-.77*smoothstep(28.0,109.0,vDepth);",
      "  gl_FragColor=vec4(.76,.81,.91,feather*fade*uOpacity);",
      "}",
    ].join("\n"),
  });
  const track = new THREE.Mesh(geometry, material);
  track.renderOrder = -1;
  return track;
}
