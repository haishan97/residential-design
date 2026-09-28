import * as THREE from "three";
import { OrbitControls } from "/assets/vendor/OrbitControls.js";

const SYSTEM_COLORS = {
  cold_water: 0x2f82d0,
  hot_water: 0xd65145,
  drainage: 0x737b77,
  power: 0xd99a28,
  weak_current: 0x8064b2,
  gas: 0x2e9a70,
};

const ROOM_COLORS = {
  living_room: 0xc9d6cf,
  bedroom: 0xded2b9,
  kitchen: 0xc6d0cb,
  bathroom: 0xb9ced2,
  dining_room: 0xd2d3bd,
  other: 0xd3d7d4,
};

const MATERIAL_COLORS = {
  mat_oak: 0x9a6f43, mat_walnut: 0x5d3826,
  mat_linen_green: 0x60766b, mat_linen_warm: 0xb8aa94,
  mat_stone_light: 0xc8c5bc, mat_cabinet_white: 0xe6e2d8,
  mat_metal_black: 0x24282a, mat_glass: 0xb9d4d1,
  mat_gray_oak: 0x8b8173, mat_herringbone: 0xa69a89,
};

function resolveMaterialColor(identifier, fallback = 0x8b918d) {
  if (identifier in MATERIAL_COLORS) return MATERIAL_COLORS[identifier];
  if (typeof identifier === "string" && /^#[0-9a-fA-F]{6}$/.test(identifier)) {
    // Client hex colors are sRGB; convert so the viewport matches the render.
    return new THREE.Color(identifier).convertSRGBToLinear();
  }
  return fallback;
}

const WALL_PALETTE = [
  ["#E8E2D6", "暖白"], ["#B4BFA8", "豆绿"], ["#CFB3A5", "陶土粉"],
  ["#D6D6D2", "浅灰"], ["#B8C8D4", "雾蓝"], ["#EFE6D4", "奶油"],
];

const MOVABLE_CATEGORIES = new Set([
  "sofa", "bed", "table", "chair", "table_lamp", "cabinet", "tv", "tv_cabinet", "ac", "toilet",
]);

function rotatedFootprint(x, z, w, d, rotRad) {
  const c = Math.abs(Math.cos(rotRad));
  const s = Math.abs(Math.sin(rotRad));
  const halfW = (w * c + d * s) / 2;
  const halfD = (w * s + d * c) / 2;
  return [x - halfW, z - halfD, x + halfW, z + halfD];
}

function closestPointOnSegment(px, pz, start, end) {
  const dx = end.x - start.x, dz = end.z - start.z;
  const lengthSquared = dx * dx + dz * dz;
  if (lengthSquared <= 1e-9) return { x: start.x, z: start.z };
  const t = Math.max(0, Math.min(1, ((px - start.x) * dx + (pz - start.z) * dz) / lengthSquared));
  return { x: start.x + t * dx, z: start.z + t * dz };
}

function footprintsOverlap(first, second) {
  return !(
    first[2] <= second[0] || second[2] <= first[0]
    || first[3] <= second[1] || second[3] <= first[1]
  );
}

// Mirror of the server rule: wall-hung screens and split AC units occupy no
// floor space, so they are excluded from footprint checks.
function isFloorAsset(asset) {
  if (asset.category === "tv") return false;
  if (asset.category === "ac" && asset.height_mm <= 500) return false;
  return true;
}

function disposeObject(object) {
  object.traverse((child) => {
    child.geometry?.dispose?.();
    if (Array.isArray(child.material)) child.material.forEach((material) => material.dispose());
    else child.material?.dispose?.();
  });
}

let plankTextureCache = null;

function plankTexture() {
  // Procedural oak plank texture drawn once on a canvas: plank rows with
  // per-plank tone variation, seams and subtle grain streaks.
  if (plankTextureCache) return plankTextureCache;
  const canvas = document.createElement("canvas");
  canvas.width = 512; canvas.height = 512;
  const context = canvas.getContext("2d");
  const rows = 8, plankHeight = canvas.height / rows;
  for (let row = 0; row < rows; row += 1) {
    const offset = (row % 2) * 128;
    for (let start = -256; start < canvas.width; start += 256) {
      const tone = 0.86 + Math.random() * 0.22;
      const base = [212, 168, 116];
      context.fillStyle = `rgb(${base.map((c) => Math.round(Math.min(255, c * tone))).join(",")})`;
      context.fillRect(start + offset, row * plankHeight, 253, plankHeight - 2);
      context.strokeStyle = "rgba(84, 56, 30, 0.55)";
      context.lineWidth = 2;
      context.strokeRect(start + offset + 1, row * plankHeight + 1, 251, plankHeight - 3);
      context.strokeStyle = "rgba(140, 100, 60, 0.25)";
      context.lineWidth = 1;
      for (let grain = 0; grain < 5; grain += 1) {
        const y = row * plankHeight + 4 + Math.random() * (plankHeight - 8);
        context.beginPath();
        context.moveTo(start + offset + 4, y);
        context.bezierCurveTo(start + offset + 90, y + 3, start + offset + 170, y - 3, start + offset + 250, y + 1);
        context.stroke();
      }
    }
  }
  plankTextureCache = new THREE.CanvasTexture(canvas);
  plankTextureCache.wrapS = THREE.RepeatWrapping;
  plankTextureCache.wrapT = THREE.RepeatWrapping;
  plankTextureCache.colorSpace = THREE.SRGBColorSpace;
  plankTextureCache.anisotropy = 4;
  return plankTextureCache;
}

function scaledSphereMesh(radiusMm, scale, material) {
  const geometry = new THREE.SphereGeometry(0.5, 18, 14);
  const mesh = new THREE.Mesh(geometry, material);
  mesh.scale.set(radiusMm * scale[0], radiusMm * scale[1], radiusMm * scale[2]);
  return mesh;
}

function bounds(room) {
  const xs = room.boundary.map((point) => point.x_mm / 1000);
  const zs = room.boundary.map((point) => point.y_mm / 1000);
  return {
    minX: Math.min(...xs), maxX: Math.max(...xs),
    minZ: Math.min(...zs), maxZ: Math.max(...zs),
  };
}

function pointSegmentDistance(point, start, end) {
  const dx = end.x - start.x, dz = end.z - start.z;
  const lengthSquared = dx * dx + dz * dz;
  if (lengthSquared <= 1e-9) return Math.hypot(point.x - start.x, point.z - start.z);
  const fraction = Math.max(0, Math.min(1, ((point.x - start.x) * dx + (point.z - start.z) * dz) / lengthSquared));
  return Math.hypot(point.x - (start.x + fraction * dx), point.z - (start.z + fraction * dz));
}

function segmentsIntersect(a, b, c, d) {
  const cross = (p, q, r) => (q.x - p.x) * (r.z - p.z) - (q.z - p.z) * (r.x - p.x);
  const firstA = cross(a, b, c), firstB = cross(a, b, d);
  const secondA = cross(c, d, a), secondB = cross(c, d, b);
  return ((firstA > 0 && firstB < 0) || (firstA < 0 && firstB > 0))
    && ((secondA > 0 && secondB < 0) || (secondA < 0 && secondB > 0));
}

const WEATHER_ENVIRONMENTS = {
  sunny: { background: 0x64788c, sun: 2.6, hemi: 2.3, sunColor: 0xfff3e0 },
  cloudy: { background: 0x49525c, sun: 1.0, hemi: 1.7, sunColor: 0xdfe6ee },
  rainy: { background: 0x3a424c, sun: 0.45, hemi: 1.15, sunColor: 0xc9d2da },
  night: { background: 0x14171c, sun: 0.04, hemi: 0.35, sunColor: 0x8ea4c8 },
};

