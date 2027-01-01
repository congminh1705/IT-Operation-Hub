import * as T from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
export type Action = "in" | "out" | "reset" | "iso" | "top";

export function CameraController(
  canvas: HTMLCanvasElement,
  width: number,
  depth: number,
) {
  const camera = new T.OrthographicCamera(-1, 1, 1, -1, 0.1, 160);
  const home = new T.Vector3(0.66, 1.22, 1).normalize().multiplyScalar(42);
  const center = new T.Vector3(0, 0.85, 0);
  camera.position.copy(home).add(center);
  const controls = new OrbitControls(camera, canvas);
  controls.target.copy(center);
  controls.enableDamping = true;
  controls.dampingFactor = 0.15;
  controls.minPolarAngle = 0.001;
  controls.maxPolarAngle = 1.17;
  controls.minAzimuthAngle = -Math.PI * 0.82;
  controls.maxAzimuthAngle = Math.PI * 0.82;
  controls.minZoom = 0.68;
  controls.maxZoom = 3.8;
  controls.zoomSpeed = 0.8;
  controls.screenSpacePanning = false;
  controls.update();
  let transition:
    | undefined
    | {
        at: number;
        start: T.Vector3;
        destination: T.Vector3;
        from: T.Vector3;
        to: T.Vector3;
        zoom: number;
        endZoom: number;
      };
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  controls.addEventListener("start", () => {
    transition = undefined;
  });
  function travel(
    target: T.Vector3,
    endZoom: number,
    offset = camera.position.clone().sub(controls.target),
  ) {
    transition = {
      at: performance.now(),
      start: controls.target.clone(),
      destination: target.clone(),
      from: camera.position.clone().sub(controls.target),
      to: offset,
      zoom: camera.zoom,
      endZoom: T.MathUtils.clamp(endZoom, controls.minZoom, controls.maxZoom),
    };
  }
  function action(key: Action) {
    if (key === "in" || key === "out")
      travel(
        controls.target,
        (transition?.endZoom ?? camera.zoom) * (key === "in" ? 1.27 : 1 / 1.27),
      );
    else travel(center, 1, key === "top" ? new T.Vector3(0, 42, 0.05) : home);
  }
  function resize(w: number, h: number) {
    const ratio = w / h;
    const span = Math.max(
      ((width * 0.85 + depth * 0.56) * 1.17) / ratio,
      (width * 0.56 + depth * 0.85) * 0.84 + 4,
    );
    camera.top = span / 2;
    camera.bottom = -camera.top;
    camera.right = camera.top * ratio;
    camera.left = -camera.right;
    camera.updateProjectionMatrix();
  }
  function update(now: number) {
    if (transition) {
      const t = transition;
      const f = reduced.matches
        ? 1
        : T.MathUtils.smoothstep(now - t.at, 0, 470);
      controls.target.lerpVectors(t.start, t.destination, f);
      camera.position
        .lerpVectors(t.from, t.to, f)
        .normalize()
        .multiplyScalar(42)
        .add(controls.target);
      camera.zoom = T.MathUtils.lerp(t.zoom, t.endZoom, f);
      camera.updateProjectionMatrix();
      if (f === 1) transition = undefined;
    }
    const changed = controls.update();
    const bounded = controls.target
      .clone()
      .clamp(
        new T.Vector3(-width * 0.51, 0.85, -depth * 0.51),
        new T.Vector3(width * 0.51, 0.85, depth * 0.51),
      );
    camera.position.add(bounded.clone().sub(controls.target));
    controls.target.copy(bounded);
    camera.updateMatrixWorld();
    return changed || !!transition;
  }
  return {
    camera,
    controls,
    action,
    resize,
    update,
    focus: (p: T.Vector3) =>
      travel(new T.Vector3(p.x, 0.85, p.z), Math.max(camera.zoom, 1.24)),
  };
}
