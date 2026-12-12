import * as Three from "three";
import earthTextureUrl from "../../assets/planets/earth-blue-marble.jpg";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { EffectComposer } from "three/examples/jsm/postprocessing/EffectComposer.js";
import { RenderPass } from "three/examples/jsm/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/examples/jsm/postprocessing/UnrealBloomPass.js";

const THREE = { ...Three, OrbitControls, EffectComposer, RenderPass, UnrealBloomPass };

/* =========================================================
   HELIOGUARD — INTERACTIVE 3D SOLAR SYSTEM + DASHBOARD
   - Three.js r128 + OrbitControls + subtle UnrealBloomPass
   - Camera-facing solar illustration
   - All 8 planets, Earth daylight/atmosphere/Moon/satellites,
     Saturn rings, 1500-rock asteroid belt, and flare arcs
   ========================================================= */

export {};

(() => {
  "use strict";

  if (globalThis.__HELIOGUARD_LEGACY_APP__) return;
  globalThis.__HELIOGUARD_LEGACY_APP__ = true;


  const prefersReducedMotion = window.matchMedia(
    "(prefers-reduced-motion: reduce)"
  ).matches;

  /* ---------------------------------------------------------
     1. INTRO CURTAIN & UTC CLOCKS
     --------------------------------------------------------- */
  const introCurtain = document.getElementById("intro-curtain");
  const wordmarkEl = document.getElementById("hero-wordmark");
  const heroUtc = document.getElementById("hero-utc");
  const footerUtc = document.getElementById("footer-utc");

  if (wordmarkEl) {
    const text = wordmarkEl.textContent.trim();
    wordmarkEl.innerHTML = text
      .split("")
      .map((ch, i) => {
        const delay = prefersReducedMotion ? 0 : 1.0 + i * 0.065;
        return `<span class="char" style="transition-delay:${delay.toFixed(3)}s">${ch}</span>`;
      })
      .join("");
  }

  const revealPage = () => {
    requestAnimationFrame(() => {
      if (introCurtain) introCurtain.classList.add("is-done");
      document.body.classList.add("is-loaded");
    });
  };

  if (document.readyState === "complete") {
    revealPage();
  } else {
    window.addEventListener("load", revealPage, { once: true });
  }

  function formatUtc(d) {
    const hh = String(d.getUTCHours()).padStart(2, "0");
    const mm = String(d.getUTCMinutes()).padStart(2, "0");
    const ss = String(d.getUTCSeconds()).padStart(2, "0");
    return `${hh}:${mm}:${ss} UTC`;
  }

  function updateClocks() {
    const stamp = formatUtc(new Date());
    if (heroUtc) heroUtc.textContent = stamp;
    if (footerUtc) footerUtc.textContent = stamp;
  }

  updateClocks();
  setInterval(updateClocks, 1000);

  /* ---------------------------------------------------------
     2. CUSTOM CURSOR PLANET-HOVER STATE
     --------------------------------------------------------- */
  let isPlanetHovered = false;

  /* ---------------------------------------------------------
     3. SOLAR SYSTEM HERO (THREE.JS + ORBITCONTROLS + BLOOM)
     --------------------------------------------------------- */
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

  const solarCanvas = document.getElementById("solar-canvas");
  const hoverLabel = document.getElementById("planet-hover-label");
  const hoverNameEl = document.getElementById("hover-name");
  const hoverAuEl = document.getElementById("hover-au");
  const planetDrawer = document.getElementById("planet-drawer");
  const drawerNameEl = document.getElementById("drawer-planet-name");
  const drawerKickerEl = document.getElementById("drawer-kicker");
  const drawerFactsEl = document.getElementById("drawer-facts");
  const drawerHelioEl = document.getElementById("drawer-helioguard");
  const drawerBackBtn = document.getElementById("drawer-back-btn");
  const drawerForecastLink = document.getElementById("drawer-forecast-link");
  const timeButtons = document.querySelectorAll(".time-btn");

  function initSolarSystem() {
    if (!solarCanvas || typeof THREE === "undefined") return null;

    const isMobile = window.innerWidth <= 768;
    const renderer = new THREE.WebGLRenderer({
      canvas: solarCanvas,
      alpha: true,
      antialias: true,
      powerPreference: "high-performance",
    });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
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

    const DEFAULT_CAM_POS = isMobile
      ? new THREE.Vector3(0, 19, 46)
      : new THREE.Vector3(-2.5, 16, 42);
    const DEFAULT_TARGET = isMobile
      ? new THREE.Vector3(0, 0, 0)
      : new THREE.Vector3(-3.4, 0, 0);
    camera.position.copy(DEFAULT_CAM_POS);

    let controls = null;
    if (typeof THREE.OrbitControls !== "undefined") {
      controls = new THREE.OrbitControls(camera, renderer.domElement);
      controls.target.copy(DEFAULT_TARGET);
      controls.enableDamping = true;
      controls.dampingFactor = 0.05;
      controls.enablePan = false;
      controls.minDistance = 4.2;
      controls.maxDistance = 115;
    }

    // Subtle UnrealBloomPass (desktop only): high threshold so blacks stay pure
    let composer = null;
    if (
      !isMobile &&
      typeof THREE.EffectComposer !== "undefined" &&
      typeof THREE.RenderPass !== "undefined" &&
      typeof THREE.UnrealBloomPass !== "undefined"
    ) {
      composer = new THREE.EffectComposer(renderer);
      composer.addPass(new THREE.RenderPass(scene, camera));
      const bloom = new THREE.UnrealBloomPass(
        new THREE.Vector2(window.innerWidth, window.innerHeight),
        0.35, // lower strength
        0.45, // radius
        0.85  // high threshold: brightest Sun areas only
      );
      composer.addPass(bloom);
    }

    const texLoader = new THREE.TextureLoader();

    // Dim sky and a layered twinkling starfield
    const skyMat = new THREE.MeshBasicMaterial({
      color: 0x1e2433,
      side: THREE.BackSide,
      transparent: true,
      opacity: 0,
    });
    const skySphere = new THREE.Mesh(new THREE.SphereGeometry(260, 32, 32), skyMat);
    scene.add(skySphere);

    // Sparse crisp 3-depth star field with subtle twinkle
    const starLayers = [
      { count: isMobile ? 90 : 220, minR: 130, maxR: 165, size: 0.48, baseOp: 0.72, speed: 0.9 },
      { count: isMobile ? 110 : 260, minR: 170, maxR: 205, size: 0.34, baseOp: 0.52, speed: 0.6 },
      { count: isMobile ? 120 : 300, minR: 210, maxR: 245, size: 0.24, baseOp: 0.34, speed: 0.4 },
    ].map((layer) => {
      const geo = new THREE.BufferGeometry();
      const pos = new Float32Array(layer.count * 3);
      for (let i = 0; i < layer.count; i++) {
        const r = layer.minR + Math.random() * (layer.maxR - layer.minR);
        const theta = Math.random() * Math.PI * 2;
        const phi = Math.acos(2 * Math.random() - 1);
        pos[i * 3] = r * Math.sin(phi) * Math.cos(theta);
        pos[i * 3 + 1] = r * Math.sin(phi) * Math.sin(theta);
        pos[i * 3 + 2] = r * Math.cos(phi);
      }
      geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
      const mat = new THREE.PointsMaterial({
        color: 0xe8ecf2,
        size: layer.size,
        transparent: true,
        opacity: 0,
      });
      scene.add(new THREE.Points(geo, mat));
      return { mat, baseOp: layer.baseOp, speed: layer.speed };
    });

    // Lighting: Sun PointLight at center + subtle ambient fill
    const sunLight = new THREE.PointLight(0xfff1d6, 2.7, 240, 0.32);
    scene.add(sunLight);
    scene.add(new THREE.AmbientLight(0x161d30, 0.28));

    // Camera-facing solar illustration
    const sunUniforms = {
      uOpacity: { value: 0 },
    };

    const sunBillboardMat = new THREE.ShaderMaterial({
      uniforms: sunUniforms,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      vertexShader: `
        varying vec2 vUv;
        void main() {
          vUv = uv;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: `
        uniform float uOpacity;
        varying vec2 vUv;
        void main() {
          vec2 centered = vUv - 0.5;
          float dist = length(centered) * 2.0;
          float mask = 1.0 - smoothstep(0.76, 0.99, dist);
          if (mask <= 0.001) discard;

          vec3 col = vec3(1.0, 0.62, 0.14) * (1.0 - dist * 0.45);
          gl_FragColor = vec4(col, mask * uOpacity);
        }
      `,
    });

    const sunBillboard = new THREE.Mesh(
      new THREE.PlaneGeometry(5.8, 5.8),
      sunBillboardMat
    );
    scene.add(sunBillboard);

    // Warm amber-to-gold glow behind the Sun billboard (#F59E0B -> #FFC46B)
    const glowCanvas = document.createElement("canvas");
    glowCanvas.width = 256;
    glowCanvas.height = 256;
    const gCtx = glowCanvas.getContext("2d");
    const gGrad = gCtx.createRadialGradient(128, 128, 18, 128, 128, 128);
    gGrad.addColorStop(0, "rgba(255, 196, 107, 0.55)");
    gGrad.addColorStop(0.38, "rgba(245, 158, 11, 0.24)");
    gGrad.addColorStop(0.7, "rgba(245, 158, 11, 0.06)");
    gGrad.addColorStop(1, "rgba(0, 0, 0, 0)");
    gCtx.fillStyle = gGrad;
    gCtx.fillRect(0, 0, 256, 256);

    const sunGlowSprite = new THREE.Sprite(
      new THREE.SpriteMaterial({
        map: new THREE.CanvasTexture(glowCanvas),
        blending: THREE.AdditiveBlending,
        transparent: true,
        depthWrite: false,
        opacity: 0,
      })
    );
    sunGlowSprite.scale.set(9.2, 9.2, 1);
    scene.add(sunGlowSprite);

    // Solar Flare Arc toward Earth (every 10-15s)
    const flareMat = new THREE.LineBasicMaterial({
      color: 0xffc46b,
      transparent: true,
      opacity: 0,
      blending: THREE.AdditiveBlending,
    });
    const flareLine = new THREE.Line(
      new THREE.BufferGeometry().setFromPoints(
        new THREE.QuadraticBezierCurve3(
          new THREE.Vector3(2.1, 0, 0),
          new THREE.Vector3(3.4, 1.0, 0),
          new THREE.Vector3(2.15, 0.35, 0.25)
        ).getPoints(32)
      ),
      flareMat
    );
    scene.add(flareLine);

    // Helper: create elliptical orbit line with drawRange support
    const ORBIT_SEGMENTS = 128;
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
      const geo = new THREE.BufferGeometry().setFromPoints(pts);
      geo.setDrawRange(0, 0);
      const mat = new THREE.LineBasicMaterial({
        color: 0xfff4e0,
        transparent: true,
        opacity: 0.15,
      });
      const line = new THREE.Line(geo, mat);
      scene.add(line);
      return line;
    }

    // Build all 8 planets
    const planets = [];
    const pickables = [];

    PLANET_SPECS.forEach((spec, idx) => {
      const orbitLine = createOrbitLine(spec);
      const pivot = new THREE.Group();
      scene.add(pivot);

      const tiltGroup = new THREE.Group();
      tiltGroup.rotation.z = THREE.MathUtils.degToRad(spec.tilt);
      pivot.add(tiltGroup);

      let mesh;
      let earthUniforms = null;
      let moonPivot = null;
      const earthSatellites = [];

      if (spec.isEarth) {
        earthUniforms = {
          uDayTex: { value: null },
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
            uniform sampler2D uDayTex;
            uniform float uHasDay;
            uniform float uOpacity;
            varying vec2 vUv;
            varying vec3 vWorldNormal;
            varying vec3 vWorldPos;
            void main() {
              vec3 toSun = normalize(-vWorldPos);
              float ndotl = dot(normalize(vWorldNormal), toSun);
              float dayFactor = smoothstep(-0.15, 0.2, ndotl);

              vec3 dayCol = uHasDay > 0.5
                ? texture2D(uDayTex, vUv).rgb * max(0.15, ndotl)
                : vec3(0.18, 0.36, 0.62) * max(0.15, ndotl);

              vec3 nightCol = vec3(0.02, 0.03, 0.06);

              vec3 col = mix(nightCol, dayCol, dayFactor);
              gl_FragColor = vec4(col, uOpacity);
            }
          `,
        });

        mesh = new THREE.Mesh(new THREE.SphereGeometry(spec.radius, 36, 36), earthMat);
        tiltGroup.add(mesh);

        texLoader.load(earthTextureUrl, (t) => {
          earthUniforms.uDayTex.value = t;
          earthUniforms.uHasDay.value = 1;
        }, undefined, () => {});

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
              float rim = pow(0.62 - dot(vNormal, vView), 2.5);
              gl_FragColor = vec4(0.24, 0.55, 1.0, clamp(rim, 0.0, 0.55));
            }
          `,
        });
        tiltGroup.add(new THREE.Mesh(new THREE.SphereGeometry(spec.radius * 1.08, 32, 32), atmoMat));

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
        const pMat = new THREE.MeshStandardMaterial({
          color: spec.color,
          roughness: 0.85,
          metalness: 0.05,
          transparent: true,
          opacity: 0,
        });
        mesh = new THREE.Mesh(new THREE.SphereGeometry(spec.radius, 32, 32), pMat);
        tiltGroup.add(mesh);

      }

      if (spec.hasRings) {
        const innerR = spec.radius * 1.35;
        const outerR = spec.radius * 2.35;
        const ringGeo = new THREE.RingGeometry(innerR, outerR, 64);
        const ringMat = new THREE.MeshBasicMaterial({
          color: 0xd9c5a0,
          side: THREE.DoubleSide,
          transparent: true,
          opacity: 0.65,
        });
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
        earthSatellites,
        angle: idx * 0.95 + 0.4,
      });
    });

    // Asteroid Belt (~1500 desktop, ~500 mobile) between Mars & Jupiter
    const asteroidCount = isMobile ? 500 : 1500;
    const astGeo = new THREE.DodecahedronGeometry(0.055, 0);
    const astMat = new THREE.MeshStandardMaterial({
      color: 0x8a837a,
      roughness: 0.95,
      transparent: true,
      opacity: 0,
    });
    const asteroidMesh = new THREE.InstancedMesh(astGeo, astMat, asteroidCount);
    const asteroidData = [];
    const dummy = new THREE.Object3D();

    for (let i = 0; i < asteroidCount; i++) {
      const r = 17.6 + Math.random() * 2.8;
      const angle = Math.random() * Math.PI * 2;
      const y = (Math.random() - 0.5) * 0.65;
      const scale = 0.5 + Math.random() * 1.1;
      const speed = 0.036 + (1 / r) * 0.12;
      asteroidData.push({ r, angle, y, scale, speed });
      dummy.position.set(Math.cos(angle) * r, y, Math.sin(angle) * r);
      dummy.scale.setScalar(scale);
      dummy.updateMatrix();
      asteroidMesh.setMatrixAt(i, dummy.matrix);
    }
    scene.add(asteroidMesh);

    // Simulation Speed & Interaction State
    let simSpeed = 1;
    let hoveredIndex = -1;
    let selectedIndex = -1;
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

    timeButtons.forEach((btn) => {
      btn.addEventListener("click", () => {
        simSpeed = Number(btn.dataset.speed);
        timeButtons.forEach((b) => b.classList.remove("is-active"));
        btn.classList.add("is-active");
      });
    });

    const raycaster = new THREE.Raycaster();
    const pointerNdc = new THREE.Vector2();

    function updatePlanetHover(clientX, clientY) {
      const rect = solarCanvas.getBoundingClientRect();
      pointerNdc.x = ((clientX - rect.left) / rect.width) * 2 - 1;
      pointerNdc.y = -((clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointerNdc, camera);
      const hits = raycaster.intersectObjects(pickables, false);

      if (hits.length > 0) {
        const idx = hits[0].object.userData.planetIndex;
        hoveredIndex = idx;
        isPlanetHovered = true;
        document.body.classList.add("cursor-hover");
        const p = planets[idx];
        if (hoverLabel && hoverNameEl && hoverAuEl) {
          hoverNameEl.textContent = p.spec.name;
          hoverAuEl.textContent = p.spec.facts.au;
          hoverLabel.style.left = `${clientX}px`;
          hoverLabel.style.top = `${clientY}px`;
          hoverLabel.hidden = false;
        }
      } else {
        hoveredIndex = -1;
        isPlanetHovered = false;
        document.body.classList.remove("cursor-hover");
        if (hoverLabel) hoverLabel.hidden = true;
      }

      planets.forEach((p, idx) => {
        p.orbitLine.material.opacity = idx === hoveredIndex || idx === selectedIndex ? 0.55 : 0.15;
      });
    }

    solarCanvas.addEventListener("pointermove", (e) => {
      updatePlanetHover(e.clientX, e.clientY);
    });

    solarCanvas.addEventListener("pointerdown", (e) => {
      pointerDownPos = { x: e.clientX, y: e.clientY };
    });

    solarCanvas.addEventListener("pointerup", (e) => {
      const moved = Math.hypot(e.clientX - pointerDownPos.x, e.clientY - pointerDownPos.y);
      if (moved > 6) return;
      updatePlanetHover(e.clientX, e.clientY);
      if (hoveredIndex >= 0) {
        selectPlanet(hoveredIndex);
      }
    });

    function selectPlanet(idx) {
      selectedIndex = idx;
      const p = planets[idx];
      const worldPos = p.pivot.position.clone();
      const offsetDist = Math.max(1.8, p.spec.radius * 4.2);
      const targetCam = worldPos
        .clone()
        .add(new THREE.Vector3(offsetDist * 0.75, offsetDist * 0.42, offsetDist));

      flyState = {
        startTime: performance.now(),
        duration: 2000,
        fromPos: camera.position.clone(),
        toPos: targetCam,
        fromTarget: controls ? controls.target.clone() : DEFAULT_TARGET.clone(),
        toTarget: worldPos,
        trackIndex: idx,
      };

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
        planetDrawer.classList.add("is-open");
        planetDrawer.setAttribute("aria-hidden", "false");
        document.body.classList.add("drawer-open-mobile");
      }
    }

    function resetToSystemView(resetAll = false) {
      selectedIndex = -1;
      if (resetAll) {
        hoveredIndex = -1;
        isPlanetHovered = false;
        if (hoverLabel) hoverLabel.hidden = true;
        planets.forEach((p) => {
          p.orbitLine.material.opacity = 0.15;
        });
        simSpeed = 1;
        timeButtons.forEach((b) => {
          b.classList.toggle("is-active", b.dataset.speed === "1");
        });
      }
      if (planetDrawer) {
        planetDrawer.classList.remove("is-open");
        planetDrawer.setAttribute("aria-hidden", "true");
      }
      document.body.classList.remove("drawer-open-mobile");
      flyState = {
        startTime: performance.now(),
        duration: 1500,
        fromPos: camera.position.clone(),
        toPos: DEFAULT_CAM_POS.clone(),
        fromTarget: controls ? controls.target.clone() : new THREE.Vector3(),
        toTarget: DEFAULT_TARGET.clone(),
        trackIndex: -1,
      };
    }

    if (drawerBackBtn) drawerBackBtn.addEventListener("click", () => resetToSystemView(false));

    const resetViewBtn = document.getElementById("reset-view-btn");
    if (resetViewBtn) {
      resetViewBtn.addEventListener("click", (e) => {
        e.preventDefault();
        resetToSystemView(true);
      });
    }

    document.addEventListener("keydown", (e) => {
      if (
        e.key.toLowerCase() === "r" &&
        !e.metaKey &&
        !e.ctrlKey &&
        !e.altKey &&
        !e.target.closest("input, textarea, select")
      ) {
        resetToSystemView(true);
      }
    });

    if (drawerForecastLink) {
      drawerForecastLink.addEventListener("click", () => {
        resetToSystemView(false);
        const scene1 = document.getElementById("feature-forecast");
        if (scene1) scene1.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    }

    // Intro sequencing state (~3.2s)
    const introStart = performance.now();
    let nextFlareAt = 10;
    let flareStart = -1;

    function resize() {
      const w = window.innerWidth;
      const h = window.innerHeight;
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      renderer.setSize(w, h);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      if (composer) composer.setSize(w, h);
    }

    function update(elapsedSec, dt) {
      const introAge = (performance.now() - introStart) / 1000;
      const starAlpha = prefersReducedMotion ? 1 : Math.min(1, introAge / 1.2);
      const sunAlpha = prefersReducedMotion ? 1 : Math.min(1, Math.max(0, (introAge - 0.3) / 1.2));
      const planetAlpha = prefersReducedMotion ? 1 : Math.min(1, Math.max(0, (introAge - 1.8) / 1.0));

      skyMat.opacity = starAlpha * 0.09;
      starLayers.forEach((layer, i) => {
        const tw = prefersReducedMotion
          ? 1
          : 0.78 + 0.22 * Math.sin(elapsedSec * layer.speed + i * 1.7);
        layer.mat.opacity = starAlpha * layer.baseOp * tw;
      });
      sunUniforms.uOpacity.value = sunAlpha;
      sunGlowSprite.material.opacity = sunAlpha * 0.9;
      astMat.opacity = planetAlpha * 0.85;

      // SDO Billboard: always face camera + 10 fps frame crossfade
      sunBillboard.lookAt(camera.position);
      // The bundled solar texture has no recorded capture timestamp.

      // Draw orbit lines inside-out over ~3s
      planets.forEach((p, idx) => {
        const orbitStart = 0.7 + idx * 0.22;
        const orbitProg = prefersReducedMotion
          ? 1
          : Math.min(1, Math.max(0, (introAge - orbitStart) / 0.85));
        p.orbitLine.geometry.setDrawRange(0, Math.floor(orbitProg * (ORBIT_SEGMENTS + 1)));

        // Advance orbital angle
        const stepDt = dt * simSpeed * (prefersReducedMotion ? 0.15 : 1);
        p.angle += p.spec.speed * stepDt;

        const b = p.spec.a * Math.sqrt(1 - p.spec.e * p.spec.e);
        const cOffset = p.spec.a * p.spec.e;
        const prevPos = p.pivot.position.clone();
        const x = p.spec.a * Math.cos(p.angle) - cOffset;
        const z = b * Math.sin(p.angle);
        const y = Math.sin(p.angle) * p.spec.inc * p.spec.a;
        p.pivot.position.set(x, y, z);

        // If tracking selected planet (after fly-to finishes), carry camera with it
        if (selectedIndex === idx && !flyState && controls) {
          const delta = p.pivot.position.clone().sub(prevPos);
          camera.position.add(delta);
          controls.target.add(delta);
        }

        // Axial spin & Earth layers
        p.mesh.rotation.y += p.spec.spin * stepDt * 0.6;
        if (p.earthUniforms) p.earthUniforms.uOpacity.value = planetAlpha;
        else p.mesh.material.opacity = planetAlpha;

        if (p.moonPivot) p.moonPivot.rotation.y += stepDt * 0.85;
        p.earthSatellites.forEach((sat) => {
          sat.pivot.rotation.y += sat.speed * stepDt;
        });
      });

      // Update Asteroid Belt
      if (simSpeed > 0 && !prefersReducedMotion) {
        const beltStep = dt * simSpeed;
        for (let i = 0; i < asteroidCount; i++) {
          const d = asteroidData[i];
          d.angle += d.speed * beltStep;
          dummy.position.set(Math.cos(d.angle) * d.r, d.y, Math.sin(d.angle) * d.r);
          dummy.scale.setScalar(d.scale);
          dummy.updateMatrix();
          asteroidMesh.setMatrixAt(i, dummy.matrix);
        }
        asteroidMesh.instanceMatrix.needsUpdate = true;
      }

      // Periodic solar flare arc toward Earth's direction every 10-15s
      if (!prefersReducedMotion) {
        if (flareStart < 0 && elapsedSec >= nextFlareAt) {
          flareStart = elapsedSec;
          const earthPos = planets[2].pivot.position;
          flareLine.rotation.y = Math.atan2(-earthPos.z, earthPos.x);
        }
        if (flareStart >= 0) {
          const age = elapsedSec - flareStart;
          if (age < 3.0) {
            flareMat.opacity = Math.sin((age / 3.0) * Math.PI) * 0.65;
          } else {
            flareMat.opacity = 0;
            flareStart = -1;
            nextFlareAt = elapsedSec + 10 + Math.random() * 5;
          }
        }
      }

      // Camera Fly-To Eased Transition (2s)
      if (flyState) {
        const t = Math.min(1, (performance.now() - flyState.startTime) / flyState.duration);
        const eased = 1 - Math.pow(1 - t, 3);
        const destTarget =
          flyState.trackIndex >= 0
            ? planets[flyState.trackIndex].pivot.position
            : flyState.toTarget;
        camera.position.lerpVectors(flyState.fromPos, flyState.toPos, eased);
        if (controls) controls.target.lerpVectors(flyState.fromTarget, destTarget, eased);
        if (t >= 1) flyState = null;
      } else if (selectedIndex < 0 && !isDragging && !prefersReducedMotion && controls) {
        // Very slow automatic drift in wide view
        const driftAngle = dt * 0.018;
        const cosA = Math.cos(driftAngle);
        const sinA = Math.sin(driftAngle);
        const cx = camera.position.x;
        const cz = camera.position.z;
        camera.position.x = cx * cosA - cz * sinA;
        camera.position.z = cx * sinA + cz * cosA;
      }

      // Scroll transition: only dim after the user actually scrolls
      if (window.scrollY > 2) {
        const scrollProg = Math.min(window.scrollY / window.innerHeight, 1);
        solarCanvas.style.opacity = String(Math.max(0.08, 1 - scrollProg * 0.92));
      } else {
        solarCanvas.style.opacity = "1";
      }

      if (controls) controls.update();
      if (composer) composer.render();
      else renderer.render(scene, camera);
    }

    return {
      resize,
      update,
      cleanup: () => {
        if (controls && typeof controls.dispose === "function") controls.dispose();
        if (composer && typeof composer.dispose === "function") composer.dispose();
        renderer.dispose();
      },
    };
  }

  /* ---------------------------------------------------------
     4. FEATURE SCENES CONTINUOUS STARFIELD
     --------------------------------------------------------- */
  const featuresStarCanvas = document.getElementById("features-starfield");

  function initFeaturesStarfield() {
    if (!featuresStarCanvas) return null;
    const ctx = featuresStarCanvas.getContext("2d");
    let width = 0;
    let height = 0;
    const stars = Array.from({ length: 65 }, () => ({
      x: Math.random(),
      y: Math.random(),
      r: 0.4 + Math.random() * 0.7,
      a: 0.14 + Math.random() * 0.35,
    }));

    function resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = window.innerWidth;
      height = window.innerHeight;
      featuresStarCanvas.width = width * dpr;
      featuresStarCanvas.height = height * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    function update() {
      ctx.clearRect(0, 0, width, height);
      for (const s of stars) {
        ctx.fillStyle = `rgba(232, 236, 242, ${s.a.toFixed(2)})`;
        ctx.beginPath();
        ctx.arc(s.x * width, s.y * height, s.r, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    return { resize, update };
  }

  /* ---------------------------------------------------------
     5. MAIN ANIMATION LOOP (Pause on Hidden Tab)
     --------------------------------------------------------- */
  let solarSystem = null;
  try {
    solarSystem = initSolarSystem();
  } catch {
    solarCanvas?.classList.add("static-sun");
  }
  const featuresStars = initFeaturesStarfield();

  function onResize() {
    if (solarSystem) solarSystem.resize();
    if (featuresStars) {
      featuresStars.resize();
      featuresStars.update();
    }
  }
  onResize();
  window.addEventListener("resize", onResize);

  window.addEventListener("helioguard:legacy-unmount", () => {
    if (rafId) cancelAnimationFrame(rafId);
    rafId = null;
    heroInView = false;
    if (solarSystem && typeof solarSystem.cleanup === "function") {
      solarSystem.cleanup();
    }
    window.removeEventListener("resize", onResize);
    document.removeEventListener("visibilitychange", syncHeroLoop);
  }, { once: true });

  let rafId = null;
  let lastTime = performance.now();
  let elapsedSec = 0;
  let heroInView = true;

  function animate(now) {
    if (document.hidden || !heroInView) {
      rafId = null;
      return;
    }
    const dt = Math.min((now - lastTime) / 1000, 0.1);
    lastTime = now;
    elapsedSec += dt;

    if (solarSystem) solarSystem.update(elapsedSec, dt);

    rafId = requestAnimationFrame(animate);
  }

  function syncHeroLoop() {
    if (!document.hidden && heroInView) {
      if (!rafId) {
        lastTime = performance.now();
        rafId = requestAnimationFrame(animate);
      }
    } else if (rafId) {
      cancelAnimationFrame(rafId);
      rafId = null;
    }
  }

  syncHeroLoop();

  document.addEventListener("visibilitychange", syncHeroLoop);

  const heroEl = document.getElementById("hero");
  if (heroEl && "IntersectionObserver" in window) {
    const heroIo = new IntersectionObserver(
      (entries) => {
        heroInView = entries[0].isIntersecting;
        syncHeroLoop();
      },
      { threshold: 0 }
    );
    heroIo.observe(heroEl);
  }

  /* ---------------------------------------------------------
     6. FOUR FULL-SCREEN FEATURE SCENES (Preload + Sticky Crossfade + Live GOES)
     --------------------------------------------------------- */
  // Sticky Stage Active Scene Driver + Progress Indicator + Reveal Lines
  const featureScenes = Array.from(document.querySelectorAll(".feature-scene"));
  const progressTicks = Array.from(document.querySelectorAll(".progress-tick"));
  const progressNameEl = document.getElementById("progress-name");
  const featuresWrap = document.getElementById("dashboard");
  const exitTimers = new WeakMap();
  let activeSceneIdx = 0;

  function setActiveScene(nextIdx) {
    if (nextIdx === activeSceneIdx || nextIdx < 0 || nextIdx >= featureScenes.length) return;
    const prevScene = featureScenes[activeSceneIdx];
    const nextScene = featureScenes[nextIdx];

    if (prevScene) {
      clearTimeout(exitTimers.get(prevScene));
      prevScene.classList.remove("is-active");
      prevScene.classList.add("is-exiting");
      const tid = setTimeout(() => {
        prevScene.classList.remove("is-exiting");
      }, 620);
      exitTimers.set(prevScene, tid);
    }

    if (nextScene) {
      clearTimeout(exitTimers.get(nextScene));
      nextScene.classList.remove("is-exiting");
      nextScene.classList.add("is-active");

      const activeId = nextScene.dataset.scene;
      progressTicks.forEach((t) => {
        t.classList.toggle("is-active", t.dataset.scene === activeId);
      });
      if (progressNameEl && nextScene.dataset.title) {
        progressNameEl.textContent = nextScene.dataset.title;
      }
    }

    activeSceneIdx = nextIdx;
  }

  if (featuresWrap) {
    let scrollTicking = false;
    const updateStageFromScroll = () => {
      scrollTicking = false;
      const vh = window.innerHeight || 1;
      const rect = featuresWrap.getBoundingClientRect();
      const inFeatures = rect.top < vh * 0.65 && rect.bottom > vh * 0.35;
      document.body.classList.toggle("in-features", inFeatures);

      const scrolledInto = Math.max(0, -rect.top);
      const nextIdx = Math.min(featureScenes.length - 1, Math.max(0, Math.floor((scrolledInto + vh * 0.4) / vh)));
      setActiveScene(nextIdx);
    };

    window.addEventListener(
      "scroll",
      () => {
        if (!scrollTicking) {
          scrollTicking = true;
          requestAnimationFrame(updateStageFromScroll);
        }
      },
      { passive: true }
    );
    updateStageFromScroll();
  }

  if ("IntersectionObserver" in window) {
    const revealLines = document.querySelectorAll(".reveal-line");
    const lineIo = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            lineIo.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.14 }
    );
    revealLines.forEach((el) => lineIo.observe(el));
  } else {
    document.querySelectorAll(".reveal-line").forEach((el) => el.classList.add("is-visible"));
  }

})();
