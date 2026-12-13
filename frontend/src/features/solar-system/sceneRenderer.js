import * as THREE from "three";
import earthTextureUrl from "../../../assets/planets/earth-blue-marble.jpg";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";

import { eruptionAt, rippleStrengthAt, seededRandom } from "./simulationClock";
import { asteroidMaterial, litPlanetMaterial, sunMaterial, zodiacalMaterial } from "./sceneShaders";
import { createDeepStars, createOrbitTrack, createSolarWeather } from "./spaceWeather";
import sunTexture from "../../../assets/sun.jpg";
import cloudTexture from "../../../assets/planets/earth_clouds.png";
import nightTexture from "../../../assets/planets/earth_night.jpg";
import saturnRing from "../../../assets/planets/saturn_ring.png";

const planetImages = import.meta.glob(
  "../../../assets/planets/{mercury,venus,mars,jupiter,saturn,uranus,neptune}.jpg",
  { eager: true, import: "default", query: "?url" },
);
import { planetSurface, ringSurface } from "./surfaceMaterials";

const PLANET_SPECS = [
  {
    id: "mercury",
    name: "Mercury",
    a: 6.2,
    e: 0.14,
    inc: 0.08,
    speed: 0.24,
    radius: 0.26,
    tilt: 0.03,
    spin: 0.08,
    color: 0x9c958d,
    facts: {
      diameter: "4,879 km",
      day: "58.6 Earth days",
      year: "88.0 days",
      au: "0.39 AU",
      temp: "167 °C",
    },
  },
  {
    id: "venus",
    name: "Venus",
    a: 8.6,
    e: 0.01,
    inc: 0.04,
    speed: 0.14,
    radius: 0.44,
    tilt: 177.4,
    spin: -0.04,
    color: 0xd9b37c,
    facts: {
      diameter: "12,104 km",
      day: "243.0 Earth days",
      year: "224.7 days",
      au: "0.72 AU",
      temp: "464 °C",
    },
  },
  {
    id: "earth",
    name: "Earth",
    a: 11.8,
    e: 0.02,
    inc: 0.0,
    speed: 0.095,
    radius: 0.48,
    tilt: 23.4,
    spin: 0.55,
    color: 0x3b6ea5,
    isEarth: true,
    facts: {
      diameter: "12,742 km",
      day: "23.9 hours",
      year: "365.25 days",
      au: "1.00 AU",
      temp: "15 °C",
    },
  },
  {
    id: "mars",
    name: "Mars",
    a: 15.2,
    e: 0.07,
    inc: 0.03,
    speed: 0.062,
    radius: 0.34,
    tilt: 25.2,
    spin: 0.52,
    color: 0xc1603d,
    facts: {
      diameter: "6,779 km",
      day: "24.6 hours",
      year: "687.0 days",
      au: "1.52 AU",
      temp: "-65 °C",
    },
  },
  {
    id: "jupiter",
    name: "Jupiter",
    a: 22.8,
    e: 0.04,
    inc: 0.02,
    speed: 0.028,
    radius: 1.25,
    tilt: 3.1,
    spin: 1.15,
    color: 0xc9a882,
    facts: {
      diameter: "139,820 km",
      day: "9.9 hours",
      year: "11.86 years",
      au: "5.20 AU",
      temp: "-110 °C",
    },
  },
  {
    id: "saturn",
    name: "Saturn",
    a: 29.5,
    e: 0.05,
    inc: 0.04,
    speed: 0.018,
    radius: 1.05,
    tilt: 26.7,
    spin: 1.05,
    color: 0xdcc599,
    hasRings: true,
    facts: {
      diameter: "116,460 km",
      day: "10.7 hours",
      year: "29.45 years",
      au: "9.58 AU",
      temp: "-140 °C",
    },
  },
  {
    id: "uranus",
    name: "Uranus",
    a: 36.0,
    e: 0.04,
    inc: 0.02,
    speed: 0.011,
    radius: 0.72,
    tilt: 97.8,
    spin: -0.75,
    color: 0x8cc6d4,
    facts: {
      diameter: "50,724 km",
      day: "17.2 hours",
      year: "84.0 years",
      au: "19.20 AU",
      temp: "-195 °C",
    },
  },
  {
    id: "neptune",
    name: "Neptune",
    a: 42.0,
    e: 0.01,
    inc: 0.03,
    speed: 0.0075,
    radius: 0.7,
    tilt: 28.3,
    spin: 0.78,
    color: 0x456cb3,
    facts: {
      diameter: "49,244 km",
      day: "16.1 hours",
      year: "164.8 years",
      au: "30.05 AU",
      temp: "-200 °C",
    },
  },
];

