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

function disposeObject(object) {
  object.traverse((child) => {
    child.geometry?.dispose?.();
    if (Array.isArray(child.material)) child.material.forEach((material) => material.dispose());
    else child.material?.dispose?.();
  });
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
  constructor(canvas, { onSelect, onSceneChange } = {}) {
    this.canvas = canvas;
    this.onSelect = onSelect || (() => {});
    this.onSceneChange = onSceneChange || (() => {});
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
    canvas.addEventListener("pointerup", (event) => this.pick(event));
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
    preview.render.assets.forEach((asset) => this.addCatalogAsset(asset));
    preview.render.staircases.forEach((stair) => this.addStaircase(stair));
    (preview.render.ceiling_zones || []).forEach((zone) => this.addCeiling(zone));
    (preview.render.light_fixtures || []).forEach((fixture) => this.addLightFixture(fixture));
    preview.mep.routes.forEach((route) => this.addRoute(route));
    this.setWallsTransparent(this.transparentWalls);
    this.setFloorSlabVisible(this.floorSlabVisible);
    this.setMepVisible(this.mepVisible);
    this.applyEnvironment(this.environmentOptions || { weather: "sunny" });
    if (!this.setCameraView(preview.render.camera_views?.[0]?.id)) this.fitView();
    this.onSceneChange(this.listObjects(), this.sceneStats());
  }

  clearRoot() {
    this.selectables = [];
    this.selected = null;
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
    const wood = new THREE.MeshStandardMaterial({ color: MATERIAL_COLORS[slab.finish_material_id] || MATERIAL_COLORS.mat_oak, roughness: .48 });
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
    const material = new THREE.MeshStandardMaterial({ color: 0xd8ddd9, roughness: 0.78, transparent: true });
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
    const color = MATERIAL_COLORS[asset.material_id] || 0x8b918d;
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
    const wood = new THREE.MeshStandardMaterial({ color: MATERIAL_COLORS.mat_walnut, roughness: 0.52 });
    const white = new THREE.MeshStandardMaterial({ color: 0xe7e3d9, roughness: 0.9 });
    const metal = new THREE.MeshStandardMaterial({ color: MATERIAL_COLORS.mat_metal_black, roughness: 0.28, metalness: 0.68 });
    const part = (name, dimensions, position, material = upholstery) => {
      const mesh = new THREE.Mesh(new THREE.BoxGeometry(...dimensions), material);
      mesh.name = name;
      mesh.position.set(...position);
      mesh.castShadow = true; mesh.receiveShadow = true;
      mesh.userData = data;
      root.add(mesh); this.selectables.push(mesh);
      return mesh;
    };
    if (asset.category === "sofa") {
      part("沙发底座", [width, height * .30, depth], [0, height * .18, 0]);
      part("沙发靠背", [width, height * .72, depth * .16], [0, height * .58, depth * .42]);
      part("左扶手", [width * .10, height * .58, depth], [-width * .46, height * .42, 0]);
      part("右扶手", [width * .10, height * .58, depth], [width * .46, height * .42, 0]);
      for (let index = -1; index <= 1; index += 1) part(`坐垫 ${index + 2}`, [width * .275, height * .18, depth * .68], [index * width * .29, height * .42, -depth * .08], upholstery);
    } else if (asset.category === "bed") {
      part("床架", [width, .28, depth], [0, .14, 0], wood);
      part("床垫", [width * .96, .28, depth * .92], [0, .42, -depth * .02], white);
      part("软包床头", [width, height, .16], [0, height / 2, depth * .47]);
      part("左枕", [width * .38, .14, depth * .20], [-width * .24, .64, depth * .28], white);
      part("右枕", [width * .38, .14, depth * .20], [width * .24, .64, depth * .28], white);
      part("床尾被面", [width * .92, .08, depth * .46], [0, .61, -depth * .20], upholstery);
    } else if (asset.category === "table") {
      part("桌面", [width, .10, depth], [0, height - .05, 0], upholstery);
      [-.42, .42].forEach((dx) => [-.36, .36].forEach((dz) => part("桌腿", [.055, height * .90, .055], [width * dx, height * .45, depth * dz], metal)));
      if (asset.catalog_id.includes("dining")) {
        [-1, 0, 1].forEach((index) => {
          [-1, 1].forEach((side) => {
            part("餐椅座", [width * .21, .10, .42], [index * width * .29, .46, side * (depth * .78)], upholstery);
            part("餐椅背", [width * .21, .48, .08], [index * width * .29, .69, side * (depth * .78 + .17)], upholstery);
          });
        });
      }
    } else if (asset.category === "chair") {
      part("椅座", [width, .15, depth], [0, .45, 0]);
      part("椅背", [width, height * .58, .13], [0, height * .70, depth * .42]);
      [-.38, .38].forEach((dx) => [-.34, .34].forEach((dz) => part("椅腿", [.045, .44, .045], [width * dx, .22, depth * dz], metal)));
    } else if (asset.category === "table_lamp") {
      part("台灯底座", [width * .72, .06, depth * .72], [0, .03, 0], metal);
      part("台灯杆", [.045, height * .62, .045], [0, height * .34, 0], metal);
      const shade = new THREE.Mesh(new THREE.CylinderGeometry(width * .28, width * .45, height * .32, 24), new THREE.MeshStandardMaterial({ color: 0xe7dcc7, roughness: .72, emissive: 0xffb968, emissiveIntensity: .55 }));
      shade.position.set(0, height * .78, 0); shade.userData = data; root.add(shade); this.selectables.push(shade);
    } else {
      part("柜体", [width, height, depth], [0, height / 2, 0], upholstery);
      part("左柜门", [width * .48, height * .94, .025], [-width * .245, height / 2, -depth * .51], white);
      part("右柜门", [width * .48, height * .94, .025], [width * .245, height / 2, -depth * .51], white);
      part("柜门拉手", [.025, .26, .035], [-.035, height * .53, -depth * .55], metal);
      part("柜门拉手", [.025, .26, .035], [.035, height * .53, -depth * .55], metal);
    }
    root.userData = data;
    this.furnitureGroup.add(root);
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
    const rect = this.canvas.getBoundingClientRect();
    this.pointer.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
    this.pointer.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
    this.raycaster.setFromCamera(this.pointer, this.camera);
    const hit = this.raycaster.intersectObjects(this.selectables, false)[0];
    if (hit) this.selectObject(hit.object.userData.id);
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
