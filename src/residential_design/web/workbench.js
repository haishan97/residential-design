import * as THREE from "three";
import { OrbitControls } from "/assets/vendor/OrbitControls.js";
import { GLTFLoader } from "/assets/vendor/GLTFLoader.js";
import { realProductBindings } from "./real-products-gate.js";
import { t, onLocaleChange } from "/assets/i18n/index.js";

// ---------------------------------------------------------------------------
// Localised scene metadata. workbench.js authors the category, label and
// status values shown in the scene outliner and property panel; names that
// come from the backend or the catalog (room.name, asset.label, ...) stay
// verbatim. Bindings are re-evaluated in place whenever the locale changes.
// ---------------------------------------------------------------------------

const CATEGORY_LABEL_KEYS = {
  room: "workbench.wb.category.room",
  wall: "workbench.wb.category.wall",
  furniture: "workbench.wb.category.furniture",
  fixedFurniture: "workbench.wb.category.fixedFurniture",
  catalogFurniture: "workbench.wb.category.catalogFurniture",
  openings: "workbench.wb.category.openings",
  entryDoor: "workbench.wb.category.entryDoor",
  stairs: "workbench.wb.category.stairs",
  ceiling: "workbench.wb.category.ceiling",
  lighting: "workbench.wb.category.lighting",
  mepRoute: "workbench.wb.category.mepRoute",
  wallPoint: "workbench.wb.category.wallPoint",
  plumbingFixture: "workbench.wb.category.plumbingFixture",
  softFurnishing: "workbench.wb.category.softFurnishing",
  floorFinish: "workbench.wb.category.floorFinish",
  floorZone: "workbench.wb.category.floorZone",
  structuralSlab: "workbench.wb.category.structuralSlab",
};

const i18nBindings = new WeakMap();
const activeWorkbenches = new Set();

function applyLocalizedData(data) {
  const bindings = i18nBindings.get(data);
  if (!bindings) return data;
  for (const [field, translate] of Object.entries(bindings)) data[field] = translate();
  return data;
}

onLocaleChange(() => {
  for (const workbench of activeWorkbenches) workbench.refreshLocale();
});

// ---------------------------------------------------------------------------
// Warm Quiet Luxury — material & presentation language
// ---------------------------------------------------------------------------

const SYSTEM_COLORS = {
  cold_water: 0x2f82d0,
  hot_water: 0xd65145,
  drainage: 0x737b77,
  power: 0xd99a28,
  weak_current: 0x8064b2,
  gas: 0x2e9a70,
};

// Floor-fill colours used only when the wood finish is hidden.
const ROOM_COLORS = {
  living_room: 0xd9cfc0,
  bedroom: 0xcdbfa9,
  kitchen: 0xcfc8bb,
  bathroom: 0xc3c8c4,
  dining_room: 0xd3c6b2,
  courtyard: 0xb9b8a6,
  other: 0xd0cabd,
};

// Every catalog material id must be present here (mirrors base_color in
// src/residential_design/data/asset_catalog.json).
const MATERIAL_COLORS = {
  mat_oak: 0x8e7256,
  mat_walnut: 0x4f3b2d,
  mat_linen_green: 0x888879,
  mat_linen_warm: 0xb4a68f,
  mat_stone_light: 0xc9bfad,
  mat_cabinet_white: 0xe4ded2,
  mat_metal_black: 0x2b2927,
  mat_glass: 0xd8deda,
  mat_gray_oak: 0x85796a,
  mat_herringbone: 0xa0937f,
  mat_leather_black: 0x24211f,
  mat_leather_brown: 0x6b4a34,
  mat_leather_cream: 0xd2c4ae,
  mat_fabric_gray: 0x8c8a84,
  mat_fabric_terracotta: 0xa0705a,
  mat_paint_warmwhite: 0xe8e1d4,
  mat_paint_sage: 0xadb0a0,
  mat_paint_clay: 0xcbb8aa,
};

// PBR response per catalog material. `map` is a tinted colour texture,
// `bump` a height texture shared with the colour map for wood / stone.
const MATERIAL_LIBRARY = {
  mat_oak: { color: MATERIAL_COLORS.mat_oak, roughness: 0.46, metalness: 0, clearcoat: 0.10, clearcoatRoughness: 0.32, map: "wood", bump: "wood", bumpScale: 0.06 },
  mat_walnut: { color: MATERIAL_COLORS.mat_walnut, roughness: 0.42, metalness: 0, clearcoat: 0.14, clearcoatRoughness: 0.28, map: "wood", bump: "wood", bumpScale: 0.06 },
  mat_linen_green: { color: MATERIAL_COLORS.mat_linen_green, roughness: 0.88, metalness: 0, sheen: 0.45, sheenColor: 0xfff4e4, sheenRoughness: 0.62, bump: "weave", bumpScale: 0.12 },
  mat_linen_warm: { color: MATERIAL_COLORS.mat_linen_warm, roughness: 0.90, metalness: 0, sheen: 0.50, sheenColor: 0xfff1df, sheenRoughness: 0.60, bump: "weave", bumpScale: 0.12 },
  mat_stone_light: { color: MATERIAL_COLORS.mat_stone_light, roughness: 0.40, metalness: 0, clearcoat: 0.06, clearcoatRoughness: 0.24, map: "stone", bump: "stone", bumpScale: 0.07 },
  mat_cabinet_white: { color: MATERIAL_COLORS.mat_cabinet_white, roughness: 0.36, metalness: 0, clearcoat: 0.18, clearcoatRoughness: 0.18, bump: "plaster", bumpScale: 0.012 },
  mat_metal_black: { color: MATERIAL_COLORS.mat_metal_black, roughness: 0.34, metalness: 0.85, bump: "brushed", bumpScale: 0.04 },
  mat_glass: { color: MATERIAL_COLORS.mat_glass, roughness: 0.06, metalness: 0, transmission: 0.90, ior: 1.46, opacity: 0.40 },
  mat_gray_oak: { color: MATERIAL_COLORS.mat_gray_oak, roughness: 0.50, metalness: 0, clearcoat: 0.10, clearcoatRoughness: 0.34, map: "wood", bump: "wood", bumpScale: 0.06 },
  mat_herringbone: { color: MATERIAL_COLORS.mat_herringbone, roughness: 0.48, metalness: 0, clearcoat: 0.10, clearcoatRoughness: 0.34, map: "wood", bump: "wood", bumpScale: 0.06 },
  mat_leather_black: { color: MATERIAL_COLORS.mat_leather_black, roughness: 0.40, metalness: 0, clearcoat: 0.25, clearcoatRoughness: 0.30, bump: "leather", bumpScale: 0.07 },
  mat_leather_brown: { color: MATERIAL_COLORS.mat_leather_brown, roughness: 0.42, metalness: 0, clearcoat: 0.22, clearcoatRoughness: 0.32, bump: "leather", bumpScale: 0.07 },
  mat_leather_cream: { color: MATERIAL_COLORS.mat_leather_cream, roughness: 0.42, metalness: 0, clearcoat: 0.20, clearcoatRoughness: 0.30, bump: "leather", bumpScale: 0.07 },
  mat_fabric_gray: { color: MATERIAL_COLORS.mat_fabric_gray, roughness: 0.90, metalness: 0, sheen: 0.40, sheenColor: 0xfff6ea, sheenRoughness: 0.64, bump: "weave", bumpScale: 0.11 },
  mat_fabric_terracotta: { color: MATERIAL_COLORS.mat_fabric_terracotta, roughness: 0.90, metalness: 0, sheen: 0.40, sheenColor: 0xffe8d8, sheenRoughness: 0.64, bump: "weave", bumpScale: 0.11 },
  mat_paint_warmwhite: { color: MATERIAL_COLORS.mat_paint_warmwhite, roughness: 0.78, metalness: 0, bump: "plaster", bumpScale: 0.028 },
  mat_paint_sage: { color: MATERIAL_COLORS.mat_paint_sage, roughness: 0.80, metalness: 0, bump: "plaster", bumpScale: 0.028 },
  mat_paint_clay: { color: MATERIAL_COLORS.mat_paint_clay, roughness: 0.80, metalness: 0, bump: "plaster", bumpScale: 0.028 },
};

// Renderer-internal finishes (never catalog ids): brass, bronze, ceramic,
// linen whites, drapery, foliage. Keeps the catalog purely product-facing.
const ACCENTS = {
  __brass: { color: 0xa8845a, roughness: 0.30, metalness: 0.88, bump: "brushed", bumpScale: 0.035 },
  __bronze: { color: 0x2b2927, roughness: 0.34, metalness: 0.85, bump: "brushed", bumpScale: 0.035 },
  __darkBronze: { color: 0x26231f, roughness: 0.36, metalness: 0.80, bump: "brushed", bumpScale: 0.03 },
  __ceramic: { color: 0xd8cdbb, roughness: 0.34, metalness: 0, clearcoat: 0.08, clearcoatRoughness: 0.3, bump: "plaster", bumpScale: 0.03 },
  __porcelain: { color: 0xece8df, roughness: 0.14, metalness: 0, clearcoat: 0.30, clearcoatRoughness: 0.10 },
  __linenWhite: { color: 0xe9e3d8, roughness: 0.90, metalness: 0, sheen: 0.45, sheenColor: 0xfffaf2, sheenRoughness: 0.6, bump: "weave", bumpScale: 0.09 },
  __smokeOak: { color: 0x6e5b49, roughness: 0.50, metalness: 0, clearcoat: 0.08, map: "wood", bump: "wood", bumpScale: 0.05 },
  __entryWood: { color: 0x3a2a21, roughness: 0.40, metalness: 0, clearcoat: 0.16, clearcoatRoughness: 0.3, map: "wood", bump: "wood", bumpScale: 0.06 },
  __rugField: { color: 0x9e9280, roughness: 0.96, metalness: 0, sheen: 0.35, sheenColor: 0xf0e6d6, sheenRoughness: 0.7, bump: "weave", bumpScale: 0.26 },
  __rugBorder: { color: 0x7c7061, roughness: 0.96, metalness: 0, sheen: 0.30, sheenColor: 0xe8dcc8, sheenRoughness: 0.7, bump: "weave", bumpScale: 0.26 },
  __rugFieldDining: { color: 0x8b8375, roughness: 0.96, metalness: 0, sheen: 0.35, sheenColor: 0xeee4d4, sheenRoughness: 0.7, bump: "weave", bumpScale: 0.26 },
  __rugBorderDining: { color: 0x6d6659, roughness: 0.96, metalness: 0, sheen: 0.30, sheenColor: 0xe4d8c6, sheenRoughness: 0.7, bump: "weave", bumpScale: 0.26 },
  __curtain: { color: 0xcfc2ad, roughness: 0.92, metalness: 0, sheen: 0.40, sheenColor: 0xfff6e8, sheenRoughness: 0.65, bump: "weave", bumpScale: 0.16, doubleSide: true },
  __sheer: { color: 0xe8e1d5, roughness: 0.94, metalness: 0, sheen: 0.25, sheenColor: 0xffffff, bump: "weave", bumpScale: 0.08, doubleSide: true, transparent: true, opacity: 0.5 },
  __wall: { color: 0xe4dbcb, roughness: 0.92, metalness: 0, bump: "plaster", bumpScale: 0.035 },
  __ceiling: { color: 0xefeadf, roughness: 0.94, metalness: 0, bump: "plaster", bumpScale: 0.025 },
  __skirting: { color: 0xd6cdbd, roughness: 0.50, metalness: 0 },
  __planter: { color: 0x9c9384, roughness: 0.62, metalness: 0, bump: "stone", bumpScale: 0.06 },
  __soil: { color: 0x3a2f26, roughness: 0.98, metalness: 0 },
  __bark: { color: 0x5b4a3b, roughness: 0.84, metalness: 0, map: "wood", bump: "wood", bumpScale: 0.06 },
  __leafDeep: { color: 0x586850, roughness: 0.60, metalness: 0, sheen: 0.2, sheenColor: 0xc8d4b8, doubleSide: true },
  __leafSage: { color: 0x74846a, roughness: 0.58, metalness: 0, sheen: 0.2, sheenColor: 0xd2dcc2, doubleSide: true },
  __leafSilver: { color: 0x94a088, roughness: 0.56, metalness: 0, sheen: 0.22, sheenColor: 0xdfe6d0, doubleSide: true },
  __graphite: { color: 0x4a4743, roughness: 0.42, metalness: 0.35 },
  __stoneStair: { color: 0xb9b0a2, roughness: 0.45, metalness: 0, map: "stone", bump: "stone", bumpScale: 0.05 },
  __concrete: { color: 0x9a948b, roughness: 0.92, metalness: 0, bump: "plaster", bumpScale: 0.04 },
  __studioGround: { color: 0xc9bfaf, roughness: 0.96, metalness: 0 },
  __fixtureLens: { color: 0xf1ebdf, roughness: 0.3, metalness: 0 },
  __panel: { color: 0xd6cfc3, roughness: 0.5, metalness: 0 },
};

function resolveMaterialColor(identifier, fallback = 0x8b918d) {
  if (identifier in MATERIAL_COLORS) return MATERIAL_COLORS[identifier];
  if (typeof identifier === "string" && /^#[0-9a-fA-F]{6}$/.test(identifier)) {
    // ColorManagement converts the sRGB hex string into the linear working
    // space once; do not call convertSRGBToLinear() on top of it.
    return new THREE.Color(identifier);
  }
  return fallback;
}

// ---------------------------------------------------------------------------
// v0.4.0 — CC0 photo-scanned furniture library (hybrid GLTF + procedural)
// ---------------------------------------------------------------------------
// Bundled Poly Haven models live in /assets/models/<model_id>/ (1k glTF with
// local .bin + textures, see data/model_library.json). The procedural geometry
// built by addCatalogAsset()/addDecorations()/addLightFixture() is shown first
// and replaced in place once the matching GLTF has decoded. Every entry below
// is optional: an asset without a binding (or whose load fails) keeps its
// procedural geometry. `fit` is expressed against the preview asset's
// width_mm / depth_mm / height_mm; `rotation_offset_deg` aligns the scan's
// native axes with the workbench convention (front = local -Z, width = +X).
const MODEL_LIBRARY = {
  // Seating — cognac leather lounge chair / black leather + oak armchair.
  lounge_chair: {
    model_id: "mid_century_lounge_chair",
    category: "chair",
    fit: { mode: "stretch", width_mm: 760, depth_mm: 820, height_mm: 850 },
    // Both Poly Haven chairs are authored facing native +Z; the workbench
    // convention is front = local -Z, so turn them around.
    rotation_offset_deg: 180,
    y_offset_m: 0,
    material: { env_map_intensity: 1.0 },
  },
  dining_chair_case: {
    model_id: "modern_arm_chair_01",
    category: "chair",
    fit: { mode: "stretch", width_mm: 490, depth_mm: 490, height_mm: 870 },
    rotation_offset_deg: 180,
    y_offset_m: 0,
    material: { env_map_intensity: 1.0 },
  },
  "category:chair": {
    model_id: "modern_arm_chair_01",
    category: "chair",
    fit: { mode: "contain" },
    rotation_offset_deg: 180,
    y_offset_m: 0,
    material: { env_map_intensity: 1.0 },
  },
  // Coffee table — stone top + oak legs; native long axis is Z → rotate 90°.
  coffee_table_stone: {
    model_id: "modern_coffee_table_01",
    category: "coffee_table",
    fit: { mode: "stretch", width_mm: 1200, depth_mm: 650, height_mm: 380 },
    rotation_offset_deg: 90,
    y_offset_m: 0,
    material: { env_map_intensity: 1.0 },
  },
  // Sideboard — slatted walnut doors sit on native +Z → rotate 180° so the
  // front faces local -Z like the procedural TV cabinet. Width governs the
  // uniform scale so the taller floor-standing cabinet is never squashed.
  tv_cabinet_1800: {
    model_id: "modern_wooden_cabinet",
    category: "tv_cabinet",
    fit: { mode: "width", width_mm: 1800, depth_mm: 380, height_mm: 420 },
    rotation_offset_deg: 180,
    y_offset_m: 0,
    material: { env_map_intensity: 1.0 },
  },
  "category:tv_cabinet": {
    model_id: "modern_wooden_cabinet",
    category: "tv_cabinet",
    fit: { mode: "width" },
    rotation_offset_deg: 180,
    y_offset_m: 0,
    material: { env_map_intensity: 1.0 },
  },
  // Pendant light — replaces only `kind === "pendant"` fixtures; the model is
  // hung from the ceiling underside (anchor top) and its globe gets a warm
  // emissive that follows the existing ceiling_lights toggle. Downlights and
  // table lamps stay procedural.
  "fixture:pendant": {
    model_id: "modern_ceiling_lamp_01",
    category: "lighting",
    fit: { mode: "height", height_mm: 820 },
    rotation_offset_deg: 0,
    y_offset_m: 0,
    anchor: "top",
    material: { env_map_intensity: 1.0 },
    material_overrides: {
      modern_ceiling_globe: { emissive: 0xffd2a0, emissiveIntensity: 0.9 },
    },
  },
  // Soft-furnishing vignette beside each sofa (replaces the procedural olive
  // tree): oak side table with a haworthia pot on top. Both keep procedural
  // fallbacks independently.
  "decor:side_table": {
    model_id: "side_table_01",
    category: "side_table",
    fit: { mode: "native", scale: 1.0 },
    rotation_offset_deg: 0,
    y_offset_m: 0,
    material: { env_map_intensity: 1.0 },
  },
  "decor:potted_plant": {
    model_id: "potted_plant_04",
    category: "plant",
    fit: { mode: "height", height_mm: 340 },
    rotation_offset_deg: 0,
    y_offset_m: 0,
    material: { env_map_intensity: 1.0 },
  },
};

// Soft baked-AO decal for floor-standing furniture (P0/W1). One shared
// radial-gradient alpha texture and one shared unit plane; every shadow gets
// its own cheap material so disposeObject() can free it with its asset root.
let contactShadowTextureCache = null;
function contactShadowTexture() {
  if (contactShadowTextureCache) return contactShadowTextureCache;
  const canvas = document.createElement("canvas");
  canvas.width = 256; canvas.height = 256;
  const ctx = canvas.getContext("2d");
  const gradient = ctx.createRadialGradient(128, 128, 16, 128, 128, 126);
  gradient.addColorStop(0, "rgba(24,16,10,0.62)");
  gradient.addColorStop(0.55, "rgba(24,16,10,0.30)");
  gradient.addColorStop(1, "rgba(24,16,10,0)");
  ctx.fillStyle = gradient;
  ctx.fillRect(0, 0, 256, 256);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.NoColorSpace;
  contactShadowTextureCache = texture;
  return texture;
}
const contactShadowGeometry = new THREE.PlaneGeometry(1, 1);
contactShadowGeometry.userData.shared = true; // clearRoot() must not dispose the shared plane

const MODEL_STATUS_EVENT = "rd:assets-status";
// StaticFiles mounts the `web/` directory at /assets, so the bundled model
// library (web/assets/models) is served under /assets/assets/models.
const MODEL_ASSET_BASE = "/assets/assets/models";
const SIDE_TABLE_TOP_M = 0.5507;

// v0.4.0: user-supplied real product models (Taobao/JD/photogrammetry) enter
// through /v1/assets/real-products. Only entries that pass the render gate
// (approved + eligible + not expired/revoked) become bindings; everything
// else keeps the procedural or CC0 fallback.
const REAL_PRODUCT_BINDINGS = {};
const PROCEDURAL_BINDINGS = {};

async function loadRealProductBindings() {
  try {
    const response = await fetch("/v1/assets/real-products", {
      headers: { Accept: "application/json" },
      cache: "no-store",
    });
    if (!response.ok) return;
    const manifest = await response.json();
    Object.assign(REAL_PRODUCT_BINDINGS, realProductBindings(manifest));
  } catch (error) {
    console.warn("[rd:assets] Real-product manifest unavailable; continuing with procedural/CC0 assets:", error?.message || error);
  }
}

await loadRealProductBindings();

async function loadProceduralBindings() {
  try {
    const response = await fetch("/v1/assets/procedural", {
      headers: { Accept: "application/json" },
      cache: "no-store",
    });
    if (!response.ok) return;
    const manifest = await response.json();
    for (const entry of manifest.assets || []) {
      if (!entry || typeof entry !== "object" || entry.kind !== "llm-procedural") continue;
      const modelUrl = String(entry.model_url || "");
      if (!modelUrl.startsWith("/v1/library/assets/") || modelUrl.includes("..")) continue;
      const width = Number(entry.width_mm);
      const depth = Number(entry.depth_mm);
      const height = Number(entry.height_mm);
      if (!(width > 0 && depth > 0 && height > 0)) continue;
      const base = {
        model_id: `procedural:${entry.asset_id}`,
        category: "procedural_asset",
        url: modelUrl,
        fit: { mode: "contain" },
        rotation_offset_deg: 0,
        y_offset_m: 0,
        material: { env_map_intensity: 0.95 },
        license: entry.license || "User-Provided-1.0",
        procedural_asset: true,
        approximate: true,
      };
      for (const catalogId of entry.bind_catalog_ids || []) {
        if (typeof catalogId !== "string" || !catalogId || PROCEDURAL_BINDINGS[catalogId]) continue;
        PROCEDURAL_BINDINGS[catalogId] = { ...base, mapping_key: catalogId };
      }
    }
  } catch (error) {
    console.warn("[rd:assets] Procedural asset manifest unavailable; continuing with bundled models:", error?.message || error);
  }
}

await loadProceduralBindings();

function modelAssetUrl(modelId) {
  return `${MODEL_ASSET_BASE}/${modelId}/${modelId}_1k.gltf`;
}

function resolveModelBinding(asset) {
  if (!asset) return null;
  const catalogId = String(asset.catalog_id || "");
  if (catalogId && Object.prototype.hasOwnProperty.call(REAL_PRODUCT_BINDINGS, catalogId)) {
    return { ...REAL_PRODUCT_BINDINGS[catalogId] };
  }
  const categoryKey = `category:${asset.category || ""}`;
  if (asset.category && Object.prototype.hasOwnProperty.call(REAL_PRODUCT_BINDINGS, categoryKey)) {
    return { ...REAL_PRODUCT_BINDINGS[categoryKey] };
  }
  if (catalogId && Object.prototype.hasOwnProperty.call(PROCEDURAL_BINDINGS, catalogId)) {
    return { ...PROCEDURAL_BINDINGS[catalogId] };
  }
  if (catalogId && Object.prototype.hasOwnProperty.call(MODEL_LIBRARY, catalogId)) {
    const binding = MODEL_LIBRARY[catalogId];
    return binding ? { ...binding, mapping_key: catalogId } : null;
  }
  if (asset.category && Object.prototype.hasOwnProperty.call(MODEL_LIBRARY, categoryKey)) {
    const binding = MODEL_LIBRARY[categoryKey];
    return binding ? { ...binding, mapping_key: categoryKey } : null;
  }
  return null;
}

function deriveModelSource(status) {
  if (!status.total) return "procedural";
  if (status.loaded > 0 && status.failed > 0) return "hybrid";
  if (status.loaded > 0) return "gltf";
  if (status.failed > 0 && status.pending === 0) return "procedural";
  return "gltf";
}

