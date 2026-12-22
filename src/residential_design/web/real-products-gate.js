// v0.4.0 real-product render gate (see docs/assets/real-product-asset-spec.md §10).
//
// User-supplied real product models (Taobao/JD/photogrammetry/measured scans)
// may only be rendered when they are approved, their render gate is open and
// their license has not expired or been revoked.  Everything else keeps the
// procedural / CC0 fallback so an unauthorized or withdrawn asset never shows
// up in a client-facing plan.

const REAL_PRODUCT_PREFIX = "/assets/assets/real_products/";

function expiresAt(entry) {
  if (!entry || typeof entry !== "object") return null;
  if (entry.expires_at !== undefined) return entry.expires_at;
  const scope = entry.license_scope;
  return scope && typeof scope === "object" ? scope.expires_at : null;
}

export function isRealProductEligible(entry, today) {
  if (!entry || typeof entry !== "object") return false;
  const day = typeof today === "string" && today ? today : new Date().toISOString().slice(0, 10);
  const expires = expiresAt(entry);
  const gate = entry.render_gate;
  if (!gate || gate.eligible !== true) return false;
  if (entry.status !== "approved" || entry.review_status !== "approved") return false;
  if (entry.authorization_status === "revoked" || entry.revocation != null) return false;
  if (expires != null && String(expires) < day) return false;
  const url = entry.web_url;
  if (typeof url !== "string" || !url.startsWith(REAL_PRODUCT_PREFIX)) return false;
  if (url.includes("..")) return false;
  return true;
}

function minYmm(entry) {
  const raw = entry && entry.bbox ? entry.bbox.min_mm : null;
  if (Array.isArray(raw)) return Number(raw[1]) || 0;
  if (raw && typeof raw === "object") return Number(raw.y) || 0;
  return 0;
}

export function realProductBindings(manifest, today) {
  const bindings = {};
  const assets = manifest && typeof manifest.assets === "object" && manifest.assets ? manifest.assets : {};
  for (const entry of Object.values(assets)) {
    if (!isRealProductEligible(entry, today)) continue;
    const dims = entry.dimensions_mm || {};
    const width = Number(dims.width);
    const depth = Number(dims.depth);
    const height = Number(dims.height);
    if (!(width > 0 && depth > 0 && height > 0)) continue;
    const grounded = entry.pivot_check ? entry.pivot_check.grounded !== false : true;
    const hint = entry.workbench_hint || {};
    const base = {
      model_id: entry.asset_id,
      category: "real_product",
      url: entry.web_url,
      fit: { mode: "stretch", width_mm: width, depth_mm: depth, height_mm: height },
      rotation_offset_deg: Number(hint.rotation_offset_deg) || 0,
      y_offset_m: grounded ? 0 : minYmm(entry) / 1000,
      material: { env_map_intensity: 1.0 },
      license: entry.license || "",
      real_product: true,
    };
    for (const catalogId of entry.bind_catalog_ids || []) {
      if (typeof catalogId === "string" && catalogId) bindings[catalogId] = { ...base, mapping_key: catalogId };
    }
    for (const category of entry.bind_categories || []) {
      if (typeof category === "string" && category) {
        const key = `category:${category}`;
        bindings[key] = { ...base, mapping_key: key };
      }
    }
  }
  return bindings;
}
