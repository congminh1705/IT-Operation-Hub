import * as T from "three";
import { CameraController } from "./camera-controller";
import { officeModel } from "./department-room";
export function OfficeScene(
  canvas: HTMLCanvasElement,
  names: string[],
  pick: (index: number) => void,
  fail: () => void,
) {
  const host = canvas.parentElement!;
  const labels = Array.from(
    host.querySelectorAll<HTMLElement>("[data-office-label]"),
  );
  const renderer = new T.WebGLRenderer({
    canvas,
    antialias: true,
    alpha: true,
    powerPreference: "low-power",
  });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = T.PCFSoftShadowMap;
  renderer.shadowMap.autoUpdate = false;
  renderer.shadowMap.needsUpdate = true;
  const office = officeModel(names);
  const scene = new T.Scene();
  const light = new T.DirectionalLight(0xfff2db, 2.04);
  light.position.set(-7, 16, 9);
  light.castShadow = true;
  const span = Math.hypot(office.width, office.depth) * 0.55;
  Object.assign(light.shadow.camera, {
    left: -span,
    right: span,
    top: span,
    bottom: -span,
    near: 0.3,
    far: 48,
  });
  light.shadow.camera.updateProjectionMatrix();
  light.shadow.mapSize.set(1024, 1024);
  light.shadow.normalBias = 0.028;
  light.shadow.bias = -0.00035;
  scene.add(
    office.model,
    new T.HemisphereLight(0xf1f8ff, 0xd7e2ec, 1.87),
    light,
  );
  const view = CameraController(canvas, office.width, office.depth);
  const { camera, controls } = view;
  const caster = new T.Raycaster();
  const targets: T.InstancedMesh[] = [];
  office.model.traverse((obj) => {
    if (obj instanceof T.InstancedMesh) targets.push(obj);
  });
  let selected = -1,
    hovered = -1,
    w = 0,
    h = 0,
    frame = 0,
    disposed = false;
  function schedule() {
    if (!frame && !disposed) frame = requestAnimationFrame(draw);
  }
  function highlight() {
    office.rooms.forEach((room, i) => {
      const hot = i === hovered || i === selected;
      room.outline.visible = hot;
      room.material.color.setScalar(selected >= 0 && !hot ? 0.52 : 1);
      room.material.emissive.setHex(hot ? 0x064037 : 0);
      labels[i].dataset.hot = String(hot);
    });
    schedule();
  }
  function hover(i: number) {
    if (hovered === i) return;
    hovered = i;
    canvas.style.cursor = i < 0 ? "grab" : "pointer";
    highlight();
  }
  function positionLabels() {
    const placed: { x: number; y: number; w: number; h: number }[] = [];
    const order = office.rooms
      .map((_, i) => i)
      .sort(
        (a, b) =>
          Number(b === hovered) * 2 +
          Number(b === selected) -
          Number(a === hovered) * 2 -
          Number(a === selected),
      );
    for (const i of order) {
      const p = office.rooms[i].anchor.clone().project(camera);
      const label = labels[i];
      const x = ((p.x + 1) * w) / 2,
        y = ((1 - p.y) * h) / 2;
      const hot = hovered === i;
      label.dataset.detail =
        camera.zoom < 0.92 ||
        w < 490 ||
        (names.length > 4 && camera.zoom < 0.95)
          ? "small"
          : "normal";
      label.dataset.tooltip = String(hot);
      const lw = label.offsetWidth,
        lh = label.offsetHeight;
      const left = Math.max(5, Math.min(x - lw / 2, w - lw - 5));
      let top = Math.max(6, y - lh - 15);
      const collides = () =>
        placed.some(
          (r) =>
            left < r.x + r.w + 4 &&
            left + lw + 4 > r.x &&
            top < r.y + r.h + 4 &&
            top + lh + 4 > r.y,
        );
      if (collides()) top = y + 12;
      const hidden =
        x < 0 || x > w || y < 0 || y > h || top + lh > h || collides();
      label.style.visibility = hidden ? "hidden" : "visible";
      if (!hidden) {
        label.style.left = left + "px";
        label.style.top = top + "px";
        placed.push({ x: left, y: top, w: lw, h: lh });
      }
    }
  }
  function draw(now: number) {
    frame = 0;
    if (disposed || !w || !h) return;
    if (view.update(now)) schedule();
    positionLabels();
    renderer.render(scene, camera);
  }
  function resize() {
    w = host.clientWidth;
    h = host.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    view.resize(w, h);
    schedule();
  }
  const observer = new ResizeObserver(resize);
  observer.observe(host);
  const labelObserver = new ResizeObserver(schedule);
  labels.forEach((el) => labelObserver.observe(el));
  controls.addEventListener("change", schedule);
  const events = new AbortController();
  const opts = { signal: events.signal };
  function hit(e: PointerEvent) {
    const rect = canvas.getBoundingClientRect();
    caster.setFromCamera(
      new T.Vector2(
        ((e.clientX - rect.left) / rect.width) * 2 - 1,
        1 - ((e.clientY - rect.top) / rect.height) * 2,
      ),
      camera,
    );
    return Number(
      caster.intersectObjects(targets, false)[0]?.object.userData.room ?? -1,
    );
  }
  let down: PointerEvent | undefined;
  canvas.addEventListener(
    "pointerdown",
    (e) => {
      down = e.button === 0 && e.isPrimary ? e : undefined;
      hover(-1);
    },
    opts,
  );
  canvas.addEventListener(
    "pointermove",
    (e) => {
      if (
        down &&
        Math.hypot(down.clientX - e.clientX, down.clientY - e.clientY) > 5
      )
        down = undefined;
      if (!e.buttons && e.pointerType !== "touch") hover(hit(e));
    },
    opts,
  );
  canvas.addEventListener("pointerleave", () => hover(-1), opts);
  canvas.addEventListener(
    "pointercancel",
    () => {
      down = undefined;
    },
    opts,
  );
  canvas.addEventListener(
    "pointerup",
    (e) => {
      if (down?.pointerId === e.pointerId) {
        const i = hit(e);
        if (i >= 0) pick(i);
      }
      down = undefined;
    },
    opts,
  );
  canvas.addEventListener(
    "webglcontextlost",
    () => {
      if (!disposed) fail();
    },
    opts,
  );
  canvas.addEventListener(
    "keydown",
    (e) => {
      const dir: Record<string, [number, number]> = {
        ArrowLeft: [-0.15, 0],
        ArrowRight: [0.15, 0],
        ArrowUp: [0, -0.13],
        ArrowDown: [0, 0.13],
      };
      if (Object.hasOwn(dir, e.key)) {
        e.preventDefault();
        const s = new T.Spherical().setFromVector3(
          camera.position.clone().sub(controls.target),
        );
        s.theta += dir[e.key][0];
        s.phi += dir[e.key][1];
        camera.position.setFromSpherical(s.makeSafe()).add(controls.target);
        schedule();
      }
    },
    opts,
  );
  resize();
  return {
    action: (command: Parameters<typeof view.action>[0]) => {
      view.action(command);
      schedule();
    },
    hover,
    select(i: number, focus: boolean) {
      selected = i;
      if (i >= 0 && focus) view.focus(office.rooms[i].group.position);
      highlight();
    },
    dispose() {
      disposed = true;
      cancelAnimationFrame(frame);
      observer.disconnect();
      labelObserver.disconnect();
      events.abort();
      controls.removeEventListener("change", schedule);
      controls.dispose();
      office.dispose();
      light.shadow.dispose();
      renderer.dispose();
    },
  };
}