function cloneModelMaterial(material, binding, overrides) {
  const copy = material.clone();
  const envIntensity = binding.material?.env_map_intensity;
  if (envIntensity !== undefined && "envMapIntensity" in copy) copy.envMapIntensity = envIntensity;
  const override = overrides[material.name];
  if (override) {
    if (override.emissive !== undefined && copy.emissive) copy.emissive.setHex(override.emissive);
    if (override.emissiveIntensity !== undefined && "emissiveIntensity" in copy) copy.emissiveIntensity = override.emissiveIntensity;
    if (override.roughness !== undefined && "roughness" in copy) copy.roughness = override.roughness;
    if (override.metalness !== undefined && "metalness" in copy) copy.metalness = override.metalness;
    if (override.envMapIntensity !== undefined && "envMapIntensity" in copy) copy.envMapIntensity = override.envMapIntensity;
  }
  copy.userData = { ...(copy.userData || {}), model_source_material: material.name || "", gltf_pbr: true };
  return copy;
}

const MOVABLE_CATEGORIES = new Set([
  "sofa", "bed", "table", "chair", "table_lamp", "cabinet", "tv", "tv_cabinet", "ac", "toilet", "catalogFurniture",
]);

// ---------------------------------------------------------------------------
// Small math / graph helpers (unchanged contracts)
// ---------------------------------------------------------------------------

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
    if (child.geometry && !child.geometry.userData?.shared) child.geometry.dispose?.();
    if (Array.isArray(child.material)) child.material.forEach((material) => material.dispose?.());
    else child.material?.dispose?.();
  });
}

function pointInPolygon(px, pz, polygon) {
  let inside = false;
  for (let index = 0, previous = polygon.length - 1; index < polygon.length; previous = index, index += 1) {
    const xi = polygon[index].x, zi = polygon[index].z;
    const xj = polygon[previous].x, zj = polygon[previous].z;
    if ((zi > pz) !== (zj > pz) && px < ((xj - xi) * (pz - zi)) / (zj - zi) + xi) inside = !inside;
  }
  return inside;
}

function seededRandom(seed) {
  let state = (seed >>> 0) || 1;
  return () => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    return state / 4294967296;
  };
}

// ---------------------------------------------------------------------------
// Procedural textures (deterministic, no external assets)
// ---------------------------------------------------------------------------

const textureCache = new Map();
const clampByte = (value) => Math.max(0, Math.min(255, Math.round(value)));

function cachedTexture(key, painter, { srgb = false, repeat = 1 } = {}) {
  if (textureCache.has(key)) return textureCache.get(key);
  const canvas = document.createElement("canvas");
  painter(canvas);
  const texture = new THREE.CanvasTexture(canvas);
  texture.wrapS = THREE.RepeatWrapping;
  texture.wrapT = THREE.RepeatWrapping;
  texture.repeat.set(repeat, repeat);
  texture.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace;
  texture.anisotropy = 4;
  texture.needsUpdate = true;
  textureCache.set(key, texture);
  return texture;
}

function woodGrainCanvas() {
  return cachedTexture("grain-wood", (canvas) => {
    canvas.width = 256; canvas.height = 256;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#ece4d6";
    ctx.fillRect(0, 0, 256, 256);
    const random = seededRandom(4217);
    for (let line = 0; line < 120; line += 1) {
      const y = random() * 256;
      const dark = random() > 0.35;
      ctx.strokeStyle = dark ? `rgba(92,72,52,${0.04 + random() * 0.11})` : `rgba(255,250,240,${0.05 + random() * 0.1})`;
      ctx.lineWidth = 0.6 + random() * 1.8;
      ctx.beginPath();
      ctx.moveTo(0, y);
      const wobble = (random() - 0.5) * 14;
      ctx.bezierCurveTo(85, y + wobble, 170, y - wobble, 256, y + wobble * 0.4);
      ctx.stroke();
    }
    for (let knot = 0; knot < 4; knot += 1) {
      const kx = random() * 256, ky = random() * 256;
      const gradient = ctx.createRadialGradient(kx, ky, 0, kx, ky, 12 + random() * 14);
      gradient.addColorStop(0, "rgba(80,60,42,0.22)");
      gradient.addColorStop(1, "rgba(80,60,42,0)");
      ctx.fillStyle = gradient;
      ctx.fillRect(kx - 28, ky - 28, 56, 56);
    }
  }, { srgb: true });
}

function stoneCanvas() {
  return cachedTexture("grain-stone", (canvas) => {
    canvas.width = 256; canvas.height = 256;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#eee8dc";
    ctx.fillRect(0, 0, 256, 256);
    const random = seededRandom(991);
    for (let band = 0; band < 26; band += 1) {
      const y = random() * 256;
      ctx.strokeStyle = random() > 0.4 ? `rgba(150,132,108,${0.05 + random() * 0.12})` : `rgba(255,252,244,${0.08 + random() * 0.12})`;
      ctx.lineWidth = 1 + random() * 5;
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.bezierCurveTo(70, y + (random() - 0.5) * 26, 170, y + (random() - 0.5) * 22, 256, y + (random() - 0.5) * 12);
      ctx.stroke();
    }
    for (let pore = 0; pore < 360; pore += 1) {
      const px = random() * 256, py = random() * 256;
      ctx.fillStyle = `rgba(120,104,84,${0.06 + random() * 0.16})`;
      ctx.beginPath();
      ctx.ellipse(px, py, 0.6 + random() * 2.2, 0.4 + random() * 1.0, 0, 0, Math.PI * 2);
      ctx.fill();
    }
  }, { srgb: true });
}

function weaveCanvas() {
  return cachedTexture("bump-weave", (canvas) => {
    canvas.width = 128; canvas.height = 128;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "rgb(128,128,128)";
    ctx.fillRect(0, 0, 128, 128);
    const random = seededRandom(733);
    for (let y = 0; y < 128; y += 2) {
      ctx.fillStyle = `rgba(${random() > 0.5 ? 255 : 0},${random() > 0.5 ? 255 : 0},${random() > 0.5 ? 255 : 0},${0.05 + random() * 0.09})`;
      ctx.fillRect(0, y, 128, 1);
    }
    for (let x = 0; x < 128; x += 2) {
      const light = (x / 2) % 2 === 0;
      ctx.fillStyle = light ? "rgba(255,255,255,0.10)" : "rgba(0,0,0,0.10)";
      ctx.fillRect(x, 0, 1, 128);
    }
    for (let dot = 0; dot < 1400; dot += 1) {
      const v = random() > 0.5 ? 255 : 0;
      ctx.fillStyle = `rgba(${v},${v},${v},${0.04 + random() * 0.08})`;
      ctx.fillRect(random() * 128, random() * 128, 1, 1 + random() * 2);
    }
  });
}

function leatherCanvas() {
  return cachedTexture("bump-leather", (canvas) => {
    canvas.width = 128; canvas.height = 128;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "rgb(128,128,128)";
    ctx.fillRect(0, 0, 128, 128);
    const random = seededRandom(557);
    for (let cell = 0; cell < 1500; cell += 1) {
      const x = random() * 128, y = random() * 128, r = 0.6 + random() * 1.8;
      const v = random() > 0.5 ? 255 : 0;
      ctx.fillStyle = `rgba(${v},${v},${v},${0.05 + random() * 0.12})`;
      ctx.beginPath();
      ctx.ellipse(x, y, r, r * (0.6 + random() * 0.6), random() * Math.PI, 0, Math.PI * 2);
      ctx.fill();
    }
  });
}

function brushedCanvas() {
  return cachedTexture("bump-brushed", (canvas) => {
    canvas.width = 128; canvas.height = 128;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "rgb(128,128,128)";
    ctx.fillRect(0, 0, 128, 128);
    const random = seededRandom(313);
    for (let line = 0; line < 220; line += 1) {
      const y = random() * 128;
      const v = random() > 0.5 ? 255 : 0;
      ctx.fillStyle = `rgba(${v},${v},${v},${0.04 + random() * 0.08})`;
      ctx.fillRect(0, y, 128, 0.8 + random());
    }
  });
}

function plasterCanvas() {
  return cachedTexture("bump-plaster", (canvas) => {
    canvas.width = 128; canvas.height = 128;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "rgb(128,128,128)";
    ctx.fillRect(0, 0, 128, 128);
    const random = seededRandom(811);
    for (let blob = 0; blob < 420; blob += 1) {
      const x = random() * 128, y = random() * 128, r = 2 + random() * 9;
      const gradient = ctx.createRadialGradient(x, y, 0, x, y, r);
      const v = random() > 0.5 ? 255 : 0;
      gradient.addColorStop(0, `rgba(${v},${v},${v},${0.04 + random() * 0.05})`);
      gradient.addColorStop(1, `rgba(${v},${v},${v},0)`);
      ctx.fillStyle = gradient;
      ctx.fillRect(x - r, y - r, r * 2, r * 2);
    }
  });
}

function textureFor(kind) {
  if (kind === "wood") return woodGrainCanvas();
  if (kind === "stone") return stoneCanvas();
  if (kind === "weave") return weaveCanvas();
  if (kind === "leather") return leatherCanvas();
  if (kind === "brushed") return brushedCanvas();
  if (kind === "plaster") return plasterCanvas();
  return null;
}

// Smoked-oak plank floor: neutral-warm planks, tinted per finish material.
let plankTextureCache = null;
function plankTexture() {
  if (plankTextureCache) return plankTextureCache;
  const canvas = document.createElement("canvas");
  canvas.width = 512; canvas.height = 512;
  const ctx = canvas.getContext("2d");
  const random = seededRandom(2025);
  const rows = 10, plankHeight = canvas.height / rows;
  for (let row = 0; row < rows; row += 1) {
    const offset = (row % 2) * 256;
    for (let start = -512; start < canvas.width; start += 512) {
      const tone = 0.90 + random() * 0.13;
      ctx.fillStyle = `rgb(${clampByte(236 * tone)},${clampByte(227 * tone)},${clampByte(212 * tone)})`;
      ctx.fillRect(start + offset, row * plankHeight, 509, plankHeight - 1.5);
      ctx.strokeStyle = "rgba(74,56,38,0.48)";
      ctx.lineWidth = 1.4;
      ctx.strokeRect(start + offset + 0.5, row * plankHeight + 0.5, 508, plankHeight - 2);
      for (let grain = 0; grain < 6; grain += 1) {
        const y = row * plankHeight + 3 + random() * (plankHeight - 6);
        ctx.strokeStyle = `rgba(104,80,56,${0.05 + random() * 0.07})`;
        ctx.lineWidth = 0.8 + random() * 0.8;
        ctx.beginPath();
        ctx.moveTo(start + offset + 4, y);
        ctx.bezierCurveTo(start + offset + 130, y + (random() - 0.5) * 5, start + offset + 300, y - (random() - 0.5) * 5, start + offset + 506, y);
        ctx.stroke();
      }
      if (random() > 0.72) {
        const kx = start + offset + 40 + random() * 420, ky = row * plankHeight + plankHeight * (0.25 + random() * 0.5);
        ctx.fillStyle = "rgba(92,70,48,0.16)";
        ctx.beginPath();
        ctx.ellipse(kx, ky, 10 + random() * 12, 2.2 + random() * 2.5, 0, 0, Math.PI * 2);
        ctx.fill();
      }
    }
  }
  plankTextureCache = new THREE.CanvasTexture(canvas);
  plankTextureCache.wrapS = THREE.RepeatWrapping;
  plankTextureCache.wrapT = THREE.RepeatWrapping;
  plankTextureCache.colorSpace = THREE.SRGBColorSpace;
  plankTextureCache.anisotropy = 8;
  return plankTextureCache;
}

// ---------------------------------------------------------------------------
// Flooring company sample library — CC0 PBR textures (Poly Haven, 1k JPEG).
// Manifest: src/residential_design/data/flooring_library.json (authoritative).
// FLOORING_LIBRARY mirrors the manifest's items + material_map; the parity
// test tests/test_flooring_library.py keeps both sides in sync. Textures are
// served by FastAPI StaticFiles (web/ -> /assets), hence /assets/assets/...
// ---------------------------------------------------------------------------

const FLOORING_TEXTURE_BASE = "/assets/assets/flooring";
const FLOORING_TEXTURE_KINDS = ["map", "normalMap", "roughnessMap"];

// Keep in sync with items[] in data/flooring_library.json.
const FLOORING_LIBRARY = {
  floor_oak_natural_wide: {
    tint: "#fff4e8", roughness: 0.471, normalStrength: 0.9, clearcoat: 0.06,
    clearcoatRoughness: 0.32, envMapIntensity: 0.75, repeatM: 1.7,
    files: { map: "diff.jpg", normalMap: "nor_gl.jpg", roughnessMap: "rough.jpg", arm: "arm.jpg" },
  },
  floor_herringbone_oak_smoked: {
    tint: "#dcd5cb", roughness: 0.098, normalStrength: 0.8, clearcoat: 0.16,
    clearcoatRoughness: 0.22, envMapIntensity: 0.8, repeatM: 3.4,
    files: { map: "diff.jpg", normalMap: "nor_gl.jpg", roughnessMap: "rough.jpg", arm: "arm.jpg" },
  },
  floor_walnut_dark: {
    tint: "#93abf4", roughness: 0.47, normalStrength: 1.0, clearcoat: 0.08,
    clearcoatRoughness: 0.30, envMapIntensity: 0.7, repeatM: 2.0,
    files: { map: "diff.jpg", normalMap: "nor_gl.jpg", roughnessMap: "rough.jpg", arm: "arm.jpg" },
  },
  floor_limestone_cream: {
    tint: "#fffaf0", roughness: 0.506, normalStrength: 0.9, clearcoat: 0.04,
    clearcoatRoughness: 0.35, envMapIntensity: 0.6, repeatM: 1.5,
    files: { map: "diff.jpg", normalMap: "nor_gl.jpg", roughnessMap: "rough.jpg", arm: "arm.jpg" },
  },
  floor_terrazzo_warm: {
    tint: "#fff4e8", roughness: 0.283, normalStrength: 0.7, clearcoat: 0.08,
    clearcoatRoughness: 0.25, envMapIntensity: 0.65, repeatM: 2.0,
    files: { map: "diff.jpg", normalMap: "nor_gl.jpg", roughnessMap: "rough.jpg", arm: "arm.jpg" },
  },
  floor_tile_microcement: {
    tint: "#fff6ec", roughness: 0.767, normalStrength: 0.8, clearcoat: 0.04,
    clearcoatRoughness: 0.40, envMapIntensity: 0.55, repeatM: 2.0,
    files: { map: "diff.jpg", normalMap: "nor_gl.jpg", roughnessMap: "rough.jpg", arm: "arm.jpg" },
  },
};

// Catalog floor-finish ids -> flooring sample library item (+ optional colour
// grade). Applied only on floor surfaces (slab finish / floor zones), so oak
// furniture and stone tops keep their procedural catalog materials.
const FLOORING_MATERIAL_MAP = {
  mat_oak: { item: "floor_oak_natural_wide" },
  mat_gray_oak: { item: "floor_oak_natural_wide", tint: "#c4d8ec" },
  mat_herringbone: { item: "floor_herringbone_oak_smoked" },
  mat_walnut: { item: "floor_walnut_dark" },
  mat_stone_light: { item: "floor_limestone_cream" },
};

const flooringTextureCache = new Map();
const flooringActiveMaterials = new Set();
const flooringStatus = { loaded: 0, total: 0, failed: 0 };
let flooringAnisotropy = 8;

// ---------------------------------------------------------------------------
// Furniture PBR library (CC0 maps, see data/pbr_library.json — authoritative).
// PBR_LIBRARY mirrors items[] (viewport fields only), PBR_MATERIAL_MAP mirrors
// material_map; tests/test_pbr_library.py keeps the manifest, this mirror and
// the blender_worker.py mirror in sync. Textures are served by FastAPI
// StaticFiles (web/ -> /assets), hence /assets/assets/pbr/...
// ---------------------------------------------------------------------------

const PBR_TEXTURE_BASE = "/assets/assets/pbr";
const PBR_TEXTURE_KINDS = ["map", "normalMap", "roughnessMap", "metalnessMap"];

// Keep in sync with items[] in data/pbr_library.json.
const PBR_LIBRARY = {
  pbr_oak_warm: { dir: "../flooring/floor_oak_natural_wide", repeatM: 0.75, roughness: 0.45, normalStrength: 0.45, metallic: 0 },
  pbr_walnut_dark: { dir: "../flooring/floor_walnut_dark", repeatM: 0.8, roughness: 0.42, normalStrength: 0.45, metallic: 0 },
  pbr_stone_light: { dir: "../flooring/floor_limestone_cream", repeatM: 0.9, roughness: 0.4, normalStrength: 0.5, metallic: 0 },
  pbr_fabric_linen: { dir: "pbr_fabric_linen", repeatM: 0.35, roughness: 0.88, normalStrength: 0.55, metallic: 0 },
  pbr_leather_grain: { dir: "pbr_leather_grain", repeatM: 0.45, roughness: 0.41, normalStrength: 0.5, metallic: 0 },
  pbr_plaster_paint: { dir: "pbr_plaster_paint", repeatM: 1.4, roughness: 0.62, normalStrength: 0.35, metallic: 0 },
  pbr_metal_brushed: { dir: "pbr_metal_brushed", repeatM: 0.5, roughness: 0.34, normalStrength: 0.4, metallic: 1 },
};

// Keep in sync with material_map in data/pbr_library.json.
const PBR_MATERIAL_MAP = {
  mat_oak: { item: "pbr_oak_warm" },
  mat_gray_oak: { item: "pbr_oak_warm", tint: "#cfd8de" },
  mat_walnut: { item: "pbr_walnut_dark" },
  mat_stone_light: { item: "pbr_stone_light" },
  mat_linen_green: { item: "pbr_fabric_linen", tint: "#8a9a7e" },
  mat_linen_warm: { item: "pbr_fabric_linen", tint: "#e2d3b6" },
  mat_fabric_gray: { item: "pbr_fabric_linen", tint: "#a8a49b" },
  mat_fabric_terracotta: { item: "pbr_fabric_linen", tint: "#c07a58" },
  mat_leather_black: { item: "pbr_leather_grain", tint: "#2a2624" },
  mat_leather_brown: { item: "pbr_leather_grain", tint: "#7a4a2b" },
  mat_leather_cream: { item: "pbr_leather_grain", tint: "#e0d2ba" },
  mat_cabinet_white: { item: "pbr_plaster_paint", tint: "#f4f1ea" },
  mat_paint_warmwhite: { item: "pbr_plaster_paint", tint: "#f5efe2" },
  mat_paint_sage: { item: "pbr_plaster_paint", tint: "#d2d7c5" },
  mat_paint_clay: { item: "pbr_plaster_paint", tint: "#dcbcaa" },
  mat_metal_black: { item: "pbr_metal_brushed", tint: "#3d3d40" },
  __brass: { item: "pbr_metal_brushed", tint: "#b89668" },
  __bronze: { item: "pbr_metal_brushed", tint: "#35322d" },
  __darkBronze: { item: "pbr_metal_brushed", tint: "#2c2925" },
  __wall: { item: "pbr_plaster_paint", tint: "#e6ddcd" },
  __ceiling: { item: "pbr_plaster_paint", tint: "#f1ecdf" },
};

const pbrTextureCache = new Map();
const pbrActiveMaterials = new Set();

// Heat-map palette for the review overlays.  Robot: amber = reachable (swept),
// red = free but cut off from the dock, transparent = blocked.  Lighting and
// airflow ramp dim→strong along the same blue→yellow→red scale.
function reviewHeatmapColor(kind, v) {
  if (kind === "robot") {
    if (v < 0) return [0, 0, 0, 0];
    if (v < 0.5) return [220, 60, 40, 150];
    return [235, 170, 60, 110];
  }
  const span = kind === "airflow" ? 0.35 : 220;
  const t = Math.max(0, Math.min(1, v / span));
  const ramp = t <= 0.55
    ? [30 + Math.round((225 - 30) * (t / 0.55)), 90 + Math.round((200 - 90) * (t / 0.55)), 230 + Math.round((40 - 230) * (t / 0.55))]
    : [225, 200 - Math.round((200 - 60) * ((t - 0.55) / 0.45)), 40];
  return [ramp[0], ramp[1], ramp[2], 120];
}

function pbrLibraryTexture(itemId, kind) {
  const item = PBR_LIBRARY[itemId];
  const file = { map: "diff.jpg", normalMap: "nor_gl.jpg", roughnessMap: "rough.jpg", metalnessMap: "metal.jpg" }[kind];
  const key = `${itemId}:${kind}`;
  let entry = pbrTextureCache.get(key);
  if (entry) return entry;
  entry = { texture: null, url: file ? `${PBR_TEXTURE_BASE}/${item.dir}/${file}` : "" };
  pbrTextureCache.set(key, entry);
  if (!item || !file) return entry;
  new THREE.TextureLoader().load(entry.url, (texture) => {
    texture.wrapS = THREE.RepeatWrapping;
    texture.wrapT = THREE.RepeatWrapping;
    texture.colorSpace = kind === "map" ? THREE.SRGBColorSpace : THREE.NoColorSpace;
    texture.anisotropy = flooringAnisotropy;
    texture.needsUpdate = true;
    entry.texture = texture;
    refreshFurniturePbrMaterials();
  }, undefined, () => {
    // Load failure: the procedural catalog material is the fallback.
    entry.texture = null;
  });
  return entry;
}

function refreshFurniturePbrMaterials() {
  for (const material of Array.from(pbrActiveMaterials)) {
    const state = material.userData.pbr;
    if (!state) { pbrActiveMaterials.delete(material); continue; }
    const item = PBR_LIBRARY[state.itemId];
    let pending = 0;
    for (const kind of PBR_TEXTURE_KINDS) {
      const entry = state.entries[kind];
      if (!entry) continue;
      if (!entry.texture) { if (entry.url) pending += 1; continue; }
      const texture = entry.texture.clone();
      texture.wrapS = THREE.RepeatWrapping;
      texture.wrapT = THREE.RepeatWrapping;
      texture.colorSpace = kind === "map" ? THREE.SRGBColorSpace : THREE.NoColorSpace;
      texture.anisotropy = flooringAnisotropy;
      // Furniture meshes carry per-face 0..1 UVs, so the tile repeats within
      // each face; physical per-piece scale lands with the UV rework.
      texture.repeat.set(1 / (item.repeatM || 0.8), 1 / (item.repeatM || 0.8));
      texture.needsUpdate = true;
      state.applied[kind] = texture;
      if (kind === "map") material.map = texture;
      else if (kind === "normalMap") {
        material.normalMap = texture;
        material.normalScale.set(item.normalStrength ?? 0.5, item.normalStrength ?? 0.5);
      } else if (kind === "roughnessMap") {
        material.roughnessMap = texture;
        material.roughness = 1.0; // The Rough map is already absolute (0..1).
      } else if (kind === "metalnessMap") {
        material.metalnessMap = texture;
        material.metalness = 1.0;
      }
      material.needsUpdate = true;
    }
    if (pending === 0) pbrActiveMaterials.delete(material);
  }
}