export class BlenderWorkbench {
  constructor(canvas, { onSelect, onSceneChange, onAssetMove } = {}) {
    this.canvas = canvas;
    this.onSelect = onSelect || (() => {});
    this.onSceneChange = onSceneChange || (() => {});
    this.onAssetMove = onAssetMove || (() => {});
    this.assetRoots = new Map();
    this.moveables = [];
    this.dragAsset = null;
    this.walls = [];
    this.snapToWall = true;
    this.preview = null;
    this.selectables = [];
    this.selected = null;
    this.transparentWalls = true;
    this.floorSlabVisible = true;
    this.mepVisible = false;
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x292c31);
    this.camera = new THREE.PerspectiveCamera(48, 1, 0.01, 200);
    this.activeHorizontalFov = null;
    this.renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: true,
      alpha: false,
      preserveDrawingBuffer: true,
    });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.screenSpacePanning = true;
    this.raycaster = new THREE.Raycaster();
    this.pointer = new THREE.Vector2();
    this.root = new THREE.Group();
    this.root.name = "Scene IR";
    this.scene.add(this.root);
    this.addEnvironment();
    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(canvas.parentElement);
    canvas.addEventListener("pointerdown", (event) => this.startAssetDrag(event));
    canvas.addEventListener("pointermove", (event) => this.dragAssetMove(event));
    canvas.addEventListener("pointerup", (event) => this.endAssetDrag(event));
    this.animate = this.animate.bind(this);
    this.frame = requestAnimationFrame(this.animate);
  }

  addEnvironment() {
    this.hemisphere = new THREE.HemisphereLight(0xe8f1ff, 0x42403a, 2.2);
    this.scene.add(this.hemisphere);
    this.sun = new THREE.DirectionalLight(0xffffff, 2.4);
    this.sun.position.set(-8, 14, -9);
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(1024, 1024);
    this.scene.add(this.sun);
    this.grid = new THREE.GridHelper(30, 60, 0x65696f, 0x3a3d42);
    this.grid.position.y = -0.01;
    this.scene.add(this.grid);
    this.axes = new THREE.AxesHelper(1.2);
    this.axes.position.set(-0.4, 0.02, -0.4);
    this.scene.add(this.axes);
    this.fixtureLights = [];
  }

  applyEnvironment({ weather, daylight = true, ceiling_lights = true, accent_lights = true } = {}) {
    this.environmentOptions = { weather, daylight, ceiling_lights, accent_lights };
    const environment = WEATHER_ENVIRONMENTS[weather] || WEATHER_ENVIRONMENTS.sunny;
    this.scene.background = new THREE.Color(environment.background);
    this.sun.intensity = daylight ? environment.sun : 0.04;
    this.sun.color.setHex(environment.sunColor);
    this.hemisphere.intensity = Math.max(environment.hemi, daylight ? 0.6 : 0.18);
    (this.fixtureLights || []).forEach(({ light, lens, group }) => {
      const enabled = group === "accent" ? accent_lights : ceiling_lights;
      light.intensity = enabled ? light.userData.baseIntensity : 0;
      lens.material.emissiveIntensity = enabled ? light.userData.baseEmissive : 0.05;
    });
  }

  setPreview(preview) {
    // Same-project refreshes (drag/nudge/finish/paint) keep the current orbit;
    // switching projects resets to the designed camera view.
    const sameProject = this.preview && this.preview.project_id === preview.project_id;
    this.preview = preview;
    this.clearRoot();
    this.roomsGroup = new THREE.Group(); this.roomsGroup.name = "Rooms";
    this.floorGroup = new THREE.Group(); this.floorGroup.name = "Floor Slab and Finish";
    this.wallsGroup = new THREE.Group(); this.wallsGroup.name = "Walls";
    this.furnitureGroup = new THREE.Group(); this.furnitureGroup.name = "Furniture";
    this.openingsGroup = new THREE.Group(); this.openingsGroup.name = "Doors and Windows";
    this.stairsGroup = new THREE.Group(); this.stairsGroup.name = "Staircases";
    this.ceilingGroup = new THREE.Group(); this.ceilingGroup.name = "Ceilings";
    this.fixturesGroup = new THREE.Group(); this.fixturesGroup.name = "Lighting fixtures";
    this.mepGroup = new THREE.Group(); this.mepGroup.name = "MEP";
    this.root.add(this.floorGroup, this.roomsGroup, this.wallsGroup, this.openingsGroup, this.furnitureGroup, this.stairsGroup, this.ceilingGroup, this.fixturesGroup, this.mepGroup);
    (preview.render.floor_slabs || []).forEach((slab) => this.addFloorSlab(slab));
    (preview.render.floor_zones || []).forEach((zone) => this.addFloorZone(zone));
    preview.render.rooms.forEach((room) => this.addRoom(room));
    preview.construction.walls.filter((wall) => wall.renderable !== false).forEach((wall) => this.addWall(wall));
    preview.construction.openings
      .filter((opening) => opening.eligible_for_blender !== false)
      .forEach((opening) => this.addOpening(opening));
    preview.render.assets.forEach((asset) => {
      this.addCatalogAsset(asset);
      if (isFloorAsset(asset)) {
        this.moveables.push({
          id: asset.id,
          w: asset.width_mm / 1000,
          d: asset.depth_mm / 1000,
          slack: String(asset.catalog_id || "").includes("dining") ? 0.38 : 0,
        });
      }
    });
    this.addFixtures(preview);
    this.addDecorations(preview);
    preview.construction.openings
      .filter((opening) => opening.kind !== "door" && opening.eligible_for_blender !== false)
      .forEach((opening) => this.addCurtains(opening));
    preview.render.staircases.forEach((stair) => this.addStaircase(stair));
    (preview.render.ceiling_zones || []).forEach((zone) => this.addCeiling(zone));
    (preview.render.light_fixtures || []).forEach((fixture) => this.addLightFixture(fixture));
    preview.mep.routes.forEach((route) => this.addRoute(route));
    this.setWallsTransparent(this.transparentWalls);
    this.setFloorSlabVisible(this.floorSlabVisible);
    this.setMepVisible(this.mepVisible);
    this.applyEnvironment(this.environmentOptions || { weather: "sunny" });
    if (!sameProject) {
      // First load (or project switch): jump to the designed view.
      if (!this.setCameraView(preview.render.camera_views?.[0]?.id)) this.fitView();
    }
    this.onSceneChange(this.listObjects(), this.sceneStats());
  }

  clearRoot() {
    this.selectables = [];
    this.selected = null;
    this.assetRoots.clear();
    this.moveables = [];
    this.dragAsset = null;
    this.walls = (this.preview?.construction.walls || [])
      .filter((wall) => wall.renderable !== false)
      .map((wall) => [
        { x: wall.start.x_mm / 1000, z: wall.start.y_mm / 1000 },
        { x: wall.end.x_mm / 1000, z: wall.end.y_mm / 1000 },
      ]);
    while (this.root.children.length) {
      const child = this.root.children.pop();
      disposeObject(child);
    }
  }

  addRoom(room) {
    const shape = new THREE.Shape();
    room.boundary.forEach((point, index) => {
      const x = point.x_mm / 1000;
      const y = point.y_mm / 1000;
      if (index === 0) shape.moveTo(x, y); else shape.lineTo(x, y);
    });
    shape.closePath();
    const geometry = new THREE.ShapeGeometry(shape);
    geometry.rotateX(Math.PI / 2);
    const material = new THREE.MeshStandardMaterial({
      color: ROOM_COLORS[room.type] || ROOM_COLORS.other,
      roughness: 0.88,
      metalness: 0,
      side: THREE.DoubleSide,
    });
    const mesh = new THREE.Mesh(geometry, material);
    mesh.receiveShadow = true;
    mesh.name = room.name;
    mesh.userData = { id: room.id, category: "房间", type: room.type, label: room.name };
    this.roomsGroup.add(mesh);
    this.selectables.push(mesh);
  }

  addFloorSlab(slab) {
    const width = slab.width_mm / 1000, depth = slab.depth_mm / 1000;
    const thickness = slab.thickness_mm / 1000, finish = slab.finish_thickness_mm / 1000;
    const concrete = new THREE.MeshStandardMaterial({ color: 0x8e9290, roughness: .92 });
    const texture = plankTexture().clone();
    texture.needsUpdate = true;
    texture.repeat.set(width / 2.9, depth / 2.9);
    const wood = new THREE.MeshStandardMaterial({ map: texture, color: 0xd8c4a4, roughness: .42 });
    const structure = new THREE.Mesh(new THREE.BoxGeometry(width, thickness, depth), concrete);
    structure.position.set(width / 2, -thickness / 2, depth / 2);
    structure.name = slab.label; structure.receiveShadow = true;
    structure.userData = { id: slab.id, label: slab.label, category: "结构楼板", thickness_mm: slab.thickness_mm };
    const floor = new THREE.Mesh(new THREE.BoxGeometry(width, finish, depth), wood);
    floor.position.set(width / 2, finish / 2, depth / 2);
    floor.name = "木地板完成面"; floor.receiveShadow = true;
    floor.userData = { id: `${slab.id}_finish`, label: "地板完成面", category: "地板", thickness_mm: slab.finish_thickness_mm, material: slab.finish_material_id };
    this.floorGroup.add(structure, floor); this.selectables.push(structure, floor);
  }

  addFloorZone(zone) {
    const width = zone.width_mm / 1000, depth = zone.depth_mm / 1000;
    const height = Math.max(.006, (zone.elevation_mm || 22) / 1000);
    const material = new THREE.MeshStandardMaterial({
      color: MATERIAL_COLORS[zone.material_id] || MATERIAL_COLORS.mat_oak,
      roughness: .50,
    });
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(width, height, depth), material);
    mesh.position.set(zone.center.x_mm / 1000, height / 2 + .018, zone.center.y_mm / 1000);
    mesh.rotation.y = THREE.MathUtils.degToRad(zone.rotation_deg || 0);
    mesh.name = zone.label;
    mesh.receiveShadow = true;
    mesh.userData = {
      id: zone.id, label: zone.label, category: "地面饰面分区",
      material: zone.material_id, provenance: zone.provenance, confidence: zone.confidence,
    };
    this.floorGroup.add(mesh);
    this.selectables.push(mesh);
  }

  addWall(wall) {
    const startX = wall.start.x_mm / 1000;
    const startZ = wall.start.y_mm / 1000;
    const endX = wall.end.x_mm / 1000;
    const endZ = wall.end.y_mm / 1000;
    const length = Math.hypot(endX - startX, endZ - startZ);
    const height = this.preview.render.wall_height_mm / 1000;
    const thickness = wall.width_mm / 1000;
    const angle = -Math.atan2(endZ - startZ, endX - startX);
    const ux = (endX - startX) / length, uz = (endZ - startZ) / length;
    const wallHex = this.preview.render.wall_color_hex || "";
    const wallColor = /^#[0-9a-fA-F]{6}$/.test(wallHex)
      ? new THREE.Color(wallHex).convertSRGBToLinear()
      : 0xd8ddd9;
    const material = new THREE.MeshStandardMaterial({ color: wallColor, roughness: 0.78, transparent: true });
    const data = { id: wall.id, category: "墙体", type: wall.kind, label: wall.id, length_m: length.toFixed(3), thickness_mm: wall.width_mm, start_x: startX, start_z: startZ, end_x: endX, end_z: endZ };
    const addPart = (name, from, to, bottom, top) => {
      if (to - from < .03 || top - bottom < .03) return;
      const mesh = new THREE.Mesh(new THREE.BoxGeometry(to - from, top - bottom, thickness), material.clone());
      const center = (from + to) / 2;
      mesh.position.set(startX + ux * center, (bottom + top) / 2, startZ + uz * center);
      mesh.rotation.y = angle; mesh.castShadow = true; mesh.receiveShadow = true; mesh.name = name;
      mesh.userData = data; this.wallsGroup.add(mesh); this.selectables.push(mesh);
    };
    const hosted = (this.preview.construction.source === "cad_import" ? [] : this.preview.construction.openings)
      .filter((opening) => opening.eligible_for_blender !== false)
      .filter((opening) => opening.host_wall_id === wall.id)
      .map((opening) => {
        const px = opening.position.x_mm / 1000 - startX, pz = opening.position.y_mm / 1000 - startZ;
        return { opening, center: Math.max(0, Math.min(length, px * ux + pz * uz)) };
      }).sort((a, b) => a.center - b.center);
    let cursor = 0;
    hosted.forEach(({ opening, center }, index) => {
      const half = Math.min(opening.width_mm / 2000, length / 2);
      const from = Math.max(cursor, center - half), to = Math.min(length, center + half);
      addPart(`${wall.id} segment ${index + 1}`, cursor, from, 0, height);
      if (opening.kind === "door") addPart(`${wall.id} door head`, from, to, Math.min(height, opening.height_mm / 1000), height);
      else {
        const sill = (opening.sill_height_mm ?? 900) / 1000;
        const openingTop = Math.min(height, sill + Math.min(1.6, opening.height_mm / 1000));
        addPart(`${wall.id} window sill wall`, from, to, 0, sill);
        addPart(`${wall.id} window head`, from, to, openingTop, height);
      }
      cursor = Math.max(cursor, to);
    });
    addPart(`${wall.id} final segment`, cursor, length, 0, height);
  }

  addBox({ id, label, category, x, y, z, width, height, depth, color }) {
    const geometry = new THREE.BoxGeometry(width, height, depth);
    const material = new THREE.MeshStandardMaterial({ color, roughness: 0.72 });
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.set(x + width / 2, y + height / 2, z + depth / 2);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    mesh.name = label;
    mesh.userData = { id, label, category, width_m: width.toFixed(2), depth_m: depth.toFixed(2), height_m: height.toFixed(2) };
    this.furnitureGroup.add(mesh);
    this.selectables.push(mesh);
  }

  addFurniture(room) {
    const box = bounds(room);
    const width = box.maxX - box.minX;
    const depth = box.maxZ - box.minZ;
    if (room.type === "living_room") {
      this.addBox({ id: `furniture_${room.id}_sofa`, label: "沙发", category: "家具", x: box.minX + width * 0.13, y: 0, z: box.minZ + depth * 0.36, width: Math.min(2.4, width * 0.48), height: 0.72, depth: 0.86, color: 0x527463 });
      this.addBox({ id: `furniture_${room.id}_table`, label: "茶几", category: "家具", x: box.minX + width * 0.30, y: 0, z: box.minZ + depth * 0.62, width: 1.1, height: 0.38, depth: 0.58, color: 0x927a5b });
    } else if (room.type === "bedroom") {
      this.addBox({ id: `furniture_${room.id}_bed`, label: `${room.name}床`, category: "家具", x: box.minX + width * 0.14, y: 0, z: box.minZ + depth * 0.15, width: Math.min(1.8, width * 0.60), height: 0.48, depth: Math.min(2.0, depth * 0.66), color: 0xcbb88e });
    } else if (room.type === "kitchen") {
      this.addBox({ id: `furniture_${room.id}_counter`, label: "厨房操作台", category: "固定家具", x: box.minX + 0.10, y: 0, z: box.minZ + 0.10, width: Math.min(0.62, width * 0.24), height: 0.90, depth: Math.max(0.8, depth - 0.2), color: 0x879a91 });
    } else if (room.type === "bathroom") {
      this.addBox({ id: `furniture_${room.id}_vanity`, label: "浴室柜", category: "固定家具", x: box.minX + 0.12, y: 0, z: box.minZ + 0.12, width: Math.min(0.72, width * 0.45), height: 0.82, depth: 0.48, color: 0x98aaa7 });
    }
  }

  addCatalogAsset(asset) {
    const width = asset.width_mm / 1000;
    const depth = asset.depth_mm / 1000;
    const height = asset.height_mm / 1000;
    const color = resolveMaterialColor(asset.material_id);
    const root = new THREE.Group();
    const data = {
      id: asset.id, label: asset.label, category: "案例库家具",
      width_m: width.toFixed(2), depth_m: depth.toFixed(2), height_m: height.toFixed(2),
      catalog_id: asset.catalog_id,
      material: asset.material_id,
      provenance: asset.provenance === "catalog_placeholder" ? "案例库占位" : "已选择",
      confidence: `${Math.round(asset.confidence * 100)}%`,
      room: asset.room_name || "-", movable: asset.movable ? "可通过对话移动" : "固定",
    };
    root.name = asset.label;
    root.position.set(asset.position.x_mm / 1000, 0, asset.position.y_mm / 1000);
    root.rotation.y = THREE.MathUtils.degToRad(asset.rotation_deg || 0);
    const upholstery = new THREE.MeshStandardMaterial({ color, roughness: 0.82 });
    const cushion = new THREE.MeshStandardMaterial({ color: new THREE.Color(color).offsetHSL(0, -0.04, 0.05), roughness: 0.86 });
    const wood = new THREE.MeshStandardMaterial({ color: MATERIAL_COLORS.mat_walnut, roughness: 0.52 });
    const white = new THREE.MeshStandardMaterial({ color: 0xe7e3d9, roughness: 0.9 });
    const metal = new THREE.MeshStandardMaterial({ color: MATERIAL_COLORS.mat_metal_black, roughness: 0.28, metalness: 0.68 });
    const pillowTone = new THREE.MeshStandardMaterial({ color: 0xcbb89a, roughness: 0.88 });
    const pillowTone2 = new THREE.MeshStandardMaterial({ color: 0x8ba394, roughness: 0.88 });
    const box = (name, dimensions, position, material = upholstery) => {
      const mesh = new THREE.Mesh(new THREE.BoxGeometry(...dimensions), material);
      mesh.name = name;
      mesh.position.set(...position);
      mesh.castShadow = true; mesh.receiveShadow = true;
      mesh.userData = data;
      root.add(mesh); this.selectables.push(mesh);
      return mesh;
    };
    const puff = (name, dimensions, position, material = cushion) => {
      const mesh = scaledSphereMesh(1, dimensions, material);
      mesh.name = name;
      mesh.position.set(...position);
      mesh.castShadow = true; mesh.receiveShadow = true;
      mesh.userData = data;
      root.add(mesh); this.selectables.push(mesh);
      return mesh;
    };
    const leg = (name, position, radius = .028, legHeight = .22, material = wood) => {
      const mesh = new THREE.Mesh(new THREE.CylinderGeometry(radius, radius * 0.85, legHeight, 12), material);
      mesh.name = name;
      mesh.position.set(...position);
      mesh.castShadow = true;
      mesh.userData = data;
      root.add(mesh); this.selectables.push(mesh);
      return mesh;
    };
    if (asset.category === "sofa") {
      box("沙发底座", [width * .96, height * .30, depth * .96], [0, height * .24, 0]);
      box("沙发靠背", [width * .96, height * .68, depth * .17], [0, height * .62, depth * .40]);
      box("左扶手", [width * .09, height * .50, depth * .94], [-width * .455, height * .46, 0]);
      box("右扶手", [width * .09, height * .50, depth * .94], [width * .455, height * .46, 0]);
      const cushionCount = Math.max(1, Math.min(4, Number(asset.custom_params?.cushion_count) || 3));
      const cushionSpan = width * .88;
      const cushionWidth = (cushionSpan / cushionCount) * .98;
      for (let index = 0; index < cushionCount; index += 1) {
        const cushionX = -cushionSpan / 2 + (cushionSpan * (index + .5)) / cushionCount;
        puff(`坐垫 ${index + 1}`, [cushionWidth * .96, height * .17, depth * .68], [cushionX, height * .44, -depth * .10]);
        puff(`靠包 ${index + 1}`, [cushionWidth * .92, height * .34, depth * .13], [cushionX, height * .60, depth * .28]);
      }
      puff("抱枕左", [width * .16, width * .16, depth * .12], [-width * .32, height * .56, depth * .18], pillowTone).rotation.x = -0.24;
      puff("抱枕右", [width * .16, width * .16, depth * .12], [width * .32, height * .56, depth * .18], pillowTone2).rotation.x = -0.24;
      box("搭毯", [width * .11, height * .10, depth * .55], [-width * .455, height * .60, -depth * .10], pillowTone);
      for (const dx of [-.40, .40]) for (const dz of [-.38, .38]) leg(`沙发脚${dx}${dz}`, [width * dx, .11, depth * dz]);
    } else if (asset.category === "bed") {
      box("床架", [width, .30, depth], [0, .17, 0], wood);
      box("床垫", [width * .96, .28, depth * .93], [0, .42, 0], white);
      box("被子", [width * 1.04, .13, depth * .82], [0, .56, -depth * .04], upholstery);
      box("被褶", [width * .98, .07, depth * .30], [0, .63, depth * .26], upholstery);
      box("软包床头", [width * 1.02, height, .14], [0, height / 2, depth * .47]);
      for (const [index, dx] of [-width * .26, 0, width * .27].entries()) {
        puff(`枕头 ${index + 1}`, [width * .28, .15, depth * .20], [dx, .665, depth * .30], white);
      }
      const bolster = new THREE.Mesh(new THREE.CylinderGeometry(.07, .07, width * .5, 14), upholstery);
      bolster.name = "长枕"; bolster.position.set(-width * .13, .70, depth * .35);
      bolster.rotation.z = Math.PI / 2;
      bolster.castShadow = true; bolster.userData = data;
      root.add(bolster); this.selectables.push(bolster);
    } else if (asset.category === "table") {
      const isDining = String(asset.catalog_id || "").includes("dining");
      box("桌面", [width, .08, depth], [0, height - .04, 0]);
      if (isDining) {
        box("餐桌腿左", [.08, height - .08, depth * .82], [-width * .34, (height - .04) / 2, 0], upholstery);
        box("餐桌腿右", [.08, height - .08, depth * .82], [width * .34, (height - .04) / 2, 0], upholstery);
        box("桌撑", [width * .62, .06, .07], [0, .18, 0], upholstery);
        for (let index = -1; index <= 1; index += 1) {
          for (const side of [-1, 1]) {
            const chairX = index * width * .29, chairZ = side * depth * .84;
            box(`餐椅座${index}${side}`, [width * .20, .09, .42], [chairX, .455, chairZ], white);
            box(`餐椅背${index}${side}`, [width * .20, .50, .05], [chairX, .72, chairZ + side * .19], white);
            for (const legDx of [-.075, .075]) for (const legDz of [-.16, .16]) {
              leg(`餐椅腿${index}${side}${legDx}${legDz}`, [chairX + legDx, .225, chairZ + legDz], .014, .45, metal);
            }
          }
        }
      } else {
        for (const dx of [-.40, .40]) for (const dz of [-.36, .36]) {
          leg(`茶几腿${dx}${dz}`, [width * dx, (height - .04) / 2, depth * dz], .026, height - .08, metal);
        }
        box("茶几层板", [width * .80, .035, depth * .76], [0, height * .28, 0]);
        const bowl = new THREE.Mesh(new THREE.CylinderGeometry(.09, .07, .05, 18), white);
        bowl.name = "摆件"; bowl.position.set(0, height - .01, 0);
        bowl.castShadow = true; bowl.userData = data;
        root.add(bowl); this.selectables.push(bowl);
      }
    } else if (asset.category === "chair") {
      box("椅座", [width, .13, depth], [0, .45, 0]);
      box("椅背", [width, height * .56, .06], [0, height * .70, depth * .40]);
      box("椅背框", [width * .9, .12, .04], [0, .48, depth * .43], metal);
      for (const dx of [-.36, .36]) for (const dz of [-.32, .32]) {
        leg(`椅腿${dx}${dz}`, [width * dx, .225, depth * dz], .014, .45, metal);
      }
    } else if (asset.category === "table_lamp") {
      leg("台灯底座", [0, .022, 0], width * .34, .045, metal);
      leg("台灯杆", [0, height * .36, 0], .017, height * .68, metal);
      const shade = new THREE.Mesh(new THREE.CylinderGeometry(width * .28, width * .45, height * .32, 24), new THREE.MeshStandardMaterial({ color: 0xe7dcc7, roughness: .72, emissive: 0xffb968, emissiveIntensity: .55 }));
      shade.name = "灯罩"; shade.position.set(0, height * .78, 0); shade.userData = data; root.add(shade); this.selectables.push(shade);
    } else if (asset.category === "tv") {
      const screen = new THREE.MeshStandardMaterial({ color: 0x050507, roughness: .12, metalness: .4 });
      const centerY = 1.15;
      box("电视屏幕", [width, height, .035], [0, centerY, 0], screen);
      box("电视边框", [width + .02, height + .02, .018], [0, centerY, .012], metal);
      box("壁挂支架", [width * .3, height * .3, .05], [0, centerY, .03], metal);
    } else if (asset.category === "tv_cabinet") {
      box("电视柜体", [width, height - .02, depth], [0, height / 2 + .35, 0]);
      for (let index = 0; index < 3; index += 1) {
        box(`柜翻门 ${index + 1}`, [width / 3 - .014, height * .82, .02], [-width / 2 + (width * (index + .5)) / 3, height / 2 + .35, -depth * .5], white);
      }
      box("柜托架左", [.06, .36, depth * .7], [-width * .32, .18, 0], metal);
      box("柜托架右", [.06, .36, depth * .7], [width * .32, .18, 0], metal);
    } else if (asset.category === "ac") {
      const louver = new THREE.MeshStandardMaterial({ color: 0xb8babc, roughness: .3, metalness: .5 });
      if (height > 1.0) {
        box("柜机机身", [width, height, depth], [0, height / 2, 0]);
        box("柜机出风口", [width * .8, height * .55, .02], [0, height * .55, -depth * .52], louver);
        box("柜机显示屏", [width * .18, .05, .015], [width * .3, height * .88, -depth * .52], metal);
      } else {
        box("挂机机身", [width, height, depth], [0, 2.05, 0]);
        box("挂机导风板", [width * .9, .035, depth * .6], [0, 2.05 - height * .28, -depth * .52], louver);
        box("挂机显示屏", [.05, .12, .012], [-width * .32, 2.09, -depth * .52], metal);
      }
    } else {
      const doorCount = width > 1.6 ? 4 : 2;
      const doorWidth = (width - .06) / doorCount;
      const plinth = new THREE.MeshStandardMaterial({ color: 0x1a1b1c, roughness: .5 });
      box("柜体", [width, height - .10, depth], [0, height / 2 + .05, 0]);
      box("柜顶线", [width * 1.02, .03, depth * 1.04], [0, height - .015, 0]);
      box("柜脚座", [width * .96, .10, depth * .92], [0, .05, 0], plinth);
      for (let index = 0; index < doorCount; index += 1) {
        const doorX = -width / 2 + .03 + doorWidth * (index + .5);
        box(`柜门 ${index + 1}`, [doorWidth - .012, height - .16, .022], [doorX, height / 2 + .05, -depth * .51], white);
        leg(`柜门拉手 ${index + 1}`, [doorX + (index % 2 === 0 ? -1 : 1) * (doorWidth / 2 - .035), height * .55, -depth * .53], .009, height * .34, metal);
      }
    }
    root.userData = data;
    this.assetRoots.set(asset.id, root);
    this.furnitureGroup.add(root);
  }

  startAssetDrag(event) {
    if (!this.preview || event.button !== 0) return;
    // Walk all ray hits (near→far) and grab the first *draggable* object:
    // in top view the ray hits a ceiling panel before the furniture beneath it.
    const hits = this.raycastHits(event);
    let target = null;
    for (const hit of hits) {
      const userData = hit.object?.userData || {};
      if (!MOVABLE_CATEGORIES.has(userData.category)) continue;
      const root = this.assetRoots.get(userData.id);
      if (root) { target = { id: userData.id, root }; break; }
    }
    if (!target) return;
    const { id, root } = target;
    const floorPoint = this.floorPointAt(event);
    if (!floorPoint) return;
    this.dragAsset = {
      id,
      root,
      offsetX: floorPoint.x - root.position.x,
      offsetZ: floorPoint.z - root.position.z,
      startX: root.position.x,
      startZ: root.position.z,
      colliding: false,
    };
    this.controls.enabled = false;
  }

  dragAssetMove(event) {
    if (!this.dragAsset) return;
    const floorPoint = this.floorPointAt(event);
    if (!floorPoint) return;
    const root = this.dragAsset.root;
    root.position.x = floorPoint.x - this.dragAsset.offsetX;
    root.position.z = floorPoint.z - this.dragAsset.offsetZ;
    if (this.snapToWall) this.snapAgainstNearestWall(root);
    const colliding = this.dragAssetHits(root);
    this.dragAsset.colliding = colliding;
    this.dragAsset.root.traverse((child) => {
      const emissive = child.material?.emissive;
      if (!emissive) return;
      if (child.userData.baseEmissive === undefined) {
        child.userData.baseEmissive = child.material.emissive.getHex();
      }
      emissive.setHex(colliding ? 0x7a1f16 : child.userData.baseEmissive);
    });
  }

  dragAssetHits(root) {
    const meta = this.moveables.find((item) => root.userData.id === item.id);
    if (!meta) return false;
    const box = rotatedFootprint(
      root.position.x, root.position.z, meta.w, meta.d, root.rotation.y,
    );
    box[0] -= meta.slack + 0.04; box[1] -= meta.slack + 0.04;
    box[2] += meta.slack + 0.04; box[3] += meta.slack + 0.04;
    for (const other of this.moveables) {
      if (other.id === meta.id) continue;
      const otherRoot = this.assetRoots.get(other.id);
      if (!otherRoot) continue;
      const otherBox = rotatedFootprint(
        otherRoot.position.x, otherRoot.position.z, other.w, other.d, otherRoot.rotation.y,
      );
      otherBox[0] -= other.slack; otherBox[1] -= other.slack;
      otherBox[2] += other.slack; otherBox[3] += other.slack;
      if (footprintsOverlap(box, otherBox)) return true;
    }
    return false;
  }

  endAssetDrag(event) {
    if (!this.dragAsset) {
      this.pick(event);
      return;
    }
    const { id, root, colliding, startX, startZ } = this.dragAsset;
    this.dragAsset = null;
    this.controls.enabled = true;
    if (colliding) {
      // Revert instead of committing an overlap; the server would 409 anyway.
      root.position.x = startX;
      root.position.z = startZ;
      root.traverse((child) => {
        if (child.userData.baseEmissive !== undefined) {
          child.material?.emissive?.setHex(child.userData.baseEmissive);
        }
      });
      this.onAssetBlocked?.(id);
      return;
    }
    const xMm = Math.round(
      Math.max(60, Math.min(this.preview.width_mm - 60, root.position.x * 1000)),
    );
    const yMm = Math.round(
      Math.max(60, Math.min(this.preview.height_mm - 60, root.position.z * 1000)),
    );
    root.position.x = xMm / 1000;
    root.position.z = yMm / 1000;
    this.onAssetMove(id, xMm, yMm, null);
  }

  floorPointAt(event) {
    const rect = this.canvas.getBoundingClientRect();
    this.pointer.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
    this.pointer.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
    const plane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
    const point = new THREE.Vector3();
    this.raycaster.setFromCamera(this.pointer, this.camera);
    return this.raycaster.ray.intersectPlane(plane, point) ? point : null;
  }

  raycastAt(event) {
    return this.raycastHits(event)[0] || null;
  }

  raycastHits(event) {
    const rect = this.canvas.getBoundingClientRect();
    this.pointer.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
    this.pointer.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
    this.raycaster.setFromCamera(this.pointer, this.camera);
    return this.raycaster.intersectObjects(this.selectables, false);
  }

  setSnapToWall(value) {
    this.snapToWall = Boolean(value);
  }

  snapAgainstNearestWall(root) {
    // 家具背贴最近墙面：吸附半径 450mm，法向偏移半件深 + 2mm 缝。
    const SNAP_RADIUS = 0.45;
    const meta = this.moveables.find((item) => root.userData.id === item.id);
    if (!meta || !this.walls.length) return;
    const px = root.position.x, pz = root.position.z;
    let best = null;
    let bestDistance = Infinity;
    let roomCenterX = 0, roomCenterZ = 0;
    if (this.preview) {
      roomCenterX = this.preview.width_mm / 2000;
      roomCenterZ = this.preview.height_mm / 2000;
    }
    for (const [start, end] of this.walls) {
      const closest = closestPointOnSegment(px, pz, start, end);
      const distance = Math.hypot(px - closest.x, pz - closest.z);
      if (distance < bestDistance) {
        bestDistance = distance;
        best = { start, end, closest };
      }
    }
    if (!best || bestDistance > SNAP_RADIUS) return;
    let dx = best.end.x - best.start.x, dz = best.end.z - best.start.z;
    const wallLength = Math.hypot(dx, dz);
    if (wallLength < 0.2) return;
    dx /= wallLength; dz /= wallLength;
    let normalX = dz, normalZ = -dx;
    const midX = (best.start.x + best.end.x) / 2, midZ = (best.start.z + best.end.z) / 2;
    if ((roomCenterX - midX) * normalX + (roomCenterZ - midZ) * normalZ < 0) {
      normalX = -normalX; normalZ = -normalZ;
    }
    const offset = meta.d / 2 + 0.02;
    root.position.x = best.closest.x + normalX * offset;
    root.position.z = best.closest.z + normalZ * offset;
    // 家具正面（local -z）朝向房间内 = 内法线方向。
    const theta = Math.atan2(-normalX, -normalZ);
    root.rotation.y = theta;
  }

  nudgeAsset(id, dxMm, dyMm) {
    const root = this.assetRoots.get(id);
    if (!root || !this.preview) return;
    const xMm = Math.round(Math.max(60, Math.min(this.preview.width_mm - 60, root.position.x * 1000 + dxMm)));
    const yMm = Math.round(Math.max(60, Math.min(this.preview.height_mm - 60, root.position.z * 1000 + dyMm)));
    root.position.x = xMm / 1000;
    root.position.z = yMm / 1000;
    this.onAssetMove(id, xMm, yMm, null);
  }

  rotateAsset(id, deltaDeg) {
    const root = this.assetRoots.get(id);
    if (!root) return;
    root.rotation.y += THREE.MathUtils.degToRad(deltaDeg);
    const degrees = ((Math.round(THREE.MathUtils.radToDeg(root.rotation.y)) % 360) + 360) % 360;
    this.onAssetMove(id, null, null, degrees);
  }

  rotatePlan(offsetX, offsetZ, angle) {
    const cos = Math.cos(angle), sin = Math.sin(angle);
    return [offsetX * cos + offsetZ * sin, -offsetX * sin + offsetZ * cos];
  }

  addFixtures(preview) {
    // Initial reference design: outlet plates on walls, plus sink/faucet/toilet
    // bodies, so the scene is never an empty room shell.
    const plateMat = new THREE.MeshStandardMaterial({ color: 0xdedad5, roughness: .32 });
    const panelMat = new THREE.MeshStandardMaterial({ color: 0x2a2f33, roughness: .35, metalness: .3 });
    const porcelain = new THREE.MeshStandardMaterial({ color: 0xe5e3dd, roughness: .18 });
    const steel = new THREE.MeshStandardMaterial({ color: 0x8d9296, roughness: .28, metalness: .85 });
    const walls = (preview.construction.walls || []).filter((wall) => wall.renderable !== false);
    const nearestWall = (px, pz) => {
      let best = null;
      let bestD = Infinity;
      for (const wall of walls) {
        const d = pointSegmentDistance(
          { x: px, z: pz },
          { x: wall.start.x_mm / 1000, z: wall.start.y_mm / 1000 },
          { x: wall.end.x_mm / 1000, z: wall.end.y_mm / 1000 },
        );
        if (d < bestD) { bestD = d; best = wall; }
      }
      return best;
    };
    (preview.mep.points || []).forEach((point) => {
      const kind = point.point_kind || "";
      if (!["socket", "data_socket", "data_outlet", "switch", "distribution_panel", "manifold"].includes(kind)) return;
      const host = nearestWall(point.position.x_mm / 1000, point.position.y_mm / 1000);
      if (!host) return;
      const isPanel = kind === "distribution_panel" || kind === "manifold";
      const box = isPanel
        ? new THREE.BoxGeometry(.30, .42, .09)
        : new THREE.BoxGeometry(.086, .086, .014);
      const plate = new THREE.Mesh(box, isPanel ? panelMat : plateMat);
      plate.position.set(point.position.x_mm / 1000, (point.elevation_mm ?? 300) / 1000, point.position.y_mm / 1000);
      plate.rotation.y = -Math.atan2(host.end.y_mm - host.start.y_mm, host.end.x_mm - host.start.x_mm);
      plate.name = point.label;
      plate.userData = { id: `plate_${point.id}`, label: point.label, category: "墙电点位", elevation_mm: point.elevation_mm, kind };
      this.wallsGroup.add(plate);
      this.selectables.push(plate);
    });
    (preview.render.assets || []).forEach((asset) => {
      const w = asset.width_mm / 1000, d = asset.depth_mm / 1000, h = asset.height_mm / 1000;
      const x = asset.position.x_mm / 1000, z = asset.position.y_mm / 1000;
      const parts = [];
      const push = (geo, mat, px, py, pz, label) => {
        const mesh = new THREE.Mesh(geo, mat);
        mesh.position.set(px, py, pz);
        mesh.castShadow = true;
        mesh.userData = { id: `fixture_${asset.id}`, label, category: "水暖器件", host_asset: asset.label };
        parts.push(mesh); this.selectables.push(mesh);
      };
      if (String(asset.catalog_id || "").startsWith("kitchen_base")) {
        push(new THREE.BoxGeometry(w * .42, .1, d * .55), steel, x, h - .05, z - d * .1, "水槽");
        push(new THREE.CylinderGeometry(.018, .018, .24, 10), steel, x + w * .26, h + .12, z + d * .3, "水龙头");
      } else if (String(asset.catalog_id || "").startsWith("bath_vanity")) {
        const bowl = new THREE.SphereGeometry(w * .26, 18, 12);
        bowl.scale(1, .5, 1);
        push(bowl, porcelain, x, h + .05, z, "台盆");
        push(new THREE.CylinderGeometry(.015, .015, .16, 10), steel, x, h + .18, z - d * .32, "面盆龙头");
      } else if (asset.category === "toilet") {
        push(new THREE.BoxGeometry(w * .52, .42, d * .6), porcelain, x, .21, z - d * .08, "马桶座体");
        push(new THREE.BoxGeometry(w * .92, h * .5, .19), porcelain, x, h * .72, z + d * .4, "水箱");
        push(new THREE.CylinderGeometry(w * .31, w * .31, .07, 18), porcelain, x, .45, z - d * .12, "马桶圈");
      }
      if (!parts.length) return;
      const root = new THREE.Group();
      root.name = "水暖器件";
      root.add(...parts);
      const angle = THREE.MathUtils.degToRad(asset.rotation_deg || 0);
      parts.forEach((mesh) => {
        const dx = mesh.position.x - x, dz = mesh.position.z - z;
        mesh.position.x = x + dx * Math.cos(angle) + dz * Math.sin(angle);
        mesh.position.z = z - dx * Math.sin(angle) + dz * Math.cos(angle);
        mesh.rotation.y = angle;
      });
      this.furnitureGroup.add(root);
    });
  }

  addDecorations(preview) {
    const fabric = new THREE.MeshStandardMaterial({ color: 0x8a7d6a, roughness: .94 });
    const diningFabric = new THREE.MeshStandardMaterial({ color: 0x746f64, roughness: .94 });
    let plantBudget = 3;
    const leafDark = new THREE.MeshStandardMaterial({ color: 0x17402a, roughness: .68 });
    const leafLight = new THREE.MeshStandardMaterial({ color: 0x2a5a30, roughness: .66 });
    const potMaterial = new THREE.MeshStandardMaterial({ color: 0x522919, roughness: .78 });
    (preview.render.assets || []).forEach((asset) => {
      if (asset.provenance === "catalog_placeholder" && (asset.confidence ?? 0) < .55) return;
      if (!["sofa", "table"].includes(asset.category)) return;
      const x = asset.position.x_mm / 1000, z = asset.position.y_mm / 1000;
      const angle = THREE.MathUtils.degToRad(asset.rotation_deg || 0);
      const width = asset.width_mm / 1000, depth = asset.depth_mm / 1000;
      const isDining = String(asset.catalog_id || "").includes("dining");
      const [rugW, rugD] = isDining
        ? [Math.max(1.7, width * 1.35), Math.max(1.7, depth * 2.3)]
        : [Math.max(1.9, width * 1.28), Math.max(1.4, depth * 1.9)];
      const [ox, oz] = isDining ? [0, 0] : this.rotatePlan(0, -depth * .62, angle);
      const [swapW, swapD] = Math.abs(Math.sin(angle)) < .7 ? [rugW, rugD] : [rugD, rugW];
      const rug = new THREE.Mesh(new THREE.BoxGeometry(swapW, .022, swapD), isDining ? diningFabric : fabric);
      rug.name = "地毯";
      rug.position.set(x + ox, .012, z + oz);
      rug.receiveShadow = true;
      rug.userData = { id: `rug_${asset.id}`, label: "地毯", category: "软装", size: `${swapW.toFixed(1)} × ${swapD.toFixed(1)} m` };
      this.furnitureGroup.add(rug); this.selectables.push(rug);
      if (plantBudget > 0 && asset.category === "sofa") {
        const [px, pz] = this.rotatePlan(width / 2 + .42, depth / 2, angle);
        const plant = new THREE.Group();
        plant.name = "绿植";
        plant.position.set(x + px, 0, z + pz);
        const pot = new THREE.Mesh(new THREE.CylinderGeometry(.125, .10, .30, 14), potMaterial);
        pot.position.y = .15; pot.castShadow = true;
        const rim = new THREE.Mesh(new THREE.CylinderGeometry(.14, .125, .03, 14), potMaterial);
        rim.position.y = .305;
        plant.add(pot, rim);
        const clusters = [
          [0, .46, 0, .17, leafDark], [.11, .56, .03, .14, leafLight], [-.11, .58, -.02, .14, leafLight],
          [.05, .74, -.09, .13, leafDark], [-.07, .76, .08, .12, leafLight], [0, .92, 0, .13, leafDark],
          [.07, 1.02, .04, .09, leafLight], [-.06, 1.04, -.04, .08, leafLight],
        ];
        clusters.forEach(([cx, cy, cz, radius, material], index) => {
          const blob = scaledSphereMesh(radius, [1, .88, 1], material);
          blob.name = `绿植叶 ${index + 1}`;
          blob.position.set(cx, cy, cz);
          blob.castShadow = true;
          plant.add(blob);
        });
        plant.traverse((child) => { if (child.isMesh) child.userData = { id: `plant_${asset.id}`, label: "绿植", category: "软装", height_m: "1.1" }; });
        this.furnitureGroup.add(plant);
        plant.traverse((child) => { if (child.isMesh) this.selectables.push(child); });
        plantBudget -= 1;
      }
    });
  }

  addCurtains(opening) {
    const rodMaterial = new THREE.MeshStandardMaterial({ color: MATERIAL_COLORS.mat_metal_black, roughness: .28, metalness: .68 });
    const linen = new THREE.MeshStandardMaterial({ color: 0xc7bfae, roughness: .92 });
    const x = opening.position.x_mm / 1000, z = opening.position.y_mm / 1000;
    const width = Math.min(3.2, opening.width_mm / 1000);
    const top = (opening.sill_height_mm ?? 900) / 1000 + (opening.height_mm ?? 1420) / 1000;
    const root = new THREE.Group();
    root.name = "窗帘";
    root.position.set(x, 0, z);
    root.rotation.y = THREE.MathUtils.degToRad(opening.rotation_deg || 0);
    const rod = new THREE.Mesh(new THREE.CylinderGeometry(.013, .013, width + .34, 10), rodMaterial);
    rod.rotation.z = Math.PI / 2;
    rod.position.y = top + .09;
    root.add(rod);
    const data = { id: `curtain_${opening.id}`, label: "窗帘", category: "软装", width_m: width.toFixed(2) };
    for (const side of [-1, 1]) {
      const panelWidth = width * .30;
      for (let index = 0; index < 6; index += 1) {
        const slat = new THREE.Mesh(
          new THREE.BoxGeometry(panelWidth / 6 * 1.28, top + .04, .055 + (index % 2) * .035),
          linen,
        );
        slat.name = "帘片";
        slat.position.set(side * (width / 2 + .06) - panelWidth / 2 + panelWidth * (index + .5) / 6, (top + .06) / 2, 0);
        slat.castShadow = true;
        slat.userData = data;
        root.add(slat); this.selectables.push(slat);
      }
    }
    root.traverse((child) => { if (child.isMesh && !child.userData.id) child.userData = data; });
    this.openingsGroup.add(root);
  }

  addOpening(opening) {
    const x = opening.position.x_mm / 1000;
    const z = opening.position.y_mm / 1000;
    const width = Math.min(3.2, opening.width_mm / 1000);
    const root = new THREE.Group();
    const data = { id: opening.id, label: opening.is_entry ? "入户防盗大门" : opening.kind === "door" ? "门框与开启门扇" : "窗框与玻璃", category: opening.is_entry ? "入户门" : "门窗", width_mm: opening.width_mm, height_mm: opening.height_mm, sill_height_mm: opening.sill_height_mm ?? "-", host_wall: opening.host_wall_id || "-", host_wall_angle: `${opening.rotation_deg || 0}°`, validation: opening.validation_status || "pass", validation_issues: (opening.validation_issues || []).join("；") || "-", source_entity_ids: (opening.source_entity_ids || []).join(", ") || "-", plan_x: x, plan_z: z };
    root.position.set(x, 0, z);
    root.rotation.y = THREE.MathUtils.degToRad(opening.rotation_deg || 0);
    const wood = new THREE.MeshStandardMaterial({ color: opening.is_entry ? 0x3b2721 : 0x5d3826, roughness: .42, metalness: opening.is_entry ? .22 : 0 });
    const metal = new THREE.MeshStandardMaterial({ color: 0x24282a, roughness: .24, metalness: .78 });
    const glass = new THREE.MeshPhysicalMaterial({ color: 0xa8c9cf, roughness: .08, transmission: .72, transparent: true, opacity: .48 });
    const add = (name, dimensions, position, material) => {
      const mesh = new THREE.Mesh(new THREE.BoxGeometry(...dimensions), material);
      mesh.name = name; mesh.position.set(...position); mesh.castShadow = true; mesh.receiveShadow = true; mesh.userData = data;
      root.add(mesh); this.selectables.push(mesh); return mesh;
    };
    if (opening.kind === "door") {
      const frameHeight = opening.height_mm / 1000;
      add("左门套", [.07, frameHeight, .12], [-width / 2, frameHeight / 2, 0], wood);
      add("右门套", [.07, frameHeight, .12], [width / 2, frameHeight / 2, 0], wood);
      add("上门套", [width + .14, .07, .12], [0, frameHeight, 0], wood);
      const leaf = add("开启门扇", [Math.max(.45, width - .10), 2.04, .045], [-width * .17, 1.02, -width * .20], wood);
      leaf.rotation.y = THREE.MathUtils.degToRad(-28);
      if (opening.is_entry) {
        add("智能门锁", [.045, .28, .07], [width * .28, 1.05, -.09], metal);
        add("入户门槛", [width + .08, .035, .18], [0, .018, 0], metal);
      }
    } else {
      const sill = (opening.sill_height_mm ?? 900) / 1000, height = opening.height_mm / 1000, center = sill + height / 2;
      add("窗玻璃", [width - .10, height - .10, .025], [0, center, 0], glass);
      add("左窗框", [.055, height, .10], [-width / 2, center, 0], wood);
      add("右窗框", [.055, height, .10], [width / 2, center, 0], wood);
      add("上窗框", [width, .055, .10], [0, sill + height, 0], wood);
      add("窗台", [width + .10, .06, .18], [0, sill, 0], wood);
      add("中梃", [.045, height - .06, .10], [0, center, 0], wood);
    }
    root.userData = data;
    this.openingsGroup.add(root);
  }

  addStaircase(stair) {
    const root = new THREE.Group();
    root.name = stair.id;
    const width = stair.width_mm / 1000;
    const length = stair.length_mm / 1000;
    const totalHeight = stair.floor_height_mm / 1000;
    const steps = stair.steps_per_flight;
    const landingDepth = Math.max(1.0, Math.min(length * .28, width * .62));
    const runLength = length - landingDepth;
    const tread = runLength / steps;
    const rise = totalHeight / (steps * 2);
    const material = new THREE.MeshStandardMaterial({ color: 0xa5a099, roughness: 0.36 });
    const metal = new THREE.MeshStandardMaterial({ color: 0x24282a, roughness: .26, metalness: .72 });
    const flightWidth = width * .43;
    const runStart = -length / 2;
    const runEnd = runStart + runLength;
    const treadThickness = Math.max(.09, Math.min(.14, rise * .72));
    for (let index = 0; index < steps; index += 1) {
      const firstY = rise * (index + 1);
      const first = new THREE.Mesh(new THREE.BoxGeometry(flightWidth, treadThickness, tread * 1.08), material);
      first.position.set(-width * .25, firstY - treadThickness / 2, runStart + tread * (index + .5));
      const secondY = totalHeight * .5 + rise * (index + 1);
      const second = new THREE.Mesh(new THREE.BoxGeometry(flightWidth, treadThickness, tread * 1.08), material);
      second.position.set(width * .25, secondY - treadThickness / 2, runEnd - tread * (index + .5));
      [first, second].forEach((step) => { step.castShadow = true; step.receiveShadow = true; root.add(step); });
    }
    const landingThickness = Math.max(0.14, rise);
    const landing = new THREE.Mesh(new THREE.BoxGeometry(width, landingThickness, landingDepth), material);
    landing.position.set(0, totalHeight * 0.5 - landingThickness / 2, runEnd + landingDepth / 2);
    root.add(landing);
    const railHeight = 1.0;
    const rail = (x, startZ, endZ, startY, endY) => {
      const posts = 5;
      for (let index = 0; index < posts; index += 1) {
        const fraction = index / (posts - 1);
        const z = THREE.MathUtils.lerp(startZ, endZ, fraction);
        const y = THREE.MathUtils.lerp(startY, endY, fraction);
        const post = new THREE.Mesh(new THREE.CylinderGeometry(.016, .016, railHeight, 10), metal);
        post.position.set(x, y + railHeight / 2, z); root.add(post);
      }
      const direction = new THREE.Vector3(0, endY - startY, endZ - startZ);
      const handrail = new THREE.Mesh(new THREE.CylinderGeometry(.022, .022, direction.length(), 12), metal);
      handrail.position.set(x, (startY + endY) / 2 + railHeight, (startZ + endZ) / 2);
      handrail.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), direction.clone().normalize());
      root.add(handrail);
    };
    rail(-width * .48, runStart, runEnd, 0, totalHeight * .5);
    rail(width * .48, runEnd, runStart, totalHeight * .5, totalHeight);
    root.position.set(stair.center.x_mm / 1000, 0, stair.center.y_mm / 1000);
    root.rotation.y = THREE.MathUtils.degToRad(stair.orientation_deg || 0);
    root.userData = { id: stair.id, label: "双跑楼梯", category: "楼梯", steps: steps * 2, floor_height_mm: stair.floor_height_mm, provenance: stair.provenance === "source_drawing" ? "源图识别" : "规则建议" };
    root.traverse((object) => { if (object.isMesh) object.userData = root.userData; });
    this.stairsGroup.add(root);
    this.selectables.push(...root.children.filter((object) => object.isMesh));
  }

  addCeiling(zone) {
    const material = new THREE.MeshStandardMaterial({ color: 0xe0ded7, roughness: .86, transparent: true, opacity: .72, depthWrite: false, side: THREE.DoubleSide });
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(zone.width_mm / 1000, zone.drop_mm / 1000, zone.depth_mm / 1000), material);
    mesh.position.set(zone.center.x_mm / 1000, (zone.elevation_mm - zone.drop_mm / 2) / 1000, zone.center.y_mm / 1000);
    mesh.rotation.y = THREE.MathUtils.degToRad(zone.rotation_deg || 0);
    mesh.name = zone.label;
    mesh.receiveShadow = true;
    mesh.userData = { id: zone.id, label: zone.label, category: "吊顶", elevation_mm: zone.elevation_mm, drop_mm: zone.drop_mm };
    this.ceilingGroup.add(mesh); this.selectables.push(mesh);
  }

  addLightFixture(fixture) {
    const enabledColor = fixture.group === "accent" ? 0xffb36b : 0xffdfae;
    const lens = new THREE.Mesh(
      new THREE.CylinderGeometry(fixture.kind === "pendant" ? .09 : .065, fixture.kind === "pendant" ? .09 : .065, .035, 24),
      new THREE.MeshStandardMaterial({ color: 0xe7e2d8, roughness: .28, emissive: enabledColor, emissiveIntensity: fixture.group === "accent" ? 1.2 : .8 }),
    );
    lens.position.set(fixture.position.x_mm / 1000, fixture.elevation_mm / 1000, fixture.position.y_mm / 1000);
    lens.name = fixture.label;
    lens.userData = { id: fixture.id, label: fixture.label, category: "灯具", group: fixture.group === "accent" ? "重点照明" : "基础照明", kind: fixture.kind, power_w: fixture.power_w };
    const light = new THREE.PointLight(enabledColor, fixture.power_w * .28, 4.5, 2);
    light.position.copy(lens.position); light.position.y -= .1; light.castShadow = false;
    light.userData.baseIntensity = fixture.power_w * .28;
    lens.userData.baseEmissive = fixture.group === "accent" ? 1.2 : .8;
    this.fixtureLights = this.fixtureLights || [];
    this.fixtureLights.push({ light, lens, group: fixture.group });
    this.fixturesGroup.add(lens, light); this.selectables.push(lens);
  }

  addRoute(route) {
    const points = route.points.map((point, index) => new THREE.Vector3(point.x_mm / 1000, 0.08 + index * 0.002, point.y_mm / 1000));
    const curve = new THREE.CurvePath();
    for (let index = 0; index < points.length - 1; index += 1) {
      curve.add(new THREE.LineCurve3(points[index], points[index + 1]));
    }
    const radius = Math.max(0.012, (route.diameter_mm || 20) / 2000);
    const geometry = new THREE.TubeGeometry(curve, Math.max(8, points.length * 8), radius, 8, false);
    const material = new THREE.MeshStandardMaterial({ color: SYSTEM_COLORS[route.system], roughness: 0.42, metalness: 0.08 });
    const mesh = new THREE.Mesh(geometry, material);
    mesh.name = route.label;
    mesh.userData = { id: route.id, label: route.label, category: "MEP 管线", system: route.system, route_kind: route.route_kind, circuit_id: route.circuit_id || "-", knowledge_refs: (route.knowledge_refs || []).join("、") || "-", provenance: route.provenance === "source_drawing" ? "源图" : "规则建议", confidence: `${Math.round(route.confidence * 100)}%`, diameter_mm: route.diameter_mm || "-", slope: route.slope ?? "-" };
    this.mepGroup.add(mesh);
    this.selectables.push(mesh);
  }

  setWallsTransparent(value) {
    this.transparentWalls = value;
    if (!this.wallsGroup) return;
    this.wallsGroup.children.forEach((wall) => {
      wall.material.transparent = value;
      wall.material.opacity = value ? 0.16 : 1;
      wall.material.depthWrite = !value;
      wall.material.needsUpdate = true;
    });
  }

  setMepVisible(value) {
    this.mepVisible = value;
    if (this.mepGroup) this.mepGroup.visible = value;
  }

  setFloorSlabVisible(value) {
    this.floorSlabVisible = value;
    if (this.floorGroup) this.floorGroup.visible = value;
  }

  fitView() {
    if (!this.preview) return;
    const width = this.preview.width_mm / 1000;
    const depth = this.preview.height_mm / 1000;
    const size = Math.max(width, depth);
    this.camera.up.set(0, 1, 0);
    this.activeHorizontalFov = null;
    this.camera.fov = 48;
    this.controls.target.set(width / 2, 0.7, depth / 2);
    this.camera.position.set(width * 0.5 - size * 0.85, size * 0.88, depth * 0.5 - size * 0.98);
    this.camera.near = 0.01;
    this.camera.far = size * 20;
    this.camera.updateProjectionMatrix();
    this.restoreWalls();
    this.controls.update();
  }

  restoreWalls() {
    this.wallsGroup?.children.forEach((wall) => { wall.visible = true; });
    this.openingsGroup?.children.forEach((opening) => { opening.visible = true; });
  }

  applyWallCutaway(camera, target) {
    this.wallsGroup?.children.forEach((wall) => {
      const start = { x: wall.userData.start_x, z: wall.userData.start_z };
      const end = { x: wall.userData.end_x, z: wall.userData.end_z };
      const blocks = pointSegmentDistance(camera, start, end) < 1.5
        || pointSegmentDistance(target, start, end) < .55
        || segmentsIntersect(camera, target, start, end);
      wall.visible = !blocks;
    });
    this.openingsGroup?.children.forEach((opening) => {
      const point = { x: opening.userData.plan_x, z: opening.userData.plan_z };
      const blocks = Math.hypot(point.x - camera.x, point.z - camera.z) < 2.4
        || pointSegmentDistance(point, camera, target) < 1.35;
      opening.visible = !blocks;
    });
  }

  setCameraView(cameraId) {
    if (!this.preview || !cameraId) return false;
    const view = this.preview.render.camera_views?.find((item) => item.id === cameraId);
    if (!view) return false;
    this.camera.up.set(0, 1, 0);
    this.camera.position.set(view.position.x_mm / 1000, view.position.y_mm / 1000, view.position.z_mm / 1000);
    this.controls.target.set(view.target.x_mm / 1000, view.target.y_mm / 1000, view.target.z_mm / 1000);
    this.activeHorizontalFov = THREE.MathUtils.radToDeg(2 * Math.atan(36 / (2 * view.lens_mm)));
    this.updateCameraFov();
    const size = Math.max(this.preview.width_mm, this.preview.height_mm) / 1000;
    this.camera.near = .03; this.camera.far = size * 20;
    this.camera.updateProjectionMatrix();
    this.applyWallCutaway(
      { x: this.camera.position.x, z: this.camera.position.z },
      { x: this.controls.target.x, z: this.controls.target.z },
    );
    this.controls.update();
    return true;
  }

  setView(view) {
    if (!this.preview) return;
    const width = this.preview.width_mm / 1000;
    const depth = this.preview.height_mm / 1000;
    const size = Math.max(width, depth);
    const target = new THREE.Vector3(width / 2, 0.6, depth / 2);
    this.controls.target.copy(target);
    if (view === "top") {
      this.activeHorizontalFov = null;
      this.camera.fov = 48;
      this.restoreWalls();
      this.camera.up.set(0, 0, -1);
      this.camera.position.set(width / 2, size * 2.2, depth / 2 + 0.01);
    } else if (view === "front") {
      this.activeHorizontalFov = null;
      this.camera.fov = 48;
      this.restoreWalls();
      this.camera.up.set(0, 1, 0);
      this.camera.position.set(width / 2, size * 0.45, -size * 1.6);
    }
    else if (!this.setCameraView(this.preview.render.camera_views?.[0]?.id)) this.fitView();
    this.controls.update();
  }

  pick(event) {
    if (!this.preview) return;
    const hits = this.raycastHits(event);
    // Prefer a draggable object so a top-view click on furniture selects the
    // furniture, not the ceiling panel drawn in front of it.
    const target =
      hits.find((hit) => MOVABLE_CATEGORIES.has(hit.object?.userData?.category))
      || hits[0];
    if (target) this.selectObject(target.object.userData.id);
  }

  selectObject(id) {
    if (this.selected?.material?.emissive) this.selected.material.emissive.setHex(this.selected.userData.previousEmissive || 0x000000);
    this.selected = this.selectables.find((object) => object.userData.id === id) || null;
    if (this.selected?.material?.emissive) {
      this.selected.userData.previousEmissive = this.selected.material.emissive.getHex();
      this.selected.material.emissive.setHex(0x276d88);
    }
    this.onSelect(this.selected?.userData || null);
  }

  listObjects() {
    const objects = new Map();
    this.selectables.forEach((object) => {
      if (!objects.has(object.userData.id)) objects.set(object.userData.id, { ...object.userData });
    });
    return [...objects.values()];
  }

  sceneStats() {
    let triangles = 0;
    this.root.traverse((object) => {
      if (!object.geometry) return;
      const count = object.geometry.index?.count || object.geometry.attributes.position?.count || 0;
      triangles += object.geometry.index ? count / 3 : count / 3;
    });
    return { objects: this.selectables.length, triangles: Math.round(triangles) };
  }

  resize() {
    const parent = this.canvas.parentElement;
    const width = Math.max(1, parent.clientWidth);
    const height = Math.max(1, parent.clientHeight);
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.updateCameraFov();
    this.camera.updateProjectionMatrix();
  }

  updateCameraFov() {
    if (!this.activeHorizontalFov) return;
    const horizontal = THREE.MathUtils.degToRad(this.activeHorizontalFov);
    const vertical = 2 * Math.atan(Math.tan(horizontal / 2) / Math.max(.2, this.camera.aspect));
    this.camera.fov = THREE.MathUtils.clamp(THREE.MathUtils.radToDeg(vertical), 32, 105);
  }

  animate() {
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
    this.frame = requestAnimationFrame(this.animate);
  }

  destroy() {
    cancelAnimationFrame(this.frame);
    this.resizeObserver.disconnect();
    this.controls.dispose();
    this.clearRoot();
    this.renderer.dispose();
  }
}
