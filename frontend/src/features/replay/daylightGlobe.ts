import {
  Cartesian3,
  Cartographic,
  CesiumWidget,
  Color,
  ImageryLayer,
  JulianDate,
  Math as CesiumMath,
  Matrix3,
  PerspectiveFrustum,
  Simon1994PlanetaryPositions,
  SingleTileImageryProvider,
  SkyAtmosphere,
  Transforms,
} from "cesium";
import "cesium/Build/Cesium/Widgets/CesiumWidget/CesiumWidget.css";
import earthTextureUrl from "../../../assets/planets/earth-blue-marble.jpg";

export interface DaylightGlobe {
  setTime(cursorMs: number): void;
  resetView(cursorMs: number): void;
  destroy(): void;
}

function sunDirection(cursorMs: number) {
  const time = JulianDate.fromDate(new Date(cursorMs));
  const inertial = Simon1994PlanetaryPositions.computeSunPositionInEarthInertialFrame(time);
  const rotation = Transforms.computeIcrfToFixedMatrix(time) ?? Transforms.computeTemeToPseudoFixedMatrix(time);
  return Cartographic.fromCartesian(Matrix3.multiplyByVector(rotation, inertial, new Cartesian3()));
}

// Trace the solar horizon on the equirectangular basemap. The pole pointing
// away from the Sun determines which side of the curve should be shaded.
export function nightPolygon(cursorMs: number) {
  const sun = sunDirection(cursorMs);
  const pole = sun.latitude >= 0 ? 180 : 0;
  const edge = Array.from({ length: 721 }, (_, i) => {
    const angle = CesiumMath.toRadians(i / 2 - 180) - sun.longitude;
    const latitude = Math.atan(-Math.cos(angle) / (Math.tan(sun.latitude) || Number.EPSILON));
    return `${i / 2},${(90 - CesiumMath.toDegrees(latitude)).toFixed(2)}`;
  });
  return `0,${pole} ${edge.join(" ")} 360,${pole}`;
}

export async function createDaylightGlobe(
  container: HTMLElement,
  signal: AbortSignal,
  onError: () => void,
): Promise<DaylightGlobe | null> {
  const imagery = await SingleTileImageryProvider.fromUrl(earthTextureUrl);
  if (signal.aborted) return null;

  const atmosphere = new SkyAtmosphere();
  atmosphere.atmosphereLightIntensity = 22;

  const widget = new CesiumWidget(container, {
    baseLayer: new ImageryLayer(imagery, { contrast: 1.14, saturation: 1.12 }),
    scene3DOnly: true,
    skyBox: false,
    skyAtmosphere: atmosphere,
    useBrowserRecommendedResolution: false,
    shouldAnimate: false,
    showRenderLoopErrors: false,
    requestRenderMode: true,
    maximumRenderTimeChange: Infinity,
  });
  widget.resolutionScale = Math.min(1, 1.5 / (window.devicePixelRatio || 1));
  const { scene, clock } = widget;
  scene.backgroundColor = Color.fromCssColorString("#030509");
  scene.globe.enableLighting = true;
  scene.globe.dynamicAtmosphereLightingFromSun = true;
  scene.globe.atmosphereLightIntensity = 5;
  scene.globe.lambertDiffuseMultiplier = 1.2;
  scene.globe.vertexShadowDarkness = 0.27;
  scene.globe.maximumScreenSpaceError = 1.25;
  scene.globe.lightingFadeOutDistance = 0;
  scene.globe.lightingFadeInDistance = 1;
  scene.screenSpaceCameraController.enableTranslate = false;
  scene.screenSpaceCameraController.enableTilt = false;
  scene.screenSpaceCameraController.enableZoom = false;
  const removeRenderListener = scene.renderError.addEventListener(onError);
  widget.canvas.addEventListener("webglcontextlost", onError);
  widget.canvas.tabIndex = 0;
  widget.canvas.setAttribute("aria-label", "Earth daylight globe. Use arrow keys to rotate.");
  widget.canvas.addEventListener("keydown", rotateWithKeyboard);
  let viewSet = false;
  const resizeObserver = new ResizeObserver(refitView);
  resizeObserver.observe(container);

  function rotateWithKeyboard(event: KeyboardEvent) {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    const step = CesiumMath.toRadians(12);
    switch (event.key) {
      case "ArrowLeft": scene.camera.rotateLeft(step); break;
      case "ArrowRight": scene.camera.rotateRight(step); break;
      case "ArrowUp": scene.camera.rotateUp(step); break;
      case "ArrowDown": scene.camera.rotateDown(step); break;
      default: return;
    }
    event.preventDefault();
    scene.requestRender();
  }

  function framingHeight() {
    const { clientWidth: width, clientHeight: height } = container;
    if (!width || !height) return 15_400_000;
    const frustum = scene.camera.frustum;
    const fieldOfView = (frustum instanceof PerspectiveFrustum ? frustum.fov : undefined) ?? CesiumMath.PI_OVER_THREE;
    // Cesium measures field of view along the longer viewport dimension.
    // Leave room for the atmospheric edge along the shorter dimension.
    const halfAngleTangent = 0.84 * Math.min(width, height) / Math.max(width, height) * Math.tan(fieldOfView / 2);
    return scene.globe.ellipsoid.maximumRadius * (Math.hypot(1, 1 / halfAngleTangent) - 1);
  }

  function refitView() {
    if (!viewSet || !container.clientWidth || !container.clientHeight) return;
    const delta = scene.camera.positionCartographic.height - framingHeight();
    if (Math.abs(delta) > 1) {
      scene.camera.moveForward(delta);
      scene.requestRender();
    }
  }

  function resetView(cursorMs: number) {
    const sun = sunDirection(cursorMs);
    const longitude = sun.longitude - CesiumMath.toRadians(61);
    scene.camera.setView({
      destination: Cartesian3.fromRadians(longitude, CesiumMath.toRadians(12), framingHeight()),
      orientation: { heading: 0, pitch: -CesiumMath.PI_OVER_TWO, roll: 0 },
    });
    viewSet = true;
    scene.requestRender();
  }

  return {
    setTime(cursorMs) {
      clock.currentTime = JulianDate.fromDate(new Date(cursorMs));
      if (!viewSet) resetView(cursorMs);
      scene.requestRender();
    },
    resetView,
    destroy() {
      resizeObserver.disconnect();
      removeRenderListener();
      widget.canvas.removeEventListener("webglcontextlost", onError);
      widget.canvas.removeEventListener("keydown", rotateWithKeyboard);
      widget.destroy();
    },
  };
}
