import * as T from "three";

const accents = [0x148f87, 0x5274ba, 0xd5813f, 0x7761ad, 0x317c9b, 0xb15e72];
const ink = 0x25394c,
  edge = 0x4a6174,
  white = 0xfaf8f0,
  oak = 0xe2b98b;
type Piece = { matrix: T.Matrix4; color: number };
export function officeModel(names: string[]) {
  const model = new T.Group();
  const cols = names.length <= 2 ? names.length : names.length <= 4 ? 2 : 3;
  const rows = Math.ceil(names.length / cols);
  const width = cols * 7,
    depth = rows * 6;
  const boxes = new T.BoxGeometry();
  const pots = new T.CylinderGeometry(0.5, 0.39, 1, 12);
  const leaves = new T.SphereGeometry(0.5, 8, 6);
  const glass = new T.MeshStandardMaterial({
    color: 0x88bfce,
    transparent: true,
    opacity: 0.27,
    depthWrite: false,
    roughness: 0.23,
  });
  const slab = new T.MeshStandardMaterial({ color: 0x95aaba });
  const foundation = new T.Mesh(boxes, slab);
  foundation.scale.set(width + 0.18, 0.38, depth + 0.18);
  foundation.position.y = -0.25;
  foundation.receiveShadow = true;
  model.add(foundation);
  const rooms = names.map(DepartmentRoom);
  function DepartmentRoom(name: string, i: number) {
    const row = Math.floor(i / cols),
      col = i % cols;
    const group = new T.Group();
    group.position.set(
      (col - (cols - 1) / 2) * 7,
      0,
      (row - (rows - 1) / 2) * 6,
    );
    model.add(group);
    const accent = accents[i];
    const pieces = new Map<T.BufferGeometry, Piece[]>();
    const material = new T.MeshStandardMaterial({ roughness: 0.74 });
    const dummy = new T.Object3D();
    function part(
      x: number,
      y: number,
      z: number,
      w: number,
      h: number,
      d: number,
      color: number,
      geo: T.BufferGeometry = boxes,
      tilt = 0,
    ) {
      dummy.position.set(x, y, z);
      dummy.scale.set(w, h, d);
      dummy.rotation.set(0, 0, tilt);
      dummy.updateMatrix();
      if (!pieces.has(geo)) pieces.set(geo, []);
      pieces.get(geo)!.push({ matrix: dummy.matrix.clone(), color });
    }
    function plant(x: number, z: number) {
      part(x, 0.3, z, 0.59, 0.56, 0.59, white, pots);
      for (let j = 0; j < 9; j++) {
        const a = j * 2.4;
        part(
          x + Math.cos(a) * 0.17,
          0.92 + (j % 3) * 0.13,
          z + Math.sin(a) * 0.18,
          0.21,
          0.68 + 0.08 * (j % 3),
          0.26,
          [0x27876d, 0x56a777, 0x88ba75][j % 3],
          leaves,
          -Math.cos(a) * 0.52,
        );
      }
    }
    function chair(x: number, z: number, side = 1) {
      part(x, 0.29, z, 0.12, 0.48, 0.12, ink, pots);
      part(x, 0.09, z, 0.65, 0.08, 0.65, edge, pots);
      part(x, 0.55, z, 0.76, 0.17, 0.72, ink);
      part(x, 0.96, z + side * 0.33, 0.73, 0.85, 0.13, edge);
      part(x, 1.03, z + side * 0.34, 0.62, 0.57, 0.15, accent);
      for (const s of [-1, 1])
        part(x + s * 0.36, 0.77, z, 0.07, 0.12, 0.48, edge);
    }
    function desk(x: number, z: number) {
      for (const side of [-1, 1])
        part(x + side * 0.97, 0.45, z, 0.09, 0.9, 1.05, white);
      part(x, 0.92, z, 2.26, 0.12, 1.28, oak);
      part(x, 1.18, z - 0.28, 0.09, 0.48, 0.1, edge);
      part(x, 1.61, z - 0.31, 1.32, 0.74, 0.1, ink);
      part(x, 1.61, z - 0.25, 1.21, 0.63, 0.03, 0x245876);
      for (let j = 0; j < 3; j++)
        part(
          x - 0.27 + j * 0.055,
          1.76 - j * 0.14,
          z - 0.22,
          0.44 + j * 0.11,
          0.045,
          0.02,
          j === 0 ? 0x7fffea : 0xcde6fc,
        );
      part(x, 1, z + 0.23, 0.74, 0.05, 0.24, edge);
      part(x + 0.62, 1, z + 0.23, 0.14, 0.05, 0.21, ink);
      part(x - 0.87, 1.1, z, 0.22, 0.25, 0.22, white, pots);
      chair(x, z + 1.05);
    }
    function rack(x: number) {
      part(x, 1.17, -1.94, 0.92, 2.34, 1.24, ink);
      for (let j = 0; j < 8; j++) {
        part(x, 0.22 + j * 0.26, -1.3, 0.8, 0.19, 0.05, edge);
        part(
          x + 0.23,
          0.22 + j * 0.26,
          -1.26,
          0.16,
          0.055,
          0.03,
          j % 2 ? 0x80efca : 0xffc564,
        );
      }
    }
    // Shared plan: two perimeter walls, glass partitions and a continuous front aisle.
    part(0, -0.04, 0, 7, 0.12, 6, 0xe2e9ed);
    for (let j = 0; j < 7; j++)
      part(-3 + j, 0.023, 0, 0.985, 0.012, 5.95, 0xeff2ef);
    part(0, 0.045, 0.05, 5.68, 0.045, 3.83, 0xc6d7dc);
    part(0, 0.078, 1.91, 5.68, 0.034, 0.09, accent);
    part(0, 0.041, 2.72, 7, 0.04, 0.08, 0xb2c4cb);
    if (!row) {
      part(0, 1.34, -2.96, 7, 2.68, 0.15, 0xe1ebf3);
      part(0, 2.68, -2.96, 7, 0.08, 0.19, white);
      part(-1.06, 1.64, -2.85, 4.3, 1.58, 0.09, 0x9fc7dc);
      for (let k = 0; k < 5; k++)
        part(-3.2 + k * 1.07, 1.64, -2.78, 0.062, 1.65, 0.11, white);
      part(-1.06, 0.85, -2.74, 4.43, 0.09, 0.32, white);
      part(2.14, 1.64, -2.82, 2.15, 1.62, 0.17, accent);
      for (let j = 0; j < 4; j++)
        part(
          1.52 + j * 0.39,
          1.24 + j * 0.08,
          -2.71,
          0.23,
          0.36 + j * 0.16,
          0.06,
          white,
        );
    } else {
      part(0.7, 0.51, -2.96, 5.55, 1, 0.1, white);
      part(0.7, 1.01, -2.96, 5.55, 0.06, 0.16, accent);
    }
    if (!col) {
      part(-3.47, 1.21, -0.48, 0.14, 2.42, 5, 0xf5f6f4);
      for (let k = 0; k < 7; k++)
        part(-3.36, 1.24, -2.65 + k * 0.28, 0.12, 2.32, 0.13, oak);
      part(-3.36, 1.5, 0.62, 0.1, 1.24, 1.77, accent);
    } else {
      const pane = new T.Mesh(boxes, glass);
      pane.scale.set(0.07, 1.86, 4.58);
      pane.position.set(-3.48, 0.96, -0.63);
      group.add(pane);
      for (let j = 0; j < 4; j++)
        part(-3.48, 1, -2.92 + j * 1.53, 0.07, 2, 0.07, edge);
      part(-3.48, 1.98, -0.63, 0.09, 0.08, 4.64, edge);
    }
    const server = /hạ tầng|mạng|server|\bit\b|infra|network|công nghệ/i.test(
      name,
    );
    const meeting =
      /họp|nhân sự|quản lý|điều hành|hr\b/i.test(name) ||
      (!server && i % 3 === 2);
    if (meeting) {
      part(0, 0.49, -0.25, 2.94, 0.92, 0.52, white);
      part(0, 0.97, -0.25, 4.4, 0.15, 1.6, oak);
      for (const s of [-1, 1])
        for (const x of [-1.44, 0, 1.44]) {
          chair(x, -0.25 + s * 1.17, s);
          part(x, 1.06, -0.25 + s * 0.46, 0.55, 0.025, 0.36, white);
        }
      part(0, 1.13, -0.25, 0.37, 0.16, 0.33, accent, pots);
    } else {
      desk(-1.47, -1.12);
      if (server || i % 3 === 1) {
        rack(1.02);
        rack(2.1);
        part(1.46, 0.46, 0.99, 2.02, 0.88, 0.74, white);
        part(1.46, 0.93, 0.99, 2.08, 0.09, 0.78, oak);
        part(1.5, 0.5, 1.37, 1.83, 0.61, 0.04, accent);
      } else desk(1.15, -1.12);
    }
    plant(2.88, 1.55);
    plant(-2.87, 1.62);
    // A low colored sill keeps the entrance and sight lines clear.
    part(-1.86, 0.35, 2.09, 3.19, 0.68, 0.15, accent);
    part(-1.86, 0.71, 2.09, 3.22, 0.08, 0.19, white);
    for (const [geometry, batch] of pieces) {
      const mesh = new T.InstancedMesh(geometry, material, batch.length);
      batch.forEach((piece, j) => {
        mesh.setMatrixAt(j, piece.matrix);
        mesh.setColorAt(j, new T.Color(piece.color));
      });
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      mesh.userData.room = i;
      group.add(mesh);
    }
    const outline = new T.LineSegments(
      new T.EdgesGeometry(new T.BoxGeometry(6.92, 0.03, 5.92)),
      new T.LineBasicMaterial({ color: 0x00af95 }),
    );
    outline.position.y = 0.1;
    outline.visible = false;
    group.add(outline);
    return {
      group,
      material,
      outline,
      anchor: group.position.clone().add(new T.Vector3(0, 2.65, 0)),
    };
  }
  return {
    model,
    width,
    depth,
    rooms,
    dispose() {
      for (const room of rooms) {
        room.group.traverse((obj) => {
          if (obj instanceof T.InstancedMesh) obj.dispose();
        });
        room.material.dispose();
        room.outline.geometry.dispose();
        room.outline.material.dispose();
      }
      boxes.dispose();
      pots.dispose();
      leaves.dispose();
      glass.dispose();
      slab.dispose();
    },
  };
}