function makeFurniturePbrMaterial(id, opts = {}) {
  const mapped = PBR_MATERIAL_MAP[id];
  const item = mapped && PBR_LIBRARY[mapped.item];
  if (!item) return null;
  // The catalog definition still tunes the secondary response (sheen on
  // fabric, clearcoat on leather); the CC0 maps own colour/normal/roughness.
  const def = MATERIAL_LIBRARY[id] || ACCENTS[id] || null;
  const material = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color(opts.tint ?? mapped.tint ?? "#ffffff"),
    roughness: item.roughness ?? 0.5,
    metalness: item.metallic ? 1 : 0,
    envMapIntensity: 0.7,
  });
  if (def?.clearcoat > 0) {
    material.clearcoat = def.clearcoat;
    material.clearcoatRoughness = def.clearcoatRoughness ?? 0.3;
  }
  if (def?.sheen > 0) {
    material.sheen = def.sheen;
    material.sheenRoughness = def.sheenRoughness ?? 0.65;
    material.sheenColor = new THREE.Color(def.sheenColor ?? 0xffffff);
  }
  const state = {
    itemId: mapped.item,
    entries: {},
    applied: {},
  };
  for (const kind of PBR_TEXTURE_KINDS) {
    if (kind === "metalnessMap" && !item.metallic) continue;
    state.entries[kind] = pbrLibraryTexture(mapped.item, kind);
  }
  material.userData.pbr = state;
  pbrActiveMaterials.add(material);
  refreshFurniturePbrMaterials();
  material.name = `pbr_${id}`;
  return material;
}

function resolveFlooring(id) {
  if (typeof id !== "string") return null;
  if (FLOORING_LIBRARY[id]) return { itemId: id, tint: null };
  const mapped = FLOORING_MATERIAL_MAP[id];
  if (mapped && FLOORING_LIBRARY[mapped.item]) return { itemId: mapped.item, tint: mapped.tint || null };
  return null;
}

function publishFlooringStatus() {
  const detail = {
    loaded: flooringStatus.loaded,
    total: flooringStatus.total,
    failed: flooringStatus.failed,
    pending: flooringStatus.total - flooringStatus.loaded - flooringStatus.failed,
  };
  if (typeof window !== "undefined" && typeof window.dispatchEvent === "function") {
    window.dispatchEvent(new CustomEvent("rd:flooring-status", { detail }));
  }
}

function flooringTexture(itemId, kind) {
  const key = `${itemId}:${kind}`;
  const cached = flooringTextureCache.get(key);
  if (cached) return cached;
  const item = FLOORING_LIBRARY[itemId];
  const entry = {
    texture: null,
    state: "loading",
    url: item && item.files[kind] ? `${FLOORING_TEXTURE_BASE}/${itemId}/${item.files[kind]}` : "",
  };
  flooringTextureCache.set(key, entry);
  if (!entry.url) { entry.state = "failed"; return entry; }
  flooringStatus.total += 1;
  entry.texture = new THREE.TextureLoader().load(entry.url, (texture) => {
    texture.wrapS = THREE.RepeatWrapping;
    texture.wrapT = THREE.RepeatWrapping;
    texture.colorSpace = kind === "map" ? THREE.SRGBColorSpace : THREE.NoColorSpace;
    texture.anisotropy = flooringAnisotropy;
    texture.needsUpdate = true;
    entry.state = "ready";
    flooringStatus.loaded += 1;
    refreshFlooringMaterials();
    publishFlooringStatus();
  }, undefined, () => {
    // Load failure: keep the procedural fallback already on the material.
    entry.state = "failed";
    entry.texture = null;
    flooringStatus.failed += 1;
    refreshFlooringMaterials();
    publishFlooringStatus();
  });
  entry.texture.name = `flooring_${itemId}_${kind}`;
  return entry;
}

function refreshFlooringMaterials() {
  for (const material of Array.from(flooringActiveMaterials)) {
    const state = material.userData.flooring;
    if (!state) { flooringActiveMaterials.delete(material); continue; }
    let pending = 0;
    for (const kind of FLOORING_TEXTURE_KINDS) {
      const entry = state.entries[kind];
      if (!entry) continue;
      if (entry.state === "loading") pending += 1;
      if (entry.state !== "ready" || state.applied[kind]) continue;
      const texture = entry.texture.clone();
      texture.wrapS = THREE.RepeatWrapping;
      texture.wrapT = THREE.RepeatWrapping;
      texture.colorSpace = kind === "map" ? THREE.SRGBColorSpace : THREE.NoColorSpace;
      texture.anisotropy = state.anisotropy;
      texture.repeat.set(state.repeatX, state.repeatY);
      texture.needsUpdate = true;
      state.applied[kind] = texture;
      if (kind === "map") {
        material.map = texture;
        material.color.set(state.tint);
      } else if (kind === "normalMap") {
        material.normalMap = texture;
        material.normalScale.set(state.normalStrength, state.normalStrength);
        material.bumpMap = null;
      } else if (kind === "roughnessMap") {
        material.roughnessMap = texture;
        material.roughness = 1.0; // Poly Haven Rough is already absolute (0..1).
      }
      material.needsUpdate = true;
    }
    if (pending === 0) flooringActiveMaterials.delete(material);
  }
}

function makeFlooringMaterial(id, { widthM = 1, depthM = 1, anisotropy = 8, fallback = null } = {}) {
  const resolved = resolveFlooring(id);
  if (!resolved) return null;
  const item = FLOORING_LIBRARY[resolved.itemId];
  const tint = resolved.tint || item.tint || "#ffffff";
  const repeatM = item.repeatM || 1.7;
  const repeatX = Math.max(0.05, widthM / repeatM);
  const repeatY = Math.max(0.05, depthM / repeatM);
  const material = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color(tint),
    roughness: item.roughness ?? 0.5,
    metalness: 0,
    clearcoat: item.clearcoat ?? 0.06,
    clearcoatRoughness: item.clearcoatRoughness ?? 0.3,
    envMapIntensity: item.envMapIntensity ?? 0.75,
  });
  material.name = `flooring_${resolved.itemId}`;
  // Procedural planks stay visible until the CC0 maps arrive (and remain the
  // fallback if any texture fails to load).
  if (fallback && fallback.map) {
    const map = fallback.map.clone();
    map.wrapS = THREE.RepeatWrapping;
    map.wrapT = THREE.RepeatWrapping;
    map.colorSpace = THREE.SRGBColorSpace;
    map.anisotropy = anisotropy;
    map.repeat.set(repeatX, repeatY);
    map.needsUpdate = true;
    material.map = map;
    material.bumpMap = map;
    material.bumpScale = 0.035;
    if (fallback.color) material.color.copy(fallback.color);
  }
  const state = {
    itemId: resolved.itemId,
    tint,
    repeatX,
    repeatY,
    anisotropy: Math.max(1, Math.min(16, anisotropy || 8)),
    normalStrength: item.normalStrength ?? 1,
    entries: {},
    applied: {},
  };
  for (const kind of FLOORING_TEXTURE_KINDS) state.entries[kind] = flooringTexture(resolved.itemId, kind);
  material.userData.flooring = state;
  flooringActiveMaterials.add(material);
  refreshFlooringMaterials();
  return material;
}

function proceduralFloorFallback(finishId, widthM, depthM, anisotropy = 8) {
  const texture = plankTexture().clone();
  texture.needsUpdate = true;
  texture.wrapS = THREE.RepeatWrapping;
  texture.wrapT = THREE.RepeatWrapping;
  texture.anisotropy = anisotropy;
  texture.repeat.set(widthM / 1.9, depthM / 1.9);
  const finishColor = typeof finishId === "string" && finishId.startsWith("#")
    ? new THREE.Color(finishId)
    : new THREE.Color(MATERIAL_COLORS[finishId] || MATERIAL_COLORS.mat_oak);
  finishColor.lerp(new THREE.Color(0x8f8a80), 0.38).multiplyScalar(0.8);
  return { map: texture, color: finishColor };
}

// Floor surface factory: CC0 PBR sample when the finish maps to the library,
// otherwise the original procedural tinted plank material.
function makeFloorMaterial(id, { widthM = 1, depthM = 1, anisotropy = 8 } = {}) {
  const fallback = proceduralFloorFallback(id, widthM, depthM, anisotropy);
  if (resolveFlooring(id)) return makeFlooringMaterial(id, { widthM, depthM, anisotropy, fallback });
  const material = new THREE.MeshStandardMaterial({
    map: fallback.map, color: fallback.color, roughness: 0.44, metalness: 0, envMapIntensity: 0.7,
  });
  material.name = `floor_${id}`;
  return material;
}

const gradientCache = new Map();
function gradientTexture(top, bottom) {
  const key = `${top}|${bottom}`;
  if (gradientCache.has(key)) return gradientCache.get(key);
  const canvas = document.createElement("canvas");
  canvas.width = 8; canvas.height = 256;
  const ctx = canvas.getContext("2d");
  const gradient = ctx.createLinearGradient(0, 0, 0, 256);
  gradient.addColorStop(0, top);
  gradient.addColorStop(0.55, bottom);
  gradient.addColorStop(1, bottom);
  ctx.fillStyle = gradient;
  ctx.fillRect(0, 0, 8, 256);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.magFilter = THREE.LinearFilter;
  texture.minFilter = THREE.LinearFilter;
  gradientCache.set(key, texture);
  return texture;
}

// ---------------------------------------------------------------------------
// PBR material factory
// ---------------------------------------------------------------------------

const linearBumpCache = new WeakMap();
function linearBumpTexture(source) {
  // wood/stone paint one canvas for colour + height; a height map must be
  // sampled as linear data (NoColorSpace), never through the sRGB decode.
  if (linearBumpCache.has(source)) return linearBumpCache.get(source);
  const data = source.clone();
  data.colorSpace = THREE.NoColorSpace;
  data.needsUpdate = true;
  linearBumpCache.set(source, data);
  return data;
}

function makeMaterial(id, opts = {}) {
  // Direct flooring sample-library ids (e.g. "floor_terrazzo_warm") are valid
  // material ids anywhere; 1 m of UV maps to one texture tile.
  if (typeof id === "string" && FLOORING_LIBRARY[id]) {
    const repeatM = FLOORING_LIBRARY[id].repeatM || 1.7;
    return makeFlooringMaterial(id, { widthM: repeatM, depthM: repeatM, anisotropy: flooringAnisotropy });
  }
  // Furniture PBR: real CC0 maps when the material id maps into the library
  // (data/pbr_library.json); the procedural path below stays the fallback.
  if (typeof id === "string" && PBR_MATERIAL_MAP[id]) {
    const material = makeFurniturePbrMaterial(id, opts);
    if (material) return material;
  }
  const def = MATERIAL_LIBRARY[id] || ACCENTS[id] || null;
  const color = def ? new THREE.Color(def.color) : new THREE.Color(resolveMaterialColor(id));
  if (opts.tint) color.multiply(new THREE.Color(opts.tint));
  const roughness = opts.roughness ?? def?.roughness ?? 0.62;
  const metalness = opts.metalness ?? def?.metalness ?? 0;
  const clearcoat = opts.clearcoat ?? def?.clearcoat ?? 0;
  const sheen = opts.sheen ?? def?.sheen ?? 0;
  const transmission = def?.transmission ?? 0;
  const params = { color, roughness, metalness };
  if (clearcoat > 0) {
    params.clearcoat = clearcoat;
    params.clearcoatRoughness = def?.clearcoatRoughness ?? 0.26;
  }
  if (sheen > 0) {
    params.sheen = sheen;
    params.sheenRoughness = def?.sheenRoughness ?? 0.65;
    params.sheenColor = new THREE.Color(def?.sheenColor ?? 0xffffff);
  }
  if (transmission > 0) {
    params.transmission = transmission;
    params.ior = def?.ior ?? 1.45;
    params.thickness = 0.012;
    params.transparent = true;
    params.opacity = def?.opacity ?? 0.5;
    params.depthWrite = false;
    params.side = THREE.DoubleSide;
  }
  if (def?.map) {
    const map = textureFor(def.map);
    if (map) params.map = map;
  }
  if (def?.bump) {
    const painted = textureFor(def.bump);
    const bump = painted && painted === params.map ? linearBumpTexture(painted) : painted;
    if (bump) {
      params.bumpMap = bump;
      params.bumpScale = opts.bumpScale ?? def.bumpScale ?? 0.1;
    }
  }
  if (def?.doubleSide) params.side = THREE.DoubleSide;
  if (def?.transparent) {
    params.transparent = true;
    params.opacity = def.opacity ?? 0.6;
    params.depthWrite = false;
  }
  if (opts.emissive !== undefined) {
    params.emissive = new THREE.Color(opts.emissive);
    params.emissiveIntensity = opts.emissiveIntensity ?? 1;
  }
  const material = (clearcoat > 0 || sheen > 0 || transmission > 0) ? new THREE.MeshPhysicalMaterial(params) : new THREE.MeshStandardMaterial(params);
  material.name = id;
  return material;
}

function makeUpholstery(id) {
  if (typeof id === "string" && id.startsWith("#")) {
    return makeMaterial(id, { roughness: 0.86, metalness: 0, sheen: 0.32 });
  }
  return makeMaterial(id);
}

// ---------------------------------------------------------------------------
// Geometry helpers
// ---------------------------------------------------------------------------

const geometryCache = new Map();

// True rounded box: box vertices are projected onto a rounded-box surface and
// analytic normals are written per vertex, so duplicated seam vertices share
// identical normals and bevels shade seamlessly.
function roundedBoxGeometry(width, height, depth, radius = 0.04, segments = 3) {
  const r = Math.max(0.0005, Math.min(radius, width / 2 - 1e-4, height / 2 - 1e-4, depth / 2 - 1e-4));
  const key = `rb|${width.toFixed(4)}|${height.toFixed(4)}|${depth.toFixed(4)}|${r.toFixed(4)}|${segments}`;
  const cached = geometryCache.get(key);
  if (cached) return cached;
  const seg = Math.max(2, segments) * 2 + 1;
  const geometry = new THREE.BoxGeometry(width, height, depth, seg, seg, seg);
  const position = geometry.attributes.position;
  const normal = geometry.attributes.normal;
  const hx = width / 2 - r, hy = height / 2 - r, hz = depth / 2 - r;
  for (let index = 0; index < position.count; index += 1) {
    const x = position.getX(index), y = position.getY(index), z = position.getZ(index);
    const ix = Math.min(hx, Math.max(-hx, x));
    const iy = Math.min(hy, Math.max(-hy, y));
    const iz = Math.min(hz, Math.max(-hz, z));
    let dx = x - ix, dy = y - iy, dz = z - iz;
    let length = Math.hypot(dx, dy, dz);
    if (length < 1e-8) {
      dx = x / (width / 2); dy = y / (height / 2); dz = z / (depth / 2);
      length = Math.hypot(dx, dy, dz) || 1;
    }
    dx /= length; dy /= length; dz /= length;
    position.setXYZ(index, ix + dx * r, iy + dy * r, iz + dz * r);
    normal.setXYZ(index, dx, dy, dz);
  }
  position.needsUpdate = true;
  normal.needsUpdate = true;
  geometry.computeBoundingSphere();
  geometry.computeBoundingBox();
  geometry.userData.shared = true;
  geometryCache.set(key, geometry);
  return geometry;
}

function strutMesh(start, end, rStart, rEnd, material, seg = 18) {
  const direction = new THREE.Vector3().subVectors(end, start);
  const length = direction.length();
  if (length < 1e-5) return null;
  const geometry = new THREE.CylinderGeometry(rEnd, rStart, length, seg, 1, false);
  geometry.userData.shared = false;
  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.copy(start).add(end).multiplyScalar(0.5);
  mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), direction.normalize());
  return mesh;
}

let leafGeometryCache = null;
function leafGeometry() {
  if (leafGeometryCache) return leafGeometryCache;
  const vertices = new Float32Array([
    0, -0.5, 0, 0.5, -0.11, 0.035, 0, 0.5, 0, -0.5, -0.11, 0.035, 0, -0.09, -0.02,
  ]);
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(vertices, 3));
  geometry.setIndex([0, 1, 4, 1, 2, 4, 2, 3, 4, 3, 0, 4]);
  geometry.computeVertexNormals();
  geometry.userData.shared = true;
  leafGeometryCache = geometry;
  return geometry;
}