export function createScene(root, { wake, isActive, onOpenLive, prefersReducedMotion }) {
  const find = id => root.querySelector("#" + id);
  const listeners = new AbortController();
  const listen = (target, type, handler) => target?.addEventListener(type, handler, { signal: listeners.signal });
const solarCanvas = find("solar-canvas");
const hoverLabel = find("planet-hover-label");
const hoverNameEl = find("hover-name");
const hoverAuEl = find("hover-au");
const planetDrawer = find("planet-drawer");
const drawerNameEl = find("drawer-planet-name");
const drawerKickerEl = find("drawer-kicker");
const drawerFactsEl = find("drawer-facts");
const drawerHelioEl = find("drawer-helioguard");
const drawerBackBtn = find("drawer-back-btn");
const drawerForecastLink = find("drawer-forecast-link");
const timeButtons = root.querySelectorAll(".time-btn");


  if (!solarCanvas) throw new Error("Missing solar system canvas");

  const isMobile = window.innerWidth <= 768;
  const qualityScales = [1, .82, .69, .58];
  let quality = 0;
  let slowFrames = 0;
  let controlsMoving = false;
  const renderer = new THREE.WebGLRenderer({
    canvas: solarCanvas,
    alpha: true,
    antialias: false,
    powerPreference: "high-performance",
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.25) * qualityScales[quality]);
  renderer.setSize(window.innerWidth, window.innerHeight);
  renderer.setClearColor(0x000000, 0);
  renderer.toneMapping = THREE.NoToneMapping;

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(
    44,
    window.innerWidth / window.innerHeight,
    0.1,
    600
  );

  const DEFAULT_CAM_POS = new THREE.Vector3();
  const DEFAULT_TARGET = new THREE.Vector3();
  let compact = isMobile;
  function frameSystem(width) {
    compact = width <= 768;
    const shift = compact ? 0 : -Math.min(17, 5.05 * width / window.innerHeight);
    DEFAULT_CAM_POS.set(shift, compact ? 20 : 14, compact ? 42 : 32);
    DEFAULT_TARGET.set(shift, compact ? -10 : 0.5, 0);
  }
  frameSystem(window.innerWidth);
  camera.position.copy(DEFAULT_CAM_POS);

  let controls = null;
  if (typeof OrbitControls !== "undefined") {
    controls = new OrbitControls(camera, renderer.domElement);
    controls.target.copy(DEFAULT_TARGET);
    controls.enableDamping = true;
    controls.dampingFactor = 0.05;
    controls.enablePan = false;
    controls.minDistance = 4.2;
    controls.maxDistance = 115;
  }

  // Keep the parallax offset out of OrbitControls and use the rendered camera for picking.
  const renderCamera = camera.clone();
  const parallaxOffset = new THREE.Vector3();
  const pointerOffset = new THREE.Vector2();
  const parallax = new THREE.Vector2();
  const desiredParallax = new THREE.Vector2();
  let scrollFraction = 0;
  let parallaxMoving = false;

  function trackScroll() {
    scrollFraction = Math.max(0, Math.min(1, window.scrollY / window.innerHeight));
    if (isActive()) wake();
  }
  listen(window, "scroll", trackScroll);
  if (!prefersReducedMotion) {
    listen(window, "pointermove", event => {
      if (event.pointerType !== "mouse" || !isActive() || window.innerWidth <= 768) return;
      pointerOffset.set(event.clientX / window.innerWidth * 2 - 1, 1 - event.clientY / window.innerHeight * 2);
      wake();
    });
    listen(document, "pointerleave", () => {
      pointerOffset.set(0, 0);
      if (isActive()) wake();
    });
  }
  trackScroll();

  const texLoader = new THREE.TextureLoader();
  const textures = new Set();
  const random = seededRandom(58231);
  let disposed = false;
  function loadTexture(url, onReady) {
    if (!url) return;
    textures.add(texLoader.load(url, texture => {
      if (disposed) { texture.dispose(); return; }
      onReady(texture);
      wake();
    }, undefined, () => {}));
  }

  const stars = createDeepStars(seededRandom(58231), isMobile);
  scene.add(stars);

  // Lighting: Sun PointLight at center + subtle ambient fill
  const sunLight = new THREE.PointLight(0xfff1d6, 2.7, 240, 0.32);
  scene.add(sunLight);
  scene.add(new THREE.AmbientLight(0xb2c5ed, 0.40));

  const zodiacal = new THREE.Mesh(new THREE.PlaneGeometry(51, 35), zodiacalMaterial());
  zodiacal.rotation.x = -Math.PI / 2;
  zodiacal.position.y = -.24;
  zodiacal.renderOrder = -1;
  scene.add(zodiacal);

  // Blend the recovered surface with animated granulation and the corona.
  const sunUniforms = {
    uSimTime: { value: 0 }, uOpacity: { value: 0 },
    uSurface: { value: null }, uHasSurface: { value: 0 },
    uFlareSite: { value: new THREE.Vector2() }, uFlash: { value: 0 }, uActiveRegion: { value: 0 },
  };
  const sunBillboard = new THREE.Mesh(new THREE.PlaneGeometry(17, 17), sunMaterial(sunUniforms));
  sunBillboard.userData.isSun = true;
  scene.add(sunBillboard);
  loadTexture(sunTexture, texture => {
    sunUniforms.uSurface.value = texture;
    sunUniforms.uHasSurface.value = 1;
  });

  const weather = createSolarWeather(seededRandom(43430), isMobile);
  scene.add(weather.group);
  const activeRegion = new THREE.Vector3();
  const windPositions = new Float32Array(64 * 3);
  const windGeometry = new THREE.BufferGeometry();
  windGeometry.setAttribute("position", new THREE.BufferAttribute(windPositions, 3));
  const wind = new THREE.Points(windGeometry, new THREE.PointsMaterial({
    color: 0xffb580, size: 0.07, transparent: true, opacity: 0.20, depthWrite: false,
  }));
  wind.frustumCulled = false;
  scene.add(wind);

  // Helper: create elliptical orbit line with drawRange support
  const ORBIT_SEGMENTS = 160;
  const orbitViewport = new THREE.Vector2(window.innerWidth, window.innerHeight);
  function createOrbitLine(spec) {
    const pts = [];
    const b = spec.a * Math.sqrt(1 - spec.e * spec.e);
    const cOffset = spec.a * spec.e;
    for (let i = 0; i <= ORBIT_SEGMENTS; i++) {
      const theta = (i / ORBIT_SEGMENTS) * Math.PI * 2;
      const x = spec.a * Math.cos(theta) - cOffset;
      const z = b * Math.sin(theta);
      const y = Math.sin(theta) * spec.inc * spec.a;
      pts.push(new THREE.Vector3(x, y, z));
    }
    const track = createOrbitTrack(pts, orbitViewport);
    scene.add(track);
    return track;
  }

  // Build all 8 planets
  const planets = [];
  const pickables = [sunBillboard];

  PLANET_SPECS.forEach((spec, idx) => {
    const orbitLine = createOrbitLine(spec);
    const pivot = new THREE.Group();
    scene.add(pivot);

    const tiltGroup = new THREE.Group();
    tiltGroup.rotation.z = THREE.MathUtils.degToRad(spec.tilt);
    pivot.scale.setScalar(1.38);
    pivot.add(tiltGroup);

    let mesh;
    let earthUniforms = null;
    let moonPivot = null;
    let bowShock = null;
    const earthSatellites = [];

    if (spec.isEarth) {
      earthUniforms = {
        uDayTex: { value: null },
        uCloudTex: { value: null }, uHasCloud: { value: 0 },
        uNightTex: { value: null }, uHasNight: { value: 0 },
        uSimTime: { value: 0 },
        uHasDay: { value: 0 },
        uOpacity: { value: 0 },
      };

      const earthMat = new THREE.ShaderMaterial({
        uniforms: earthUniforms,
        transparent: true,
        vertexShader: `
          varying vec2 vUv;
          varying vec3 vWorldNormal;
          varying vec3 vWorldPos;
          void main() {
            vUv = uv;
            vec4 wp = modelMatrix * vec4(position, 1.0);
            vWorldPos = wp.xyz;
            vWorldNormal = normalize(mat3(modelMatrix) * normal);
            gl_Position = projectionMatrix * viewMatrix * wp;
          }
        `,
        fragmentShader: `
          uniform sampler2D uDayTex, uCloudTex, uNightTex;
          uniform float uHasCloud, uHasNight;
          uniform float uSimTime;
          uniform float uHasDay;
          uniform float uOpacity;
          varying vec2 vUv;
          varying vec3 vWorldNormal;
          varying vec3 vWorldPos;
          void main() {
            vec3 toSun = normalize(-vWorldPos);
            float ndotl = dot(normalize(vWorldNormal), toSun);
            float dayFactor = smoothstep(-0.19, 0.28, ndotl);

            vec3 surface = uHasDay > 0.5 ? texture2D(uDayTex, vUv).rgb : vec3(0.18, 0.36, 0.62);
            vec3 dayCol = surface * (0.30 + 0.70 * max(0.0, ndotl));

            vec2 cloudUv = vUv * vec2(27.0, 19.0);
            cloudUv.x -= uSimTime * 0.025;
            float clouds = sin(cloudUv.x + 2.2 * sin(cloudUv.y)) + sin(cloudUv.y * 1.35 + cloudUv.x * 0.73);
            float cloudMask = uHasCloud > 0.5
              ? smoothstep(0.08, 0.86, texture2D(uCloudTex, vec2(fract(vUv.x - uSimTime * 0.0017 + sin(vUv.y * 15.0 + uSimTime * .075) * .008), vUv.y)).r)
              : smoothstep(1.31, 1.94, clouds);
            dayCol = mix(dayCol, vec3(0.87, 0.93, 1.0) * (0.30 + 0.70 * max(0.0, ndotl)),
              cloudMask * 0.49);
            vec3 nightCol = vec3(0.035, 0.071, 0.14) + surface * vec3(0.25, 0.33, 0.41);

            if (uHasNight > 0.5) nightCol += texture2D(uNightTex, vUv).rgb * vec3(0.45, 0.31, 0.18);
            vec3 col = mix(nightCol, dayCol, dayFactor);
            gl_FragColor = vec4(col, uOpacity);
          }
        `,
      });

      mesh = new THREE.Mesh(new THREE.SphereGeometry(spec.radius, 36, 36), earthMat);
      tiltGroup.add(mesh);

      loadTexture(earthTextureUrl, texture => {
        earthUniforms.uDayTex.value = texture;
        earthUniforms.uHasDay.value = 1;
      });
      loadTexture(cloudTexture, texture => {
        earthUniforms.uCloudTex.value = texture;
        earthUniforms.uHasCloud.value = 1;
      });
      loadTexture(nightTexture, texture => {
        earthUniforms.uNightTex.value = texture;
        earthUniforms.uHasNight.value = 1;
      });

      // Thin Blue Atmosphere Rim (Fresnel Shader)
      const atmoMat = new THREE.ShaderMaterial({
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        side: THREE.BackSide,
        vertexShader: `
          varying vec3 vNormal;
          varying vec3 vView;
          void main() {
            vec4 mv = modelViewMatrix * vec4(position, 1.0);
            vNormal = normalize(normalMatrix * normal);
            vView = normalize(-mv.xyz);
            gl_Position = projectionMatrix * mv;
          }
        `,
        fragmentShader: `
          varying vec3 vNormal;
          varying vec3 vView;
          void main() {
            float bend = 1.0 - clamp(abs(dot(normalize(vNormal), normalize(vView))), 0.0, 1.0);
            float halo = bend * bend * bend * bend;
            gl_FragColor = vec4(0.21, 0.57, 1.0, halo * 0.44);
          }
        `,
      });
      tiltGroup.add(new THREE.Mesh(new THREE.SphereGeometry(spec.radius * 1.058, 28, 28), atmoMat));

      bowShock = new THREE.Line(
        new THREE.BufferGeometry().setFromPoints(Array.from({ length: 21 }, (_, i) => {
          const angle = (i / 20 - 0.5) * 2.2;
          return new THREE.Vector3(Math.cos(angle) * spec.radius * 1.62, 0, Math.sin(angle) * spec.radius * 2.15);
        })),
        new THREE.LineBasicMaterial({ color: 0x75c4f4, transparent: true, opacity: 0.28 })
      );
      pivot.add(bowShock);

      // Moon
      moonPivot = new THREE.Group();
      pivot.add(moonPivot);
      const moonMat = new THREE.MeshStandardMaterial({ color: 0x9b9b9b, roughness: 0.9 });
      const moon = new THREE.Mesh(new THREE.SphereGeometry(0.12, 18, 18), moonMat);
      moon.position.set(1.15, 0.06, 0);
      moonPivot.add(moon);

      // 3 Tiny Satellites around Earth (visible when zoomed in)
      for (let s = 0; s < 3; s++) {
        const satPivot = new THREE.Group();
        satPivot.rotation.z = (s - 1) * 0.55;
        satPivot.rotation.x = s * 0.4;
        const satGroup = new THREE.Group();
        const body = new THREE.Mesh(
          new THREE.BoxGeometry(0.028, 0.028, 0.04),
          new THREE.MeshBasicMaterial({ color: 0xe8ecf2 })
        );
        const wing = new THREE.Mesh(
          new THREE.BoxGeometry(0.11, 0.005, 0.025),
          new THREE.MeshBasicMaterial({ color: 0x60a5fa })
        );
        satGroup.add(body, wing);
        satGroup.position.set(spec.radius + 0.14 + s * 0.05, 0, 0);
        satPivot.add(satGroup);
        pivot.add(satPivot);
        earthSatellites.push({ pivot: satPivot, speed: 0.9 + s * 0.35 });
      }
    } else {
      const pMat = litPlanetMaterial(planetSurface(spec));
      textures.add(pMat.uniforms.uMap.value);
      loadTexture(planetImages["../../../assets/planets/" + spec.id + ".jpg"], texture => {
        pMat.uniforms.uMap.value = texture;
      });
      mesh = new THREE.Mesh(new THREE.SphereGeometry(spec.radius, 32, 32), pMat);
      tiltGroup.add(mesh);

    }

    if (spec.hasRings) {
      const innerR = spec.radius * 1.35;
      const outerR = spec.radius * 2.35;
      const ringGeo = new THREE.RingGeometry(innerR, outerR, 64);
      const ringUv = ringGeo.attributes.uv;
      const ringPos = ringGeo.attributes.position;
      for (let i = 0; i < ringUv.count; i++) {
        const radius = Math.hypot(ringPos.getX(i), ringPos.getY(i));
        ringUv.setXY(i, (radius - innerR) / (outerR - innerR), 0.5);
      }
      const ringMat = litPlanetMaterial(ringSurface(), true);
      textures.add(ringMat.uniforms.uMap.value);
      ringMat.uniforms.uOpacity.value = 0.88;
      loadTexture(saturnRing, texture => { ringMat.uniforms.uMap.value = texture; });
      const ringMesh = new THREE.Mesh(ringGeo, ringMat);
      ringMesh.rotation.x = Math.PI / 2;
      tiltGroup.add(ringMesh);

    }

    mesh.userData = { planetIndex: idx };
    pickables.push(mesh);

    planets.push({
      spec,
      orbitLine,
      pivot,
      mesh,
      earthUniforms,
      moonPivot,
      bowShock,
      earthSatellites,
      angle: [2.5, 0.65, 5.31, 4.3, 5.48, 4.45, 5.18, 4.9][idx],
    });
  });

  // Use one point pass to keep the belt quiet and avoid per-frame matrix uploads.
  const asteroidCount = isMobile ? 590 : 1320;
  const asteroidOrbits = new Float32Array(asteroidCount * 3);
  for (let i = 0; i < asteroidCount; i++) {
    asteroidOrbits[i * 3] = 17.6 + random() * 2.8;
    asteroidOrbits[i * 3 + 1] = random() * Math.PI * 2;
    asteroidOrbits[i * 3 + 2] = (random() - 0.5) * 0.94;
  }
  const beltGeo = new THREE.BufferGeometry();
  beltGeo.setAttribute("position", new THREE.BufferAttribute(asteroidOrbits, 3));
  const astMat = asteroidMaterial();
  const belt = new THREE.Points(beltGeo, astMat);
  belt.frustumCulled = false;
  scene.add(belt);

  // Simulation Speed & Interaction State
  let simSpeed = prefersReducedMotion ? 0 : 1;
  let hoveredIndex = -1;
  let sunHovered = false;
  let currentEruption = eruptionAt(0);
  let earthRipple = 0;
  let selectedIndex = -1;
  let driftTime = 0;
  let flyState = null;
  let isDragging = false;
  let pointerDownPos = { x: 0, y: 0 };

  if (controls) {
    controls.addEventListener("start", () => {
      isDragging = true;
    });
    controls.addEventListener("end", () => {
      isDragging = false;
    });
  }

  function setSpeed(speed) {
    simSpeed = speed;
    timeButtons.forEach(button => {
      const pressed = Number(button.dataset.speed) === speed;
      button.classList.toggle("is-active", pressed);
      button.setAttribute("aria-pressed", String(pressed));
    });
    wake();
  }

  setSpeed(simSpeed);
  timeButtons.forEach(button => {
    listen(button, "click", () => setSpeed(Number(button.dataset.speed)));
  });

  const raycaster = new THREE.Raycaster();
  const pointerNdc = new THREE.Vector2();

  const sunUvCenter = new THREE.Vector2(0.5, 0.5);
  function updateHoverDetail() {
    if (!hoverAuEl) return;
    const detail = sunHovered
      ? (currentEruption.opacity > 0.12 ? "Simulated flare" : "Active region · simulation")
      : hoveredIndex === 2
        ? (earthRipple > 0.16 ? "Simulated ripple at bow shock" : "Sunward bow shock · illustration")
        : planets[hoveredIndex]?.spec.facts.au;
    if (detail && hoverAuEl.textContent !== detail) hoverAuEl.textContent = detail;
  }

  function updatePlanetHover(clientX, clientY) {
    const rect = solarCanvas.getBoundingClientRect();
    pointerNdc.x = ((clientX - rect.left) / rect.width) * 2 - 1;
    pointerNdc.y = -((clientY - rect.top) / rect.height) * 2 + 1;
    raycaster.setFromCamera(pointerNdc, renderCamera);
    const hit = raycaster.intersectObjects(pickables, false).find(result =>
      !result.object.userData.isSun || result.uv.distanceTo(sunUvCenter) <= 0.25);
    sunHovered = Boolean(hit?.object.userData.isSun);
    hoveredIndex = hit && !sunHovered ? hit.object.userData.planetIndex : -1;
    if (hit) {
      document.body.classList.add("cursor-hover");
      if (hoverLabel && hoverNameEl && hoverAuEl) {
        hoverNameEl.textContent = sunHovered ? "Sun" : planets[hoveredIndex].spec.name;
        updateHoverDetail();
        const edge = clientX > rect.right - 225;
        hoverLabel.style.left = (edge ? Math.max(rect.left + 14, clientX - 215) : clientX) + "px";
        hoverLabel.style.top = Math.max(rect.top + 25, clientY) + "px";
        hoverLabel.hidden = false;
      }
    } else {
      document.body.classList.remove("cursor-hover");
      if (hoverLabel) hoverLabel.hidden = true;
    }

    planets.forEach((p, idx) => {
      p.orbitLine.material.uniforms.uOpacity.value = idx === hoveredIndex || idx === selectedIndex ? .42 : .14;
    });
  }

  listen(solarCanvas, "pointermove", (e) => {
    updatePlanetHover(e.clientX, e.clientY);
  });

  listen(solarCanvas, "pointerdown", (e) => {
    pointerDownPos = { x: e.clientX, y: e.clientY };
  });

  listen(solarCanvas, "pointerup", (e) => {
    const moved = Math.hypot(e.clientX - pointerDownPos.x, e.clientY - pointerDownPos.y);
    if (moved > 6) return;
    updatePlanetHover(e.clientX, e.clientY);
    if (hoveredIndex >= 0) {
      selectPlanet(hoveredIndex);
    }
  });

  function planetCameraOffset(position, distance, out = new THREE.Vector3()) {
    const radius = Math.hypot(position.x, position.z) || 1;
    const x = -position.x / radius;
    const z = -position.z / radius;
    return out.set(distance * (x * 0.72 + z * 0.91), distance * 0.42, distance * (z * 0.72 - x * 0.91));
  }

  function selectPlanet(idx) {
    selectedIndex = idx;
    if (bodyPicker) bodyPicker.value = String(idx);
    const p = planets[idx];
    const worldPos = p.pivot.position.clone();
    const offsetDist = Math.max(1.8, p.spec.radius * p.pivot.scale.x * (compact ? 7.6 : 4.2));
    const targetCam = worldPos.clone().add(planetCameraOffset(worldPos, offsetDist));

    flyState = {
      startTime: performance.now(),
      duration: 1050,
      fromPos: camera.position.clone(),
      toPos: targetCam,
      fromTarget: controls ? controls.target.clone() : DEFAULT_TARGET.clone(),
      toTarget: worldPos,
      trackIndex: idx,
      distance: offsetDist,
    };

    wake();

    // Populate info panel
    if (drawerNameEl && drawerKickerEl && drawerFactsEl && drawerHelioEl && planetDrawer) {
      drawerKickerEl.textContent = `PLANET 0${idx + 1} // SOLAR SYSTEM`;
      drawerNameEl.textContent = p.spec.name;
      const f = p.spec.facts;
      drawerFactsEl.innerHTML = `
        <tr><td>Diameter</td><td>${f.diameter}</td></tr>
        <tr><td>Day length</td><td>${f.day}</td></tr>
        <tr><td>Year length</td><td>${f.year}</td></tr>
        <tr><td>Distance from Sun</td><td>${f.au}</td></tr>
        <tr><td>Avg. temperature</td><td>${f.temp}</td></tr>
      `;
      drawerHelioEl.hidden = !p.spec.isEarth;
      planetDrawer.inert = false;
      planetDrawer.classList.add("is-open");
      planetDrawer.setAttribute("aria-hidden", "false");
      document.body.classList.add("drawer-open-mobile");
    }
  }

  const bodyPicker = find("solar-body-picker");
  listen(bodyPicker, "change", () => {
    if (bodyPicker.value === "") resetToSystemView();
    else selectPlanet(Number(bodyPicker.value));
  });
  if (controls) controls.addEventListener("change", wake);
  listen(solarCanvas, "pointermove", wake);
  listen(solarCanvas, "pointerleave", () => {
    hoveredIndex = -1;
    sunHovered = false;
    document.body.classList.remove("cursor-hover");
    if (hoverLabel) hoverLabel.hidden = true;
    wake();
  });

  function resetToSystemView(resetAll = false) {
    selectedIndex = -1;
    if (bodyPicker) bodyPicker.value = "";
    if (resetAll) {
      hoveredIndex = -1;

      if (hoverLabel) hoverLabel.hidden = true;
      planets.forEach((p) => {
        p.orbitLine.material.uniforms.uOpacity.value = .14;
      });
      document.body.classList.remove("cursor-hover");
    }
    if (planetDrawer) {
      if (planetDrawer.contains(document.activeElement)) bodyPicker?.focus();
      planetDrawer.inert = true;
      planetDrawer.classList.remove("is-open");
      planetDrawer.setAttribute("aria-hidden", "true");
    }
    document.body.classList.remove("drawer-open-mobile");
    flyState = {
      startTime: performance.now(),
      duration: 870,
      fromPos: camera.position.clone(),
      toPos: DEFAULT_CAM_POS.clone(),
      fromTarget: controls ? controls.target.clone() : new THREE.Vector3(),
      toTarget: DEFAULT_TARGET.clone(),
      trackIndex: -1,
    };
    wake();
  }

  if (drawerBackBtn) listen(drawerBackBtn, "click", () => resetToSystemView(false));

  const resetViewBtn = find("reset-view-btn");
  if (resetViewBtn) {
    listen(resetViewBtn, "click", (e) => {
      e.preventDefault();
      resetToSystemView(true);
    });
  }

  listen(document, "keydown", (e) => {
    if (
      isActive() && e.key.toLowerCase() === "r" &&
      !e.metaKey &&
      !e.ctrlKey &&
      !e.altKey &&
      !(e.target instanceof Element && e.target.closest("input, textarea, select"))
    ) {
      resetToSystemView(true);
    }
  });

  if (drawerForecastLink) {
    listen(drawerForecastLink, "click", () => {
      resetToSystemView(false);
      onOpenLive();
    });
  }

  // Intro sequencing state (~3.2s)
  const introStart = performance.now();
  const previousTrackedPosition = new THREE.Vector3();
  const trackedOffset = new THREE.Vector3();
  let lastWindTime = null;

  function resize() {
    const w = window.innerWidth;
    const h = window.innerHeight;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.25) * qualityScales[quality]);
    renderer.setSize(w, h);
    stars.material.uniforms.uPixels.value = renderer.getPixelRatio();
    weather.resize(renderer.getPixelRatio());
    orbitViewport.set(w, h);
    astMat.uniforms.uPixels.value = renderer.getPixelRatio();
    if ((w <= 768) !== compact) {
      frameSystem(w);
      if (selectedIndex === -1) {
        camera.position.copy(DEFAULT_CAM_POS);
        controls?.target.copy(DEFAULT_TARGET);
      }
    }
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }

  function update(elapsedSec, dt) {
    const introAge = (performance.now() - introStart) / 1000;
    if (quality < qualityScales.length - 1 && introAge > 2 && simSpeed > 0) {
      slowFrames = dt > .022 ? slowFrames + 1 : Math.max(0, slowFrames - 2);
      if (slowFrames >= 28) {
        quality += 1;
        slowFrames = 0;
        resize();
      }
    }
    const starAlpha = prefersReducedMotion ? 1 : Math.min(1, introAge / 1.2);
    const sunAlpha = prefersReducedMotion ? 1 : Math.min(1, Math.max(0, (introAge - 0.3) / 1.2));
    const planetAlpha = prefersReducedMotion ? 1 : Math.min(1, Math.max(0, (introAge - .65) / .7));

    stars.material.uniforms.uOpacity.value = starAlpha * .93;
    stars.material.uniforms.uTime.value = prefersReducedMotion ? 0 : elapsedSec;
    sunUniforms.uOpacity.value = sunAlpha;
    sunUniforms.uSimTime.value = elapsedSec;
    astMat.uniforms.uTime.value = elapsedSec;
    astMat.uniforms.uOpacity.value = planetAlpha * .64;
    zodiacal.material.uniforms.uOpacity.value = sunAlpha * .077;
    currentEruption = eruptionAt(elapsedSec);

    // Draw orbit lines inside-out over ~3s
    planets.forEach((p, idx) => {
      if (p.orbitLine.geometry.drawRange.count !== ORBIT_SEGMENTS * 6) {
        const start = .7 + idx * .22;
        const progress = prefersReducedMotion ? 1 : THREE.MathUtils.smoothstep(introAge, start, start + .85);
        p.orbitLine.geometry.setDrawRange(0, Math.floor(progress * ORBIT_SEGMENTS) * 6);
      }

      // Advance orbital angle
      const angle = p.angle + p.spec.speed * elapsedSec;

      const b = p.spec.a * Math.sqrt(1 - p.spec.e * p.spec.e);
      const cOffset = p.spec.a * p.spec.e;
      const tracking = selectedIndex === idx && !flyState && controls;
      if (tracking) previousTrackedPosition.copy(p.pivot.position);
      const x = p.spec.a * Math.cos(angle) - cOffset;
      const z = b * Math.sin(angle);
      const y = Math.sin(angle) * p.spec.inc * p.spec.a;
      p.pivot.position.set(x, y, z);

      // If tracking selected planet (after fly-to finishes), carry camera with it
      if (tracking) {
        trackedOffset.subVectors(p.pivot.position, previousTrackedPosition);
        camera.position.add(trackedOffset);
        controls.target.add(trackedOffset);
      }

      // Axial spin & Earth layers
      p.mesh.rotation.y = p.spec.spin * elapsedSec * 0.6;
      if (p.earthUniforms) {
        p.earthUniforms.uOpacity.value = planetAlpha;
        p.earthUniforms.uSimTime.value = elapsedSec;
        p.bowShock.rotation.y = Math.atan2(z, -x);
        earthRipple = rippleStrengthAt(currentEruption, Math.hypot(x, z), Math.atan2(-z, x));
        p.bowShock.material.opacity = planetAlpha * (0.20 + earthRipple * 0.53);
        p.bowShock.scale.setScalar(1 + earthRipple * 0.14);
      } else {
        p.mesh.material.uniforms.uOpacity.value = planetAlpha;
      }

      if (p.moonPivot) p.moonPivot.rotation.y = elapsedSec * 0.85;
      p.earthSatellites.forEach((sat) => {
        sat.pivot.rotation.y = sat.speed * elapsedSec;
      });
    });

    const eruption = currentEruption;
    if (sunHovered || hoveredIndex === 2) updateHoverDetail();
    weather.update(elapsedSec, eruption, sunAlpha);
    if (lastWindTime !== elapsedSec) {
      lastWindTime = elapsedSec;
      for (let i = 0; i < windPositions.length / 3; i++) {
        const phase = (elapsedSec * 0.36 + i * 0.93) % 25;
        const angle = i * 2.39996 + phase * 0.097;
        const radius = 2.9 + phase;
        windPositions[i * 3] = Math.cos(angle) * radius;
        windPositions[i * 3 + 1] = Math.sin(i * 7.19) * phase * 0.056;
        windPositions[i * 3 + 2] = Math.sin(angle) * radius;
      }
      windGeometry.attributes.position.needsUpdate = true;
    }

    // Camera Fly-To Eased Transition (2s)
    if (flyState) {
      const t = prefersReducedMotion ? 1 : Math.min(1, (performance.now() - flyState.startTime) / flyState.duration);
      const eased = 1 - Math.pow(1 - t, 3);
      const destTarget =
        flyState.trackIndex >= 0
          ? planets[flyState.trackIndex].pivot.position
          : flyState.toTarget;
      const destination = flyState.trackIndex >= 0
        ? planetCameraOffset(destTarget, flyState.distance, trackedOffset).add(destTarget)
        : flyState.toPos;
      camera.position.lerpVectors(flyState.fromPos, destination, eased);
      if (controls) controls.target.lerpVectors(flyState.fromTarget, destTarget, eased);
      if (t >= 1) flyState = null;
    } else if (selectedIndex < 0 && !isDragging && simSpeed > 0 && !prefersReducedMotion && controls) {
      // Keep the Sun clear of the headline throughout long presentations.
      driftTime += dt;
      const driftAngle = dt * .006 * Math.cos(driftTime * .08);
      const x = camera.position.x - controls.target.x;
      const z = camera.position.z - controls.target.z;
      camera.position.x = controls.target.x + x * Math.cos(driftAngle) - z * Math.sin(driftAngle);
      camera.position.z = controls.target.z + x * Math.sin(driftAngle) + z * Math.cos(driftAngle);
    }

    const sceneOpacity = scrollFraction > .005 ? String(Math.max(.08, 1 - scrollFraction * .92)) : "1";
    if (solarCanvas.style.opacity !== sceneOpacity) solarCanvas.style.opacity = sceneOpacity;
    if (!prefersReducedMotion) {
      desiredParallax.copy(pointerOffset).multiplyScalar(selectedIndex === -1 ? 1 : .25);
      desiredParallax.y -= scrollFraction * .64;
      parallaxMoving = parallax.distanceToSquared(desiredParallax) > .000025;
      if (parallaxMoving) {
        parallax.lerp(desiredParallax, 1 - Math.exp(-8 * (dt || 1 / 60)));

      }
    }

    controlsMoving = controls?.update() ?? false;
    renderCamera.copy(camera, false);
    if (compact && selectedIndex >= 0) {
      // Keep the focused body between the navigation and the mobile facts sheet.
      renderCamera.setViewOffset(window.innerWidth, window.innerHeight, 0,
        window.innerHeight * .15, window.innerWidth, window.innerHeight);
    }
    parallaxOffset.set(parallax.x * 1.13, parallax.y * .72, 0).applyQuaternion(camera.quaternion);
    renderCamera.position.add(parallaxOffset);
    renderCamera.updateMatrixWorld();
    sunBillboard.lookAt(renderCamera.position);
    activeRegion.set(Math.cos(eruption.longitude) * .96, .18, -Math.sin(eruption.longitude) * .96)
      .transformDirection(renderCamera.matrixWorldInverse);
    sunUniforms.uFlareSite.value.set(activeRegion.x * .94, activeRegion.y * .94);
    const regionVisibility = THREE.MathUtils.smoothstep(activeRegion.z, -.10, .35);
    sunUniforms.uActiveRegion.value = regionVisibility * Math.min(1, eruption.loopFade * 1.4);
    sunUniforms.uFlash.value = eruption.flash * regionVisibility;
    renderer.render(scene, renderCamera);
  }

  return {
    resize,
    update,
    get speed() { return simSpeed; },
    get needsFrame() {
      const introRunning = !prefersReducedMotion && performance.now() - introStart < 3600;
      return introRunning || simSpeed > 0 || !!flyState || controlsMoving || parallaxMoving;
    },
    cleanup() {
      disposed = true;
      listeners.abort();
      if (planetDrawer) {
        planetDrawer.inert = true;
        planetDrawer.classList.remove("is-open");
        planetDrawer.setAttribute("aria-hidden", "true");
      }
      document.body.classList.remove("cursor-hover", "drawer-open-mobile");
      controls?.dispose();
      const geometries = new Set();
      const materials = new Set();
      scene.traverse(object => {
        if (object.geometry) geometries.add(object.geometry);
        if (object.material) materials.add(object.material);
      });
      for (const geometry of geometries) geometry.dispose();
      for (const material of materials) {
        if (material.map) textures.add(material.map);
        material.dispose();
      }
      for (const texture of textures) texture.dispose();
      renderer.dispose();
    },
  };

}