function pleatedPanelGeometry(width, height, folds, amplitude, columns = 36) {
  const positions = new Float32Array((columns + 1) * 2 * 3);
  const uvs = new Float32Array((columns + 1) * 2 * 2);
  const indices = [];
  for (let column = 0; column <= columns; column += 1) {
    const u = column / columns;
    const x = -width / 2 + width * u;
    const wave = Math.sin(u * Math.PI * 2 * folds);
    const z = amplitude * wave * (0.72 + 0.28 * (1 - u));
    const offset = column * 2;
    positions.set([x, 0, z, x, height, z], offset * 3);
    uvs.set([u, 0, u, 1], offset * 2);
    if (column < columns) indices.push(offset, offset + 2, offset + 3, offset, offset + 3, offset + 1);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  geometry.setAttribute("uv", new THREE.BufferAttribute(uvs, 2));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return geometry;
}

// ---------------------------------------------------------------------------
// Lighting / atmosphere looks
// ---------------------------------------------------------------------------

const LIGHT_LOOKS = {
  daylight: {
    bgTop: "#F1E8DA", bgBottom: "#D0C2AE", sun: 2.2, sunColor: 0xfff3e2, hemi: 0.30,
    hemiSky: 0xfff5e6, hemiGround: 0x9a8a76, fill: 0.20, fillColor: 0xcdd8ec, envIntensity: 0.44, exposure: 0.78,
  },
  golden: {
    bgTop: "#F2D6B0", bgBottom: "#C49A74", sun: 1.9, sunColor: 0xffc27a, hemi: 0.34,
    hemiSky: 0xffdcb4, hemiGround: 0x7a5c44, fill: 0.28, fillColor: 0xffc48a, envIntensity: 0.48, exposure: 0.9,
  },
  studio: {
    bgTop: "#EFEAE2", bgBottom: "#D3CCC1", sun: 1.0, sunColor: 0xfbf4e9, hemi: 0.62,
    hemiSky: 0xfbf7f0, hemiGround: 0xb0a698, fill: 0.45, fillColor: 0xffffff, envIntensity: 0.8, exposure: 0.86,
  },
  rainy: {
    bgTop: "#D4D2CD", bgBottom: "#ADAAA4", sun: 0.55, sunColor: 0xe8e6e0, hemi: 0.62,
    hemiSky: 0xe6e6e4, hemiGround: 0x8e8a84, fill: 0.25, fillColor: 0xe6ebf0, envIntensity: 0.72, exposure: 0.88,
  },
  night: {
    bgTop: "#1C1B21", bgBottom: "#2C2620", sun: 0.02, sunColor: 0x8ea4c8, hemi: 0.18,
    hemiSky: 0x9aa6bd, hemiGround: 0x3a3028, fill: 0.04, fillColor: 0x9aa6bd, envIntensity: 0.16, exposure: 1.05,
  },
};

function pickLook(weather, daylight, accentLights) {
  if (!daylight || weather === "night") return LIGHT_LOOKS.night;
  if (weather === "sunny") return LIGHT_LOOKS.daylight;
  if (weather === "cloudy") return accentLights ? LIGHT_LOOKS.golden : LIGHT_LOOKS.studio;
  if (weather === "rainy") return LIGHT_LOOKS.rainy;
  return LIGHT_LOOKS.daylight;
}

// ---------------------------------------------------------------------------
// Workbench
// ---------------------------------------------------------------------------

export class BlenderWorkbench {
  constructor(canvas, { onSelect, onSceneChange, onAssetMove, lookCalibration = null } = {}) {
    this.canvas = canvas;
    this.localizedRecords = new Set();
    activeWorkbenches.add(this);
    this.onSelect = onSelect || (() => {});
    this.onSceneChange = onSceneChange || (() => {});
    this.onAssetMove = onAssetMove || (() => {});
    this.assetRoots = new Map();
    this.moveables = [];
    this.dragAsset = null;
    this.walls = [];
    this.systemFocus = null;
    this.snapToWall = true;
    this.preview = null;
    this.selectables = [];
    this.selected = null;
    // Cutaway mode: eye-level cameras keep solid walls and hide only blocking foreground walls; exterior cameras show a translucent model.
    this.transparentWalls = true;
    this.floorSlabVisible = true;
    this.mepVisible = false;
    this.viewMode = "perspective";
    this.roomPolygons = [];
    this.fixtureLights = [];
    this.modelLoader = null;
    this.modelTemplatePromises = new Map();
    this.modelRequests = [];
    this.modelGeneration = 0;
    this.modelStatus = { loaded: 0, total: 0, failed: 0, pending: 0, source: "procedural" };
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0xe9e1d4);
    this.camera = new THREE.PerspectiveCamera(42, 1, 0.03, 300);
    this.activeHorizontalFov = null;
    // Optional W4 calibration hook, e.g. { daylight: { exposure: 0.82, fill: 0.12 } }.
    // Null by default: shipping look values stay untouched until screenshot QA.
    this.lookCalibration = lookCalibration && typeof lookCalibration === "object" ? lookCalibration : null;
    this.renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: true,
      alpha: false,
      preserveDrawingBuffer: true,
      powerPreference: "high-performance",
    });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 0.78;
    // Flooring PBR maps: clamp anisotropy to what this GPU actually supports.
    flooringAnisotropy = Math.max(1, Math.min(8, this.renderer.capabilities.getMaxAnisotropy()));
    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.screenSpacePanning = true;
    this.controls.minDistance = 0.6;
    this.controls.maxDistance = 45;
    this.controls.maxPolarAngle = Math.PI * 0.495;
    this.raycaster = new THREE.Raycaster();
    this.pointer = new THREE.Vector2();
    this.root = new THREE.Group();
    this.root.name = "Scene IR";
    this.scene.add(this.root);
    this.buildStudioEnvironment();
    this.addEnvironment();
    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(canvas.parentElement);
    canvas.addEventListener("pointerdown", (event) => this.startAssetDrag(event));
    canvas.addEventListener("pointermove", (event) => this.dragAssetMove(event));
    canvas.addEventListener("pointerup", (event) => this.endAssetDrag(event));
    // Interaction performance: shadow maps only depend on static lights and
    // geometry, so pause their per-frame refresh while the user is orbiting
    // or dragging, then refresh once on release. Idle quality is unchanged.
    this.interacting = false;
    this.beginInteraction = () => {
      if (this.interacting) return;
      this.interacting = true;
      this.renderer.shadowMap.autoUpdate = false;
    };
    this.endInteraction = () => {
      if (!this.interacting) return;
      this.interacting = false;
      this.renderer.shadowMap.autoUpdate = true;
      this.renderer.shadowMap.needsUpdate = true;
    };
    canvas.addEventListener("pointerdown", this.beginInteraction);
    window.addEventListener("pointerup", this.endInteraction);
    window.addEventListener("pointercancel", this.endInteraction);
    window.addEventListener("blur", this.endInteraction);
    this.animate = this.animate.bind(this);
    this.resetModelStatus();
    // Diagnostics hook for QA / Playwright (read-only usage expected).
    if (typeof window !== "undefined") window.__rdWorkbench = this;
    this.frame = requestAnimationFrame(this.animate);
  }

  localizeData(data, bindings = {}) {
    const categoryKey = CATEGORY_LABEL_KEYS[data.category];
    if (categoryKey) bindings = { ...bindings, categoryLabel: () => t(categoryKey) };
    i18nBindings.set(data, bindings);
    this.localizedRecords.add(data);
    return applyLocalizedData(data);
  }

  // Shallow userData copies (GLTF instances, procedural vignette parts) must
  // keep sharing the locale bindings of the record they were copied from.
  inheritLocalizedData(target, source) {
    const bindings = i18nBindings.get(source);
    if (bindings) {
      i18nBindings.set(target, bindings);
      this.localizedRecords.add(target);
      applyLocalizedData(target);
    }
    return target;
  }

  // Re-evaluate every localised userData field in place and let the shell
  // re-render the outliner / property panel without rebuilding the scene.
  refreshLocale() {
    for (const data of this.localizedRecords) applyLocalizedData(data);
    if (!this.preview) return;
    this.onSceneChange(this.listObjects(), this.sceneStats());
    this.onSelect(this.selected?.userData || null);
  }

  buildStudioEnvironment() {
    // Equirectangular IBL with a warm/cool split: cool zenith, one large warm
    // window-like softbox (the key) and a cool sky patch opposite (the fill),
    // over a warm floor bounce.  Gives leather, brass and lacquer believable
    // reflections that carry the same warm-key/cool-fill contrast as the
    // lights, without any external HDRI.
    const canvas = document.createElement("canvas");
    canvas.width = 1024; canvas.height = 512;
    const ctx = canvas.getContext("2d");
    ctx.scale(2, 2); // keep the softbox layout below in 512x256 design units
    const gradient = ctx.createLinearGradient(0, 0, 0, 256);
    gradient.addColorStop(0, "#bccadb");
    gradient.addColorStop(0.34, "#e3e2d6");
    gradient.addColorStop(0.52, "#eadfc9");
    gradient.addColorStop(0.72, "#a8927a");
    gradient.addColorStop(1, "#6f5f4e");
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, 512, 256);
    const softbox = (x, y, rx, ry, strength, inner, outer) => {
      const glow = ctx.createRadialGradient(x, y, 0, x, y, Math.max(rx, ry));
      glow.addColorStop(0, inner.replace("$", strength.toFixed(2)));
      glow.addColorStop(0.55, outer.replace("$", (strength * 0.45).toFixed(2)));
      glow.addColorStop(1, outer.replace("$", "0"));
      ctx.save();
      ctx.translate(x, y);
      ctx.scale(1, ry / Math.max(rx, ry));
      ctx.fillStyle = glow;
      ctx.beginPath();
      ctx.arc(0, 0, Math.max(rx, ry), 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    };
    const warmInner = "rgba(255,242,214,$)";
    const warmOuter = "rgba(255,236,200,$)";
    const coolInner = "rgba(196,214,236,$)";
    const coolOuter = "rgba(176,198,226,$)";
    softbox(92, 92, 96, 54, 0.95, warmInner, warmOuter);   // window side: warm key
    softbox(408, 70, 88, 46, 0.6, coolInner, coolOuter);   // opposite: cool sky fill
    softbox(250, 30, 180, 26, 0.45, warmInner, warmOuter); // soft ceiling glow
    const source = new THREE.CanvasTexture(canvas);
    source.mapping = THREE.EquirectangularReflectionMapping;
    source.colorSpace = THREE.SRGBColorSpace;
    try {
      const pmrem = new THREE.PMREMGenerator(this.renderer);
      const target = pmrem.fromEquirectangular(source);
      this.studioEnv = target.texture;
      pmrem.dispose();
    } catch (error) {
      this.studioEnv = null;
    }
    source.dispose();
  }

  addEnvironment() {
    this.hemisphere = new THREE.HemisphereLight(0xfff5e6, 0x9a8a76, 0.52);
    this.scene.add(this.hemisphere);
    this.sun = new THREE.DirectionalLight(0xfff0da, 2.5);
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(2048, 2048);
    this.sun.shadow.bias = -0.00035;
    this.sun.shadow.normalBias = 0.025;
    this.sun.shadow.radius = 3.5;
    this.scene.add(this.sun, this.sun.target);
    this.fill = new THREE.DirectionalLight(0xffe9d2, 0.38);
    this.scene.add(this.fill, this.fill.target);
    this.grid = new THREE.GridHelper(30, 60, 0x9a8f80, 0xb5aa9a);
    this.grid.position.y = -0.16;
    this.grid.visible = false;
    this.scene.add(this.grid);
    this.axes = new THREE.AxesHelper(1.2);
    this.axes.visible = false;
    this.scene.add(this.axes);
    const groundMaterial = makeMaterial("__studioGround");
    this.studioGround = new THREE.Mesh(new THREE.PlaneGeometry(60, 60), groundMaterial);
    this.studioGround.rotation.x = -Math.PI / 2;
    this.studioGround.position.y = -0.165;
    this.studioGround.receiveShadow = true;
    this.studioGround.name = "Studio ground";
    this.scene.add(this.studioGround);
    this.fixtureLights = [];
  }

  applyEnvironment({ weather, daylight = true, ceiling_lights = true, accent_lights = true } = {}) {
    this.environmentOptions = { weather, daylight, ceiling_lights, accent_lights };
    const baseLook = pickLook(weather, daylight, accent_lights);
    const lookName = Object.keys(LIGHT_LOOKS).find((name) => LIGHT_LOOKS[name] === baseLook);
    const calibrated = lookName ? this.lookCalibration?.[lookName] : null;
    const look = calibrated && typeof calibrated === "object" ? { ...baseLook, ...calibrated } : baseLook;
    this.currentLook = look;
    this.scene.background = gradientTexture(look.bgTop, look.bgBottom);
    if (this.studioEnv) {
      this.scene.environment = this.studioEnv;
      this.scene.environmentIntensity = daylight ? look.envIntensity : look.envIntensity * 0.5;
    }
    this.sun.intensity = daylight ? look.sun : 0.02;
    this.sun.color.setHex(look.sunColor);
    this.hemisphere.color.setHex(look.hemiSky);
    this.hemisphere.groundColor.setHex(look.hemiGround);
    this.hemisphere.intensity = look.hemi;
    this.fill.intensity = daylight ? look.fill : 0.04;
    this.fill.color.setHex(look.fillColor);
    this.renderer.toneMappingExposure = look.exposure;
    (this.fixtureLights || []).forEach((entry) => {
      const { light, lens, group } = entry;
      const enabled = group === "accent" ? accent_lights : ceiling_lights;
      light.intensity = enabled ? light.userData.baseIntensity : 0;
      if (lens?.material) lens.material.emissiveIntensity = enabled ? light.userData.baseEmissive : 0.08;
      this.applyFixtureGlow(entry);
    });
  }

  setPreview(preview) {
    // Same-project refreshes (drag/nudge/finish/paint) keep the current orbit;
    // switching projects resets to the designed camera view.
    const sameProject = this.preview && this.preview.project_id === preview.project_id;
    this.preview = preview;
    this.clearRoot();
    this.roomPolygons = (preview.construction.rooms || []).map((room) => room.boundary.map((point) => ({ x: point.x_mm / 1000, z: point.y_mm / 1000 })));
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
    // Full ceiling shell for interior views (decorative zones alone left gaps).
    const shellWidth = preview.width_mm / 1000 + 0.8, shellDepth = preview.height_mm / 1000 + 0.8;
    const wallHeight = preview.render.wall_height_mm / 1000;
    this.ceilingShell = new THREE.Mesh(new THREE.BoxGeometry(shellWidth, 0.024, shellDepth), makeMaterial("__ceiling"));
    this.ceilingShell.position.set(preview.width_mm / 2000, wallHeight + 0.012, preview.height_mm / 2000);
    this.ceilingShell.name = "Ceiling shell";
    this.ceilingShell.userData = this.localizeData(
      { id: "ceiling_shell", label: "", category: "ceiling" },
      { label: () => t("workbench.wb.label.ceilingUnderside") },
    );
    this.ceilingGroup.add(this.ceilingShell);
    this.selectables.push(this.ceilingShell);
    (preview.render.light_fixtures || []).forEach((fixture) => this.addLightFixture(fixture));
    preview.mep.routes.forEach((route) => this.addRoute(route));
    this.setFloorSlabVisible(this.floorSlabVisible);
    this.setMepVisible(this.mepVisible);
    this.configureStudioForScene();
    this.applyEnvironment(this.environmentOptions || { weather: "sunny" });
    if (!sameProject) {
      // First load (or project switch): jump to the designed view.
      if (!this.setCameraView(preview.render.camera_views?.[0]?.id)) this.fitView();
    } else {
      this.refreshPresentation();
    }
    this.startModelRequests();
    this.onSceneChange(this.listObjects(), this.sceneStats());
  }

  configureStudioForScene() {
    if (!this.preview) return;
    const width = this.preview.width_mm / 1000, depth = this.preview.height_mm / 1000;
    const height = this.preview.render.wall_height_mm / 1000;
    const cx = width / 2, cz = depth / 2, span = Math.max(width, depth, 8);
    this.sun.target.position.set(cx, 0.9, cz);
    this.sun.position.set(cx + span * 0.52, Math.max(7.6, height * 2.9), cz - span * 0.62);
    this.sun.target.updateMatrixWorld();
    const shadowCamera = this.sun.shadow.camera;
    shadowCamera.left = -span * 0.74; shadowCamera.right = span * 0.74;
    shadowCamera.top = span * 0.74; shadowCamera.bottom = -span * 0.74;
    shadowCamera.near = 0.5; shadowCamera.far = span * 3.4;
    shadowCamera.updateProjectionMatrix();
    this.fill.position.set(cx - span * 0.5, Math.max(4.2, height * 1.5), cz + span * 0.55);
    this.fill.target.position.set(cx, 1.0, cz);
    this.fill.target.updateMatrixWorld();
    this.studioGround.position.set(cx, -0.165, cz);
    this.studioGround.scale.setScalar(Math.max(1, span / 7));
  }

  clearRoot() {
    this.modelGeneration += 1;
    this.modelRequests = [];
    this.resetModelStatus();
    this.selectables = [];
    this.localizedRecords.clear();
    this.selected = null;
    this.assetRoots.clear();
    this.moveables = [];
    this.dragAsset = null;
    this.fixtureLights = [];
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
      roughness: 0.9,
      metalness: 0,
      side: THREE.DoubleSide,
    });
    const mesh = new THREE.Mesh(geometry, material);
    mesh.receiveShadow = true;
    mesh.name = room.name;
    mesh.userData = this.localizeData({ id: room.id, category: "room", type: room.type, label: room.name });
    this.roomsGroup.add(mesh);
    this.selectables.push(mesh);
  }

  addFloorSlab(slab) {
    const width = slab.width_mm / 1000, depth = slab.depth_mm / 1000;
    const thickness = slab.thickness_mm / 1000, finish = slab.finish_thickness_mm / 1000;
    const concrete = makeMaterial("__concrete");
    const finishId = slab.finish_material_id || "mat_oak";
    // Flooring company sample library (CC0 PBR); procedural planks if unmapped or textures fail.
    const wood = makeFloorMaterial(finishId, { widthM: width, depthM: depth, anisotropy: flooringAnisotropy });
    wood.name = `floor_${finishId}`;
    const structure = new THREE.Mesh(new THREE.BoxGeometry(width, thickness, depth), concrete);
    structure.position.set(width / 2, -thickness / 2, depth / 2);
    structure.name = slab.label; structure.receiveShadow = true;
    structure.userData = this.localizeData({ id: slab.id, label: slab.label, category: "structuralSlab", thickness_mm: slab.thickness_mm });
    const floor = new THREE.Mesh(new THREE.BoxGeometry(width, finish, depth), wood);
    floor.position.set(width / 2, finish / 2, depth / 2);
    floor.name = "Wood floor finish"; floor.receiveShadow = true;
    floor.userData = this.localizeData(
      { id: `${slab.id}_finish`, label: "", category: "floorFinish", thickness_mm: slab.finish_thickness_mm, material: slab.finish_material_id },
      { label: () => t("workbench.wb.label.floorFinish") },
    );
    this.floorGroup.add(structure, floor); this.selectables.push(structure, floor);
  }

  addFloorZone(zone) {
    const width = zone.width_mm / 1000, depth = zone.depth_mm / 1000;
    const height = Math.max(.006, (zone.elevation_mm || 22) / 1000);
    // Finish zones resolve catalog floor finishes and direct sample ids to the
    // flooring library; non-floor catalog materials keep their old path.
    const material = resolveFlooring(zone.material_id)
      ? makeFloorMaterial(zone.material_id, { widthM: width, depthM: depth, anisotropy: flooringAnisotropy })
      : makeMaterial(zone.material_id in MATERIAL_LIBRARY ? zone.material_id : "mat_oak");
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(width, height, depth), material);
    mesh.position.set(zone.center.x_mm / 1000, height / 2 + .018, zone.center.y_mm / 1000);
    mesh.rotation.y = THREE.MathUtils.degToRad(zone.rotation_deg || 0);
    mesh.name = zone.label;
    mesh.receiveShadow = true;
    mesh.userData = this.localizeData({
      id: zone.id, label: zone.label, category: "floorZone",
      material: zone.material_id, provenance: zone.provenance, confidence: zone.confidence,
    });
    this.floorGroup.add(mesh);
    this.selectables.push(mesh);
  }

  addWall(wall) {
    const rawStartX = wall.start.x_mm / 1000;
    const rawStartZ = wall.start.y_mm / 1000;
    const rawEndX = wall.end.x_mm / 1000;
    const rawEndZ = wall.end.y_mm / 1000;
    const rawLength = Math.hypot(rawEndX - rawStartX, rawEndZ - rawStartZ);
    if (rawLength < 0.05) return;
    const rawUx = (rawEndX - rawStartX) / rawLength, rawUz = (rawEndZ - rawStartZ) / rawLength;
    // Optional render contract from preview.py: trim_start_mm / trim_end_mm
    // positive = inset, negative = extend past the node. Absent fields keep
    // the legacy centreline-to-centreline behaviour.
    const trimStart = (wall.trim_start_mm || 0) / 1000;
    const trimEnd = (wall.trim_end_mm || 0) / 1000;
    const startX = rawStartX + rawUx * trimStart, startZ = rawStartZ + rawUz * trimStart;
    const endX = rawEndX - rawUx * trimEnd, endZ = rawEndZ - rawUz * trimEnd;
    const length = Math.hypot(endX - startX, endZ - startZ);
    if (length < 0.03) return;
    const height = this.preview.render.wall_height_mm / 1000;
    const thickness = (wall.thickness_mm || wall.width_mm) / 1000;
    const angle = -Math.atan2(endZ - startZ, endX - startX);
    const ux = (endX - startX) / length, uz = (endZ - startZ) / length;
    const wallHex = this.preview.render.wall_color_hex || "";
    const exterior = Boolean(wall.is_exterior) || wall.kind === "exterior";
    const baseColor = /^#[0-9a-fA-F]{6}$/.test(wallHex)
      ? new THREE.Color(wallHex)
      : new THREE.Color(exterior ? 0xd8cfc0 : 0xe2d9cb);
    const baseMaterial = makeMaterial("__wall");
    baseMaterial.color.copy(baseColor);
    if (exterior) baseMaterial.roughness = 0.94;
    const data = this.localizeData({ id: wall.id, category: "wall", type: wall.kind, label: wall.id, length_m: length.toFixed(3), thickness_mm: wall.thickness_mm || wall.width_mm, start_x: startX, start_z: startZ, end_x: endX, end_z: endZ });
    const addPart = (name, from, to, bottom, top) => {
      if (to - from < .03 || top - bottom < .03) return;
      const mesh = new THREE.Mesh(new THREE.BoxGeometry(to - from, top - bottom, thickness), baseMaterial.clone());
      const center = (from + to) / 2;
      mesh.position.set(startX + ux * center, (bottom + top) / 2, startZ + uz * center);
      mesh.rotation.y = angle; mesh.castShadow = true; mesh.receiveShadow = true; mesh.name = name;
      mesh.userData = data; this.wallsGroup.add(mesh); this.selectables.push(mesh);
    };
    // Openings stay anchored to the wall centreline; project them onto the
    // trimmed render span.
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
    this.addSkirting(wall, startX, startZ, endX, endZ, thickness, angle, ux, uz, length);
  }

  addSkirting(wall, startX, startZ, endX, endZ, thickness, angle, ux, uz, length) {
    if (length < 0.3) return;
    const material = makeMaterial("__skirting");
    const half = thickness / 2 + 0.008;
    for (const sign of [-1, 1]) {
      const strip = new THREE.Mesh(new THREE.BoxGeometry(length, 0.082, 0.014), material.clone());
      strip.position.set(startX + ux * length / 2 - uz * half * sign, 0.041, startZ + uz * length / 2 + ux * half * sign);
      strip.rotation.y = angle;
      strip.receiveShadow = true;
      strip.name = `Skirting ${wall.id} ${sign}`;
      strip.userData = this.localizeData(
        { id: `skirting_${wall.id}_${sign}`, label: "", category: "wall" },
        { label: () => t("workbench.wb.label.skirting", { id: wall.id }) },
      );
      this.wallsGroup.add(strip);
    }
  }

  addBox({ id, label, category, x, y, z, width, height, depth, color }) {
    const geometry = roundedBoxGeometry(width, height, depth, Math.min(0.05, width * 0.08), 2);
    const material = new THREE.MeshStandardMaterial({ color, roughness: 0.78, metalness: 0 });
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.set(x + width / 2, y + height / 2, z + depth / 2);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    const data = this.localizeData(
      { id, label: "", category, width_m: width.toFixed(2), depth_m: depth.toFixed(2), height_m: height.toFixed(2) },
      { label: typeof label === "function" ? label : () => label },
    );
    mesh.name = data.label;
    mesh.userData = data;
    this.furnitureGroup.add(mesh);
    this.selectables.push(mesh);
  }

  addFurniture(room) {
    const box = bounds(room);
    const width = box.maxX - box.minX;
    const depth = box.maxZ - box.minZ;
    if (room.type === "living_room") {
      this.addBox({ id: `furniture_${room.id}_sofa`, label: () => t("workbench.wb.label.sofa"), category: "furniture", x: box.minX + width * 0.13, y: 0, z: box.minZ + depth * 0.36, width: Math.min(2.4, width * 0.48), height: 0.74, depth: 0.9, color: 0xb4a68f });
      this.addBox({ id: `furniture_${room.id}_table`, label: () => t("workbench.wb.label.coffeeTable"), category: "furniture", x: box.minX + width * 0.30, y: 0, z: box.minZ + depth * 0.62, width: 1.1, height: 0.38, depth: 0.58, color: 0xc9bfad });
    } else if (room.type === "bedroom") {
      this.addBox({ id: `furniture_${room.id}_bed`, label: () => t("workbench.wb.label.bed", { room: room.name }), category: "furniture", x: box.minX + width * 0.14, y: 0, z: box.minZ + depth * 0.15, width: Math.min(1.8, width * 0.60), height: 0.5, depth: Math.min(2.0, depth * 0.66), color: 0xb4a68f });
    } else if (room.type === "kitchen") {
      this.addBox({ id: `furniture_${room.id}_counter`, label: () => t("workbench.wb.label.kitchenCounter"), category: "fixedFurniture", x: box.minX + 0.10, y: 0, z: box.minZ + 0.10, width: Math.min(0.62, width * 0.24), height: 0.90, depth: Math.max(0.8, depth - 0.2), color: 0xe4ded2 });
    } else if (room.type === "bathroom") {
      this.addBox({ id: `furniture_${room.id}_vanity`, label: () => t("workbench.wb.label.bathroomVanity"), category: "fixedFurniture", x: box.minX + 0.12, y: 0, z: box.minZ + 0.12, width: Math.min(0.72, width * 0.45), height: 0.82, depth: 0.48, color: 0x4f3b2d });
    }
  }

  // -- catalog furniture -----------------------------------------------------

  assetKit(root, data) {
    const register = (mesh, name) => {
      if (!mesh) return null;
      mesh.name = name;
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      mesh.userData = data;
      root.add(mesh);
      this.selectables.push(mesh);
      return mesh;
    };
    return {
      register,
      rbox: (name, dims, pos, material, radius = 0.04, rot = null, seg = 3) => {
        const mesh = new THREE.Mesh(roundedBoxGeometry(dims[0], dims[1], dims[2], radius, seg), material);
        mesh.position.set(pos[0], pos[1], pos[2]);
        if (rot) mesh.rotation.set(rot[0], rot[1], rot[2]);
        return register(mesh, name);
      },
      cyl: (name, rTop, rBottom, height, pos, material, rot = null, seg = 24) => {
        const mesh = new THREE.Mesh(new THREE.CylinderGeometry(rTop, rBottom, height, seg), material);
        mesh.position.set(pos[0], pos[1], pos[2]);
        if (rot) mesh.rotation.set(rot[0], rot[1], rot[2]);
        return register(mesh, name);
      },
      sphere: (name, radius, pos, material, scale = null) => {
        const mesh = new THREE.Mesh(new THREE.SphereGeometry(radius, 24, 16), material);
        mesh.position.set(pos[0], pos[1], pos[2]);
        if (scale) mesh.scale.set(scale[0], scale[1], scale[2]);
        return register(mesh, name);
      },
      strut: (name, start, end, rStart, rEnd, material, seg = 18) => register(strutMesh(
        new THREE.Vector3(start[0], start[1], start[2]), new THREE.Vector3(end[0], end[1], end[2]), rStart, rEnd, material, seg,
      ), name),
    };
  }

  contactShadowY(asset = null) {
    // Top of the visible floor finish under this asset: the slab finish, or a
    // raised floor zone only when the asset actually stands inside that zone
    // (zones elsewhere in the flat must not lift this decal). Floats 2 mm above.
    const render = this.preview?.render || {};
    let top = 0;
    for (const slab of render.floor_slabs || []) top = Math.max(top, (slab.finish_thickness_mm ?? 18) / 1000);
    if (asset?.position) {
      const x = asset.position.x_mm / 1000, z = asset.position.y_mm / 1000;
      for (const zone of render.floor_zones || []) {
        const angle = THREE.MathUtils.degToRad(zone.rotation_deg || 0);
        const dx = x - zone.center.x_mm / 1000, dz = z - zone.center.y_mm / 1000;
        const localX = dx * Math.cos(angle) - dz * Math.sin(angle);
        const localZ = dx * Math.sin(angle) + dz * Math.cos(angle);
        if (Math.abs(localX) > zone.width_mm / 2000 || Math.abs(localZ) > zone.depth_mm / 2000) continue;
        top = Math.max(top, Math.max(0.006, (zone.elevation_mm || 22) / 1000) + 0.018);
      }
    }
    return top + 0.002;
  }

  addContactShadow(asset, width, depth) {
    // Grounds furniture with a soft dark halo until a real GTAO pass (P1/W5)
    // exists. Child of the asset root so dragging and rotation carry it along;
    // installModelRequest() keeps this marked child when a glTF swap replaces
    // the procedural geometry. Never registered as selectable, never ray-picked.
    if (!isFloorAsset(asset) || asset.category === "table_lamp") return;
    const material = new THREE.MeshBasicMaterial({
      map: contactShadowTexture(), transparent: true, opacity: 0.55,
      depthWrite: false, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1,
      toneMapped: false,
    });
    const mesh = new THREE.Mesh(contactShadowGeometry, material);
    mesh.position.set(0, this.contactShadowY(asset), 0);
    mesh.rotation.x = -Math.PI / 2;
    mesh.scale.set(width * 1.2, depth * 1.22, 1);
    mesh.name = `Contact shadow · ${asset.id}`;
    mesh.renderOrder = 1;
    mesh.raycast = () => {};
    mesh.userData = { contactShadow: true, assetId: asset.id };
    return mesh;
  }

  addCatalogAsset(asset) {
    const width = asset.width_mm / 1000;
    const depth = asset.depth_mm / 1000;
    const height = asset.height_mm / 1000;
    const root = new THREE.Group();
    const data = this.localizeData({
      id: asset.id, label: asset.label, category: "catalogFurniture",
      width_m: width.toFixed(2), depth_m: depth.toFixed(2), height_m: height.toFixed(2),
      catalog_id: asset.catalog_id,
      material: asset.material_id,
      material_id: asset.material_id,
      provenance: "",
      confidence: `${Math.round(asset.confidence * 100)}%`,
      room: asset.room_name || "-", movable: "",
    }, {
      provenance: () => t(asset.provenance === "catalog_placeholder" ? "workbench.wb.provenance.catalogPlaceholder" : "workbench.wb.provenance.selected"),
      movable: () => t(asset.movable ? "workbench.wb.movable.canMove" : "workbench.wb.movable.fixed"),
    });
    root.name = asset.label;
    root.position.set(asset.position.x_mm / 1000, 0, asset.position.y_mm / 1000);
    root.rotation.y = THREE.MathUtils.degToRad(asset.rotation_deg || 0);
    const kit = this.assetKit(root, data);
    const { rbox, cyl, sphere, strut } = kit;
    const category = asset.category;
    const catalogId = String(asset.catalog_id || "");
    const materialId = String(asset.material_id || "");
    const primary = makeUpholstery(materialId);
    const walnut = makeMaterial("mat_walnut");
    const brass = makeMaterial("__brass");
    const bronze = makeMaterial("__bronze");
    const metal = makeMaterial("mat_metal_black");

    if (category === "sofa") {
      const params = asset.custom_params || {};
      const cushionCount = Math.max(1, Math.min(4, Number(params.cushion_count) || 3));
      const armStyle = String(params.arm_style || "square");
      const legStyle = String(params.leg_style || "wood");
      const legMaterial = legStyle === "metal" ? metal : walnut;
      const accentLeather = makeMaterial("mat_leather_brown");
      const accentCharcoal = makeMaterial("mat_fabric_gray");
      const throwMaterial = makeMaterial("mat_linen_green");
      const piping = primary.clone();
      piping.color.multiplyScalar(0.80);
      const legH = height >= 0.7 ? 0.13 : 0.10;
      const baseH = Math.min(0.16, height * 0.21);
      const baseTop = legH + baseH;
      const seatH = Math.min(0.16, height * 0.20);
      const armW = Math.max(0.12, Math.min(0.16, width * 0.058));
      const armTop = Math.min(height * 0.74, baseTop + seatH + 0.135);
      const frameThick = 0.17;
      const backTop = height * 0.88;
      const frameBottom = legH + baseH * 0.45;
      rbox("Sofa upholstered base", [width - 0.03, baseH, depth - 0.05], [0, legH + baseH / 2, 0], primary, 0.045);
      rbox("Sofa back frame", [width - 0.03, backTop - frameBottom, frameThick], [0, (backTop + frameBottom) / 2, depth / 2 - frameThick / 2 - 0.015], primary, 0.055);
      let innerW = width - 0.06;
      if (armStyle !== "none") {
        innerW = width - 2 * armW - 0.03;
        for (const sign of [-1, 1]) {
          if (armStyle === "round") {
            const radius = armW * 0.52;
            cyl(`Sofa round arm ${sign}`, radius, radius, depth - 0.06, [sign * (width / 2 - radius), armTop - radius, -0.01], primary, [Math.PI / 2, 0, 0], 32);
          } else {
            rbox(`Sofa arm ${sign}`, [armW, armTop - legH, depth - 0.04], [sign * (width / 2 - armW / 2 - 0.012), (legH + armTop) / 2, -0.01], primary, 0.05);
          }
        }
      }
      const gap = 0.012;
      const cushionW = (innerW - gap * (cushionCount - 1)) / cushionCount;
      const seatDepth = depth - 0.335;
      const seatZ = -depth / 2 + 0.045 + seatDepth / 2;
      const seatY = baseTop + seatH / 2 - 0.004;
      const backH = Math.max(0.22, height - baseTop - seatH - 0.02);
      const backZ = depth / 2 - frameThick - 0.03 - 0.075;
      const backY = height - backH / 2 - 0.035;
      for (let index = 0; index < cushionCount; index += 1) {
        const centerX = -innerW / 2 + cushionW / 2 + index * (cushionW + gap);
        rbox(`Sofa seat cushion ${index + 1}`, [cushionW, seatH, seatDepth], [centerX, seatY, seatZ], primary, Math.min(0.062, seatH * 0.42), null, 4);
        rbox(`Sofa seat piping ${index + 1}`, [cushionW - 0.03, 0.018, 0.018], [centerX, seatY + seatH * 0.28, seatZ - seatDepth / 2 + 0.004], piping, 0.009, null, 2);
        rbox(`Sofa back cushion ${index + 1}`, [cushionW - 0.004, backH, 0.175], [centerX, backY, backZ], primary, Math.min(0.07, backH * 0.3), [THREE.MathUtils.degToRad(7), 0, 0], 4);
      }
      const pillowSize = Math.min(0.44, width * 0.18);
      for (const [sign, pillowMaterial, label, roll] of [[-1, accentLeather, "cognac leather", 0.12], [1, accentCharcoal, "charcoal chenille", -0.1]]) {
        rbox(`Sofa accent pillow ${label}`, [pillowSize, pillowSize, 0.15], [sign * (innerW / 2 - pillowSize * 0.58), seatY + seatH / 2 + pillowSize * 0.36, seatZ + seatDepth * 0.24], pillowMaterial, 0.062, [THREE.MathUtils.degToRad(16), THREE.MathUtils.degToRad(sign * -9), roll], 4);
      }
      for (const dx of [-1, 1]) {
        for (const dz of [-1, 1]) {
          const topX = dx * (width / 2 - 0.15), topZ = dz * (depth / 2 - 0.13);
          const footX = topX + dx * 0.045, footZ = topZ + dz * 0.04;
          strut("Sofa leg", [footX, 0.035, footZ], [topX, legH + 0.01, topZ], 0.017, 0.032, legMaterial);
          cyl("Sofa brass ferrule", 0.019, 0.019, 0.036, [footX, 0.018, footZ], brass, null, 20);
        }
      }
      const armX = width / 2 - armW / 2 - 0.012;
      rbox("Sofa throw top", [armW + 0.05, 0.035, depth * 0.5], [armX, armTop + 0.016, -0.06], throwMaterial, 0.016);
      rbox("Sofa throw drape", [0.036, 0.36, depth * 0.5], [width / 2 + 0.012, armTop - 0.17, -0.06], throwMaterial, 0.016);
    } else if (category === "bed") {
      const white = makeMaterial("__linenWhite");
      const throwMaterial = makeMaterial("mat_linen_green");
      const lumbarMaterial = makeMaterial("mat_leather_brown");
      rbox("Bed recessed plinth", [width * 0.84, 0.11, depth * 0.80], [0, 0.055, 0.04], walnut, 0.015);
      rbox("Bed upholstered base", [width, 0.23, depth * 0.965], [0, 0.215, 0], primary, 0.038, null, 4);
      rbox("Bed headboard backing", [width * 1.03, height - 0.12, 0.10], [0, (height + 0.12) / 2, depth / 2 - 0.055], primary, 0.035);
      const channels = Math.max(5, Math.min(9, Math.round(width / 0.27)));
      const channelSpan = width * 1.01;
      const channelW = channelSpan / channels;
      for (let index = 0; index < channels; index += 1) {
        const channelX = -channelSpan / 2 + channelW * (index + 0.5);
        rbox(`Headboard channel ${index + 1}`, [channelW - 0.012, height - 0.17, 0.13], [channelX, (height + 0.16) / 2, depth / 2 - 0.085], primary, 0.052, null, 4);
      }
      const mattressTop = 0.58;
      rbox("Bed mattress", [width * 0.94, 0.24, depth * 0.88], [0, 0.46, -depth * 0.03], white, 0.05, null, 4);
      rbox("Bed duvet", [width * 1.0, 0.105, depth * 0.60], [0, 0.598, -depth * 0.185], primary, 0.038, null, 4);
      rbox("Bed turned-back sheet", [width * 0.985, 0.05, depth * 0.15], [0, 0.658, depth * 0.085], white, 0.024, null, 3);
      rbox("Bed wool throw", [width * 1.025, 0.038, depth * 0.24], [0, 0.667, -depth * 0.30], throwMaterial, 0.016);
      for (const sign of [-1, 1]) {
        rbox(`Bed throw drape ${sign}`, [0.026, 0.24, depth * 0.24], [sign * width * 0.512, 0.56, -depth * 0.30], throwMaterial, 0.012);
      }
      const shamH = Math.max(0.30, Math.min(0.46, height * 0.42));
      for (const [index, sign] of [[0, -1], [1, 1]]) {
        rbox(`Bed euro sham ${index + 1}`, [width * 0.36, shamH, 0.15], [sign * width * 0.215, mattressTop + shamH / 2 - 0.035, depth * 0.365], primary, 0.058, [THREE.MathUtils.degToRad(15), 0, 0], 4);
        rbox(`Bed sleeping pillow ${index + 1}`, [width * 0.38, 0.16, depth * 0.19], [sign * width * 0.205, mattressTop + 0.085, depth * 0.215], white, 0.07, [THREE.MathUtils.degToRad(20), 0, THREE.MathUtils.degToRad(sign * 1.5)], 4);
      }
      rbox("Bed leather lumbar cushion", [width * 0.30, 0.25, 0.12], [0, mattressTop + 0.12, depth * 0.11], lumbarMaterial, 0.055, [THREE.MathUtils.degToRad(18), 0, 0], 4);
    } else if (category === "table") {
      const isDining = catalogId.includes("dining");
      const stoneTop = materialId === "mat_stone_light";
      const ceramic = makeMaterial("__ceramic");
      if (isDining) {
        const topT = stoneTop ? 0.05 : 0.045;
        rbox("Table top", [width, topT, depth], [0, height - topT / 2, 0], primary, 0.02, null, 4);
        rbox("Table under-rail", [width * 0.68, 0.04, depth * 0.66], [0, height - topT - 0.022, 0], walnut, 0.012);
        const legMaterial = stoneTop ? walnut : primary;
        for (const sign of [-1, 1]) {
          rbox(`Table trestle ${sign}`, [0.075, height - topT, depth * 0.70], [sign * width * 0.33, (height - topT) / 2, 0], legMaterial, 0.028, null, 4);
        }
        strut("Table brass stretcher", [-width * 0.31, 0.15, 0], [width * 0.31, 0.15, 0], 0.013, 0.013, brass, 20);
        const chairMaterial = makeMaterial("mat_leather_brown");
        const chairW = Math.max(0.44, Math.min(0.50, width * 0.20));
        for (const index of [-1, 0, 1]) {
          for (const side of [-1, 1]) {
            const chairX = index * width * 0.30;
            const chairZ = side * (depth / 2 + 0.30);
            rbox("Dining chair seat", [chairW, 0.10, 0.44], [chairX, 0.46, chairZ], chairMaterial, 0.045, null, 4);
            rbox("Dining chair back", [chairW * 0.95, 0.34, 0.075], [chairX, 0.72, chairZ + side * 0.205], chairMaterial, 0.036, [side * THREE.MathUtils.degToRad(7), 0, 0], 4);
            for (const legDx of [-(chairW / 2 - 0.045), chairW / 2 - 0.045]) {
              for (const legDz of [-0.17, 0.17]) {
                strut("Dining chair leg", [chairX + legDx * 1.08, 0, chairZ + legDz * 1.1], [chairX + legDx * 0.9, 0.43, chairZ + legDz * 0.92], 0.014, 0.026, walnut, 16);
              }
              rbox("Dining chair back post", [0.032, 0.44, 0.032], [chairX + legDx, 0.65, chairZ + side * 0.225], walnut, 0.012);
            }
          }
        }
      } else {
        const topT = 0.055;
        rbox("Coffee table stone top", [width, topT, depth], [0, height - topT / 2, 0], primary, 0.024, null, 4);
        rbox("Coffee table apron", [width * 0.90, 0.036, depth * 0.86], [0, height - topT - 0.018, 0], stoneTop ? walnut : primary, 0.012);
        rbox("Coffee table shelf", [width * 0.84, 0.032, depth * 0.72], [0, 0.125, 0], stoneTop ? walnut : primary, 0.014, null, 3);
        for (const dx of [-1, 1]) {
          for (const dz of [-1, 1]) {
            const legX = dx * (width / 2 - 0.065), legZ = dz * (depth / 2 - 0.065);
            strut("Coffee table leg", [legX - dx * 0.012, 0, legZ - dz * 0.012], [legX, height - topT - 0.01, legZ], 0.013, 0.019, metal, 20);
          }
        }
        sphere("Coffee table ceramic bowl", 0.115, [width * 0.16, height + 0.045, depth * 0.03], ceramic, [1.0, 0.42, 1.0]);
        rbox("Coffee table art book top", [0.28, 0.038, 0.21], [-width * 0.21, height + 0.019, -depth * 0.03], makeMaterial("mat_fabric_gray"), 0.008);
        rbox("Coffee table art book bottom", [0.24, 0.03, 0.18], [-width * 0.22, height + 0.044, -depth * 0.02], makeMaterial("__smokeOak"), 0.008, [0, THREE.MathUtils.degToRad(9), 0]);
      }
    } else if (category === "chair") {
      const isLounge = width > 0.62;
      if (isLounge) {
        const seatY = 0.52, seatH = 0.16, seatD = depth * 0.74, seatW = width * 0.84;
        rbox("Lounge chair seat cushion", [seatW, seatH, seatD], [0, seatY, -0.035], primary, 0.062, null, 4);
        const backH = Math.min(0.46, height - 0.41);
        rbox("Lounge chair back cushion", [width * 0.80, backH, 0.155], [0, seatY + backH * 0.27, depth * 0.345], primary, 0.062, [THREE.MathUtils.degToRad(13), 0, 0], 4);
        for (const sign of [-1, 1]) {
          rbox(`Lounge chair side rail ${sign}`, [0.045, 0.06, seatD * 0.94], [sign * (seatW / 2 + 0.022), 0.42, -0.03], walnut, 0.014);
        }
        rbox("Lounge chair front rail", [seatW * 0.96, 0.055, 0.045], [0, 0.42, -0.035 - seatD / 2 + 0.01], walnut, 0.014);
        const armX = width / 2 - 0.055, armY = 0.635;
        for (const sign of [-1, 1]) {
          strut("Lounge chair front leg", [sign * (armX + 0.035), 0, -depth / 2 + 0.075], [sign * armX, 0.42, -depth / 2 + 0.10], 0.017, 0.03, walnut, 20);
          cyl("Lounge chair front ferrule", 0.019, 0.019, 0.04, [sign * (armX + 0.035), 0.02, -depth / 2 + 0.075], brass, null, 20);
          strut("Lounge chair arm post", [sign * armX, 0.42, -depth / 2 + 0.10], [sign * armX, armY, -depth / 2 + 0.115], 0.022, 0.018, walnut, 18);
          strut("Lounge chair rear post", [sign * (armX + 0.02), 0, depth / 2 - 0.065], [sign * armX, armY + 0.01, depth / 2 - 0.10], 0.018, 0.028, walnut, 20);
          cyl("Lounge chair rear ferrule", 0.02, 0.02, 0.04, [sign * (armX + 0.02), 0.02, depth / 2 - 0.065], brass, null, 20);
          rbox(`Lounge chair armrest ${sign}`, [0.062, 0.044, depth * 0.76], [sign * armX, armY + 0.012, -0.005], walnut, 0.02, null, 4);
        }
        rbox("Lounge chair lumbar cushion", [seatW * 0.62, 0.24, 0.115], [0, seatY + seatH / 2 + 0.105, depth * 0.085], makeMaterial("mat_linen_warm"), 0.052, [THREE.MathUtils.degToRad(15), 0, 0], 4);
      } else {
        const seatY = 0.455;
        rbox("Dining chair seat cushion", [width * 0.94, 0.105, depth * 0.94], [0, seatY, -0.005], primary, 0.048, null, 4);
        const backH = Math.max(0.24, Math.min(0.34, height - 0.56));
        rbox("Dining chair back cushion", [width * 0.90, backH, 0.075], [0, seatY + backH * 0.78, depth * 0.415], primary, 0.036, [THREE.MathUtils.degToRad(7), 0, 0], 4);
        for (const dx of [-1, 1]) {
          for (const dz of [-1, 1]) {
            const foot = [dx * width * 0.41, 0, dz * depth * 0.39];
            const head = dz > 0 ? [dx * width * 0.385, height - 0.06, depth * 0.455] : [dx * width * 0.36, seatY - 0.02, -depth * 0.33];
            strut("Dining chair leg", foot, head, 0.014, 0.024, walnut, 18);
            cyl("Dining chair leg ferrule", 0.016, 0.016, 0.032, [foot[0], 0.016, foot[2]], brass, null, 18);
          }
        }
      }
    } else if (category === "table_lamp") {
      const baseMaterial = materialId !== "mat_metal_black" ? primary : makeMaterial("__darkBronze");
      const shadeMaterial = makeMaterial("__linenWhite", { roughness: 0.86, sheen: 0.35, emissive: 0xffb774, emissiveIntensity: 0.62 });
      cyl("Lamp base plinth", width * 0.30, width * 0.30, 0.032, [0, 0.016, 0], baseMaterial, null, 40);
      strut("Lamp body", [0, 0.03, 0], [0, height * 0.17, 0], width * 0.24, width * 0.14, baseMaterial, 40);
      cyl("Lamp brass collar", width * 0.07, width * 0.07, 0.026, [0, height * 0.185, 0], brass, null, 28);
      cyl("Lamp stem", 0.011, 0.011, height * 0.46, [0, height * 0.41, 0], brass, null, 24);
      cyl("Lamp shade top ring", width * 0.30, width * 0.30, 0.012, [0, height * 0.645, 0], brass, null, 40);
      cyl("Lamp linen shade", width * 0.31, width * 0.46, height * 0.31, [0, height * 0.79, 0], shadeMaterial, null, 48).castShadow = false;
      sphere("Lamp warm bulb", 0.034, [0, height * 0.76, 0], new THREE.MeshBasicMaterial({ color: 0xffd9a8 }));
      const lampLight = new THREE.PointLight(0xffb774, 3.2, 3.8, 2);
      lampLight.position.set(0, height * 0.78, 0);
      root.add(lampLight);
    } else if (category === "tv") {
      const bezel = makeMaterial("__darkBronze");
      const screen = makeMaterial("__graphite", { roughness: 0.16, metalness: 0.35 });
      const centerY = 1.15;
      rbox("TV bezel", [width + 0.012, height + 0.012, 0.034], [0, centerY, 0.004], bezel, 0.006);
      rbox("TV screen", [width - 0.008, height - 0.008, 0.008], [0, centerY, -0.017], screen, 0.003, null, 2).castShadow = false;
      rbox("TV wall bracket", [width * 0.32, height * 0.32, 0.045], [0, centerY, 0.04], bezel, 0.008);
      rbox("TV standby LED", [0.012, 0.004, 0.004], [width * 0.40, centerY - height * 0.46, -0.022], new THREE.MeshBasicMaterial({ color: 0xff8a4a }), 0.001, null, 2);
    } else if (category === "tv_cabinet") {
      const bodyY = 0.32 + height / 2;
      const bodyH = height - 0.03;
      rbox("TV cabinet body", [width, bodyH, depth], [0, bodyY, 0], primary, 0.022, null, 4);
      const flapCount = 3, gap = 0.008;
      const flapW = (width - 0.04 - gap * (flapCount - 1)) / flapCount;
      const frontZ = -depth / 2 - 0.002;
      for (let index = 0; index < flapCount; index += 1) {
        const flapX = -width / 2 + 0.02 + flapW / 2 + index * (flapW + gap);
        rbox(`TV cabinet flap ${index + 1}`, [flapW, bodyH - 0.036, 0.022], [flapX, bodyY, frontZ], primary, 0.008);
        rbox(`TV cabinet brass lip ${index + 1}`, [flapW * 0.42, 0.012, 0.012], [flapX, bodyY + bodyH / 2 - 0.052, frontZ - 0.014], brass, 0.005);
      }
      const ledMaterial = new THREE.MeshStandardMaterial({ color: 0xffe2c0, emissive: 0xffb774, emissiveIntensity: 2.2, roughness: 0.4 });
      rbox("TV cabinet LED wash", [width * 0.9, 0.012, 0.02], [0, bodyY - bodyH / 2 - 0.008, -depth * 0.30], ledMaterial, 0.004);
      for (const dx of [-0.32, 0.32]) {
        rbox("TV cabinet wall bracket", [0.06, bodyH * 0.8, 0.05], [width * dx, bodyY + 0.05, depth * 0.32], metal, 0.006);
      }
    } else if (category === "ac") {
      const louver = makeMaterial("__graphite");
      const display = new THREE.MeshStandardMaterial({ color: 0x9fb8c4, emissive: 0x6f93a3, emissiveIntensity: 0.6, roughness: 0.3 });
      if (height > 1.0) {
        rbox("AC tower body", [width, height - 0.04, depth], [0, height / 2 + 0.02, 0], primary, 0.075, null, 4);
        rbox("AC tower louver", [width * 0.62, height * 0.68, 0.026], [0, height * 0.56, -depth * 0.47], louver, 0.012);
        rbox("AC tower display", [width * 0.32, 0.06, 0.012], [0, height * 0.92, -depth * 0.505], display, 0.006);
      } else {
        const centerY = 2.05;
        rbox("AC wall backplate", [width * 0.82, height * 0.78, 0.03], [0, centerY, depth * 0.34], metal, 0.01);
        rbox("AC indoor body", [width, height, depth * 0.82], [0, centerY, -depth * 0.06], primary, 0.07, null, 4);
        rbox("AC curved front cover", [width * 0.975, height * 0.78, depth * 0.46], [0, centerY + height * 0.06, -depth * 0.30], primary, 0.075, null, 4);
        rbox("AC outlet louver", [width * 0.84, height * 0.085, 0.06], [0, centerY - height * 0.32, -depth * 0.36], louver, 0.016);
        rbox("AC display", [0.10, 0.028, 0.012], [width * 0.20, centerY + 0.015, -depth * 0.535], display, 0.006);
      }
    } else if (category === "toilet") {
      const porcelain = makeMaterial("__porcelain");
      rbox("WC skirted pedestal", [width * 0.72, 0.40, depth * 0.62], [0, 0.20, -depth * 0.06], porcelain, 0.10, null, 4);
      rbox("WC bowl rim", [width * 0.82, 0.10, depth * 0.70], [0, 0.44, -depth * 0.10], porcelain, 0.085, null, 4);
      rbox("WC soft-close lid", [width * 0.80, 0.026, depth * 0.66], [0, 0.505, -depth * 0.10], porcelain, 0.012);
      rbox("WC tank", [width * 0.96, height * 0.56, 0.20], [0, height * 0.70, depth * 0.40], porcelain, 0.045, null, 4);
      rbox("WC tank lid", [width * 0.99, 0.03, 0.23], [0, height * 0.985, depth * 0.40], porcelain, 0.014);
      cyl("WC flush button", 0.028, 0.028, 0.012, [0, height + 0.008, depth * 0.40], brass, null, 28);
    } else if (category === "appliance") {
      // Agent-modeled parametric appliance (model_asset): washer, fridge, generic.
      const kind = String(asset.custom_params?.agent_model || "generic_appliance");
      if (kind === "refrigerator") {
        rbox("Fridge body", [width, height, depth], [0, height / 2, 0], primary, 0.02, null, 4);
        rbox("Fridge door split", [width * 0.98, 0.012, 0.02], [0, height * 0.615, -depth * 0.51], metal, 0.0);
        rbox("Fridge handle upper", [0.03, height * 0.22, 0.03], [width * 0.32, height * 0.78, -depth * 0.53], metal, 0.0);
        rbox("Fridge handle lower", [0.03, height * 0.28, 0.03], [width * 0.32, height * 0.42, -depth * 0.53], metal, 0.0);
        rbox("Fridge toe kick", [width * 0.94, 0.06, depth * 0.9], [0, 0.03, 0], metal, 0.0);
      } else {
        const door = Math.min(width, height) * 0.62;
        rbox("Washer body", [width, height, depth], [0, height / 2, 0], primary, 0.02, null, 4);
        rbox("Washer door recess", [door, door, 0.02], [0, height * 0.42, -depth * 0.52], metal, 0.0);
        rbox("Washer door glass", [door * 0.66, door * 0.66, 0.014], [0, height * 0.42, -depth * 0.55], metal, 0.0);
        rbox("Washer panel", [width * 0.92, 0.09, 0.03], [0, height - 0.09, -depth * 0.5], metal, 0.0);
        rbox("Washer knob", [0.05, 0.05, 0.03], [width * 0.3, height - 0.09, -depth * 0.55], metal, 0.0);
        rbox("Washer feet", [width * 0.9, 0.04, depth * 0.9], [0, 0.02, 0], metal, 0.0);
      }
    } else {
      // Wardrobe / kitchen base / vanity joinery.
      const isKitchen = catalogId.startsWith("kitchen_base");
      const isVanity = catalogId.startsWith("bath_vanity");
      const stone = makeMaterial("mat_stone_light");
      const shadow = makeMaterial("__darkBronze", { metalness: 0.1, roughness: 0.6 });
      const counterT = 0.04;
      let bodyBottom, bodyTop;
      if (isVanity) {
        bodyBottom = 0.28; bodyTop = height - counterT;
        rbox("Vanity stone top", [width, counterT, depth * 1.02], [0, height - counterT / 2, 0], stone, 0.01, null, 4);
      } else if (isKitchen) {
        bodyBottom = 0.09; bodyTop = height - counterT;
        rbox("Kitchen stone worktop", [width, counterT, depth * 1.02], [0, height - counterT / 2, 0], stone, 0.01, null, 4);
        rbox("Kitchen recessed toe kick", [width * 0.96, 0.09, depth * 0.84], [0, 0.045, 0.03], shadow, 0.008);
      } else {
        bodyBottom = 0.06; bodyTop = height;
        rbox("Cabinet recessed plinth", [width * 0.97, 0.06, depth * 0.86], [0, 0.03, 0.02], shadow, 0.006);
      }
      const bodyH = bodyTop - bodyBottom;
      rbox("Cabinet carcass", [width, bodyH, depth - 0.024], [0, (bodyTop + bodyBottom) / 2, 0.012], primary, 0.012);
      const doorCount = width > 1.6 ? 4 : 2;
      const gap = 0.006;
      const doorW = (width - 0.024 - gap * (doorCount - 1)) / doorCount;
      const doorH = bodyH - 0.02;
      const frontZ = -depth / 2 + 0.012;
      for (let index = 0; index < doorCount; index += 1) {
        const doorX = -width / 2 + 0.012 + doorW / 2 + index * (doorW + gap);
        rbox(`Cabinet door ${index + 1}`, [doorW, doorH, 0.022], [doorX, bodyBottom + bodyH / 2, frontZ], primary, 0.007);
        if (isVanity || isKitchen) {
          const handleX = doorX + (index % 2 === 0 ? -1 : 1) * (doorW / 2 - 0.05);
          const handleY = bodyBottom + doorH * (isKitchen ? 0.72 : 0.62);
          rbox(`Cabinet brass pull ${index + 1}`, [0.016, Math.min(0.24, doorH * 0.26), 0.02], [handleX, handleY, frontZ - 0.028], brass, 0.007);
        }
      }
    }
    root.userData = data;
    const contactShadow = this.addContactShadow(asset, width, depth);
    if (contactShadow) root.add(contactShadow);
    this.assetRoots.set(asset.id, root);
    this.furnitureGroup.add(root);
    const binding = resolveModelBinding(asset);
    if (binding) {
      this.modelRequests.push({
        kind: "catalog",
        root,
        data,
        asset,
        binding,
        anchor: binding.anchor || "bottom",
        yOffset: binding.y_offset_m ?? 0,
      });
    }
  }

  // -- v0.4.0 GLTF asset pipeline -------------------------------------------

  resetModelStatus() {
    this.modelStatus = { loaded: 0, total: 0, failed: 0, pending: 0, source: "procedural" };
    if (this.canvas) this.canvas.dataset.assetsSource = "procedural";
    if (typeof document !== "undefined" && document.body) document.body.dataset.assetsSource = "procedural";
  }

  dispatchModelStatus() {
    const status = this.modelStatus;
    const detail = {
      loaded: status.loaded,
      total: status.total,
      failed: status.failed,
      pending: status.pending,
      source: status.source,
    };
    try {
      window.dispatchEvent(new CustomEvent(MODEL_STATUS_EVENT, { detail }));
    } catch (error) {
      // Status reporting must never break rendering.
    }
  }

  publishModelStatus() {
    const status = this.modelStatus;
    status.pending = Math.max(0, status.total - status.loaded - status.failed);
    status.source = deriveModelSource(status);
    // While the first model is still in flight the screen really shows the
    // procedural placeholders, so the DOM attribute stays "procedural" until
    // at least one GLTF has been installed.
    const shown = status.loaded > 0 ? status.source : "procedural";
    if (this.canvas) this.canvas.dataset.assetsSource = shown;
    if (typeof document !== "undefined" && document.body) document.body.dataset.assetsSource = shown;
    this.dispatchModelStatus();
  }

  startModelRequests() {
    const requests = this.modelRequests.splice(0);
    const generation = this.modelGeneration;
    this.modelStatus = {
      loaded: 0,
      total: requests.length,
      failed: 0,
      pending: requests.length,
      source: requests.length ? "gltf" : "procedural",
    };
    if (this.canvas) this.canvas.dataset.assetsSource = "procedural";
    if (typeof document !== "undefined" && document.body) document.body.dataset.assetsSource = "procedural";
    this.dispatchModelStatus();
    for (const request of requests) this.loadAndInstall(request, generation);
  }

  prepareModelTemplate(modelId, gltf) {
    const template = gltf.scene || gltf.scenes?.[0];
    if (!template) throw new Error(`glTF ${modelId} has no scene`);
    template.updateMatrixWorld(true);
    let meshCount = 0;
    let triangles = 0;
    template.traverse((child) => {
      if (!child.isMesh) return;
      meshCount += 1;
      child.castShadow = true;
      child.receiveShadow = true;
      if (child.geometry) {
        // Geometry is shared by every clone; clearRoot() must not dispose it.
        child.geometry.userData.shared = true;
        const count = child.geometry.index?.count || child.geometry.attributes.position?.count || 0;
        triangles += Math.round(count / 3);
      }
    });
    if (!meshCount) throw new Error(`glTF ${modelId} has no renderable meshes`);
    const box = new THREE.Box3().setFromObject(template);
    const size = box.getSize(new THREE.Vector3());
    if (!(size.x > 1e-6 && size.y > 1e-6 && size.z > 1e-6)) throw new Error(`glTF ${modelId} has an invalid bounding box`);
    return { modelId, template, box, size, meshCount, triangles };
  }

  loadModelTemplate(modelId, sourceUrl) {
    const url = sourceUrl || modelAssetUrl(modelId);
    const cacheKey = `${modelId}|${url}`;
    if (this.modelTemplatePromises.has(cacheKey)) return this.modelTemplatePromises.get(cacheKey);
    const promise = new Promise((resolve, reject) => {
      try {
        if (!this.modelLoader) this.modelLoader = new GLTFLoader();
        this.modelLoader.load(
          url,
          (gltf) => {
            try {
              resolve(this.prepareModelTemplate(modelId, gltf));
            } catch (error) {
              reject(error);
            }
          },
          undefined,
          (error) => reject(new Error(`Unable to load ${url} (${error?.message || error?.type || error})`)),
        );
      } catch (error) {
        reject(error);
      }
    });
    this.modelTemplatePromises.set(cacheKey, promise);
    // Failed loads are not cached: a later preview refresh may retry, while
    // the current generation keeps its procedural fallback.
    promise.catch(() => {
      if (this.modelTemplatePromises.get(cacheKey) === promise) this.modelTemplatePromises.delete(cacheKey);
    });
    return promise;
  }

  instantiateModel(templateInfo, binding, request) {
    const modelId = binding.model_id;
    const clone = templateInfo.template.clone(true);
    const overrides = binding.material_overrides || {};
    const modelMaterials = [];
    clone.traverse((child) => {
      if (!child.isMesh || !child.material) return;
      const sourceMaterials = Array.isArray(child.material) ? child.material : [child.material];
      const copied = sourceMaterials.map((material) => {
        const copy = cloneModelMaterial(material, binding, overrides);
        if (overrides[material.name]) modelMaterials.push(copy);
        return copy;
      });
      child.material = Array.isArray(child.material) ? copied : copied[0];
      child.castShadow = true;
      child.receiveShadow = true;
      child.frustumCulled = true;
    });
    // Rotate the scan first so the bounding box below is in workbench axes.
    const oriented = new THREE.Group();
    oriented.name = `${modelId}:oriented`;
    oriented.add(clone);
    oriented.rotation.y = THREE.MathUtils.degToRad(binding.rotation_offset_deg || 0);
    oriented.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(oriented);
    const size = box.getSize(new THREE.Vector3());
    const center = box.getCenter(new THREE.Vector3());
    const fit = binding.fit || {};
    const asset = request.asset;
    const targetW = Number(fit.width_mm ?? asset?.width_mm ?? 0) / 1000;
    const targetD = Number(fit.depth_mm ?? asset?.depth_mm ?? 0) / 1000;
    const targetH = Number(fit.height_mm ?? asset?.height_mm ?? 0) / 1000;
    const mode = fit.mode || "contain";
    let sx;
    let sy;
    let sz;
    if (mode === "stretch") {
      if (!(targetW > 0 && targetD > 0 && targetH > 0)) throw new Error(`${modelId}: stretch requires a complete target size`);
      sx = targetW / size.x;
      sy = targetH / size.y;
      sz = targetD / size.z;
    } else if (mode === "width") {
      if (!(targetW > 0)) throw new Error(`${modelId}: width mode requires a target width`);
      sx = sy = sz = targetW / size.x;
    } else if (mode === "height") {
      if (!(targetH > 0)) throw new Error(`${modelId}: height mode requires a target height`);
      sx = sy = sz = targetH / size.y;
    } else if (mode === "depth") {
      if (!(targetD > 0)) throw new Error(`${modelId}: depth mode requires a target depth`);
      sx = sy = sz = targetD / size.z;
    } else if (mode === "native") {
      sx = sy = sz = Number(fit.scale) > 0 ? Number(fit.scale) : 1;
    } else if (mode === "cover") {
      if (!(targetW > 0 && targetD > 0 && targetH > 0)) throw new Error(`${modelId}: cover requires a complete target size`);
      sx = sy = sz = Math.max(targetW / size.x, targetH / size.y, targetD / size.z);
    } else {
      if (!(targetW > 0 && targetD > 0 && targetH > 0)) throw new Error(`${modelId}: contain requires a complete target size`);
      sx = sy = sz = Math.min(targetW / size.x, targetH / size.y, targetD / size.z);
    }
    const holder = new THREE.Group();
    holder.name = `GLTF ${modelId}`;
    holder.add(oriented);
    holder.scale.set(sx, sy, sz);
    const offsetY = Number(request.yOffset ?? binding.y_offset_m ?? 0);
    const positionY = request.anchor === "top"
      ? Number(request.topY ?? 0) - sy * box.max.y
      : offsetY - sy * box.min.y;
    holder.position.set(-sx * center.x, positionY, -sz * center.z);
    holder.updateMatrixWorld(true);
    return {
      holder,
      modelMaterials,
      scale: { x: sx, y: sy, z: sz },
      finalSize: { x: sx * size.x, y: sy * size.y, z: sz * size.z },
    };
  }

  installModelRequest(request, templateInfo, generation) {
    const root = request.root;
    if (generation !== this.modelGeneration || !root || !root.parent) return false;
    const binding = request.binding;
    const instance = this.instantiateModel(templateInfo, binding, request);
    const data = request.data || root.userData || {};
    const meshes = [];
    instance.holder.traverse((child) => {
      if (!child.isMesh) return;
      child.userData = this.inheritLocalizedData(
        { ...data, asset_source: "gltf", model_id: binding.model_id, real_product: Boolean(binding.real_product), procedural_asset: Boolean(binding.procedural_asset) },
        data,
      );
      meshes.push(child);
    });
    const replaced = new Set();
    root.traverse((child) => replaced.add(child));
    for (const child of [...root.children]) {
      if (child.userData?.contactShadow) continue; // keep the W1 contact decal across the glTF swap
      root.remove(child);
      disposeObject(child);
    }
    this.selectables = this.selectables.filter((object) => !replaced.has(object));
    if (this.selected && replaced.has(this.selected)) this.selected = null;
    root.add(instance.holder);
    root.userData = this.inheritLocalizedData(
      { ...data, asset_source: "gltf", model_id: binding.model_id, model_license: binding.license || "CC0-1.0" },
      data,
    );
    this.selectables.push(...meshes);
    if (request.kind === "fixture" && request.fixtureEntry) {
      const entry = request.fixtureEntry;
      entry.modelMaterials = instance.modelMaterials.map((material) => ({
        material,
        baseEmissiveIntensity: material.emissiveIntensity,
      }));
      this.applyFixtureGlow(entry);
      entry.light.position.y = Number(request.topY ?? 0) - Math.min(0.62, instance.finalSize.y * 0.82);
    }
    this.onSceneChange(this.listObjects(), this.sceneStats());
    return true;
  }

  settleModelRequest(generation, installed) {
    if (generation !== this.modelGeneration) return;
    if (installed) this.modelStatus.loaded += 1;
    else this.modelStatus.failed += 1;
    this.publishModelStatus();
  }

  loadAndInstall(request, generation) {
    const modelId = request.binding.model_id;
    let promise;
    try {
      promise = this.loadModelTemplate(modelId, request.binding.url);
    } catch (error) {
      promise = Promise.reject(error);
    }
    promise.then((templateInfo) => {
      if (generation !== this.modelGeneration) return;
      let installed = false;
      try {
        installed = this.installModelRequest(request, templateInfo, generation);
      } catch (error) {
        console.warn(`[rd:assets] ${modelId} failed to assemble; keeping the procedural placeholder: ${error?.message || error}`);
        installed = false;
      }
      if (generation === this.modelGeneration) this.settleModelRequest(generation, installed);
    }).catch((error) => {
      if (generation !== this.modelGeneration) return;
      console.warn(`[rd:assets] ${modelId} failed to load; keeping the procedural placeholder: ${error?.message || error}`);
      this.settleModelRequest(generation, false);
    });
  }

  applyFixtureGlow(entry) {
    if (!entry || !entry.modelMaterials) return;
    const options = this.environmentOptions || { ceiling_lights: true, accent_lights: true };
    const enabled = entry.group === "accent" ? (options.accent_lights ?? true) : (options.ceiling_lights ?? true);
    for (const item of entry.modelMaterials) {
      if (item.material && "emissiveIntensity" in item.material) {
        item.material.emissiveIntensity = enabled ? item.baseEmissiveIntensity : 0.04;
      }
    }
  }

  ceilingUndersideAt(x, z) {
    let underside = (this.preview?.render?.wall_height_mm ?? 2900) / 1000;
    let found = false;
    for (const zone of this.preview?.render?.ceiling_zones || []) {
      const angle = THREE.MathUtils.degToRad(zone.rotation_deg || 0);
      const dx = x - zone.center.x_mm / 1000;
      const dz = z - zone.center.y_mm / 1000;
      const lx = dx * Math.cos(angle) - dz * Math.sin(angle);
      const lz = dx * Math.sin(angle) + dz * Math.cos(angle);
      if (Math.abs(lx) > zone.width_mm / 2000 || Math.abs(lz) > zone.depth_mm / 2000) continue;
      const bottom = (zone.elevation_mm - (zone.drop_mm || 0)) / 1000;
      underside = found ? Math.min(underside, bottom) : bottom;
      found = true;
    }
    return underside;
  }

  buildSideTableFallback(data) {
    // Procedural oak side table used until (or if) side_table_01 arrives.
    // Same footprint / top height as the CC0 model so the pot sits correctly.
    const group = new THREE.Group();
    group.name = "Side table · oak (procedural fallback)";
    const oak = makeMaterial("mat_oak");
    const topY = SIDE_TABLE_TOP_M;
    const add = (mesh) => {
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      mesh.userData = this.inheritLocalizedData({ ...data }, data);
      group.add(mesh);
      return mesh;
    };
    const top = add(new THREE.Mesh(roundedBoxGeometry(0.55, 0.034, 0.45, 0.012, 2), oak));
    top.position.y = topY - 0.017;
    const shelf = add(new THREE.Mesh(roundedBoxGeometry(0.50, 0.026, 0.40, 0.008, 2), oak));
    shelf.position.y = 0.205;
    for (const dx of [-1, 1]) {
      for (const dz of [-1, 1]) {
        const leg = add(new THREE.Mesh(roundedBoxGeometry(0.042, 0.52, 0.042, 0.008, 2), oak));
        leg.position.set(dx * 0.238, 0.26, dz * 0.188);
      }
    }
    return group;
  }

  buildPottedPlantFallback(data) {
    // Procedural haworthia-style rosette in a stoneware pot (fallback only).
    const group = new THREE.Group();
    group.name = "Succulent planter · procedural fallback";
    const pot = new THREE.Mesh(new THREE.CylinderGeometry(0.086, 0.066, 0.112, 28), makeMaterial("__planter"));
    pot.position.y = 0.056;
    const soil = new THREE.Mesh(new THREE.CylinderGeometry(0.076, 0.076, 0.014, 24), makeMaterial("__soil"));
    soil.position.y = 0.110;
    for (const mesh of [pot, soil]) {
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      mesh.userData = this.inheritLocalizedData({ ...data }, data);
      group.add(mesh);
    }
    const leafGeo = leafGeometry();
    const leafMats = [makeMaterial("__leafDeep"), makeMaterial("__leafSage"), makeMaterial("__leafSilver")];
    const random = seededRandom(43);
    for (let index = 0; index < 22; index += 1) {
      const leaf = new THREE.Mesh(leafGeo, leafMats[index % leafMats.length]);
      const ring = index < 11 ? 0 : 1;
      const azimuth = (index % 11) / 11 * Math.PI * 2 + ring * 0.28 + random() * 0.2;
      const tilt = ring === 0 ? 0.42 + random() * 0.2 : 0.78 + random() * 0.24;
      const reach = ring === 0 ? 0.028 : 0.048;
      leaf.position.set(Math.sin(azimuth) * reach, 0.112 + (ring === 0 ? 0.018 : 0.004), Math.cos(azimuth) * reach);
      leaf.rotation.set(tilt, azimuth, (random() - 0.5) * 0.3, "YXZ");
      const length = ring === 0 ? 0.095 + random() * 0.03 : 0.12 + random() * 0.035;
      const width = 0.026 + random() * 0.008;
      leaf.scale.set(width, length, width);
      leaf.castShadow = true;
      leaf.receiveShadow = true;
      leaf.userData = this.inheritLocalizedData({ ...data }, data);
      group.add(leaf);
    }
    return group;
  }

  // -- interaction (unchanged semantics) ------------------------------------

  startAssetDrag(event) {
    if (!this.preview || event.button !== 0) return;
    // Walk all ray hits (near→far) and grab the first *draggable* object:
    // in top view the ray hits a ceiling panel before the furniture beneath it.
    const hits = this.raycastHits(event);
    let target = null;
    for (const hit of hits) {
      const userData = hit.object?.userData || {};
      const root = this.assetRoots.get(userData.id);
      if (root && this.moveables.some((item) => item.id === userData.id)) { target = { id: userData.id, root }; break; }
      if (MOVABLE_CATEGORIES.has(userData.category)) {
        const legacyRoot = this.assetRoots.get(userData.id);
        if (legacyRoot) { target = { id: userData.id, root: legacyRoot }; break; }
      }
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

  setCeilingsVisible(value) {
    if (this.ceilingGroup) this.ceilingGroup.visible = value;
    if (this.fixturesGroup) this.fixturesGroup.visible = value;
  }

  setSystemFocus(system) {
    // Pipe focus: the selected system is fully lit (including wall points); other pipes and components are dimmed.
    this.systemFocus = system || null;
    const focus = this.systemFocus;
    this.mepGroup?.traverse((child) => {
      if (!child.material) return;
      const materials = Array.isArray(child.material) ? child.material : [child.material];
      const routeSystem = child.userData?.system;
      for (const mat of materials) {
        if (mat.userData._focusBase === undefined) {
          mat.userData._focusBase = {
            opacity: mat.opacity, transparent: mat.transparent,
            depthWrite: mat.depthWrite, emissive: mat.emissive?.getHex?.() ?? null,
            emissiveIntensity: mat.emissiveIntensity,
          };
        }
        const base = mat.userData._focusBase;
        if (!focus) {
          mat.transparent = base.transparent;
          mat.opacity = base.opacity;
          mat.depthWrite = base.depthWrite;
          if (base.emissive !== null) {
            mat.emissive?.setHex(base.emissive);
            if (mat.emissiveIntensity !== undefined) mat.emissiveIntensity = base.emissiveIntensity;
          }
        } else if (routeSystem === focus) {
          mat.transparent = false;
          mat.opacity = 1;
          mat.depthWrite = true;
          mat.emissive?.setHex(SYSTEM_COLORS[routeSystem] ?? 0xffffff);
          if (mat.emissiveIntensity !== undefined) mat.emissiveIntensity = 0.85;
        } else {
          mat.transparent = true;
          mat.opacity = 0.06;
          mat.depthWrite = false;
          mat.emissive?.setHex(0x000000);
        }
      }
    });
    this.applyFocusFade(focus);
  }

  applyFocusFade(system) {
    const groups = [
      this.roomsGroup, this.floorGroup, this.wallsGroup, this.furnitureGroup,
      this.stairsGroup, this.openingsGroup, this.ceilingGroup, this.fixturesGroup,
    ];
    for (const group of groups) {
      if (!group) continue;
      group.traverse((child) => {
        if (!child.material) return;
        // Wall points of the focused system stay unchanged and are not dimmed.
        if (system && child.userData?.system === system) return;
        const materials = Array.isArray(child.material) ? child.material : [child.material];
        for (const mat of materials) {
          if (mat.userData._focusBase === undefined) {
            mat.userData._focusBase = {
              opacity: mat.opacity, transparent: mat.transparent, depthWrite: mat.depthWrite,
            };
          }
          const base = mat.userData._focusBase;
          mat.transparent = true;
          mat.opacity = system ? 0.10 : base.opacity;
          mat.depthWrite = system ? false : base.depthWrite;
        }
      });
    }
  }

  setSnapToWall(value) {
    this.snapToWall = Boolean(value);
  }

  snapAgainstNearestWall(root) {
    // Furniture back snaps to the nearest wall: snap radius 450 mm, normal offset half the item depth + 2 mm gap.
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
    // Furniture front (local -z) faces into the room = inward normal direction.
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

  // -- fixtures, decor, openings -------------------------------------------

  addFixtures(preview) {
    // Outlet plates / distribution panels plus sink & basin fittings. Toilet
    // bodies now live in addCatalogAsset, so they are not duplicated here.
    const plateMat = makeMaterial("__porcelain", { roughness: 0.4 });
    const panelMat = makeMaterial("__panel");
    const porcelain = makeMaterial("__porcelain");
    const steel = makeMaterial("__brass", { roughness: 0.3 });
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
      plate.userData = this.localizeData({ id: `plate_${point.id}`, label: point.label, category: "wallPoint", elevation_mm: point.elevation_mm, kind, system: point.system });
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
        mesh.userData = this.localizeData(
          { id: `fixture_${asset.id}`, label: "", category: "plumbingFixture", host_asset: asset.label },
          { label: typeof label === "function" ? label : () => label },
        );
        parts.push(mesh); this.selectables.push(mesh);
      };
      if (String(asset.catalog_id || "").startsWith("kitchen_base")) {
        const basin = new THREE.Mesh(roundedBoxGeometry(w * .42, .02, d * .55, .01, 2), makeMaterial("__darkBronze", { metalness: 0.75, roughness: 0.36 }));
        basin.position.set(x, h + 0.002, z - d * .1);
        basin.userData = this.localizeData(
          { id: `fixture_${asset.id}`, label: "", category: "plumbingFixture", host_asset: asset.label },
          { label: () => t("workbench.wb.label.sink") },
        );
        parts.push(basin); this.selectables.push(basin);
        push(new THREE.CylinderGeometry(.016, .018, .26, 16), steel, x + w * .26, h + .13, z + d * .30, () => t("workbench.wb.label.faucetColumn"));
        const spout = new THREE.Mesh(new THREE.CylinderGeometry(.013, .013, .20, 16), steel);
        spout.rotation.z = Math.PI / 2;
        spout.position.set(x + w * .26 - .09, h + .25, z + d * .30);
        spout.castShadow = true;
        spout.userData = this.localizeData(
          { id: `fixture_${asset.id}`, label: "", category: "plumbingFixture", host_asset: asset.label },
          { label: () => t("workbench.wb.label.faucetSpout") },
        );
        parts.push(spout); this.selectables.push(spout);
      } else if (String(asset.catalog_id || "").startsWith("bath_vanity")) {
        const bowl = new THREE.Mesh(new THREE.CylinderGeometry(w * .24, w * .19, .12, 32), porcelain);
        bowl.position.set(x, h + .06, z);
        bowl.castShadow = true;
        bowl.userData = this.localizeData(
          { id: `fixture_${asset.id}`, label: "", category: "plumbingFixture", host_asset: asset.label },
          { label: () => t("workbench.wb.label.vesselBasin") },
        );
        parts.push(bowl); this.selectables.push(bowl);
        push(new THREE.CylinderGeometry(.014, .014, .20, 16), steel, x, h + .17, z - d * .30, () => t("workbench.wb.label.basinFaucet"));
      }
      if (!parts.length) return;
      const root = new THREE.Group();
      root.name = "Plumbing fixtures";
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

  buildOliveTree(seed) {
    const random = seededRandom(seed);
    const group = new THREE.Group();
    group.name = "Olive tree";
    const potMat = makeMaterial("__planter");
    const soilMat = makeMaterial("__soil");
    const barkMat = makeMaterial("__bark");
    const leafMats = [makeMaterial("__leafDeep"), makeMaterial("__leafSage"), makeMaterial("__leafSilver")];
    const addMesh = (mesh) => {
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      group.add(mesh);
      return mesh;
    };
    const potH = 0.44;
    const pot = new THREE.Mesh(new THREE.CylinderGeometry(0.17, 0.125, potH, 36), potMat);
    pot.position.y = potH / 2; addMesh(pot);
    const rim = new THREE.Mesh(new THREE.CylinderGeometry(0.176, 0.176, 0.028, 36), potMat);
    rim.position.y = potH; addMesh(rim);
    const soil = new THREE.Mesh(new THREE.CylinderGeometry(0.156, 0.156, 0.016, 32), soilMat);
    soil.position.y = potH + 0.004; addMesh(soil);
    const trunkNodes = [
      new THREE.Vector3(0, potH, 0),
      new THREE.Vector3(0.028, potH + 0.26, -0.015),
      new THREE.Vector3(-0.022, potH + 0.52, 0.025),
      new THREE.Vector3(0.018, potH + 0.78, -0.01),
    ];
    const radii = [0.030, 0.025, 0.019, 0.012];
    for (let index = 0; index < trunkNodes.length - 1; index += 1) {
      addMesh(strutMesh(trunkNodes[index], trunkNodes[index + 1], radii[index], radii[index + 1], barkMat, 16));
    }
    const canopyOrigin = trunkNodes[trunkNodes.length - 1];
    const branchSpecs = [
      [-0.34, 0.30, 0.06, 0.36, 0.34], [0.30, 0.38, -0.08, 0.38, 0.36],
      [-0.10, 0.52, -0.24, 0.40, 0.30], [0.16, 0.56, 0.22, 0.42, 0.30],
      [-0.30, 0.62, -0.05, 0.34, 0.24], [0.34, 0.68, 0.08, 0.36, 0.22],
      [0.02, 0.74, -0.02, 0.32, 0.20], [-0.18, 0.44, 0.22, 0.34, 0.26],
    ];
    const leafGeo = leafGeometry();
    branchSpecs.forEach(([dx, dy, dz, reach, lift], branchIndex) => {
      const start = new THREE.Vector3(
        canopyOrigin.x + (random() - 0.5) * 0.06,
        canopyOrigin.y - (0.02 + random() * 0.32),
        canopyOrigin.z + (random() - 0.5) * 0.06,
      );
      const middle = new THREE.Vector3(
        start.x + dx * reach * 0.55,
        start.y + (dy * 0.62 + 0.10) * lift * 1.25,
        start.z + dz * reach * 0.55,
      );
      const end = new THREE.Vector3(
        start.x + dx * reach,
        start.y + dy * lift * 1.55,
        start.z + dz * reach,
      );
      addMesh(strutMesh(start, middle, 0.013, 0.008, barkMat, 10));
      addMesh(strutMesh(middle, end, 0.008, 0.003, barkMat, 10));
      for (let leafIndex = 0; leafIndex < 15; leafIndex += 1) {
        const t = 0.30 + random() * 0.74;
        const anchor = t <= 0.55 ? start.clone().lerp(middle, t / 0.55) : middle.clone().lerp(end, (t - 0.55) / 0.45);
        const jitter = new THREE.Vector3((random() - 0.5) * 0.10, (random() - 0.5) * 0.09, (random() - 0.5) * 0.10);
        const leaf = new THREE.Mesh(leafGeo, leafMats[(branchIndex + leafIndex) % 3]);
        leaf.position.copy(anchor).add(jitter);
        const yaw = Math.atan2(dx, dz) + (random() - 0.5) * 3.0;
        const pitch = -0.35 + random() * 1.2;
        const roll = -0.75 + random() * 1.5;
        leaf.rotation.set(pitch, yaw, roll, "YXZ");
        const length = 0.10 + random() * 0.055;
        const leafWidth = 0.032 + random() * 0.016;
        leaf.scale.set(leafWidth, length, leafWidth);
        leaf.castShadow = true;
        group.add(leaf);
      }
    });
    return group;
  }

  addDecorations(preview) {
    let plantBudget = 3;
    (preview.render.assets || []).forEach((asset) => {
      if (asset.provenance === "catalog_placeholder" && (asset.confidence ?? 0) < .55) return;
      if (!["sofa", "table"].includes(asset.category)) return;
      const x = asset.position.x_mm / 1000, z = asset.position.y_mm / 1000;
      const angle = THREE.MathUtils.degToRad(asset.rotation_deg || 0);
      const width = asset.width_mm / 1000, depth = asset.depth_mm / 1000;
      const isSofa = asset.category === "sofa";
      const catalogId = String(asset.catalog_id || "");
      const isCoffee = catalogId.includes("coffee");
      const isDining = catalogId.includes("dining") && !isCoffee;
      // Rugs belong under sofas (living) and dining tables only. A coffee table
      // already sits on the sofa's rug; giving it a second living rug stacked
      // two coplanar rugs over ~90% of the same area and caused z-fighting.
      const wantsRug = isSofa || (asset.category === "table" && isDining && !isCoffee);
      if (wantsRug) {
        const [rugW, rugD] = isDining
          ? [Math.max(1.7, width * 1.35), Math.max(1.7, depth * 2.3)]
          : [Math.max(1.9, width * 1.28), Math.max(1.4, depth * 1.9)];
        const [ox, oz] = isDining ? [0, 0] : this.rotatePlan(0, -depth * .62, angle);
        const [swapW, swapD] = Math.abs(Math.sin(angle)) < .7 ? [rugW, rugD] : [rugD, rugW];
        const border = new THREE.Mesh(roundedBoxGeometry(swapW, 0.024, swapD, 0.012, 2), makeMaterial(isDining ? "__rugBorderDining" : "__rugBorder"));
        border.name = "Rug · border";
        border.position.set(x + ox, 0.012, z + oz);
        border.receiveShadow = true;
        border.castShadow = false;
        border.userData = this.localizeData({
          id: `rug_${asset.id}`, label: "", category: "softFurnishing", size: `${swapW.toFixed(1)} × ${swapD.toFixed(1)} m`, material: "",
        }, {
          label: () => t("workbench.wb.label.rug"),
          material: () => t(isDining ? "workbench.wb.material.taupeWool" : "workbench.wb.material.oatWool"),
        });
        const field = new THREE.Mesh(roundedBoxGeometry(swapW - 0.14, 0.014, swapD - 0.14, 0.008, 2), makeMaterial(isDining ? "__rugFieldDining" : "__rugField"));
        field.name = "Rug · pile";
        field.position.set(x + ox, 0.027, z + oz);
        field.receiveShadow = true;
        field.castShadow = false;
        field.userData = border.userData;
        this.furnitureGroup.add(border, field);
        this.selectables.push(field);
      }
      if (plantBudget > 0 && isSofa) {
        this.addSideTableVignette(asset, angle, x, z, width, depth);
        plantBudget -= 1;
      }
    });
  }

  addSideTableVignette(asset, angle, x, z, width, depth) {
    // v0.4.0 soft-furnishing vignette: oak side table + haworthia pot beside
    // each sofa. Both start as procedural geometry and are swapped in place
    // by the CC0 scans; a failed table or plant simply keeps its fallback.
    const tableBinding = MODEL_LIBRARY["decor:side_table"];
    const plantBinding = MODEL_LIBRARY["decor:potted_plant"];
    const [tx, tz] = this.rotatePlan(width / 2 + 0.42, depth / 2 - 0.02, angle);
    const tableX = x + tx;
    const tableZ = z + tz;
    if (tableBinding) {
      const tableRoot = new THREE.Group();
      tableRoot.name = "Oak side table";
      tableRoot.position.set(tableX, 0, tableZ);
      tableRoot.rotation.y = angle - THREE.MathUtils.degToRad(8);
      const tableData = this.localizeData({
        id: `decor_side_table_${asset.id}`, label: "", category: "softFurnishing", material: "", size: "550 × 450 × 551 mm",
      }, {
        label: () => t("workbench.wb.label.oakSideTable"),
        material: () => t("workbench.wb.material.oak"),
      });
      const tablePlaceholder = this.buildSideTableFallback(tableData);
      tableRoot.add(tablePlaceholder);
      tablePlaceholder.traverse((child) => { if (child.isMesh) this.selectables.push(child); });
      tableRoot.userData = tableData;
      this.furnitureGroup.add(tableRoot);
      this.modelRequests.push({ kind: "decor", root: tableRoot, data: tableData, asset: null, binding: tableBinding, anchor: "bottom", yOffset: tableBinding.y_offset_m ?? 0 });
    }
    if (plantBinding) {
      const [px, pz] = this.rotatePlan(0.035, -0.03, angle);
      const plantRoot = new THREE.Group();
      plantRoot.name = "Succulent planter";
      plantRoot.position.set(tableX + px, SIDE_TABLE_TOP_M, tableZ + pz);
      plantRoot.rotation.y = angle + THREE.MathUtils.degToRad(28);
      const plantData = this.localizeData({
        id: `plant_${asset.id}`, label: "", category: "softFurnishing", material: "", height_m: "0.34",
      }, {
        label: () => t("workbench.wb.label.succulentPlanterSet"),
        material: () => t("workbench.wb.material.succulentCeramicPot"),
      });
      const plantPlaceholder = this.buildPottedPlantFallback(plantData);
      plantRoot.add(plantPlaceholder);
      plantPlaceholder.traverse((child) => { if (child.isMesh) this.selectables.push(child); });
      plantRoot.userData = plantData;
      this.furnitureGroup.add(plantRoot);
      this.modelRequests.push({ kind: "decor", root: plantRoot, data: plantData, asset: null, binding: plantBinding, anchor: "bottom", yOffset: plantBinding.y_offset_m ?? 0 });
    }
  }

  curtainInsideDistance(opening) {
    // Hang the assembly beyond the inner wall face: half wall thickness plus
    // pleat amplitude 52 mm + 20 mm air gap (240 mm wall -> 192 mm from the
    // wall centreline). Deriving it from the host wall keeps 120 mm partitions
    // from pushing the pleats through the wall as well.
    const walls = this.preview?.construction?.walls || [];
    const host = walls.find((wall) => wall.id === opening.host_wall_id) || null;
    const wallWidthMm = Number(host?.width_mm || host?.thickness_mm || 240);
    return wallWidthMm / 2000 + 0.072;
  }

  curtainSideLimits(opening) {
    // Free lateral run (metres) from the window centre to the nearest adjacent
    // opening or wall corner on each side, measured along the window's local X.
    const walls = this.preview?.construction?.walls || [];
    const openings = this.preview?.construction?.openings || [];
    const host = walls.find((wall) => wall.id === opening.host_wall_id) || null;
    const px = opening.position.x_mm, py = opening.position.y_mm;
    const angle = THREE.MathUtils.degToRad(opening.rotation_deg || 0);
    const [tx, tz] = this.rotatePlan(1, 0, angle);
    const project = (wx, wz) => (wx - px) * tx + (wz - py) * tz;
    let left = Infinity, right = Infinity;
    if (host) {
      const a = project(host.start.x_mm, host.start.y_mm);
      const b = project(host.end.x_mm, host.end.y_mm);
      const low = Math.min(a, b), high = Math.max(a, b);
      if (low < 0) left = Math.min(left, -low);
      if (high > 0) right = Math.min(right, high);
    }
    const halfOwn = opening.width_mm / 2;
    for (const other of openings) {
      if (!other || other.id === opening.id) continue;
      if (!host || other.host_wall_id !== host.id) continue;
      const ox = other.position.x_mm, oy = other.position.y_mm;
      const otherAngle = THREE.MathUtils.degToRad(other.rotation_deg || 0);
      const [otx, otz] = this.rotatePlan(1, 0, otherAngle);
      const halfOther = other.width_mm / 2;
      const e1 = project(ox + otx * halfOther, oy + otz * halfOther);
      const e2 = project(ox - otx * halfOther, oy - otz * halfOther);
      const oLow = Math.min(e1, e2), oHigh = Math.max(e1, e2);
      if (oHigh <= -halfOwn) left = Math.min(left, -oHigh);
      else if (oLow >= halfOwn) right = Math.min(right, oLow);
    }
    return { left: left / 1000, right: right / 1000 };
  }

  curtainLayout(opening) {
    // Curtain assembly in window-local metres. Each side is clipped to the free
    // lateral run (minus a 20 mm gap): the rod shortens, the finial shrinks if
    // needed, and the pleated stack slides inward along the rod (keeping its
    // fullness) so no part intrudes into an adjacent door/window or wall corner.
    const width = Math.min(3.2, opening.width_mm / 1000);
    const half = width / 2;
    const limits = this.curtainSideLimits(opening);
    const clearance = 0.02;
    const sides = {};
    for (const sign of [-1, 1]) {
      const limit = sign < 0 ? limits.left : limits.right;
      const cap = Number.isFinite(limit) ? Math.max(0, limit - clearance) : Infinity;
      const panelHalfDesired = width * 0.27 / 2;
      const panelCenterDesired = half + 0.02;
      let finialRadius, rodHalf, panelHalf, panelCenter;
      if (Number.isFinite(cap)) {
        finialRadius = Math.min(0.026, Math.max(0, cap - half));
        rodHalf = Math.min(half + 0.22, Math.max(0, cap - finialRadius));
        panelHalf = Math.min(panelHalfDesired, Math.max(0, cap));
        panelCenter = Math.min(panelCenterDesired, Math.max(0, cap - panelHalf));
      } else {
        finialRadius = 0.026;
        rodHalf = half + 0.22;
        panelHalf = panelHalfDesired;
        panelCenter = panelCenterDesired;
      }
      sides[sign] = { cap, finialRadius, rodHalf, panelHalf, panelCenter };
    }
    const symmetricCap = Math.min(sides[-1].cap, sides[1].cap);
    const sheerWidth = Number.isFinite(symmetricCap)
      ? Math.min(width * 0.92, 2 * symmetricCap)
      : width * 0.92;
    return { width, half, sides, sheerWidth };
  }

  insideOffset(opening, distance = null) {
    const angle = THREE.MathUtils.degToRad(opening.rotation_deg || 0);
    // Openings are authored with local X along the wall and local Z across it.
    // The inward offset must therefore probe the wall NORMAL (local ±Z), not
    // the tangent: probing ±X landed the rod and panels on the wall centreline.
    // Candidates are world-space normals; the return below converts the chosen
    // one back to the opening's local frame -> (localDx, localDz) = (0, ±distance).
    const offset = distance ?? this.curtainInsideDistance(opening);
    const candidates = [this.rotatePlan(0, 1, angle), this.rotatePlan(0, -1, angle)];
    const x = opening.position.x_mm / 1000, z = opening.position.y_mm / 1000;
    for (const [nx, nz] of candidates) {
      const probeX = x + nx * 0.35, probeZ = z + nz * 0.35;
      if (this.roomPolygons.some((polygon) => pointInPolygon(probeX, probeZ, polygon))) {
        return this.rotatePlan(nx * offset, nz * offset, -angle);
      }
    }
    return this.rotatePlan(candidates[0][0] * offset, candidates[0][1] * offset, -angle);
  }

  addCurtains(opening) {
    const rodMaterial = makeMaterial("__bronze");
    const linen = makeMaterial("__curtain");
    const sheer = makeMaterial("__sheer");
    const x = opening.position.x_mm / 1000, z = opening.position.y_mm / 1000;
    const layout = this.curtainLayout(opening);
    const width = layout.width;
    const leftSide = layout.sides[-1], rightSide = layout.sides[1];
    const top = (opening.sill_height_mm ?? 900) / 1000 + (opening.height_mm ?? 1420) / 1000;
    const [localDx, localDz] = this.insideOffset(opening);
    const inward = localDz < 0 ? -1 : 1;
    const root = new THREE.Group();
    root.name = "Curtains";
    root.position.set(x, 0, z);
    root.rotation.y = THREE.MathUtils.degToRad(opening.rotation_deg || 0);
    const rodY = top + 0.085;
    // The rod may be asymmetric when only one side is tight against a door/corner.
    const rodLength = Math.max(0.02, leftSide.rodHalf + rightSide.rodHalf);
    const rodCenterX = (rightSide.rodHalf - leftSide.rodHalf) / 2;
    const rod = new THREE.Mesh(new THREE.CylinderGeometry(.014, .014, rodLength, 16), rodMaterial);
    rod.rotation.z = Math.PI / 2;
    rod.position.set(localDx + rodCenterX, rodY, localDz);
    rod.castShadow = true;
    root.add(rod);
    for (const [sign, side] of [[-1, leftSide], [1, rightSide]]) {
      if (side.finialRadius <= 0.0005) continue;
      const finial = new THREE.Mesh(new THREE.SphereGeometry(side.finialRadius, 16, 12), rodMaterial);
      finial.position.set(localDx + sign * side.rodHalf, rodY, localDz);
      root.add(finial);
    }
    const data = this.localizeData(
      { id: `curtain_${opening.id}`, label: "", category: "softFurnishing", width_m: width.toFixed(2) },
      { label: () => t("workbench.wb.label.linenCurtain") },
    );
    const panelTop = rodY - 0.015, panelBottom = 0.025;
    const panelHeight = panelTop - panelBottom;
    for (const [sign, side] of [[-1, leftSide], [1, rightSide]]) {
      const panelWidth = side.panelHalf * 2;
      if (panelWidth <= 0.001) continue;
      const geometry = pleatedPanelGeometry(panelWidth, panelHeight, 6, 0.052, 34);
      const panel = new THREE.Mesh(geometry, linen);
      panel.name = "Linen curtain panel";
      panel.position.set(localDx + sign * side.panelCenter, panelBottom, localDz);
      panel.castShadow = true;
      panel.receiveShadow = true;
      panel.userData = data;
      root.add(panel);
      this.selectables.push(panel);
    }
    const sheerGeometry = pleatedPanelGeometry(Math.max(0.02, layout.sheerWidth), panelHeight - 0.04, 11, 0.018, 44);
    const sheerPanel = new THREE.Mesh(sheerGeometry, sheer);
    sheerPanel.name = "Linen sheer curtain";
    // Offset the sheer further into the room whichever local Z sign is inward;
    // a fixed +35 mm pushed the bed sheer (inward = -Z) back into the wall.
    sheerPanel.position.set(localDx, panelBottom + 0.02, localDz + inward * 0.035);
    sheerPanel.userData = data;
    root.add(sheerPanel);
    rod.userData = data;
    this.openingsGroup.add(root);
  }

  addOpening(opening) {
    const x = opening.position.x_mm / 1000;
    const z = opening.position.y_mm / 1000;
    const width = Math.min(3.2, opening.width_mm / 1000);
    const root = new THREE.Group();
    const data = this.localizeData({
      id: opening.id, label: "", category: opening.is_entry ? "entryDoor" : "openings", width_mm: opening.width_mm, height_mm: opening.height_mm, sill_height_mm: opening.sill_height_mm ?? "-", host_wall: opening.host_wall_id || "-", host_wall_angle: `${opening.rotation_deg || 0}°`, validation: opening.validation_status || "pass", validation_issues: "", source_entity_ids: (opening.source_entity_ids || []).join(", ") || "-", plan_x: x, plan_z: z,
    }, {
      label: () => t(opening.is_entry ? "workbench.wb.label.entrySecurityDoor" : opening.kind === "door" ? "workbench.wb.label.doorFrameAndLeaf" : "workbench.wb.label.windowFrameAndGlass"),
      validation_issues: () => (opening.validation_issues || []).join(t("workbench.wb.list.semicolon")) || "-",
    });
    root.position.set(x, 0, z);
    root.rotation.y = THREE.MathUtils.degToRad(opening.rotation_deg || 0);
    const wood = opening.is_entry ? makeMaterial("__entryWood") : makeMaterial("mat_walnut");
    const metal = makeMaterial("__bronze");
    const glass = new THREE.MeshPhysicalMaterial({ color: 0xdfe8e4, roughness: 0.06, metalness: 0, transmission: 0.92, transparent: true, opacity: 0.34, ior: 1.45, thickness: 0.012, side: THREE.DoubleSide, depthWrite: false });
    const add = (name, dimensions, position, material) => {
      const mesh = new THREE.Mesh(roundedBoxGeometry(dimensions[0], dimensions[1], dimensions[2], Math.min(0.008, ...dimensions.map((v) => v / 2 - 1e-4)), 2), material);
      mesh.name = name; mesh.position.set(...position); mesh.castShadow = true; mesh.receiveShadow = true; mesh.userData = data;
      root.add(mesh); this.selectables.push(mesh); return mesh;
    };
    if (opening.kind === "door") {
      const frameHeight = opening.height_mm / 1000;
      add("Door casing · left", [.07, frameHeight, .12], [-width / 2, frameHeight / 2, 0], wood);
      add("Door casing · right", [.07, frameHeight, .12], [width / 2, frameHeight / 2, 0], wood);
      add("Door casing · head", [width + .14, .07, .12], [0, frameHeight, 0], wood);
      const leaf = add("Door leaf (open)", [Math.max(.45, width - .10), 2.04, .045], [-width * .17, 1.02, -width * .20], wood);
      leaf.rotation.y = THREE.MathUtils.degToRad(-28);
      if (opening.is_entry) {
        add("Smart lock", [.045, .28, .07], [width * .28, 1.05, -.09], metal);
        add("Entry threshold", [width + .08, .035, .18], [0, .018, 0], metal);
      }
    } else {
      const sill = (opening.sill_height_mm ?? 900) / 1000, height = opening.height_mm / 1000, center = sill + height / 2;
      const glassMesh = add("Window glass", [width - .10, height - .10, .025], [0, center, 0], glass);
      glassMesh.castShadow = false;
      add("Window frame · left", [.055, height, .10], [-width / 2, center, 0], wood);
      add("Window frame · right", [.055, height, .10], [width / 2, center, 0], wood);
      add("Window frame · head", [width, .055, .10], [0, sill + height, 0], wood);
      add("Window sill", [width + .10, .06, .18], [0, sill, 0], wood);
      add("Window mullion", [.045, height - .06, .10], [0, center, 0], wood);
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
    const material = makeMaterial("__stoneStair");
    const metal = makeMaterial("__bronze");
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
    root.userData = this.localizeData({
      id: stair.id, label: "", category: "stairs", steps: steps * 2, floor_height_mm: stair.floor_height_mm, provenance: "",
    }, {
      label: () => t("workbench.wb.label.doubleFlightStair"),
      provenance: () => t(stair.provenance === "source_drawing" ? "workbench.wb.provenance.stairSourceDrawing" : "workbench.wb.provenance.ruleSuggestion"),
    });
    root.traverse((object) => { if (object.isMesh) { object.castShadow = true; object.receiveShadow = true; object.userData = root.userData; } });
    this.stairsGroup.add(root);
    this.selectables.push(...root.children.filter((object) => object.isMesh));
  }

  addCeiling(zone) {
    const material = makeMaterial("__ceiling", { roughness: 0.92 });
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(zone.width_mm / 1000, zone.drop_mm / 1000, zone.depth_mm / 1000), material);
    mesh.position.set(zone.center.x_mm / 1000, (zone.elevation_mm - zone.drop_mm / 2) / 1000, zone.center.y_mm / 1000);
    mesh.rotation.y = THREE.MathUtils.degToRad(zone.rotation_deg || 0);
    mesh.name = zone.label;
    mesh.receiveShadow = true;
    mesh.userData = this.localizeData({ id: zone.id, label: zone.label, category: "ceiling", elevation_mm: zone.elevation_mm, drop_mm: zone.drop_mm });
    this.ceilingGroup.add(mesh); this.selectables.push(mesh);
  }

  addLightFixture(fixture) {
    const enabledColor = fixture.group === "accent" ? 0xffb36b : 0xffd9a6;
    const lensMaterial = makeMaterial("__fixtureLens", { emissive: enabledColor, emissiveIntensity: 2.2 });
    const radius = fixture.kind === "pendant" ? 0.085 : 0.052;
    const x = fixture.position.x_mm / 1000;
    const z = fixture.position.y_mm / 1000;
    const elevation = fixture.elevation_mm / 1000;
    const lens = new THREE.Mesh(new THREE.CylinderGeometry(radius, radius, 0.028, 28), lensMaterial);
    lens.position.set(x, elevation, z);
    lens.name = fixture.label;
    lens.userData = this.localizeData({
      id: fixture.id, label: fixture.label, category: "lighting", group: "", kind: fixture.kind, power_w: fixture.power_w,
    }, {
      group: () => t(fixture.group === "accent" ? "workbench.wb.lightGroup.accent" : "workbench.wb.lightGroup.general"),
    });
    const trim = new THREE.Mesh(new THREE.CylinderGeometry(radius + 0.028, radius + 0.03, 0.018, 28), makeMaterial("__bronze"));
    trim.position.copy(lens.position); trim.position.y += 0.022;
    trim.name = `${fixture.label} · trim`;
    trim.userData = lens.userData;
    const light = new THREE.PointLight(enabledColor, fixture.power_w * 1.9, 8.5, 1.8);
    light.position.copy(lens.position); light.position.y -= .12; light.castShadow = false;
    light.userData.baseIntensity = Math.max(8, fixture.power_w * 1.9);
    light.intensity = light.userData.baseIntensity;
    lens.userData.baseEmissive = 2.2;
    lens.material.emissiveIntensity = 2.2;
    this.fixtureLights = this.fixtureLights || [];
    const entry = { light, lens, group: fixture.group, modelMaterials: [] };
    this.fixtureLights.push(entry);
    const binding = fixture.kind === "pendant" ? MODEL_LIBRARY["fixture:pendant"] : null;
    if (binding) {
      // Keep the procedural lens + trim as a placeholder inside a local root;
      // the GLTF pendant replaces them and hangs from the ceiling underside.
      const root = new THREE.Group();
      root.name = `${fixture.label} · pendant`;
      root.position.set(x, 0, z);
      lens.position.set(0, elevation, 0);
      trim.position.set(0, elevation + 0.022, 0);
      root.add(lens, trim);
      root.userData = lens.userData;
      this.fixturesGroup.add(root, light);
      this.selectables.push(lens);
      this.modelRequests.push({
        kind: "fixture",
        root,
        data: lens.userData,
        asset: null,
        binding,
        anchor: "top",
        topY: this.ceilingUndersideAt(x, z),
        yOffset: 0,
        fixtureEntry: entry,
      });
    } else {
      this.fixturesGroup.add(lens, trim, light); this.selectables.push(lens);
    }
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
    mesh.userData = this.localizeData({
      id: route.id, label: route.label, category: "mepRoute", system: route.system, route_kind: route.route_kind, circuit_id: route.circuit_id || "-", knowledge_refs: "", provenance: "", confidence: `${Math.round(route.confidence * 100)}%`, diameter_mm: route.diameter_mm || "-", slope: route.slope ?? "-",
    }, {
      knowledge_refs: () => (route.knowledge_refs || []).join(t("workbench.wb.list.enumeration")) || "-",
      provenance: () => t(route.provenance === "source_drawing" ? "workbench.wb.provenance.routeSourceDrawing" : "workbench.wb.provenance.ruleSuggestion"),
    });
    this.mepGroup.add(mesh);
    this.selectables.push(mesh);
  }

  // -- presentation: walls, ceilings, studio ground --------------------------

  setWallsTransparent(value) {
    // "Cutaway / translucent walls" toggle. true = presentation cutaway: interior views keep
    // solid walls and hide only blocking foreground walls; exterior views show
    // a translucent architectural model. false = every wall fully solid.
    this.transparentWalls = Boolean(value);
    this.refreshPresentation();
  }

  setMepVisible(value) {
    this.mepVisible = value;
    if (this.mepGroup) this.mepGroup.visible = value;
  }

  setFloorSlabVisible(value) {
    this.floorSlabVisible = value;
    if (this.floorGroup) this.floorGroup.visible = value;
  }

  cameraInsideRoom() {
    if (!this.preview) return false;
    const width = this.preview.width_mm / 1000, depth = this.preview.height_mm / 1000;
    const wallHeight = this.preview.render.wall_height_mm / 1000;
    const { x, y, z } = this.camera.position;
    return x > -0.25 && x < width + 0.25 && z > -0.25 && z < depth + 0.25 && y > 0.15 && y < wallHeight - 0.03;
  }

  refreshPresentation() {
    if (!this.preview || !this.wallsGroup) return;
    const inside = this.cameraInsideRoom();
    const cutaway = this.transparentWalls;
    const solidTop = this.viewMode === "top";
    const ghost = !inside && cutaway && !solidTop;
    this.setCeilingsVisible(inside);
    for (const wall of this.wallsGroup.children) {
      if (!wall.material) continue;
      wall.visible = true;
      wall.material.transparent = ghost;
      wall.material.opacity = ghost ? 0.16 : 1;
      wall.material.depthWrite = !ghost;
      wall.material.needsUpdate = true;
    }
    for (const opening of this.openingsGroup.children) opening.visible = true;
    if (inside && cutaway) {
      this.applyWallCutaway(
        { x: this.camera.position.x, z: this.camera.position.z },
        { x: this.controls.target.x, z: this.controls.target.z },
      );
    }
    if (this.studioGround) this.studioGround.visible = true;
    if (this.grid) this.grid.visible = false;
    if (this.axes) this.axes.visible = false;
  }

  restoreWalls() {
    this.wallsGroup?.children.forEach((wall) => { wall.visible = true; });
    this.openingsGroup?.children.forEach((opening) => { opening.visible = true; });
  }

  applyWallCutaway(camera, target) {
    this.wallsGroup?.children.forEach((wall) => {
      if (wall.userData.start_x === undefined) return;
      const start = { x: wall.userData.start_x, z: wall.userData.start_z };
      const end = { x: wall.userData.end_x, z: wall.userData.end_z };
      const blocks = pointSegmentDistance(camera, start, end) < 1.35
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

  focusPoint(xMm, yMm, { distance = 3.4 } = {}) {
    // Keep the current viewing direction and move the orbit target onto the
    // finding: the user keeps their mental camera pose, just closer.
    if (!this.preview) return;
    const target = new THREE.Vector3(xMm / 1000, 0.55, yMm / 1000);
    const offset = this.camera.position.clone().sub(this.controls.target);
    if (offset.lengthSq() < 1e-6) offset.set(-2.6, 2.4, -2.6);
    offset.setLength(Math.max(1.2, distance));
    this.viewMode = "focus";
    this.activeHorizontalFov = null;
    this.camera.up.set(0, 1, 0);
    this.camera.fov = 45;
    this.controls.target.copy(target);
    this.camera.position.copy(target).add(offset);
    const size = Math.max(this.preview.width_mm, this.preview.height_mm) / 1000;
    this.camera.near = 0.03;
    this.camera.far = size * 20;
    this.camera.updateProjectionMatrix();
    this.controls.update();
    this.refreshPresentation();
  }

  showReviewHeatmap(kind, grids) {
    this.clearReviewHeatmap();
    const sheets = (Array.isArray(grids) ? grids : [grids]).filter(
      (grid) => grid && Array.isArray(grid.values) && grid.values.length,
    );
    if (!sheets.length) return;
    const group = new THREE.Group();
    group.name = "review-heatmap";
    for (const grid of sheets) {
      const { x0, y0, step_mm: step, nx, ny, values } = grid;
      if (!nx || !ny) continue;
      const data = new Uint8Array(nx * ny * 4);
      for (let i = 0; i < ny; i++) {
        for (let j = 0; j < nx; j++) {
          const [r, g, b, a] = reviewHeatmapColor(kind, Number(values[i][j]) || 0);
          // DataTexture rows start at v=0, which the -90°-rotated plane maps to
          // the plan's +y side; grid rows run the other way.
          const index = ((ny - 1 - i) * nx + j) * 4;
          data[index] = r; data[index + 1] = g; data[index + 2] = b; data[index + 3] = a;
        }
      }
      const texture = new THREE.DataTexture(data, nx, ny, THREE.RGBAFormat);
      texture.colorSpace = THREE.SRGBColorSpace;
      texture.needsUpdate = true;
      const widthM = (nx * step) / 1000;
      const depthM = (ny * step) / 1000;
      const mesh = new THREE.Mesh(
        new THREE.PlaneGeometry(widthM, depthM),
        new THREE.MeshBasicMaterial({ map: texture, transparent: true, depthWrite: false, opacity: 0.85 }),
      );
      mesh.rotation.x = -Math.PI / 2;
      mesh.position.set(x0 / 1000 + widthM / 2, 0.012, y0 / 1000 + depthM / 2);
      mesh.renderOrder = 5;
      mesh.name = "review-heatmap";
      group.add(mesh);
    }
    this.root.add(group);
    this.reviewHeatmap = group;
  }

  clearReviewHeatmap() {
    if (this.reviewHeatmap) {
      this.reviewHeatmap.removeFromParent();
      this.reviewHeatmap = null;
    }
  }

  fitView() {
    if (!this.preview) return;
    const width = this.preview.width_mm / 1000;
    const depth = this.preview.height_mm / 1000;
    const size = Math.max(width, depth);
    this.viewMode = "fit";
    this.camera.up.set(0, 1, 0);
    this.activeHorizontalFov = null;
    this.camera.fov = 40;
    this.controls.target.set(width / 2, 0.85, depth / 2);
    this.camera.position.set(width * 0.5 - size * 0.78, size * 0.82, depth * 0.5 - size * 0.96);
    this.camera.near = 0.03;
    this.camera.far = size * 20;
    this.camera.updateProjectionMatrix();
    this.controls.update();
    this.refreshPresentation();
  }

  setCameraView(cameraId) {
    if (!this.preview || !cameraId) return false;
    const view = this.preview.render.camera_views?.find((item) => item.id === cameraId);
    if (!view) return false;
    this.viewMode = "camera";
    this.camera.up.set(0, 1, 0);
    this.camera.position.set(view.position.x_mm / 1000, view.position.y_mm / 1000, view.position.z_mm / 1000);
    this.controls.target.set(view.target.x_mm / 1000, view.target.y_mm / 1000, view.target.z_mm / 1000);
    if (typeof view.fov_deg === "number" && view.fov_deg >= 10 && view.fov_deg <= 140) {
      // New preview contract: explicit horizontal FOV wins over lens_mm.
      this.activeHorizontalFov = view.fov_deg;
    } else {
      this.activeHorizontalFov = THREE.MathUtils.radToDeg(2 * Math.atan(36 / (2 * (view.lens_mm || 28))));
    }
    this.updateCameraFov();
    const size = Math.max(this.preview.width_mm, this.preview.height_mm) / 1000;
    this.camera.near = .03; this.camera.far = size * 20;
    this.camera.updateProjectionMatrix();
    this.controls.update();
    this.refreshPresentation();
    return true;
  }

  setView(view) {
    if (!this.preview) return;
    const width = this.preview.width_mm / 1000;
    const depth = this.preview.height_mm / 1000;
    const size = Math.max(width, depth);
    const target = new THREE.Vector3(width / 2, 0.7, depth / 2);
    this.controls.target.copy(target);
    if (view === "top") {
      this.viewMode = "top";
      this.activeHorizontalFov = null;
      this.camera.up.set(0, 0, -1);
      this.camera.fov = 40;
      this.camera.position.set(width / 2, size * 2.1, depth / 2 + 0.01);
    } else if (view === "front") {
      this.viewMode = "front";
      this.activeHorizontalFov = null;
      this.camera.up.set(0, 1, 0);
      this.camera.fov = 40;
      this.camera.position.set(width / 2, size * 0.42, -size * 1.55);
    } else if (view === "perspective" || view === "fit") {
      this.fitView();
      return;
    } else if (!this.setCameraView(this.preview.render.camera_views?.[0]?.id)) {
      this.fitView();
      return;
    }
    this.camera.near = 0.03;
    this.camera.far = size * 20;
    this.camera.updateProjectionMatrix();
    this.controls.update();
    this.refreshPresentation();
  }

  pick(event) {
    if (!this.preview) return;
    const hits = this.raycastHits(event);
    // Prefer a draggable object so a top-view click on furniture selects the
    // furniture, not the ceiling panel drawn in front of it.
    const target =
      hits.find((hit) => this.assetRoots.has(hit.object?.userData?.id))
      || hits.find((hit) => MOVABLE_CATEGORIES.has(hit.object?.userData?.category))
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
      if (!object.geometry || object.userData?.contactShadow) return;
      const count = object.geometry.index?.count || object.geometry.attributes.position?.count || 0;
      triangles += count / 3;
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
    this.camera.fov = THREE.MathUtils.clamp(THREE.MathUtils.radToDeg(vertical), 28, 105);
  }

  animate() {
    if (this.walkMode) this.walkTick();
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
    this.frame = requestAnimationFrame(this.animate);
  }

  // ------------------------------------------------------------------
  // Walk mode: first person at ~1.55 m eye height.  WASD / arrows move,
  // drag turns the head.  Deliberately separate from the orbit views: inside
  // a room the camera must behave like a person, not a satellite.
  // ------------------------------------------------------------------

  toggleWalkMode() {
    if (this.walkMode) this.exitWalkMode();
    else this.enterWalkMode();
  }

  enterWalkMode() {
    if (!this.preview || this.walkMode) return;
    const width = this.preview.width_mm / 1000;
    const depth = this.preview.height_mm / 1000;
    const entry = (this.preview.construction.openings || []).find((opening) => opening.kind === "door" && opening.is_entry);
    const startX = entry ? entry.position.x_mm / 1000 : width / 2;
    const startZ = entry ? Math.min(entry.position.y_mm / 1000 + 0.9, depth - 0.5) : depth / 2;
    this.walkMode = true;
    this.viewMode = "walk";
    this.walkEye = new THREE.Vector3(startX, 1.55, startZ);
    // Face into the plan from the entry door.
    const inward = new THREE.Vector3(width / 2 - startX, 0, depth / 2 - startZ);
    this.walkYaw = Math.atan2(inward.x, inward.z);
    this.walkPitch = -0.04;
    this.walkKeys = new Set();
    this.walkDragging = false;
    this.camera.fov = 62;
    this.camera.up.set(0, 1, 0);
    this.activeHorizontalFov = null;
    this.controls.enabled = false;
    this.walkHandlers = {
      keydown: (event) => {
        if (["KeyW", "KeyA", "KeyS", "KeyD", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Space"].includes(event.code)) {
          event.preventDefault();
        }
        this.walkKeys.add(event.code);
      },
      keyup: (event) => this.walkKeys.delete(event.code),
      pointerdown: () => { this.walkDragging = true; },
      pointermove: (event) => {
        if (!this.walkDragging) return;
        this.walkYaw -= event.movementX * 0.0031;
        this.walkPitch = Math.max(-1.2, Math.min(1.2, this.walkPitch - event.movementY * 0.0027));
      },
      pointerup: () => { this.walkDragging = false; },
    };
    window.addEventListener("keydown", this.walkHandlers.keydown);
    window.addEventListener("keyup", this.walkHandlers.keyup);
    this.canvas.addEventListener("pointerdown", this.walkHandlers.pointerdown);
    window.addEventListener("pointermove", this.walkHandlers.pointermove);
    window.addEventListener("pointerup", this.walkHandlers.pointerup);
    this.camera.updateProjectionMatrix();
    this.walkApply();
  }

  walkDirection() {
    return new THREE.Vector3(Math.sin(this.walkYaw), 0, Math.cos(this.walkYaw));
  }

  walkApply() {
    const forward = this.walkDirection();
    const target = this.walkEye.clone()
      .add(forward.clone().multiplyScalar(Math.cos(this.walkPitch)))
      .add(new THREE.Vector3(0, Math.sin(this.walkPitch), 0));
    this.camera.position.copy(this.walkEye);
    this.camera.lookAt(target);
  }

  walkTick() {
    const now = performance.now();
    const delta = Math.min(0.05, (now - (this.walkLast ?? now)) / 1000);
    this.walkLast = now;
    const keys = this.walkKeys;
    const forward = this.walkDirection();
    const strafe = new THREE.Vector3(forward.z, 0, -forward.x);
    const move = new THREE.Vector3();
    if (keys.has("KeyW") || keys.has("ArrowUp")) move.add(forward);
    if (keys.has("KeyS") || keys.has("ArrowDown")) move.sub(forward);
    if (keys.has("KeyD") || keys.has("ArrowRight")) move.add(strafe);
    if (keys.has("KeyA") || keys.has("ArrowLeft")) move.sub(strafe);
    if (move.lengthSq() > 0) {
      move.normalize().multiplyScalar(2.4 * delta);
      const width = this.preview.width_mm / 1000;
      const depth = this.preview.height_mm / 1000;
      this.walkEye.x = Math.min(width - 0.3, Math.max(0.3, this.walkEye.x + move.x));
      this.walkEye.z = Math.min(depth - 0.3, Math.max(0.3, this.walkEye.z + move.z));
    }
    this.walkApply();
  }

  exitWalkMode() {
    this.walkMode = false;
    this.controls.enabled = true;
    if (this.walkHandlers) {
      window.removeEventListener("keydown", this.walkHandlers.keydown);
      window.removeEventListener("keyup", this.walkHandlers.keyup);
      this.canvas.removeEventListener("pointerdown", this.walkHandlers.pointerdown);
      window.removeEventListener("pointermove", this.walkHandlers.pointermove);
      window.removeEventListener("pointerup", this.walkHandlers.pointerup);
      this.walkHandlers = null;
    }
    this.walkKeys?.clear();
    this.walkLast = null;
    this.fitView();
  }

  destroy() {
    if (this.walkMode) this.exitWalkMode();
    cancelAnimationFrame(this.frame);
    this.resizeObserver.disconnect();
    if (this.beginInteraction) this.canvas.removeEventListener("pointerdown", this.beginInteraction);
    if (this.endInteraction) {
      window.removeEventListener("pointerup", this.endInteraction);
      window.removeEventListener("pointercancel", this.endInteraction);
      window.removeEventListener("blur", this.endInteraction);
    }
    this.controls.dispose();
    this.clearRoot();
    activeWorkbenches.delete(this);
    this.renderer.dispose();
    if (typeof window !== "undefined" && window.__rdWorkbench === this) delete window.__rdWorkbench;
  }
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
