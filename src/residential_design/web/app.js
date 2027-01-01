import { BlenderWorkbench } from "/assets/workbench.js";
import { t, initI18n, onLocaleChange, formatNumber, formatDate } from "/assets/i18n/index.js";

initI18n();

const state = {
  projects: [], activeId: null, project: null, preview: null,
  workflow: null,
  workspace: "cad", cadView: "architecture", cadTool: "select",
  cadViewBox: { x: 0, y: 0, width: 900, height: 620 },
  cadObjects: new Map(), cadSelected: null, measurePoints: [], drag: null,
  layerVisibility: {},
  mepFilter: "all", renderImages: [], renderVersions: [], compareA: null, compareB: null, catalog: { assets: [], materials: [] },
  cases: [], caseStyle: "all",
  processTask: null, processEvents: [], processPollTimer: null,
  drawingFiles: [], drawingExports: [], cadIngestions: [], selectedCadIngestion: null, autocadInfo: null,
  // Last rendered data, reused when the locale changes without refetching anything.
  messages: [], memories: [], clarifyQuestions: [], findings: [], workflowShown: null,
  qualityReport: null, variants: null, sceneObjects: null, sceneStats: null, blenderSelected: null,
  // App-owned Blender status line (environment preset, render progress, MEP focus). Survives
  // workbench.js replaying onSceneChange during its locale refresh; cleared on a real scene rebuild.
  blenderOverride: null,
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const APP_VERSION = "0.4.0";
const api = async (path, options = {}) => {
  const isFormData = options.body instanceof FormData;
  const headers = isFormData
    ? { ...(options.headers || {}) }
    : { "Content-Type": "application/json", ...(options.headers || {}) };
  const response = await fetch(path, { ...options, headers });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(
      typeof body.detail === "string"
        ? body.detail
        : body.detail?.message || body.detail?.code || t("errors.app.requestFailed", { status: response.status }),
    );
  }
  return response.json();
};

/* ---------- Locale-aware text registry ----------
 * Persistent nodes written by this module remember how their text was produced so a
 * language switch can re-render them in place. Raw backend messages use setRawText(),
 * which drops the entry and leaves the verbatim text alone.
 */
const localizedText = new Map();

function resolveElement(target) {
  return typeof target === "string" ? $(target) : target;
}

// App-owned dynamic nodes drop the static data-i18n fallback so i18n's applyStatic() never
// overwrites live values (even when setLocale() is called with the already active locale).
function claimElement(el) {
  if (!el || typeof el.removeAttribute !== "function") return;
  el.removeAttribute("data-i18n");
  el.removeAttribute("data-i18n-attr");
}

function setText(target, key, params) {
  const el = resolveElement(target);
  if (!el) return "";
  claimElement(el);
  const text = t(key, params);
  el.textContent = text;
  localizedText.set(el, { key, params, text });
  return text;
}

function setTextFn(target, render) {
  const el = resolveElement(target);
  if (!el) return "";
  claimElement(el);
  const text = render();
  el.textContent = text;
  localizedText.set(el, { render, text });
  return text;
}

function setRawText(target, text) {
  const el = resolveElement(target);
  if (!el) return;
  claimElement(el);
  el.textContent = text;
  localizedText.delete(el);
}

function refreshLocalizedText() {
  for (const [el, view] of localizedText) {
    if (!el.isConnected) {
      localizedText.delete(el);
      continue;
    }
    // App-owned nodes stay authoritative even though i18n's applyStatic() rewrites static
    // [data-i18n] fallbacks (for example #cad-status) before listeners run.
    const next = view.key ? t(view.key, view.params) : view.render();
    if (next !== view.text) {
      el.textContent = next;
      view.text = next;
    }
  }
}

// Nodes written through textContent/innerHTML renderers rather than the setters above.
for (const id of ["findings-count", "memory-version", "reference-count", "clarify-count", "message-count", "drawing-file-count", "drawing-export-count", "workflow-status", "workflow-next", "process-summary", "process-model", "vision-status-text", "trace-toggle"]) {
  claimElement(document.getElementById(id));
}

initAssetsStatus();
const blender = new BlenderWorkbench($("#blender-canvas"), {
  onSelect: renderBlenderProperties,
  onAssetMove: commitAssetTransform,
  onAssetBlocked: () => showToast(t("workbench.app.toast.assetBlocked"), "error", 2600),
  onSceneChange: (objects, stats) => {
    state.sceneObjects = objects;
    state.sceneStats = stats;
    renderSceneOutliner(objects);
    $("#scene-count").textContent = objects.length;
    setText("#scene-stats", "workbench.app.scene.stats", { objects: formatNumber(stats.objects), triangles: formatNumber(stats.triangles) });
    const openings = state.preview?.construction.openings || [];
    const eligible = openings.filter((opening) => opening.eligible_for_blender !== false).length;
    if (state.blenderOverride) setTextFn("#blender-status", state.blenderOverride);
    else setText("#blender-status", "workbench.app.status.sceneReady", { eligible: formatNumber(eligible), total: formatNumber(openings.length), height: state.preview?.render.wall_height_mm || 0 });
  },
});

const FALLBACK_FINISHES = ["#8f8f8b", "#6e4326", "#1f2124", "#d9cbb4", "#b0664a", "#60766b"];
const WALL_PALETTE = [
  ["#E8E2D6", () => t("workbench.app.wall.warmWhite")], ["#B4BFA8", () => t("workbench.app.wall.sageGreen")], ["#CFB3A5", () => t("workbench.app.wall.terracottaPink")],
  ["#D6D6D2", () => t("workbench.app.wall.lightGray")], ["#B8C8D4", () => t("workbench.app.wall.mistBlue")], ["#EFE6D4", () => t("workbench.app.wall.cream")],
];
const MOVABLE_FURNITURE = new Set([
  "sofa", "bed", "table", "chair", "table_lamp", "cabinet", "tv", "tv_cabinet", "ac", "catalogFurniture",
]);

async function commitAssetTransform(assetId, xMm, yMm, rotationDeg) {
  const body = {};
  if (xMm !== null && xMm !== undefined) body.position_x_mm = xMm;
  if (yMm !== null && yMm !== undefined) body.position_y_mm = yMm;
  if (rotationDeg !== null && rotationDeg !== undefined) body.rotation_deg = rotationDeg;
  if (!Object.keys(body).length) return;
  try {
    await api(`/v1/projects/${state.activeId}/furniture/${assetId}/transform`, {
      method: "PATCH",
      body: JSON.stringify(body),
    });
    showToast(t("workbench.app.toast.assetMoved"), "success", 2000);
    await refreshPreviewOnly();
  } catch (error) {
    showError(error);
    await refreshPreviewOnly();
  }
}

async function refreshPreviewOnly() {
  if (!state.activeId) return;
  try {
    state.preview = await api(`/v1/projects/${state.activeId}/preview`);
    compileWorkbenches();
  } catch (error) {
    showError(error);
  }
}

function finishOptionsFor(data) {
  const catalogAsset = (state.catalog?.assets || []).find((item) => item.id === data.catalog_id);
  if (catalogAsset?.finish_options?.length) return catalogAsset.finish_options;
  if (String(data.catalog_id || "").startsWith("custom:")) return FALLBACK_FINISHES;
  return null;
}

function finishLabel(identifier) {
  const material = (state.catalog?.materials || []).find((item) => item.id === identifier);
  if (material) return material.name;
  return identifier.startsWith("#") ? t("workbench.app.finish.customColor", { identifier }) : identifier;
}

function colorChipStyle(identifier) {
  const material = (state.catalog?.materials || []).find((item) => item.id === identifier);
  if (material?.base_color) return material.base_color;
  if (identifier.startsWith("#")) return identifier;
  return "#777";
}

const RULE_TITLES = {
  "INPUT.REQUIRED": () => t("rules.app.title.INPUT_REQUIRED"),
  "INPUT.BATHROOM.COUNT_MATCH": () => t("rules.app.title.INPUT_BATHROOM_COUNT_MATCH"),
  "MEP.FRIDGE.DEDICATED_CIRCUIT": () => t("rules.app.title.MEP_FRIDGE_DEDICATED_CIRCUIT"),
  "MEP.GAS.OPEN_KITCHEN.ALARM": () => t("rules.app.title.MEP_GAS_OPEN_KITCHEN_ALARM"),
  "LAYOUT.SOFA.VIEWING_DISTANCE": () => t("rules.app.title.LAYOUT_SOFA_VIEWING_DISTANCE"),
  "LAYOUT.CIRCULATION.WALKWAY": () => t("rules.app.title.LAYOUT_CIRCULATION_WALKWAY"),
  "LAYOUT.BED.SIDE_CLEARANCE": () => t("rules.app.title.LAYOUT_BED_SIDE_CLEARANCE"),
  "LAYOUT.DINING.KITCHEN_DISTANCE": () => t("rules.app.title.LAYOUT_DINING_KITCHEN_DISTANCE"),
  "GUARD.TEXT.HIGH_RISK": () => t("rules.app.title.GUARD_TEXT_HIGH_RISK"),
  "GUARD.TEXT.PROMPT_INJECTION": () => t("rules.app.title.GUARD_TEXT_PROMPT_INJECTION"),
  "GUARD.TEXT.AREA.CONFLICT": () => t("rules.app.title.GUARD_TEXT_AREA_CONFLICT"),
  "GUARD.TEXT.AREA.RANGE": () => t("rules.app.title.GUARD_TEXT_AREA_RANGE"),
  "GUARD.TEXT.FLOOR_HEIGHT.CONFLICT": () => t("rules.app.title.GUARD_TEXT_FLOOR_HEIGHT_CONFLICT"),
  "GUARD.TEXT.FLOOR_HEIGHT.RANGE": () => t("rules.app.title.GUARD_TEXT_FLOOR_HEIGHT_RANGE"),
  "GUARD.TEXT.DOOR_WIDTH.RANGE": () => t("rules.app.title.GUARD_TEXT_DOOR_WIDTH_RANGE"),
  "GUARD.CONTEXT.STRUCTURE.UNGROUNDED": () => t("rules.app.title.GUARD_CONTEXT_STRUCTURE_UNGROUNDED"),
  "GUARD.CONTEXT.BUILDING_CONDITION.UNGROUNDED": () => t("rules.app.title.GUARD_CONTEXT_BUILDING_CONDITION_UNGROUNDED"),
  "GUARD.CONTEXT.AREA.ORDER": () => t("rules.app.title.GUARD_CONTEXT_AREA_ORDER"),
  "GEO.ROOM.MIN_VERTICES": () => t("rules.app.title.GEO_ROOM_MIN_VERTICES"),
  "GEO.ROOM.VALID_POLYGON": () => t("rules.app.title.GEO_ROOM_VALID_POLYGON"),
  "GEO.ROOM.MIN_DIMENSION": () => t("rules.app.title.GEO_ROOM_MIN_DIMENSION"),
  "GEO.ROOM.ASPECT_RATIO": () => t("rules.app.title.GEO_ROOM_ASPECT_RATIO"),
  "GEO.DOOR.WITHIN_HOST": () => t("rules.app.title.GEO_DOOR_WITHIN_HOST"),
  "PROCESS.RENOVATION.SOURCE_DRAWING": () => t("rules.app.title.PROCESS_RENOVATION_SOURCE_DRAWING"),
  "PROCESS.FLOOR.FINISH_SLAB_SEPARATION": () => t("rules.app.title.PROCESS_FLOOR_FINISH_SLAB_SEPARATION"),
  "CN.RES.CLEAR_HEIGHT.LIVING": () => t("rules.app.title.CN_RES_CLEAR_HEIGHT_LIVING"),
  "CN.RES.CLEAR_HEIGHT.WET": () => t("rules.app.title.CN_RES_CLEAR_HEIGHT_WET"),
  "CN.RES.DOOR.OPENING.MIN": () => t("rules.app.title.CN_RES_DOOR_OPENING_MIN"),
  "CN.RES.WINDOW.SILL.GUARD": () => t("rules.app.title.CN_RES_WINDOW_SILL_GUARD"),
  "CN.WATER.DRAIN.DN110.SLOPE": () => t("rules.app.title.CN_WATER_DRAIN_DN110_SLOPE"),
  "CN.WATER.DRAIN.DN50.SLOPE": () => t("rules.app.title.CN_WATER_DRAIN_DN50_SLOPE"),
  "CN.WATER.TRAP.SEAL": () => t("rules.app.title.CN_WATER_TRAP_SEAL"),
  "CN.ELECTRIC.CIRCUIT.KITCHEN": () => t("rules.app.title.CN_ELECTRIC_CIRCUIT_KITCHEN"),
  "CN.GAS.OPEN_KITCHEN.ALARM": () => t("rules.app.title.CN_GAS_OPEN_KITCHEN_ALARM"),
  "CANDIDATE.CN.RES.CLEAR_HEIGHT": () => t("rules.app.title.CANDIDATE_CN_RES_CLEAR_HEIGHT"),
  "CANDIDATE.CN.RES.DOOR.DEFAULT_HEIGHT": () => t("rules.app.title.CANDIDATE_CN_RES_DOOR_DEFAULT_HEIGHT"),
  "CANDIDATE.CN.RES.ENTRY_DOOR": () => t("rules.app.title.CANDIDATE_CN_RES_ENTRY_DOOR"),
  "CANDIDATE.CN.RES.WINDOW.SILL": () => t("rules.app.title.CANDIDATE_CN_RES_WINDOW_SILL"),
  "CANDIDATE.CN.RES.WINDOW.SILL_GUARD": () => t("rules.app.title.CANDIDATE_CN_RES_WINDOW_SILL_GUARD"),
  "CANDIDATE.CN.RES.DOOR.DIMENSIONS": () => t("rules.app.title.CANDIDATE_CN_RES_DOOR_DIMENSIONS"),
  "CANDIDATE.CN.RES.DOOR.DRAFT_MIN": () => t("rules.app.title.CANDIDATE_CN_RES_DOOR_DRAFT_MIN"),
  "CANDIDATE.CN.RES.ENTRY_DOOR.INVALID_DIMENSION": () => t("rules.app.title.CANDIDATE_CN_RES_ENTRY_DOOR_INVALID_DIMENSION"),
  "CANDIDATE.CN.RES.ENTRY_DOOR.MIN": () => t("rules.app.title.CANDIDATE_CN_RES_ENTRY_DOOR_MIN"),
  "PRACTICE.MEP.ROUTE_COORDINATION": () => t("rules.app.title.PRACTICE_MEP_ROUTE_COORDINATION"),
  "PRACTICE.WATER.MANIFOLD": () => t("rules.app.title.PRACTICE_WATER_MANIFOLD"),
};
const EVIDENCE_LABELS = {
  locations: () => t("rules.app.evidence.locations"), count: () => t("rules.app.evidence.count"), refrigerator_intent: () => t("rules.app.evidence.refrigeratorIntent"), breaker_a: () => t("rules.app.evidence.breakerA"),
  distance_mm: () => t("rules.app.evidence.distanceMm"), facing: () => t("rules.app.evidence.facing"), min_mm: () => t("rules.app.evidence.minMm"), max_mm: () => t("rules.app.evidence.maxMm"),
  locations_count: () => t("rules.app.evidence.locationsCount"), location_count: () => t("rules.app.evidence.locationCount"), required_count: () => t("rules.app.evidence.requiredCount"),
  phrase: () => t("rules.app.evidence.phrase"), professional_review: () => t("rules.app.evidence.professionalReview"), required_fields: () => t("rules.app.evidence.requiredFields"), reason: () => t("rules.app.evidence.reason"), missing: () => t("rules.app.evidence.missing"),
};
const SEVERITY_LABELS = {
  warning: () => t("rules.app.severity.warning"), must: () => t("rules.app.severity.must"),
  suggestion: () => t("rules.app.severity.suggestion"), info: () => t("rules.app.severity.info"),
};

function severityLabel(severity) {
  const label = SEVERITY_LABELS[severity];
  return label ? label() : severity;
}

function ruleTitle(ruleId) {
  const title = RULE_TITLES[ruleId];
  if (title) return title();
  const prefix = String(ruleId || "").split(".")[0];
  switch (prefix) {
    case "GUARD": return t("rules.app.prefix.guard");
    case "CANDIDATE": return t("rules.app.prefix.candidate");
    case "CN": return t("rules.app.prefix.cn");
    case "GEO": return t("rules.app.prefix.geo");
    case "LAYOUT": return t("rules.app.prefix.layout");
    case "MEP": return t("rules.app.prefix.mep");
    case "INPUT": return t("rules.app.prefix.input");
    case "PROCESS": return t("rules.app.prefix.process");
    case "PRACTICE": return t("rules.app.prefix.practice");
    default: return ruleId;
  }
}

function findingTone(finding) {
  if (finding.outcome === "pass") return "pass";
  if (finding.outcome === "ask") return "warn";
  if (finding.outcome === "warn" || finding.outcome === "info" || ["suggestion", "info"].includes(finding.severity)) return "info";
  return finding.severity === "warning" ? "warn" : "danger";
}

function findingBadge(finding, tone) {
  if (tone === "pass") return t("rules.app.badge.passed");
  if (finding.outcome === "ask") return t("rules.app.badge.ask");
  if (finding.severity === "warning") return t("rules.app.badge.review");
  if (finding.severity === "suggestion" || finding.severity === "info") return t("rules.app.badge.info");
  return t("rules.app.badge.must");
}

function evidenceText(values) {
  return Object.entries(values || {}).map(([key, value]) => {
    const label = EVIDENCE_LABELS[key] ? EVIDENCE_LABELS[key]() : key;
    if (typeof value === "boolean") return t("rules.app.evidence.entry", { label, value: value ? t("rules.app.common.yes") : t("rules.app.common.no") });
    if (Array.isArray(value)) return t("rules.app.evidence.entry", { label, value: value.join(t("rules.app.evidence.listSeparator")) });
    return t("rules.app.evidence.entry", { label, value });
  }).join(t("rules.app.evidence.separator"));
}

function findingMarkup(finding) {
  const tone = findingTone(finding);
  const icon = tone === "pass" ? "circle-check" : tone === "danger" ? "circle-alert" : tone === "warn" ? "triangle-alert" : "info";
  const actual = evidenceText(finding.actual);
  const expected = evidenceText(finding.expected);
  const evidence = tone !== "pass" && (actual || expected)
    ? `<div class="finding-evidence">${actual ? `<span class="evidence-chip">${escapeHtml(t("rules.app.evidence.actual", { value: actual }))}</span>` : ""}${expected ? `<span class="evidence-chip">${escapeHtml(t("rules.app.evidence.expected", { value: expected }))}</span>` : ""}</div>`
    : "";
  return `<article class="finding-row ${tone}">
    <span class="finding-icon"><i data-lucide="${icon}"></i></span>
    <div class="finding-body">
      <header class="finding-head"><b>${escapeHtml(ruleTitle(finding.rule_id))}</b><span class="finding-badge">${escapeHtml(findingBadge(finding, tone))}</span></header>
      <p>${escapeHtml(finding.message)}</p>
      ${evidence}
      <small class="finding-rule">${escapeHtml(finding.rule_id)}</small>
    </div>
  </article>`;
}

function renderFindings(findings) {
  const band = $("#findings-band");
  const list = $("#findings-list");
  if (!band || !list) return;
  state.findings = findings || [];
  const visible = [...(findings || [])].sort((left, right) => Number(left.outcome === "pass") - Number(right.outcome === "pass"));
  band.hidden = visible.length === 0;
  const pending = visible.filter((finding) => finding.outcome === "ask").length;
  const review = visible.filter((finding) => finding.outcome !== "pass" && finding.outcome !== "ask").length;
  const passed = visible.length - pending - review;
  const summary = [review ? t("rules.app.summary.review", { count: review }) : "", pending ? t("rules.app.summary.pending", { count: pending }) : ""].filter(Boolean).join(t("app.app.dotSeparator")) || t("rules.app.summary.passed", { count: passed });
  $("#findings-count").textContent = summary;
  const overview = $("#findings-overview");
  if (overview) {
    const checked = state.project?.validation?.checked_rule_count;
    const parts = [];
    if (checked) parts.push(t("rules.app.overview.checked", { count: checked }));
    parts.push(review ? t("rules.app.summary.review", { count: review }) : pending ? t("rules.app.summary.pending", { count: pending }) : t("rules.app.overview.none"));
    if (review && pending) parts.push(t("rules.app.summary.pending", { count: pending }));
    if (passed) parts.push(t("rules.app.overview.passedSuggestions", { count: passed }));
    overview.textContent = t("rules.app.overview.line", { parts: parts.join(t("app.app.dotSeparator")) });
  }
  list.innerHTML = visible.map(findingMarkup).join("");
  refreshIcons();
}

async function loadQuality() {
  if (!state.activeId) return;
  const band = $("#quality-band");
  if (!band) return;
  try {
    const report = await api(`/v1/projects/${state.activeId}/quality`);
    renderQuality(report);
  } catch {
    band.hidden = true;
  }
}

function renderQuality(report) {
  const band = $("#quality-band");
  if (!band || !report) return;
  state.qualityReport = report;
  band.hidden = false;
  const score = Number(report.aesthetic?.score ?? 0);
  const scoreEl = $("#quality-score");
  const level = score >= 80 ? t("rules.app.quality.level.excellent") : score >= 60 ? t("rules.app.quality.level.good") : t("rules.app.quality.level.needsWork");
  scoreEl.className = score >= 80 ? "score-good" : score >= 60 ? "score-mid" : "score-low";
  scoreEl.innerHTML = `<strong>${score.toFixed(0)}</strong><span class="score-unit">${escapeHtml(t("rules.app.quality.scoreUnit"))}</span><em class="score-level">${escapeHtml(level)}</em>`;
  $("#quality-components").innerHTML = (report.aesthetic?.components || []).map((component) => `
    <div class="component-row">
      <span class="component-label">${escapeHtml(component.label)}</span>
      <span class="component-value">${Math.round((component.score ?? 0) * 100)}</span>
      <span class="component-track" role="presentation"><span class="component-fill" style="width:${Math.round((component.score ?? 0) * 100)}%"></span></span>
      <span class="component-detail" title="${escapeHtml(component.detail || "")}">${escapeHtml(component.detail || "")}</span>
    </div>`).join("");
  const findings = report.findings || [];
  $("#quality-findings").innerHTML = findings.length
    ? findings.map(findingMarkup).join("")
    : `<p class="quality-ok"><i data-lucide="circle-check"></i><span>${escapeHtml(t("rules.app.quality.allPassed"))}</span></p>`;
  refreshIcons();
}

async function refineLayout() {
  if (!state.activeId) return;
  const button = $("#quality-fix-btn");
  if (button) button.disabled = true;
  try {
    const report = await api(`/v1/projects/${state.activeId}/refine`, {
      method: "POST",
      body: JSON.stringify({ max_iterations: 2, apply: true }),
    });
    const moved = report.iterations.reduce((sum, item) => sum + (item.changes?.length || 0), 0);
    if (!moved) {
      showToast(t("rules.app.quality.toast.none"), "info");
    } else {
      showToast(t("rules.app.quality.toast.refined", { count: moved, score: report.final_score.toFixed(0) }), "success");
    }
    state.preview = await api(`/v1/projects/${state.activeId}/preview`);
    compileWorkbenches();
    renderQuality(report);
  } catch (error) {
    showError(error);
  } finally {
    if (button) button.disabled = false;
  }
}

async function loadVariants() {
  if (!state.activeId) return;
  const band = $("#variants-band");
  if (!band) return;
  try {
    const variants = await api(`/v1/projects/${state.activeId}/variants`);
    renderVariants(variants);
  } catch {
    state.variants = null;
    band.hidden = false;
    $("#variants-list").innerHTML = "";
    $("#variants-count").textContent = "";
  }
}

function renderVariants(variants) {
  const band = $("#variants-band");
  const list = $("#variants-list");
  if (!band || !list) return;
  state.variants = variants || [];
  band.hidden = false;
  $("#variants-count").textContent = variants?.length ? t("workbench.app.variants.count", { count: variants.length }) : "";
  list.innerHTML = variants?.length
    ? variants.map((variant) => `
    <div class="variant-row">
      <div class="variant-head">
        <b>${escapeHtml(variant.label)}</b>
        <span class="variant-score">${escapeHtml(t("workbench.app.variants.score", { score: variant.score.toFixed(1) }))}</span>
      </div>
      <p class="variant-desc">${escapeHtml(variant.description)}</p>
      <div class="variant-actions">
        <span class="variant-wall" style="background:${escapeHtml(variant.wall_color_hex)}" title="${escapeHtml(t("workbench.app.variants.wallColor"))}"></span>
        <button type="button" class="variant-apply" data-apply-variant="${escapeHtml(variant.variant_id)}">${escapeHtml(t("workbench.app.variants.apply"))}</button>
      </div>
    </div>`).join("")
    : `<p class="variants-empty">${escapeHtml(t("workbench.app.variants.empty"))}</p>`;
  list.querySelectorAll("[data-apply-variant]").forEach((button) =>
    button.addEventListener("click", () => applyVariant(button.dataset.applyVariant)));
}

async function generateVariants() {
  if (!state.activeId) return;
  const button = $("#variants-gen-btn");
  if (button) button.disabled = true;
  try {
    const variants = await api(`/v1/projects/${state.activeId}/variants`, { method: "POST" });
    renderVariants(variants);
    showToast(t("workbench.app.variants.toast.generated"), "success");
  } catch (error) {
    showError(error);
  } finally {
    if (button) button.disabled = false;
  }
}

async function applyVariant(variantId) {
  if (!state.activeId) return;
  try {
    await api(`/v1/projects/${state.activeId}/variants/${encodeURIComponent(variantId)}/apply`, { method: "POST" });
    showToast(t("workbench.app.variants.toast.applied"), "success");
    state.preview = await api(`/v1/projects/${state.activeId}/preview`);
    compileWorkbenches();
    loadQuality();
  } catch (error) {
    showError(error);
  }
}

function renderClarifications(questions) {
  const band = $("#clarify-band");
  const list = $("#clarify-list");
  if (!band || !list) return;
  state.clarifyQuestions = questions || [];
  const open = (questions || []).filter((q) => q.category === "required");
  band.hidden = open.length === 0;
  $("#clarify-count").textContent = t("chat.app.clarify.count", { count: open.length });
  if (!open.length) {
    list.innerHTML = "";
    return;
  }
  list.innerHTML = open.map((question) => {
    const why = question.why ? `<p class="clarify-why">${escapeHtml(question.why)}</p>` : "";
    let body = "";
    if (question.options?.length) {
      body = `<div class="clarify-options">${question.options.map(
        (option) => `<button type="button" class="clarify-option" data-question="${escapeHtml(question.id)}" data-value='${escapeHtml(JSON.stringify(option.value))}'>${escapeHtml(option.label)}</button>`,
      ).join("")}</div>`;
    } else if (question.id === "required.area_range") {
      body = `<div class="clarify-inputs">
        <label>${escapeHtml(t("chat.app.clarify.areaMin"))}<input type="number" min="5" max="2000" step="1" id="area-min" placeholder="85"></label>
        <label>${escapeHtml(t("chat.app.clarify.areaMax"))}<input type="number" min="5" max="2000" step="1" id="area-max" placeholder="95"></label>
        <button type="button" class="primary clarify-submit" data-question="${escapeHtml(question.id)}" data-kind="area_range">${escapeHtml(t("chat.app.clarify.confirm"))}</button>
      </div>`;
    } else if (question.id === "required.floor_height") {
      body = `<div class="clarify-inputs">
        <label>${escapeHtml(t("chat.app.clarify.floorHeight"))}<input type="number" min="2" max="6" step="0.01" id="floor-height-value" placeholder="2.8"></label>
        <label>${escapeHtml(t("chat.app.clarify.unit"))}<select id="floor-height-unit"><option value="m">${escapeHtml(t("chat.app.clarify.unitMeter"))}</option><option value="mm">${escapeHtml(t("chat.app.clarify.unitMillimeter"))}</option></select></label>
        <button type="button" class="primary clarify-submit" data-question="${escapeHtml(question.id)}" data-kind="floor_height">${escapeHtml(t("chat.app.clarify.confirm"))}</button>
      </div>`;
    } else if (question.id === "required.bathrooms") {
      body = `<div class="clarify-inputs">
        <label>${escapeHtml(t("chat.app.clarify.count"))}<input type="number" min="0" max="10" step="1" id="bath-count" value="1"></label>
        <label>${escapeHtml(t("chat.app.clarify.locationsLabel"))}<input type="text" id="bath-locations" placeholder="${escapeHtml(t("chat.app.clarify.locationsPlaceholder"))}"></label>
        <button type="button" class="primary clarify-submit" data-question="${escapeHtml(question.id)}" data-kind="bathrooms">${escapeHtml(t("chat.app.clarify.confirm"))}</button>
      </div>`;
    }
    return `<article class="clarify-card" data-question-id="${escapeHtml(question.id)}">
      <header><b>${escapeHtml(question.prompt)}</b><span class="clarify-blocking">${escapeHtml(t("chat.app.clarify.required"))}</span></header>
      ${why}${body}
    </article>`;
  }).join("");

  $$("#clarify-list .clarify-option").forEach((button) => button.addEventListener("click", () => {
    submitClarification(button.dataset.question, JSON.parse(button.dataset.value));
  }));
  $$("#clarify-list .clarify-submit").forEach((button) => button.addEventListener("click", () => {
    submitClarificationInput(button.dataset.question, button.dataset.kind);
  }));
}

async function submitClarification(questionId, value) {
  if (!state.project) return;
  try {
    await api(`/v1/projects/${state.activeId}/clarifications`, {
      method: "POST",
      body: JSON.stringify({
        base_spec_version: state.project.spec.spec_version,
        answers: [{ question_id: questionId, value }],
      }),
    });
    showToast(t("chat.app.clarify.toast.confirmed"), "success", 2400);
    await loadProjects();
    await selectProject(state.activeId);
  } catch (error) {
    showError(error);
  }
}

function submitClarificationInput(questionId, kind) {
  if (kind === "area_range") {
    const minValue = Number($("#area-min").value);
    const maxValue = Number($("#area-max").value);
    if (!(minValue >= 5 && maxValue >= minValue && maxValue <= 2000)) {
      showToast(t("chat.app.clarify.error.areaRange"), "error");
      return;
    }
    submitClarification(questionId, { min_m2: minValue, max_m2: maxValue });
  } else if (kind === "floor_height") {
    const value = Number($("#floor-height-value").value);
    const unit = $("#floor-height-unit").value;
    const valid = unit === "m" ? value >= 2 && value <= 6 : value >= 2000 && value <= 6000;
    if (!valid) {
      showToast(t("chat.app.clarify.error.floorHeight"), "error");
      return;
    }
    submitClarification(questionId, { value, unit });
  } else if (kind === "bathrooms") {
    const count = Number($("#bath-count").value);
    const locations = $("#bath-locations").value
      .split(/[\u3001,\uFF0C;\uFF1B\s]+/).map((item) => item.trim()).filter(Boolean);
    if (!(count >= 0 && count <= 10)) {
      showToast(t("chat.app.clarify.error.bathroomCount"), "error");
      return;
    }
    if (count > 0 && !locations.length) {
      showToast(t("chat.app.clarify.error.bathroomLocations"), "error");
      return;
    }
    submitClarification(questionId, { count, locations });
  }
}

function refreshIcons() {
  window.lucide?.createIcons({ attrs: { "aria-hidden": "true" } });
}

function showToast(message, kind = "info", duration = 4200) {
  const stack = $("#toast-stack");
  const toast = document.createElement("div");
  toast.className = `toast ${kind}`;
  toast.textContent = message;
  stack.appendChild(toast);
  window.setTimeout(() => toast.remove(), duration);
}

function showError(error) {
  showToast(t("errors.app.operationFailed", { message: error.message }), "error", 6000);
}

const ENV_PRESETS = {
  daylight: { weather: "sunny", daylight: true, ceiling_lights: false, accent_lights: false },
  golden: { weather: "cloudy", daylight: true, ceiling_lights: false, accent_lights: true },
  night: { weather: "night", daylight: false, ceiling_lights: true, accent_lights: true },
  studio: { weather: "cloudy", daylight: true, ceiling_lights: true, accent_lights: false },
};

function environmentPresetLabel(preset) {
  switch (preset) {
    case "daylight": return t("workbench.app.env.daylight");
    case "golden": return t("workbench.app.env.golden");
    case "night": return t("workbench.app.env.night");
    case "studio": return t("workbench.app.env.studio");
    default: return preset;
  }
}

function applyEnvironmentPreset(preset) {
  const options = ENV_PRESETS[preset];
  if (!options) return;
  $("#render-weather").value = options.weather;
  $("#render-daylight").checked = options.daylight;
  $("#render-ceiling-lights").checked = options.ceiling_lights;
  $("#render-accent-lights").checked = options.accent_lights;
  blender.applyEnvironment({
    weather: options.weather,
    daylight: options.daylight,
    ceiling_lights: options.ceiling_lights,
    accent_lights: options.accent_lights,
  });
  $$('[data-env-preset]').forEach((button) => button.classList.toggle("active", button.dataset.envPreset === preset));
  state.blenderOverride = () => t("workbench.app.status.envPreset", { preset: environmentPresetLabel(preset) });
  setTextFn("#blender-status", state.blenderOverride);
}

function projectLabel(project) {
  const status = project.status === "ready"
    ? { text: t("project.app.status.ready"), tone: "ok" }
    : project.status === "attention"
      ? { text: t("project.app.status.review"), tone: "warn" }
      : { text: project.open_question_count ? t("project.app.status.openWithQuestions", { count: project.open_question_count }) : t("project.app.status.open"), tone: "info" };
  return `<span class="project-icon"><i data-lucide="house"></i></span><span><b>${escapeHtml(project.name)}</b><small><i class="state-dot ${status.tone}"></i><span>${escapeHtml(status.text)}</span></small></span>`;
}

function renderProjects() {
  const list = $("#project-list");
  const count = $("#project-count");
  if (count) count.textContent = state.projects.length ? String(state.projects.length).padStart(2, "0") : "";
  list.innerHTML = state.projects.length
    ? state.projects.map((project) => `<button class="project-item ${project.project_id === state.activeId ? "active" : ""}" data-project="${project.project_id}"${project.project_id === state.activeId ? ' aria-current="true"' : ""}>${projectLabel(project)}</button>`).join("")
    : `<div class="project-empty"><b>${escapeHtml(t("project.app.empty.title"))}</b>${escapeHtml(t("project.app.empty.hint"))}</div>`;
  list.querySelectorAll("[data-project]").forEach((button) => button.addEventListener("click", () => selectProject(button.dataset.project)));
  refreshIcons();
}

async function loadProjects(selectNewest = false) {
  setProjectStatus("project.app.status.connecting", "neutral");
  state.projects = await api("/v1/projects");
  if (state.activeId && !state.projects.some((item) => item.project_id === state.activeId)) {
    state.activeId = null;
  }
  if (selectNewest && state.projects[0]) {
    // Boot reconnects to the project the user was last working on, falling
    // back to the newest one when that project is gone.
    state.activeId = state.projects[0].project_id;
    try {
      const remembered = localStorage.getItem("rd.lastProjectId");
      if (remembered && state.projects.some((item) => item.project_id === remembered)) {
        state.activeId = remembered;
      }
    } catch { /* private mode */ }
  }
  renderProjects();
  if (!state.activeId && state.projects[0]) {
    await selectProject(state.projects[0].project_id);
  } else if (!state.activeId) {
    setText("#project-title", "project.app.noProjectTitle");
    setProjectStatus("project.app.status.toBeCreated", "neutral");
    const engine = $("#engine-state");
    setText(engine, "project.app.engine.title");
    delete engine.dataset.tone;
    setText("#preview-updated", "project.app.preview.pending");
    $("#workflow-panel").hidden = true;
    state.workflowShown = null;
    $("#quality-band").hidden = true;
    state.qualityReport = null;
    $("#variants-band").hidden = true;
    state.variants = null;
    renderMemory([]);
    renderMessages([]);
    renderClarifications([]);
    renderFindings([]);
  }
}

async function addCatalogAssetToScene(assetId, assetName) {
  if (!state.project) {
    showToast(t("project.app.toast.projectRequired"), "error");
    return;
  }
  try {
    const result = await api(`/v1/projects/${state.activeId}/message-tasks`, {
      method: "POST",
      // The instruction sent to the backend stays verbatim (Unicode escapes keep the payload bytes identical); only the toast copy is localized.
      body: JSON.stringify({ text: `\u589e\u52a0${assetName}`, base_spec_version: state.project.spec.spec_version }),
    });
    state.processTask = result.task;
    state.processEvents = result.events;
    renderProcessTrace();
    scheduleProcessPoll(result.task.id);
    showToast(t("chat.app.toast.assetSubmitted", { name: assetName }), "info");
  } catch (error) {
    showError(error);
  }
}

async function submitCustomFurniture(event) {
  event.preventDefault();
  const width = Number($("#custom-furniture-width").value);
  const depth = Number($("#custom-furniture-depth").value);
  const height = Number($("#custom-furniture-height").value);
  const name = $("#custom-furniture-name").value.trim();
  if (!(width >= 300 && width <= 5000) || !(depth >= 200 && depth <= 3000) || !(height >= 200 && height <= 2600)) {
    showToast(t("chat.app.custom.error.size"), "error");
    return;
  }
  const submit = $("#custom-furniture-form .primary");
  submit.disabled = true;
  setText(submit, "chat.app.custom.analysing");
  try {
    const body = new FormData();
    body.append("width_mm", String(width));
    body.append("depth_mm", String(depth));
    body.append("height_mm", String(height));
    if (name) body.append("name", name);
    const imageFile = $("#custom-furniture-image").files[0];
    if (imageFile) body.append("image", imageFile);
    const record = await api(`/v1/projects/${state.activeId}/furniture/custom`, { method: "POST", body });
    $("#custom-furniture-dialog").close();
    showToast(t("chat.app.custom.created", { name: record.name, category: record.extraction.category }), "success", 5000);
    await selectProject(state.activeId);
  } catch (error) {
    showError(error);
  } finally {
    submit.disabled = false;
    setText(submit, "chat.app.custom.submit");
  }
}

async function loadCases() {
  try {
    state.cases = (await api("/v1/cases")).cases || [];
    renderCaseLibrary();
  } catch (error) {
    state.cases = [];
  }
}

async function selectProject(id) {
  stopProcessPolling();
  state.activeId = id;
  try { localStorage.setItem("rd.lastProjectId", id); } catch { /* private mode */ }
  state.project = null;
  state.preview = null;
  state.workflow = null;
  renderProjects();
  document.body.classList.add("loading");
  $(".project-rail").classList.remove("open");
  document.body.classList.remove("rail-open");
  try {
    setProjectStatus("project.app.status.loading", "neutral");
    const project = await api(`/v1/projects/${id}`);
    if (state.activeId !== id) return;
    state.project = project;
    const summary = state.projects.find((item) => item.project_id === id);
    if (summary) {
      const outcome = project.validation?.outcome;
      summary.status = outcome === "pass" ? "ready" : outcome === "fail" ? "attention" : "open";
      summary.outcome = outcome;
      summary.latest_spec_version = project.spec.spec_version;
      summary.open_question_count = (project.questions || []).filter((item) => item.category === "required").length;
      renderProjects();
    }
    renderProjectHeader();
    document.body.classList.remove("loading");
    const [messages, memories, preview, workflow, latestTask, drawingFiles, drawingExports, cadIngestions, catalog, renders] = await Promise.all([
      api(`/v1/projects/${id}/messages`),
      api(`/v1/projects/${id}/memory`), api(`/v1/projects/${id}/preview`),
      api(`/v1/projects/${id}/workflow`),
      api(`/v1/projects/${id}/message-tasks/latest`),
      api(`/v1/projects/${id}/files`), api(`/v1/projects/${id}/exports`),
      api(`/v1/projects/${id}/cad-ingestions`),
      api("/v1/catalog/assets"), api(`/v1/projects/${id}/blender/renders`),
    ]);
    if (state.activeId !== id) return;
    state.preview = preview;
    state.workflow = workflow;
    state.drawingFiles = drawingFiles;
    state.drawingExports = drawingExports;
    state.cadIngestions = cadIngestions;
    state.catalog = catalog;
    state.renderImages = renders.images || [];
    state.renderVersions = renders.versions || [];
    state.selectedCadIngestion = cadIngestions.find((item) => item.status === "ready" || item.status === "confirmed") || null;
    renderProjectHeader();
    renderMessages(messages);
    renderMemory(memories);
    renderWorkflow(workflow);
    renderFindings(project.validation?.findings || []);
    renderClarifications(project.questions || []);
    compileWorkbenches();
    renderDrawingFiles();
    renderReferenceImages();
    renderDrawingExports();
    renderCadAnalysis();
    renderAssetLibrary();
    renderCaseLibrary();
    renderRenderDock();
    renderEffectGallery();
    loadQuality();
    loadVariants();
    state.processTask = latestTask;
    state.processEvents = latestTask
      ? await api(`/v1/projects/${id}/message-tasks/${latestTask.id}/events`)
      : [];
    if (state.activeId !== id) return;
    renderProcessTrace();
    setComposerBusy(latestTask && ["queued", "running"].includes(latestTask.status));
    if (latestTask && ["queued", "running"].includes(latestTask.status)) {
      scheduleProcessPoll(latestTask.id);
    }
  } catch (error) {
    showError(error);
  } finally {
    document.body.classList.remove("loading");
  }
}

function setProjectStatus(key, tone = "neutral", params) {
  const el = $("#project-status");
  if (!el) return;
  setText(el, key, params);
  el.dataset.tone = tone;
}

function renderProjectHeader() {
  const summary = state.projects.find((item) => item.project_id === state.activeId);
  if (summary?.name) setRawText("#project-title", summary.name);
  else setText("#project-title", "project.app.untitled");
  const validation = state.project.validation;
  if (validation.outcome === "pass") setProjectStatus("project.app.status.ready", "ok");
  else if (validation.outcome === "fail") setProjectStatus("project.app.status.review", "warn");
  else setProjectStatus("project.app.status.open", "neutral");
  setText("#memory-version", "project.app.memory.version");
  const findings = validation.findings || [];
  const pending = findings.filter((finding) => finding.outcome === "ask").length;
  const review = findings.filter((finding) => finding.outcome !== "pass" && finding.outcome !== "ask").length;
  const engine = $("#engine-state");
  engine.dataset.tone = review ? "warn" : pending ? "accent" : "ok";
  setTextFn(engine, () => {
    const rulesText = t("project.app.engine.rulesCount", { count: validation.checked_rule_count });
    const engineSummary = [review ? t("rules.app.summary.review", { count: review }) : "", pending ? t("rules.app.summary.pending", { count: pending }) : ""].filter(Boolean).join(t("app.app.dotSeparator"));
    return t("project.app.engine.summary", { rules: rulesText, status: engineSummary || t("project.app.engine.allPassed") });
  });
}

function renderMessages(messages) {
  state.messages = messages || [];
  $("#message-count").textContent = t("chat.app.message.count", { count: state.messages.length });
  $("#messages").innerHTML = state.messages.length
    ? state.messages.map((message) => `<article class="message ${message.role}"><div class="bubble">${escapeHtml(message.content)}</div><div class="message-meta"><span class="message-role">${escapeHtml(message.role === "user" ? t("chat.app.message.role.user") : t("chat.app.message.role.assistant"))}</span><time>${escapeHtml(t("chat.app.message.meta", { time: formatTime(message.created_at) }))}</time></div></article>`).join("")
    : `<div class="empty-state">${escapeHtml(t("chat.app.message.empty"))}</div>`;
  $("#messages").scrollTop = $("#messages").scrollHeight;
}

function processStatusText(task) {
  if (task.status === "complete") return t("chat.app.process.status.complete");
  if (task.status === "failed") return t("chat.app.process.status.failed");
  if (task.status === "running") return t("chat.app.process.status.running");
  return t("chat.app.process.status.queued");
}

function renderProcessTrace() {
  const panel = $("#process-trace"), task = state.processTask;
  if (!task) {
    panel.hidden = true;
    return;
  }
  panel.hidden = false;
  const currentVersion = state.project?.spec.spec_version;
  const hasDeterministicRevision = task.status === "complete"
    && currentVersion
    && task.result_spec_version < currentVersion;
  $("#process-summary").textContent = hasDeterministicRevision
    ? t("chat.app.process.status.completeCurrent")
    : processStatusText(task);
  $("#process-model").textContent = hasDeterministicRevision
    ? t("chat.app.process.modelWithEngine", { model: task.model || t("chat.app.process.externalAgent") })
    : task.model || t("chat.app.process.connectingAgent");
  const eventMarkup = state.processEvents.map((event) => {
    const icon = event.status === "running" ? "loader-circle" : event.status === "complete" ? "circle-check" : event.status === "failed" ? "triangle-alert" : "circle";
    // Operation rows carry the typed op and its structured result; render the
    // verb as a badge and the outcome as a status chip so the trace reads like
    // a command history of the workbench.
    const op = event.metadata?.op, result = event.metadata?.result;
    if (op) {
      const badge = `<span class="op-badge" data-op-kind="${escapeHtml(op.kind)}">${escapeHtml(t(`chat.app.op.kind.${op.kind}`))}</span>`;
      const chip = result ? `<span class="op-chip" data-op-status="${escapeHtml(result.status)}">${escapeHtml(t(`chat.app.op.status.${result.status}`))}</span>` : "";
      return `<li class="process-event process-op ${event.status}" data-stage="${event.stage}" data-op-kind="${escapeHtml(op.kind)}"><i data-lucide="${icon}"></i><div><b>${badge}${escapeHtml(event.title)}${chip}</b><p>${escapeHtml(event.detail)}</p></div><time>${formatClock(event.updated_at)}</time></li>`;
    }
    if (event.stage === "modeling" && event.metadata?.progress != null) {
      // Agent-authored modeling streams real sub-steps; the bar reflects them.
      const progress = Math.max(0, Math.min(100, Number(event.metadata.progress)));
      const steps = Array.isArray(event.metadata.steps) ? event.metadata.steps : [];
      const bar = `<div class="modeling-progress" role="progressbar" aria-valuenow="${progress}" aria-valuemin="0" aria-valuemax="100"><div class="modeling-progress-fill" style="width:${progress}%"></div></div>`
        + (steps.length ? `<span class="modeling-steps">${steps.map((step, index) => `<i class="${progress >= ((index + 1) / steps.length) * 100 ? "done" : ""}">${escapeHtml(step)}</i>`).join("<b>·</b>")}</span>` : "");
      return `<li class="process-event modeling ${event.status}" data-stage="modeling"><i data-lucide="${icon}"></i><div><b>${escapeHtml(event.title)}</b><p>${escapeHtml(event.detail)}</p>${bar}</div><time>${formatClock(event.updated_at)}</time></li>`;
    }
    return `<li class="process-event ${event.status}" data-stage="${event.stage}"><i data-lucide="${icon}"></i><div><b>${escapeHtml(event.title)}</b><p>${escapeHtml(event.detail)}</p></div><time>${formatClock(event.updated_at)}</time></li>`;
  });
  if (hasDeterministicRevision) {
    const mepSummary = state.preview
      ? t("chat.app.process.deterministic.mepSummary", { points: formatNumber(state.preview.mep.points.length), routes: formatNumber(state.preview.mep.routes.length) })
      : "";
    const revisionBody = state.preview
      ? t("chat.app.process.deterministic.bodyWithMep", { version: currentVersion, mepSummary })
      : t("chat.app.process.deterministic.body", { version: currentVersion });
    eventMarkup.push(`<li class="process-event complete" data-stage="deterministic_revision"><i data-lucide="circle-check"></i><div><b>${escapeHtml(t("chat.app.process.deterministic.title"))}</b><p>${escapeHtml(revisionBody)}</p></div><time>${formatClock(state.project.spec.created_at)}</time></li>`);
  }
  $("#process-events").innerHTML = eventMarkup.join("");
  const list = $("#process-events");
  list.scrollTop = list.scrollHeight;
  refreshIcons();
}

function setComposerBusy(busy) {
  $("#message-input").disabled = Boolean(busy);
  $(".send-button").disabled = Boolean(busy);
}

function stopProcessPolling() {
  if (state.processPollTimer) window.clearTimeout(state.processPollTimer);
  state.processPollTimer = null;
}

function scheduleProcessPoll(taskId) {
  stopProcessPolling();
  state.processPollTimer = window.setTimeout(() => pollProcessTask(taskId), 600);
}

async function pollProcessTask(taskId) {
  const projectId = state.activeId;
  try {
    const [task, events] = await Promise.all([
      api(`/v1/projects/${projectId}/message-tasks/${taskId}`),
      api(`/v1/projects/${projectId}/message-tasks/${taskId}/events`),
    ]);
    if (state.activeId !== projectId || task.id !== taskId) return;
    state.processTask = task;
    state.processEvents = events;
    renderProcessTrace();
    if (["queued", "running"].includes(task.status)) {
      scheduleProcessPoll(taskId);
      return;
    }
    setComposerBusy(false);
    if (task.status === "complete") {
      showToast(t("chat.app.process.toast.complete"), "success", 2400);
      await loadProjects();
      await selectProject(projectId);
    } else if (task.status === "failed") {
      const detail = state.processEvents.findLast?.((event) => event.status === "failed");
      showToast(detail ? t("chat.app.process.toast.failedWithDetail", { detail: detail.detail }) : t("chat.app.process.toast.failed"), "error", 5200);
    }
  } catch (error) {
    setComposerBusy(false);
    showError(error);
  }
}

const MEMORY_KEY_LABELS = {
  door_height_mm: () => t("project.app.memory.key.doorHeight"), window_sill_height_mm: () => t("project.app.memory.key.windowSillHeight"), socket_height_mm: () => t("project.app.memory.key.socketHeight"), switch_height_mm: () => t("project.app.memory.key.switchHeight"),
  "context.area": () => t("project.app.memory.key.areaRange"), "context.floor_height": () => t("project.app.memory.key.floorHeight"),
  "context.structure": () => t("project.app.memory.key.structure"), "context.condition": () => t("project.app.memory.key.condition"),
  "context.kitchen": () => t("project.app.memory.key.kitchen"), "context.bathrooms": () => t("project.app.memory.key.bathrooms"),
};
const MEMORY_ENUM_LABELS = {
  frame: () => t("project.app.memory.enum.frame"), shear_wall: () => t("project.app.memory.enum.shearWall"), brick_concrete: () => t("project.app.memory.enum.brickConcrete"), steel: () => t("project.app.memory.enum.steel"),
  new: () => t("project.app.memory.enum.newBuild"), existing: () => t("project.app.memory.enum.existing"), closed: () => t("project.app.memory.enum.closedKitchen"), open: () => t("project.app.memory.enum.openKitchen"), semi_open: () => t("project.app.memory.enum.semiOpenKitchen"),
  unknown: () => t("project.app.memory.enum.unknown"),
};

// Backend memory items carry a language-neutral semantic_key; fall back to the legacy label key.
function memoryKeyLabel(item) {
  const semanticKey = item?.semantic_key;
  if (semanticKey && MEMORY_KEY_LABELS[semanticKey]) return MEMORY_KEY_LABELS[semanticKey]();
  const label = item?.label;
  if (label && MEMORY_KEY_LABELS[label]) return MEMORY_KEY_LABELS[label]();
  return label ?? "";
}

function memoryValueText(item) {
  const value = item.value;
  if (value === null || value === undefined) return t("app.app.value.unset");
  if (typeof value === "object" && !Array.isArray(value) && "min_m2" in value) {
    const min = Number(value.min_m2), max = Number(value.max_m2);
    const fmt = (number) => (Number.isInteger(number) ? String(number) : number.toFixed(1));
    return min === max ? t("project.app.memory.areaSingle", { area: fmt(min) }) : t("project.app.memory.areaRange", { range: `${fmt(min)}–${fmt(max)}` });
  }
  if (typeof value === "object" && !Array.isArray(value) && "count" in value) {
    const locations = (value.locations || []).join(t("app.app.listSeparator"));
    return t("project.app.memory.bathrooms", { count: value.count, locations: locations ? t("project.app.memory.withLocations", { locations }) : "" });
  }
  if (typeof value === "string") return MEMORY_ENUM_LABELS[value] ? MEMORY_ENUM_LABELS[value]() : value;
  if (Array.isArray(value)) return value.map((entry) => (MEMORY_ENUM_LABELS[entry] ? MEMORY_ENUM_LABELS[entry]() : entry)).join(t("app.app.listSeparator"));
  if (/_mm$/.test(item.semantic_key || "") || /_mm$/.test(item.label || "")) return `${value} mm`;
  return String(value);
}

function renderMemory(memories) {
  state.memories = memories || [];
  const groups = [
    ["fact", () => t("project.app.memory.group.fact")], ["assumption", () => t("project.app.memory.group.assumption")],
    ["decision", () => t("project.app.memory.group.decision")], ["pending", () => t("project.app.memory.group.pending")],
  ];
  const active = state.memories.filter((item) => item.status === "active");
  const level = (item) => (String(item.semantic_key || "").startsWith("/project_context/") ? 0 : 1);
  $("#memory-grid").innerHTML = groups.map(([kind, label]) => {
    const items = active.filter((item) => item.category === kind).sort((left, right) => (kind === "assumption" ? level(left) - level(right) : 0));
    const rows = items.length
      ? kind === "pending"
        ? `<div class="memory-items memory-notes">${items.map((item) => `<div class="memory-note"><p class="memory-note-title">${escapeHtml(item.label)}</p>${item.value ? `<p class="memory-note-why">${escapeHtml(memoryValueText(item))}</p>` : ""}</div>`).join("")}</div>`
        : `<div class="memory-items">${items.map((item) => `<div class="memory-item"><span class="memory-key">${escapeHtml(memoryKeyLabel(item))}</span><span class="memory-val">${escapeHtml(memoryValueText(item))}</span></div>`).join("")}</div>`
      : `<p class="memory-empty">${escapeHtml(t("project.app.memory.empty"))}</p>`;
    return `<div class="memory-group" data-kind="${kind}"><header><h3>${escapeHtml(label())}</h3><span class="memory-count">${items.length}</span></header>${rows}</div>`;
  }).join("");
}

function workflowStatusText(status) {
  switch (status) {
    case "complete": return t("chat.app.workflow.stage.complete");
    case "in_progress": return t("chat.app.workflow.stage.inProgress");
    case "blocked": return t("chat.app.workflow.stage.blocked");
    case "ready": return t("chat.app.workflow.stage.ready");
    default: return status;
  }
}

function renderWorkflow(workflow) {
  const panel = $("#workflow-panel");
  if (!panel || !workflow) return;
  state.workflowShown = workflow;
  panel.hidden = false;
  const overall = {
    complete: { text: t("chat.app.workflow.overall.complete"), tone: "ok" },
    in_progress: { text: t("chat.app.workflow.overall.inProgress"), tone: "accent" },
    blocked: { text: t("chat.app.workflow.overall.blocked"), tone: "warn" },
  }[workflow.overall_status] || { text: workflow.overall_status, tone: "neutral" };
  const statusEl = $("#workflow-status");
  statusEl.textContent = overall.text;
  statusEl.dataset.tone = overall.tone;
  $("#workflow-next").textContent = workflow.next_action;
  $("#workflow-stages").innerHTML = workflow.stages.map((item, index) => `
    <article class="workflow-stage ${item.status}${item.blocking ? " blocking" : ""}">
      <div class="workflow-stage-rail"><div class="workflow-stage-index">${index + 1}</div></div>
      <div class="workflow-stage-body"><div class="workflow-stage-head"><b>${escapeHtml(item.label)}</b><span class="stage-status">${escapeHtml(workflowStatusText(item.status))}</span></div>
      <p>${escapeHtml(item.summary)}</p><small><span class="stage-next">${escapeHtml(item.next_action)}</span><span class="stage-evidence">${escapeHtml(t("chat.app.workflow.evidence", { count: item.evidence_count }))}</span></small></div>
    </article>`).join("");
}

function artifactIcon(item) {
  if (item.kind === "image") return "image";
  if (item.kind === "dwg" || item.format === "dwg" || item.format === "dxf") return "drafting-compass";
  return "file-text";
}

function renderReferenceImages() {
  const references = state.drawingFiles.filter(
    (item) => item.discipline === "reference_render" && item.kind === "image"
  );
  const band = $("#reference-band");
  band.hidden = references.length === 0;
  $("#reference-count").textContent = t("cad.app.drawings.referenceCount", { count: references.length });
  $("#reference-list").innerHTML = references
    .map(
      (item) => `<a href="${item.download_url}" target="_blank" rel="noopener" title="${escapeHtml(item.original_name)}"><img src="${item.download_url}" alt="${escapeHtml(item.original_name)}" loading="lazy"><span>${escapeHtml(item.original_name)}</span></a>`
    )
    .join("");
}

const CAD_INGESTION_STATUS_LABELS = {
  processing: () => t("cad.app.ingest.status.processing"), ready: () => t("cad.app.ingest.status.ready"),
  confirmed: () => t("cad.app.ingest.status.confirmed"), failed: () => t("cad.app.ingest.status.failed"),
};

function drawingDisciplineLabel(discipline) {
  if (discipline === "floor_plan") return t("cad.app.disciplines.floorPlan");
  if (discipline === "reference_render") return t("cad.app.disciplines.referenceRender");
  return t("cad.app.disciplines.construction");
}

function renderDrawingFiles() {
  const list = $("#drawing-file-list");
  $("#drawing-file-count").textContent = t("cad.app.drawings.fileCount", { count: state.drawingFiles.length });
  list.innerHTML = state.drawingFiles.length
    ? state.drawingFiles.map((item) => {
      const ingestion = state.cadIngestions.find((candidate) => candidate.file_id === item.id);
      const status = ingestion
        ? (CAD_INGESTION_STATUS_LABELS[ingestion.status] ? CAD_INGESTION_STATUS_LABELS[ingestion.status]() : "")
        : t("cad.app.ingest.status.unparsed");
      const action = item.kind === "dwg"
        ? ingestion
          ? `<button type="button" data-show-cad="${ingestion.id}">${escapeHtml(ingestion.status === "confirmed" ? t("cad.app.ingest.action.view") : t("cad.app.ingest.action.candidates"))}</button>`
          : `<button type="button" data-ingest-file="${item.id}">${escapeHtml(t("cad.app.ingest.action.analyze"))}</button>`
        : "";
      return `<div class="artifact-row"><i data-lucide="${artifactIcon(item)}"></i><span><b>${escapeHtml(item.original_name)}</b><small>${escapeHtml(drawingDisciplineLabel(item.discipline))} · ${formatBytes(item.size_bytes)} · ${formatTime(item.created_at)}${item.kind === "dwg" ? ` · ${escapeHtml(status)}` : ""}</small></span><span class="artifact-actions">${action}<a href="${item.download_url}" title="${escapeHtml(t("cad.app.drawings.downloadOriginalTitle"))}">${escapeHtml(t("cad.app.drawings.download"))}</a></span></div>`;
    }).join("")
    : `<div class="artifact-empty">${escapeHtml(t("cad.app.drawings.empty"))}</div>`;
  list.querySelectorAll("[data-ingest-file]").forEach((button) => button.addEventListener("click", () => analyzeCadFile(button.dataset.ingestFile, button)));
  list.querySelectorAll("[data-show-cad]").forEach((button) => button.addEventListener("click", () => {
    state.selectedCadIngestion = state.cadIngestions.find((item) => item.id === button.dataset.showCad) || null;
    renderCadAnalysis();
  }));
  refreshIcons();
}

function renderCadAnalysis() {
  const panel = $("#cad-analysis"), ingestion = state.selectedCadIngestion;
  if (!ingestion) {
    panel.hidden = true;
    panel.innerHTML = "";
    return;
  }
  panel.hidden = false;
  const semantic = ingestion.semantic;
  const selected = ingestion.confirmed_candidate_id || semantic?.recommended_candidate_id || ingestion.candidates[0]?.id;
  const mappingCounts = (semantic?.layer_mappings || []).reduce((counts, item) => {
    counts[item.category] = (counts[item.category] || 0) + 1;
    return counts;
  }, {});
  const candidatesMarkup = ingestion.candidates.map((candidate) => {
    const details = [
      t("cad.app.candidate.entities", { count: candidate.entity_count }),
      candidate.geometry_truncated ? t("cad.app.candidate.truncated") : "",
      candidate.id === semantic?.recommended_candidate_id ? t("cad.app.candidate.recommended") : "",
    ].filter(Boolean).join(t("app.app.dotSeparator"));
    const candidateMeta = `${formatNumber(candidate.width_mm)} × ${formatNumber(candidate.height_mm)} mm · ${details}`;
    return `<label class="cad-candidate"><input type="radio" name="cad-candidate" value="${candidate.id}" ${candidate.id === selected ? "checked" : ""} ${ingestion.status === "confirmed" ? "disabled" : ""}><img src="${candidate.preview_url}" alt="${escapeHtml(candidate.label)}"><span><b>${escapeHtml(candidate.label)}</b><small>${escapeHtml(candidateMeta)}</small></span></label>`;
  }).join("");
  const mappings = Object.entries(mappingCounts).map(([key, value]) => `${key} ${value}`).join(t("app.app.dotSeparator")) || t("cad.app.analysis.noMappings");
  const analysisMeta = t("cad.app.analysis.meta", {
    modelEntities: formatNumber(ingestion.model_entity_count),
    parsedEntities: formatNumber(ingestion.parsed_entity_count || ingestion.model_entity_count),
    blockRefs: formatNumber(ingestion.insert_count || 0),
    layerMappings: formatNumber(semantic?.layer_mappings.length || 0),
    mappings,
  });
  const truncatedWarning = ingestion.geometry_truncated
    ? `<p class="cad-analysis-warning">${escapeHtml(t("cad.app.analysis.geometryTruncated", { count: ingestion.parsed_entity_count }))}</p>`
    : "";
  const semanticWarnings = (semantic?.warnings || []).length
    ? `<p class="cad-analysis-warning">${(semantic.warnings || []).map(escapeHtml).join(t("app.app.dotSeparator"))}</p>`
    : "";
  panel.innerHTML = `<div class="dialog-section-head"><b>${escapeHtml(t("cad.app.analysis.title"))}</b><span>${escapeHtml(ingestion.model || t("cad.app.analysis.defaultModel"))}</span></div>
    <p class="cad-analysis-summary">${escapeHtml(semantic?.drawing_summary || ingestion.error || t("cad.app.analysis.waiting"))}</p>
    <div class="cad-candidates">${candidatesMarkup}</div>
    <p class="cad-analysis-meta">${escapeHtml(analysisMeta)}</p>
    ${truncatedWarning}
    ${semanticWarnings}
    <div class="cad-confirm-row"><span>${escapeHtml(t("cad.app.analysis.confirmNote"))}</span><button type="button" class="primary" id="confirm-cad" ${ingestion.status === "confirmed" ? "disabled" : ""}>${escapeHtml(ingestion.status === "confirmed" ? t("cad.app.analysis.confirmed") : t("cad.app.analysis.confirm"))}</button></div>`;
  $("#confirm-cad")?.addEventListener("click", confirmCadCandidate);
}

async function analyzeCadFile(fileId, button) {
  const feedback = $("#import-feedback");
  feedback.classList.remove("error");
  button.disabled = true;
  setText(button, "cad.app.ingest.action.parsing");
  try {
    const ingestion = await api(`/v1/projects/${state.activeId}/files/${fileId}/cad-ingestions`, { method: "POST" });
    state.cadIngestions = await api(`/v1/projects/${state.activeId}/cad-ingestions`);
    state.selectedCadIngestion = ingestion;
    renderDrawingFiles();
    renderCadAnalysis();
    setText(feedback, "cad.app.ingest.auditComplete", {
      modelEntities: formatNumber(ingestion.model_entity_count),
      parsedEntities: formatNumber(ingestion.parsed_entity_count || ingestion.model_entity_count),
      blockRefs: formatNumber(ingestion.insert_count || 0),
      candidates: formatNumber(ingestion.candidates.length),
    });
  } catch (error) {
    setRawText(feedback, error.message);
    feedback.classList.add("error");
    button.disabled = false;
    setText(button, "cad.app.ingest.action.retry");
  }
}

async function confirmCadCandidate() {
  const ingestion = state.selectedCadIngestion;
  const selected = $('#cad-analysis input[name="cad-candidate"]:checked');
  if (!ingestion || !selected || !state.project) return;
  const button = $("#confirm-cad"), feedback = $("#import-feedback");
  button.disabled = true;
  setText(button, "cad.app.ingest.action.writing");
  try {
    await api(`/v1/projects/${state.activeId}/cad-ingestions/${ingestion.id}/confirm`, {
      method: "POST",
      body: JSON.stringify({ candidate_id: selected.value, base_spec_version: state.project.spec.spec_version }),
    });
    setText(feedback, "cad.app.ingest.confirmed");
    await loadProjects();
    await selectProject(state.activeId);
  } catch (error) {
    setRawText(feedback, error.message);
    feedback.classList.add("error");
    button.disabled = false;
    setText(button, "cad.app.analysis.confirm");
  }
}

function renderDrawingExports() {
  const list = $("#drawing-export-list");
  $("#drawing-export-count").textContent = t("cad.app.drawings.fileCount", { count: state.drawingExports.length });
  list.innerHTML = state.drawingExports.length
    ? state.drawingExports.slice(0, 8).map((item) => `<div class="artifact-row"><i data-lucide="${artifactIcon(item)}"></i><span><b>${escapeHtml(item.filename)}</b><small>${item.sheet} · ${item.scale} · v${item.spec_version} · ${formatBytes(item.size_bytes)}</small></span><a href="${item.download_url}" title="${escapeHtml(t("cad.app.exports.downloadTitle"))}">${escapeHtml(t("cad.app.drawings.download"))}</a></div>`).join("")
    : `<div class="artifact-empty">${escapeHtml(t("cad.app.exports.empty"))}</div>`;
  refreshIcons();
}

function renderSelectedDrawingFiles() {
  const files = [...$("#drawing-files").files];
  if (files.length) setRawText("#selected-files", files.map((file) => `${file.name} (${formatBytes(file.size)})`).join(t("app.app.dotSeparator")));
  else setText("#selected-files", "cad.app.drawings.noSelection");
}

async function openImportDialog() {
  if (!state.project) return;
  setRawText("#import-feedback", "");
  renderDrawingFiles();
  renderCadAnalysis();
  $("#import-drawing-dialog").showModal();
}

async function openExportDialog() {
  if (!state.project) return;
  setRawText("#export-feedback", "");
  $("#export-spec-version").textContent = t("app.exportDialog.currentSpec");
  try {
    state.autocadInfo = await api("/v1/system/autocad");
  } catch (error) {
    state.autocadInfo = { dwg_export_available: false };
  }
  const dwgInput = $('#dwg-format-option input[value="dwg"]');
  dwgInput.disabled = !state.autocadInfo.dwg_export_available;
  setTextFn("#dwg-format-note", () => (state.autocadInfo.dwg_export_available
    ? t("cad.app.export.convertedVia", { converter: state.autocadInfo.dwg_converter === "oda" ? "ODA 27.1" : "AutoCAD Core" })
    : t("cad.app.export.dwgUnavailable")));
  if (dwgInput.disabled && dwgInput.checked) $('#export-drawing-form input[value="pdf"]').checked = true;
  renderDrawingExports();
  $("#export-drawing-dialog").showModal();
}

async function uploadDrawingFiles(event) {
  event.preventDefault();
  const files = [...$("#drawing-files").files];
  const feedback = $("#import-feedback"), submit = $("#upload-drawings");
  feedback.classList.remove("error");
  if (!files.length) {
    setText(feedback, "cad.app.upload.noFiles");
    feedback.classList.add("error");
    return;
  }
  submit.disabled = true;
  setText(submit, "cad.app.upload.progress", { current: formatNumber(0), total: formatNumber(files.length) });
  try {
    for (let index = 0; index < files.length; index += 1) {
      setText(submit, "cad.app.upload.progress", { current: formatNumber(index + 1), total: formatNumber(files.length) });
      const body = new FormData();
      body.append("discipline", $("#drawing-discipline").value);
      body.append("file", files[index]);
      await api(`/v1/projects/${state.activeId}/files`, { method: "POST", body });
    }
    state.drawingFiles = await api(`/v1/projects/${state.activeId}/files`);
    state.cadIngestions = await api(`/v1/projects/${state.activeId}/cad-ingestions`);
    renderDrawingFiles();
    renderReferenceImages();
    $("#drawing-files").value = "";
    renderSelectedDrawingFiles();
    setText(feedback, "cad.app.upload.saved", { count: files.length });
  } catch (error) {
    setRawText(feedback, error.message);
    feedback.classList.add("error");
  } finally {
    submit.disabled = false;
    setText(submit, "cad.app.upload.submit");
  }
}

async function exportDrawing(event) {
  event.preventDefault();
  const format = $('#export-drawing-form input[name="export-format"]:checked').value;
  const feedback = $("#export-feedback"), submit = $("#generate-export");
  feedback.classList.remove("error");
  submit.disabled = true;
  setText(submit, format === "dwg" ? "cad.app.export.convertingDwg" : "cad.app.export.layoutPdf");
  try {
    const artifact = await api(`/v1/projects/${state.activeId}/exports`, {
      method: "POST",
      body: JSON.stringify({ format }),
    });
    state.drawingExports = await api(`/v1/projects/${state.activeId}/exports`);
    renderDrawingExports();
    setText(feedback, "cad.app.export.generated", { filename: artifact.filename, sheet: artifact.sheet, scale: artifact.scale });
    const link = document.createElement("a");
    link.href = artifact.download_url;
    link.download = artifact.filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
  } catch (error) {
    setRawText(feedback, error.message);
    feedback.classList.add("error");
  } finally {
    submit.disabled = false;
    setText(submit, "cad.app.export.submit");
  }
}

function svgPoint(point, width, height, pad = 56) {
  const scale = Math.min((900 - pad * 2) / width, (620 - pad * 2) / height);
  return [pad + point.x_mm * scale, pad + point.y_mm * scale, scale];
}

const CAD_LAYER_DEFS = {
  "A-ROOM": [() => t("cad.app.layer.room"), "#CFC5B2"], "A-BASE": [() => t("cad.app.layer.base"), "#B8B0A0"], "A-WALL": [() => t("cad.app.layer.wall"), "#1F1D1A"],
  "A-DOOR": [() => t("cad.app.layer.door"), "#B15F3F"], "A-WINDOW": [() => t("cad.app.layer.window"), "#4B7D96"],
  "A-DIMS": [() => t("cad.app.layer.dims"), "#8A8375"], "A-FURN": [() => t("cad.app.layer.furniture"), "#A79E8D"],
  "A-STRUCT": [() => t("cad.app.layer.structure"), "#3A3833"], "A-IMPORT": [() => t("cad.app.layer.import"), "#C2BAAE"],
  "P-COLD": [() => t("cad.app.layer.coldWater"), "#3D7EA6"],
  "P-HOT": [() => t("cad.app.layer.hotWater"), "#C05B4A"], "P-DRAIN": [() => t("cad.app.layer.drainage"), "#7C8580"],
  "E-POWER": [() => t("cad.app.layer.power"), "#C08A2E"], "E-WEAK": [() => t("cad.app.layer.weakCurrent"), "#7D6BA8"],
  "G-GAS": [() => t("cad.app.layer.gas"), "#3E9273"],
};

function cadLayerLabel(name) {
  return CAD_LAYER_DEFS[name] ? CAD_LAYER_DEFS[name][0]() : name;
}

const CAD_IMPORT_DEFAULT_VISIBILITY = {
  "A-WALL": true,
  "A-DOOR": true,
  "A-WINDOW": true,
  "A-STRUCT": false,
  "A-DIMS": false,
  "A-FURN": false,
  "A-IMPORT": false,
};

const MEP_LAYERS = {
  cold_water: "P-COLD", hot_water: "P-HOT", drainage: "P-DRAIN",
  power: "E-POWER", weak_current: "E-WEAK", gas: "G-GAS",
};

const MEP_COLORS = {
  cold_water: "#3D7EA6", hot_water: "#C05B4A", drainage: "#7C8580",
  power: "#C08A2E", weak_current: "#7D6BA8", gas: "#3E9273",
};

const MEP_FILTER_SYSTEMS = {
  all: Object.keys(MEP_LAYERS),
  water: ["cold_water", "hot_water", "drainage"],
  power: ["power"], weak: ["weak_current"], gas: ["gas"],
};

function activeMepSystems() {
  return MEP_FILTER_SYSTEMS[state.mepFilter] || MEP_FILTER_SYSTEMS.all;
}

function renderMepLegend() {
  const legend = $("#mep-legend");
  const visible = state.cadView === "mep";
  legend.hidden = !visible;
  if (!visible) return;
  legend.innerHTML = activeMepSystems().map((system) => {
    const layer = MEP_LAYERS[system];
    return `<span><i style="background:${MEP_COLORS[system]}"></i>${escapeHtml(cadLayerLabel(layer))}</span>`;
  }).join("");
}

function setMepFilter(filter) {
  state.mepFilter = filter in MEP_FILTER_SYSTEMS ? filter : "all";
  $$('[data-mep-filter]').forEach((button) => button.classList.toggle("active", button.dataset.mepFilter === state.mepFilter));
  if (state.cadView === "mep") compileCad();
}

function mepPointSymbol(point, x, y, color, attrs) {
  const kind = String(point.point_kind || "terminal").toLowerCase();
  if (point.system === "cold_water" || point.system === "hot_water") {
    if (kind.includes("manifold") || kind.includes("meter") || kind.includes("source")) {
      return `<g ${attrs}><rect x="${x - 5}" y="${y - 5}" width="10" height="10" fill="white" stroke="${color}" stroke-width="2.2" vector-effect="non-scaling-stroke"/><path d="M${x - 3} ${y}H${x + 3}" stroke="${color}" vector-effect="non-scaling-stroke"/></g>`;
    }
    return `<g ${attrs}><path d="M${x} ${y - 6}L${x + 5.5} ${y + 4.5}H${x - 5.5}Z" fill="white" stroke="${color}" stroke-width="2.2" vector-effect="non-scaling-stroke"/></g>`;
  }
  if (point.system === "drainage") {
    return `<g ${attrs}><path d="M${x} ${y - 6}L${x + 6} ${y}L${x} ${y + 6}L${x - 6} ${y}Z" fill="white" stroke="${color}" stroke-width="2.2" vector-effect="non-scaling-stroke"/><circle cx="${x}" cy="${y}" r="1.5" fill="${color}"/></g>`;
  }
  if (point.system === "weak_current") {
    return `<g ${attrs}><rect x="${x - 5}" y="${y - 5}" width="10" height="10" fill="white" stroke="${color}" stroke-width="2" vector-effect="non-scaling-stroke"/><rect x="${x - 2}" y="${y - 2}" width="4" height="4" fill="none" stroke="${color}" vector-effect="non-scaling-stroke"/></g>`;
  }
  if (point.system === "gas") {
    return `<g ${attrs}><path d="M${x - 5} ${y - 3}L${x} ${y - 6}L${x + 5} ${y - 3}V${y + 3}L${x} ${y + 6}L${x - 5} ${y + 3}Z" fill="white" stroke="${color}" stroke-width="2" vector-effect="non-scaling-stroke"/><text x="${x}" y="${y + 2.5}" text-anchor="middle" fill="${color}" font-size="7" font-weight="700">G</text></g>`;
  }
  const sourceLight = point.provenance === "source_drawing" && point.id.startsWith("mep_source_light_");
  return sourceLight
    ? `<g ${attrs}><circle cx="${x}" cy="${y}" r="4" fill="white" stroke="${color}" stroke-width="1.8" vector-effect="non-scaling-stroke"/><path d="M${x - 3} ${y}H${x + 3}M${x} ${y - 3}V${y + 3}" stroke="${color}" vector-effect="non-scaling-stroke"/></g>`
    : `<g ${attrs}><circle cx="${x}" cy="${y}" r="5" fill="white" stroke="${color}" stroke-width="2.5" vector-effect="non-scaling-stroke"/><path d="M${x - 2.5} ${y}H${x + 2.5}" stroke="${color}" vector-effect="non-scaling-stroke"/></g>`;
}

function rememberCadObject(id, data) {
  state.cadObjects.set(id, { id, ...data });
  return `data-object-id="${id}"`;
}

function cadGrid() {
  return `<defs><pattern id="minor-grid" width="10" height="10" patternUnits="userSpaceOnUse"><path d="M10 0H0V10" fill="none" stroke="#EFEBE1" stroke-width=".6"/></pattern><pattern id="major-grid" width="50" height="50" patternUnits="userSpaceOnUse"><rect width="50" height="50" fill="url(#minor-grid)"/><path d="M50 0H0V50" fill="none" stroke="#E3DDD0" stroke-width=".8"/></pattern></defs><rect x="-2000" y="-2000" width="5000" height="5000" fill="url(#major-grid)"/>`;
}

function architectureSvg() {
  const { width_mm: width, height_mm: height, construction } = state.preview;
  if (construction.source === "cad_import" && construction.cad_entities.length) {
    const categoryLayers = {
      wall: "A-WALL", structure: "A-STRUCT", door: "A-DOOR", window: "A-WINDOW",
      dimension: "A-DIMS", furniture: "A-FURN", fixture: "A-FURN",
      annotation: "A-IMPORT", room_label: "A-IMPORT", other: "A-IMPORT",
    };
    const parts = [cadGrid()];
    Object.keys(CAD_LAYER_DEFS).filter((name) => name.startsWith("A-")).forEach((layer) => {
      parts.push(`<g data-layer="${layer}">`);
      construction.cad_entities.filter((entity) => (categoryLayers[entity.category] || "A-IMPORT") === layer).forEach((entity) => {
        const points = entity.points.map((point) => svgPoint(point, width, height).slice(0, 2).join(",")).join(" ");
        const [, color] = CAD_LAYER_DEFS[layer];
        const attrs = rememberCadObject(entity.id, {
          [t("cad.app.prop.layer")]: layer, [t("cad.app.prop.sourceLayer")]: entity.source_layer, [t("cad.app.prop.type")]: cadLayerLabel(layer),
          [t("cad.app.prop.category")]: entity.category, [t("cad.app.prop.points")]: entity.points.length,
        });
        parts.push(`<polyline ${attrs} points="${points}" fill="none" stroke="${color}" stroke-width="${["A-WALL", "A-STRUCT"].includes(layer) ? 1.8 : 1}" vector-effect="non-scaling-stroke" ${entity.closed ? `data-closed="true"` : ""}/>`);
      });
      parts.push(`</g>`);
    });
    parts.push(`<g id="cad-measure-layer"></g>`);
    return parts.join("");
  }
  const parts = [cadGrid(), `<g data-layer="A-ROOM">`];
  construction.rooms.forEach((room, index) => {
    const points = room.boundary.map((point) => svgPoint(point, width, height).slice(0, 2).join(",")).join(" ");
    const xs = room.boundary.map((point) => point.x_mm), ys = room.boundary.map((point) => point.y_mm);
    const area = Math.abs(room.boundary.reduce((sum, point, i) => {
      const next = room.boundary[(i + 1) % room.boundary.length];
      return sum + point.x_mm * next.y_mm - next.x_mm * point.y_mm;
    }, 0)) / 2_000_000;
    const center = svgPoint({ x_mm: (Math.min(...xs) + Math.max(...xs)) / 2, y_mm: (Math.min(...ys) + Math.max(...ys)) / 2 }, width, height);
    const attrs = rememberCadObject(room.id, {
      [t("cad.app.prop.layer")]: "A-ROOM", [t("cad.app.prop.type")]: cadLayerLabel("A-ROOM"), [t("cad.app.prop.name")]: room.name,
      [t("cad.app.prop.usage")]: room.type, [t("cad.app.prop.area")]: t("cad.app.room.area", { area: area.toFixed(2) }),
    });
    const roomFill = room.type === "courtyard" ? "#EEF1E6" : index % 2 ? "#FAF8F3" : "#F3F0E8";
    parts.push(`<g ${attrs}><polygon points="${points}" fill="${roomFill}" stroke="none"/><text x="${center[0]}" y="${center[1]}" text-anchor="middle" fill="#2B2A25" font-size="13" font-weight="650">${escapeHtml(room.name)}</text><text x="${center[0]}" y="${center[1] + 17}" text-anchor="middle" fill="#7B7568" font-size="9">${escapeHtml(t("cad.app.room.area", { area: area.toFixed(1) }))}</text></g>`);
  });
  parts.push(`</g><g data-layer="A-WALL">`);
  construction.walls.forEach((wall) => {
    const [x1, y1, scale] = svgPoint(wall.start, width, height), [x2, y2] = svgPoint(wall.end, width, height);
    const length = Math.hypot(wall.end.x_mm - wall.start.x_mm, wall.end.y_mm - wall.start.y_mm);
    const attrs = rememberCadObject(wall.id, {
      [t("cad.app.prop.layer")]: "A-WALL", [t("cad.app.prop.type")]: cadLayerLabel("A-WALL"),
      [t("cad.app.prop.length")]: `${length.toFixed(0)} mm`, [t("cad.app.prop.thickness")]: `${wall.width_mm} mm`,
    });
    parts.push(`<line ${attrs} x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#1F1D1A" stroke-width="${Math.max(5, wall.width_mm * scale)}" stroke-linecap="square"/>`);
  });
  parts.push(`</g><g data-layer="A-DOOR">`);
  construction.openings.filter((opening) => opening.kind === "door").forEach((opening) => {
    const [x, y, scale] = svgPoint(opening.position, width, height), length = opening.width_mm * scale;
    const attrs = rememberCadObject(opening.id, {
      [t("cad.app.prop.layer")]: "A-DOOR", [t("cad.app.prop.type")]: t("cad.app.prop.doorOpening"),
      [t("cad.app.prop.width")]: `${opening.width_mm} mm`, [t("cad.app.prop.rotation")]: `${opening.rotation_deg}°`,
    });
    parts.push(`<path ${attrs} d="M${x} ${y} l${opening.rotation_deg ? 0 : length} ${opening.rotation_deg ? length : 0} M${x} ${y} A${length} ${length} 0 0 1 ${x + (opening.rotation_deg ? length : 0)} ${y + (opening.rotation_deg ? 0 : length)}" fill="none" stroke="#B15F3F" stroke-width="2" vector-effect="non-scaling-stroke"/>`);
  });
  parts.push(`</g><g data-layer="A-WINDOW">`);
  construction.openings.filter((opening) => opening.kind === "window").forEach((opening) => {
    const [x, y, scale] = svgPoint(opening.position, width, height), length = opening.width_mm * scale;
    const attrs = rememberCadObject(opening.id, {
      [t("cad.app.prop.layer")]: "A-WINDOW", [t("cad.app.prop.type")]: cadLayerLabel("A-WINDOW"), [t("cad.app.prop.width")]: `${opening.width_mm} mm`,
    });
    parts.push(`<line ${attrs} x1="${x - length / 2}" y1="${y}" x2="${x + length / 2}" y2="${y}" stroke="#4B7D96" stroke-width="6" vector-effect="non-scaling-stroke"/>`);
  });
  const origin = svgPoint({ x_mm: 0, y_mm: height }, width, height), right = svgPoint({ x_mm: width, y_mm: height }, width, height);
  parts.push(`</g><g data-layer="A-DIMS"><line x1="${origin[0]}" y1="${origin[1] + 28}" x2="${right[0]}" y2="${right[1] + 28}" stroke="#8A8375" vector-effect="non-scaling-stroke"/><text x="${(origin[0] + right[0]) / 2}" y="${origin[1] + 44}" text-anchor="middle" font-size="10" fill="#6E685C">${width} mm</text></g><g id="cad-measure-layer"></g>`);
  return parts.join("");
}

function mepSvg() {
  const { width_mm: width, height_mm: height, construction, mep } = state.preview;
  const backgroundLayer = construction.source === "cad_import" ? "A-BASE" : "A-ROOM";
  const parts = [cadGrid(), `<g data-layer="${backgroundLayer}" opacity=".72">`];
  if (construction.source === "cad_import") {
    construction.cad_entities
      .filter((entity) => ["wall", "door", "window"].includes(entity.category))
      .forEach((entity) => {
        const points = entity.points.map((point) => svgPoint(point, width, height).slice(0, 2).join(",")).join(" ");
        parts.push(`<polyline points="${points}" fill="none" stroke="#A79F91" stroke-width=".9" vector-effect="non-scaling-stroke" ${entity.closed ? `data-closed="true"` : ""}/>`);
      });
  } else {
    construction.rooms.forEach((room) => parts.push(`<polygon points="${room.boundary.map((point) => svgPoint(point, width, height).slice(0, 2).join(",")).join(" ")}" fill="#FAF8F3" stroke="#D3CCBE" vector-effect="non-scaling-stroke"/>`));
  }
  parts.push(`</g>`);
  activeMepSystems().forEach((system) => {
    parts.push(`<g data-layer="${MEP_LAYERS[system]}">`);
    mep.routes.filter((route) => route.system === system).forEach((route) => {
      const points = route.points.map((point) => svgPoint(point, width, height).slice(0, 2).join(",")).join(" ");
      const attrs = rememberCadObject(route.id, {
        [t("cad.app.prop.layer")]: MEP_LAYERS[system], [t("cad.app.prop.type")]: t("cad.app.prop.route"), [t("cad.app.prop.system")]: system,
        [t("cad.app.prop.name")]: route.label, [t("cad.app.prop.routeKind")]: route.route_kind, [t("cad.app.prop.circuit")]: route.circuit_id || "-",
        [t("cad.app.prop.knowledgeRefs")]: (route.knowledge_refs || []).join(t("app.app.listSeparator")) || "-",
        [t("cad.app.prop.source")]: route.provenance === "source_drawing" ? t("cad.app.prop.sourceDrawing") : t("cad.app.prop.ruleSuggestion"),
        [t("cad.app.prop.confidence")]: `${Math.round(route.confidence * 100)}%`,
        [t("cad.app.prop.diameter")]: route.diameter_mm ? `DN${route.diameter_mm}` : "-", [t("cad.app.prop.slope")]: route.slope ?? "-",
      });
      const dash = route.provenance === "rule_generated" ? "9 4" : system === "weak_current" ? "7 5" : "none";
      parts.push(`<polyline ${attrs} points="${points}" fill="none" stroke="${MEP_COLORS[system]}" stroke-width="3" stroke-linejoin="round" stroke-dasharray="${dash}" vector-effect="non-scaling-stroke"/>`);
    });
    mep.points.filter((point) => point.system === system).forEach((point) => {
      const [x, y] = svgPoint(point.position, width, height);
      const attrs = rememberCadObject(point.id, {
        [t("cad.app.prop.layer")]: MEP_LAYERS[system], [t("cad.app.prop.type")]: t("cad.app.prop.point"), [t("cad.app.prop.pointKind")]: point.point_kind,
        [t("cad.app.prop.system")]: system, [t("cad.app.prop.name")]: point.label, [t("cad.app.prop.circuit")]: point.circuit_id || "-",
        [t("cad.app.prop.knowledgeRefs")]: (point.knowledge_refs || []).join(t("app.app.listSeparator")) || "-",
        [t("cad.app.prop.source")]: point.provenance === "source_drawing" ? t("cad.app.prop.sourceDrawing") : t("cad.app.prop.ruleSuggestion"),
        [t("cad.app.prop.confidence")]: `${Math.round(point.confidence * 100)}%`, [t("cad.app.prop.elevation")]: `${point.elevation_mm} mm`,
      });
      parts.push(mepPointSymbol(point, x, y, MEP_COLORS[system], attrs));
    });
    parts.push(`</g>`);
  });
  parts.push(`<g id="cad-measure-layer"></g>`);
  return parts.join("");
}

function compileCad(options = {}) {
  if (!state.preview) return;
  const preserveView = Boolean(options.preserveView);
  state.cadObjects.clear();
  if (!preserveView) {
    state.cadSelected = null;
    state.measurePoints = [];
  }
  $("#drawing").innerHTML = state.cadView === "architecture" ? architectureSvg() : mepSvg();
  $("#mep-system-filter").hidden = state.cadView !== "mep";
  renderMepLegend();
  if (!preserveView) fitCad();
  else setCadViewBox();
  renderCadLayers();
  if (preserveView) {
    // Language switch only: keep the pan/zoom box, selection and measurement overlay.
    if (state.cadSelected) {
      const selectedEl = [...document.querySelectorAll("#drawing [data-object-id]")].find((el) => el.dataset.objectId === state.cadSelected);
      selectedEl?.classList.add("cad-selected");
    }
    updateMeasurement();
    renderCadProperties(state.cadSelected ? state.cadObjects.get(state.cadSelected) || null : null);
  } else {
    renderCadProperties(null);
  }
  $("#empty-state").classList.add("hidden");
  if (preserveView) return;
  if (state.cadView === "architecture") {
    const openings = state.preview.construction.openings;
    const eligible = openings.filter((opening) => opening.eligible_for_blender !== false).length;
    setText("#cad-status", "cad.app.status.architecture", { openings: formatNumber(openings.length), eligible: formatNumber(eligible), deferred: formatNumber(openings.length - eligible) });
  } else {
    const sourcePoints = state.preview.mep.points.filter((point) => point.provenance === "source_drawing").length;
    const suggestedPoints = state.preview.mep.points.length - sourcePoints;
    setText("#cad-status", "cad.app.status.mep", { sourcePoints: formatNumber(sourcePoints), suggestedPoints: formatNumber(suggestedPoints), routes: formatNumber(state.preview.mep.routes.length) });
  }
}

function activeLayerNames() {
  if (state.cadView === "architecture" && state.preview?.construction.source === "cad_import") {
    return ["A-WALL", "A-STRUCT", "A-DOOR", "A-WINDOW", "A-DIMS", "A-FURN", "A-IMPORT"];
  }
  if (state.cadView === "mep" && state.preview?.construction.source === "cad_import") {
    return ["A-BASE", ...activeMepSystems().map((system) => MEP_LAYERS[system])];
  }
  return state.cadView === "architecture"
    ? ["A-ROOM", "A-WALL", "A-DOOR", "A-WINDOW", "A-DIMS"]
    : ["A-ROOM", ...activeMepSystems().map((system) => MEP_LAYERS[system])];
}

function renderCadLayers() {
  const names = activeLayerNames();
  $("#cad-layer-count").textContent = names.length;
  $("#cad-layers").innerHTML = names.map((name) => {
    const label = cadLayerLabel(name);
    const [, color] = CAD_LAYER_DEFS[name];
    if (!(name in state.layerVisibility)) {
      state.layerVisibility[name] = state.cadView === "architecture"
        && state.preview?.construction.source === "cad_import"
        ? CAD_IMPORT_DEFAULT_VISIBILITY[name] !== false
        : true;
    }
    const checked = state.layerVisibility[name] !== false;
    return `<label class="layer-row"><input type="checkbox" data-layer-toggle="${name}" ${checked ? "checked" : ""}><span>${name}<small>${escapeHtml(label)}</small></span><i class="layer-swatch" style="background:${color}"></i></label>`;
  }).join("");
  $$('[data-layer-toggle]').forEach((input) => input.addEventListener("change", () => {
    state.layerVisibility[input.dataset.layerToggle] = input.checked;
    applyLayerVisibility();
  }));
  applyLayerVisibility();
}

function applyLayerVisibility() {
  $$('[data-layer]').forEach((group) => {
    group.style.display = state.layerVisibility[group.dataset.layer] === false ? "none" : "";
  });
}

function propertyMarkup(data) {
  if (!data) return `<p>${escapeHtml(t("cad.app.props.selectObject"))}</p>`;
  const hasCategoryLabel = Object.prototype.hasOwnProperty.call(data, "categoryLabel");
  return Object.entries(data)
    .filter(([key]) => !["id", "previousEmissive", "categoryLabel"].includes(key))
    .map(([key, value]) => {
      const displayValue = key === "category" && hasCategoryLabel ? data.categoryLabel : value;
      return `<div class="property-row"><span>${escapeHtml(key)}</span><span>${escapeHtml(displayValue)}</span></div>`;
    }).join("");
}

function renderCadProperties(data) {
  $("#cad-properties").innerHTML = data ? propertyMarkup(data) : `<p>${escapeHtml(t("cad.app.props.empty"))}</p>`;
}

function renderBlenderProperties(data) {
  state.blenderSelected = data || null;
  const rows = data ? propertyMarkup(data) : `<p>${escapeHtml(t("workbench.app.props.empty"))}</p>`;
  let controls = "";
  if (data && data.category === "wall") {
    controls = `<div class="property-controls"><b>${escapeHtml(t("workbench.app.props.wallPaint"))}</b><div class="swatch-row">${
      WALL_PALETTE.map(([hex, label]) =>
        `<button type="button" class="swatch" style="background:${hex}" title="${escapeHtml(label())}" data-wall-color="${hex}"></button>`).join("")
    }</div></div>`;
  } else if (data && MOVABLE_FURNITURE.has(data.category)) {
    const finishes = finishOptionsFor(data);
    controls = `<div class="property-controls">
      <b>${escapeHtml(t("workbench.app.props.nudge"))}</b>
      <div class="nudge-grid">
        <button type="button" data-nudge="-100,0" title="${escapeHtml(t("workbench.app.props.moveLeft"))}">←</button>
        <button type="button" data-nudge="0,-100" title="${escapeHtml(t("workbench.app.props.moveUp"))}">↑</button>
        <button type="button" data-nudge="0,100" title="${escapeHtml(t("workbench.app.props.moveDown"))}">↓</button>
        <button type="button" data-nudge="100,0" title="${escapeHtml(t("workbench.app.props.moveRight"))}">→</button>
        <button type="button" data-rotate="-15" title="${escapeHtml(t("workbench.app.props.rotateCcw"))}">↺</button>
        <button type="button" data-rotate="15" title="${escapeHtml(t("workbench.app.props.rotateCw"))}">↻</button>
      </div>
      ${finishes ? `<b>${escapeHtml(t("workbench.app.props.finish"))}</b><div class="swatch-row">${
        finishes.map((identifier) =>
          `<button type="button" class="swatch ${data.material_id === identifier ? "active" : ""}" style="background:${colorChipStyle(identifier)}" title="${escapeHtml(finishLabel(identifier))}" data-finish="${identifier}"></button>`).join("")
      }</div>` : ""}
      <button type="button" class="secondary" data-reset-asset="${data.id}">${escapeHtml(t("workbench.app.props.resetPosition"))}</button>
    </div>`;
  }
  $("#blender-properties").innerHTML = rows + controls;
  $$('[data-scene-object]').forEach((button) => button.classList.toggle("active", button.dataset.sceneObject === data?.id));
  $$('[data-wall-color]').forEach((button) => button.addEventListener("click", async () => {
    try {
      await api(`/v1/projects/${state.activeId}/walls/finish`, {
        method: "POST", body: JSON.stringify({ color_hex: button.dataset.wallColor }),
      });
      showToast(t("workbench.app.toast.wallUpdated"), "success", 2000);
      await refreshPreviewOnly();
    } catch (error) { showError(error); }
  }));
  $$('[data-nudge]').forEach((button) => button.addEventListener("click", () => {
    const [dx, dy] = button.dataset.nudge.split(",").map(Number);
    blender.nudgeAsset(data.id, dx, dy);
  }));
  $$('[data-rotate]').forEach((button) => button.addEventListener("click", () => {
    blender.rotateAsset(data.id, Number(button.dataset.rotate));
  }));
  $$('[data-finish]').forEach((button) => button.addEventListener("click", async () => {
    try {
      await api(`/v1/projects/${state.activeId}/furniture/${data.id}/transform`, {
        method: "PATCH", body: JSON.stringify({ finish_material_id: button.dataset.finish }),
      });
      showToast(t("workbench.app.toast.finishChanged", { finish: finishLabel(button.dataset.finish) }), "success", 2400);
      await refreshPreviewOnly();
    } catch (error) { showError(error); }
  }));
  $$('[data-reset-asset]').forEach((button) => button.addEventListener("click", async () => {
    try {
      await api(`/v1/projects/${state.activeId}/furniture/${button.dataset.resetAsset}/transform`, { method: "DELETE" });
      await refreshPreviewOnly();
      showToast(t("workbench.app.toast.positionReset"), "info", 2000);
    } catch (error) { showError(error); }
  }));
}

function renderSceneOutliner(objects) {
  // Stable, language-independent category codes emitted by workbench.js; categoryLabel is the display text.
  const icons = { room: "square-dashed", wall: "panels-top-left", furniture: "armchair", fixedFurniture: "archive", catalogFurniture: "armchair", openings: "door-open", entryDoor: "door-open", stairs: "layers-3", ceiling: "panels-top-left", lighting: "lightbulb", mepRoute: "workflow", wallPoint: "zap", plumbingFixture: "droplets", softFurnishing: "flower-2" };
  const groups = new Map();
  objects.forEach((object) => {
    if (!groups.has(object.category)) groups.set(object.category, []);
    groups.get(object.category).push(object);
  });
  const priority = ["catalogFurniture", "plumbingFixture", "softFurnishing", "openings", "entryDoor", "ceiling", "lighting", "stairs", "wallPoint", "room", "mepRoute", "wall"];
  const rank = (category) => priority.includes(category) ? priority.indexOf(category) : 99;
  const ordered = [...groups.entries()].sort(([first], [second]) => rank(first) - rank(second));
  $("#scene-outliner").innerHTML = ordered.map(([category, items]) => {
    const visible = items.slice(0, category === "wall" ? 36 : 80);
    const open = category === "catalogFurniture" ? " open" : "";
    const groupLabel = items[0]?.categoryLabel || category;
    const rows = visible.map((object) => `<button class="outliner-row" data-scene-object="${object.id}"><i data-lucide="${icons[category] || "box"}"></i><span>${escapeHtml(object.label)}</span><small>${escapeHtml(object.categoryLabel || object.category)}</small></button>`).join("");
    const more = items.length > visible.length ? `<p class="outliner-more">${escapeHtml(t("workbench.app.outliner.more", { count: items.length - visible.length }))}</p>` : "";
    return `<details class="outliner-group"${open}><summary><i data-lucide="${icons[category] || "box"}"></i><span>${escapeHtml(groupLabel)}</span><small>${items.length}</small></summary><div>${rows}${more}</div></details>`;
  }).join("");
  $$('[data-scene-object]').forEach((button) => button.addEventListener("click", () => blender.selectObject(button.dataset.sceneObject)));
  refreshIcons();
}

function renderAssetLibrary() {
  const assets = state.catalog?.assets || [];
  const materials = new Map((state.catalog?.materials || []).map((material) => [material.id, material.name]));
  $("#asset-count").textContent = assets.length;
  $("#asset-library").innerHTML = assets.length
    ? assets.map((asset) => {
      const material = (state.catalog.materials || []).find((item) => item.id === asset.material_id);
      return `<div class="asset-row" title="${escapeHtml(asset.id)}"><i style="background:${escapeHtml(material?.base_color || "#777")}"></i><span><b>${escapeHtml(asset.name)}</b><small>${asset.width_mm} × ${asset.depth_mm} × ${asset.height_mm} mm · ${escapeHtml(materials.get(asset.material_id) || asset.material_id)}</small></span><button type="button" class="asset-add" data-add-asset="${escapeHtml(asset.id)}" data-asset-name="${escapeHtml(asset.name)}">${escapeHtml(t("assets.app.add"))}</button></div>`;
    }).join("")
    : `<div class="artifact-empty">${escapeHtml(t("assets.app.empty"))}</div>`;
  // Rows are rebuilt on locale change, so bind the add buttons every time they are rendered.
  $$("[data-add-asset]").forEach((button) => button.addEventListener("click", () => addCatalogAssetToScene(button.dataset.addAsset, button.dataset.assetName)));
}

function renderCaseLibrary() {
  const host = $("#case-library");
  if (!host) return;
  const materials = new Map((state.catalog?.materials || []).map((material) => [material.id, material]));
  const cases = (state.cases || []).filter((item) => state.caseStyle === "all" || item.style === state.caseStyle);
  host.innerHTML = cases.length
    ? cases.map((item) => {
      const swatches = (item.palette || []).map((id) => {
        const material = materials.get(id);
        return `<i style="background:${escapeHtml(material?.base_color || "#B8B0A2")}" title="${escapeHtml(material?.name || id)}"></i>`;
      }).join("");
      const specs = [
        [t("assets.app.case.floorHeight"), `${(item.floor_height_mm / 1000).toFixed(1)} m`],
        [t("assets.app.case.kitchen"), item.kitchen_type === "open" ? t("assets.app.case.kitchenOpen") : item.kitchen_type === "semi_open" ? t("assets.app.case.kitchenSemiOpen") : t("assets.app.case.kitchenClosed")],
        [t("assets.app.case.bathrooms"), t("assets.app.case.bathroomCount", { count: item.bathrooms?.[0]?.count || 1 })],
      ].map(([label, value]) => `<div><dt>${label}</dt><dd>${escapeHtml(value)}</dd></div>`).join("");
      const composition = (item.composition || []).map((entry) => `<li><b>×${entry.count}</b><span>${escapeHtml(entry.note)}</span></li>`).join("");
      return `<article class="case-card" data-case-id="${escapeHtml(item.id)}">
        <header class="case-card-head"><div><b>${escapeHtml(item.name)}</b><small>${escapeHtml(item.style_label)}</small></div><span class="case-area">${escapeHtml(t("assets.app.case.areaRange", { range: `${formatNumber(item.area_min_m2)}–${formatNumber(item.area_max_m2)}` }))}</span></header>
        <p class="case-summary">${escapeHtml(item.summary)}</p>
        <dl class="case-meta">${specs}</dl>
        <div class="case-section-label">${escapeHtml(t("assets.app.case.composition"))}</div>
        <ul class="case-composition">${composition}</ul>
        <div class="case-swatches"><span class="case-swatch-label">${escapeHtml(t("assets.app.case.palette"))}</span>${swatches}</div>
        <footer class="case-actions">
          <button type="button" class="case-apply" data-case-apply="${escapeHtml(item.id)}">${escapeHtml(t("assets.app.case.useAsBrief"))}</button>
          <button type="button" data-case-copy="${escapeHtml(item.id)}">${escapeHtml(t("assets.app.case.copyBrief"))}</button>
        </footer>
      </article>`;
    }).join("")
    : `<div class="artifact-empty">${escapeHtml(t("assets.app.case.empty"))}</div>`;
  host.querySelectorAll("[data-case-apply]").forEach((button) => button.addEventListener("click", () => applyCase(button.dataset.caseApply)));
  host.querySelectorAll("[data-case-copy]").forEach((button) => button.addEventListener("click", () => copyCaseBrief(button.dataset.caseCopy)));
}

function applyCase(caseId) {
  const item = state.cases.find((entry) => entry.id === caseId);
  if (!item) return;
  $("#project-brief").value = item.brief;
  $("#new-project-dialog").showModal();
  showToast(t("assets.app.case.toast.loaded", { name: item.name }), "info");
}

function copyCaseBrief(caseId) {
  const item = state.cases.find((entry) => entry.id === caseId);
  if (!item) return;
  navigator.clipboard?.writeText(item.brief).then(
    () => showToast(t("assets.app.case.toast.copied"), "success"),
    () => showToast(t("assets.app.case.toast.copyFailed"), "error"),
  );
}

function setCaseStyle(style) {
  state.caseStyle = style;
  $$('[data-case-style]').forEach((button) => button.classList.toggle("active", button.dataset.caseStyle === style));
  renderCaseLibrary();
}

function switchDockTab(tab) {
  $$('[data-dock-tab]').forEach((button) => button.setAttribute("aria-selected", String(button.dataset.dockTab === tab)));
  $$('[data-dock-panel]').forEach((panel) => {
    const active = panel.dataset.dockPanel === tab;
    panel.classList.toggle("active", active);
    panel.hidden = !active;
  });
  if (tab === "review") loadReviewPanel();
}

// ---------------------------------------------------------------------------
// 找问题 panel: the deterministic design review, in the workbench.
// ---------------------------------------------------------------------------

async function loadReviewPanel() {
  const list = $("#review-list");
  const counts = $("#review-counts");
  if (!list || !counts || !state.activeId) return;
  counts.textContent = t("workbench.review.loading");
  try {
    state.review = await api(`/v1/projects/${state.activeId}/review?grids=lighting,airflow,robot`);
  } catch (error) {
    counts.textContent = t("workbench.review.error");
    list.innerHTML = "";
    return;
  }
  renderReviewPanel();
}

function renderReviewPanel() {
  const review = state.review;
  if (!review) return;
  $("#review-counts").textContent = t("workbench.review.summary", {
    must: review.counts.fail ?? 0,
    warn: review.counts.warning ?? 0,
    tip: review.counts.suggestion ?? 0,
  });
  const groups = [
    ["fail", "workbench.review.severity.fail"],
    ["warning", "workbench.review.severity.warning"],
    ["suggestion", "workbench.review.severity.suggestion"],
  ];
  $("#review-list").innerHTML = groups.map(([severity, label]) => {
    const items = review.findings.filter((item) => item.severity === severity);
    if (!items.length) return "";
    const rows = items.map((item) => `
      <button type="button" class="review-item severity-${severity}"
              data-focus-x="${item.focus?.[0] ?? ""}" data-focus-y="${item.focus?.[1] ?? ""}">
        <span class="review-item-head">
          ${item.room ? `<span class="review-item-room">${escapeHtml(item.room)}</span>` : ""}
          <span class="review-item-text">${escapeHtml(item.message)}</span>
        </span>
        <span class="review-item-fix">${escapeHtml(item.fix)}</span>
      </button>`).join("");
    return `<div class="review-group"><h4>${escapeHtml(t(label))}</h4>${rows}</div>`;
  }).join("") || `<p class="review-empty">${escapeHtml(t("workbench.review.empty"))}</p>`;
  applyActiveHeatmap();
}

function applyActiveHeatmap() {
  const kind = state.reviewHeatmapKind || null;
  $$("#review-heatmaps .review-chip").forEach((chip) => chip.classList.toggle("active", chip.dataset.heatmap === kind));
  if (!kind) {
    blender.clearReviewHeatmap();
    return;
  }
  const grids = Object.entries(state.review?.grids || {})
    .filter(([key]) => key === kind || key.startsWith(`${kind}:`))
    .map(([, grid]) => grid);
  blender.showReviewHeatmap(kind, grids);
}

$$("#review-heatmaps .review-chip").forEach((chip) => chip.addEventListener("click", () => {
  state.reviewHeatmapKind = state.reviewHeatmapKind === chip.dataset.heatmap ? null : chip.dataset.heatmap;
  applyActiveHeatmap();
}));

$("#review-refresh")?.addEventListener("click", () => loadReviewPanel());

$("#review-list")?.addEventListener("click", (event) => {
  const item = event.target.closest(".review-item");
  if (!item) return;
  const x = Number(item.dataset.focusX);
  const y = Number(item.dataset.focusY);
  if (item.dataset.focusX !== "" && Number.isFinite(x) && Number.isFinite(y)) blender.focusPoint(x, y);
});

function renderRenderDock() {
  const host = $("#render-dock-gallery");
  const items = state.renderImages || [];
  $("#render-count").textContent = items.length;
  const snapshotTime = (iso) => {
    if (!iso) return "";
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "";
    const locale = document.documentElement.lang || "zh-CN";
    return new Intl.DateTimeFormat(locale, { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false }).format(date);
  };
  const snapshotLabel = (value, fallbackIndex) => {
    if (String(value) === String(state.project?.spec.spec_version)) return t("render.app.dock.currentVersion");
    const group = (state.renderVersions || []).find((entry) => String(entry.spec_version) === String(value));
    const time = snapshotTime(group?.rendered_at);
    return time ? t("render.app.dock.snapshot", { time }) : t("render.app.dock.historyFallback", { index: fallbackIndex });
  };
  const versionOptions = (selected) => {
    const options = [`<option value="">—</option>`];
    if (items.length) options.push(`<option value="${state.project?.spec.spec_version}">${escapeHtml(t("render.app.dock.currentVersion"))}</option>`);
    (state.renderVersions || []).forEach((group, index) => {
      options.push(`<option value="${group.spec_version}" ${String(group.spec_version) === String(selected) ? "selected" : ""}>${escapeHtml(snapshotLabel(group.spec_version, index + 1))}</option>`);
    });
    return options.join("");
  };
  const compareBar = state.renderVersions?.length
    ? `<div class="compare-bar"><span>${escapeHtml(t("render.app.dock.compare"))}</span>
        <select id="compare-a">${versionOptions(state.compareA)}</select>
        <select id="compare-b">${versionOptions(state.compareB)}</select>
      </div>
      <div class="compare-grid" id="compare-grid"></div>`
    : "";
  host.innerHTML = (items.length
    ? items.map((item) => `<figure class="render-result"><a href="${item.download_url}" target="_blank" rel="noopener"><img src="${item.download_url}" alt="${escapeHtml(item.label || item.id)}" loading="lazy"></a><figcaption><span>${escapeHtml(item.label || item.id)}</span><a href="${item.download_url}" download>PNG</a></figcaption></figure>`).join("")
    : `<div class="artifact-empty">${escapeHtml(t("render.app.dock.empty"))}</div>`) + compareBar;

  const imagesForVersion = (v) => {
    if (String(v) === String(state.project?.spec.spec_version)) return items;
    const group = (state.renderVersions || []).find((entry) => String(entry.spec_version) === String(v));
    return group ? group.images : [];
  };
  const drawCompare = () => {
    const grid = $("#compare-grid");
    if (!grid) return;
    grid.innerHTML = [state.compareA, state.compareB].map((v, index) => {
      const images = v ? imagesForVersion(v) : [];
      const first = images[0];
      const label = v ? snapshotLabel(v, index + 1) : "—";
      return first
        ? `<figure class="render-result"><img src="${first.download_url}" alt="${escapeHtml(label)}"><figcaption><span>${escapeHtml(label)} · ${escapeHtml(first.label || "")}</span></figcaption></figure>`
        : `<div class="artifact-empty">${escapeHtml(t("render.app.dock.noImage", { label }))}</div>`;
    }).join("");
  };
  const selectA = $("#compare-a");
  const selectB = $("#compare-b");
  if (selectA && selectB) {
    selectA.addEventListener("change", () => { state.compareA = selectA.value || null; drawCompare(); });
    selectB.addEventListener("change", () => { state.compareB = selectB.value || null; drawCompare(); });
    if (state.compareA === null && state.renderVersions?.length) {
      state.compareA = String(state.project?.spec.spec_version);
      state.compareB = String(state.renderVersions[0].spec_version);
      selectA.value = state.compareA;
      selectB.value = state.compareB;
    }
    // Keep the selects in sync with state when the dock is rebuilt for a language switch.
    if (state.compareA !== null) selectA.value = state.compareA;
    if (state.compareB !== null) selectB.value = state.compareB;
    drawCompare();
  }
}

function renderEffectGallery(show = false) {
  const gallery = $("#render-gallery");
  const items = state.renderImages || [];
  $("#render-gallery-items").innerHTML = items.length
    ? items.map((item) => `<figure class="render-result"><a href="${item.download_url}" target="_blank" rel="noopener"><img src="${item.download_url}" alt="${escapeHtml(item.label || item.id)}" loading="lazy"></a><figcaption><span>${escapeHtml(item.label || item.id)}</span><a href="${item.download_url}" download>${escapeHtml(t("render.app.gallery.downloadPng"))}</a></figcaption></figure>`).join("")
    : `<div class="artifact-empty">${escapeHtml(t("render.app.gallery.empty"))}</div>`;
  gallery.hidden = !show || !items.length;
}

function renderEngineLabel(engine) {
  return engine === "cycles" ? t("render.app.engine.cycles") : t("render.app.engine.eevee");
}

function renderWeatherLabel(code) {
  switch (code) {
    case "sunny": return t("render.app.weather.sunny");
    case "cloudy": return t("render.app.weather.cloudy");
    case "rainy": return t("render.app.weather.rainy");
    case "night": return t("render.app.weather.night");
    default: return code;
  }
}

async function renderBlenderEffects() {
  if (!state.project) return;
  const button = $("#render-effects");
  const buttonLabel = button.querySelector("span");
  button.disabled = true;
  if (buttonLabel) setText(buttonLabel, "render.app.action.rendering");
  const engine = $("#render-engine") ? $("#render-engine").value : "eevee";
  state.blenderOverride = () => t("render.app.status.generating", { engine: renderEngineLabel(engine) });
  setTextFn("#blender-status", state.blenderOverride);
  try {
    const renderOptions = {
      weather: $("#render-weather").value,
      quality: $("#render-quality").value,
      engine,
      daylight: $("#render-daylight").checked,
      ceiling_lights: $("#render-ceiling-lights").checked,
      accent_lights: $("#render-accent-lights").checked,
      transparent_walls: $("#render-transparent-walls").checked,
      show_floor_slab: $("#render-floor-slab").checked,
    };
    const result = await api(`/v1/projects/${state.activeId}/blender/render`, {
      method: "POST",
      body: JSON.stringify(renderOptions),
    });
    if (!result.ok) throw new Error(result.error || t("render.app.error.failed"));
    state.renderImages = result.images || [];
    const imageCount = state.renderImages.length;
      renderEffectGallery(true);
    renderRenderDock();
    switchDockTab("gallery");
    state.blenderOverride = () => t("render.app.status.complete", { count: imageCount, weather: renderWeatherLabel(renderOptions.weather), engine: renderEngineLabel(engine) });
    setTextFn("#blender-status", state.blenderOverride);
    showToast(t("render.app.toast.complete", { count: imageCount }), "success");
  } catch (error) {
    showError(error);
    state.blenderOverride = () => t("render.app.status.failed");
    setTextFn("#blender-status", state.blenderOverride);
  } finally {
    button.disabled = false;
    if (buttonLabel) setText(buttonLabel, "render.app.action.render");
  }
}

function compileWorkbenches() {
  if (!state.preview) return;
  setText("#preview-updated", "project.app.preview.version");
  state.blenderOverride = null;
  compileCad();
  blender.setPreview(state.preview);
  const cameraSelect = $("#blender-camera-view");
  cameraSelect.innerHTML = (state.preview.render.camera_views || []).map((view) => `<option value="${escapeHtml(view.id)}">${escapeHtml(view.label)}</option>`).join("");
  $("#blender-empty").classList.add("hidden");
  if (state.workspace === "blender") requestAnimationFrame(() => blender.resize());
}

function switchWorkspace(name) {
  closeWorkspaceDocks();
  state.workspace = name;
  $$('[data-workspace]').forEach((button) => button.setAttribute("aria-selected", String(button.dataset.workspace === name)));
  $("#cad-workspace").hidden = name !== "cad";
  $("#blender-workspace").hidden = name !== "blender";
  if (name === "blender") requestAnimationFrame(() => blender.resize());
}

function setCadTool(tool) {
  state.cadTool = tool;
  state.measurePoints = [];
  updateMeasurement();
  $("#cad-stage").dataset.tool = tool;
  $$('[data-cad-tool]').forEach((button) => button.classList.toggle("active", button.dataset.cadTool === tool));
  if (tool === "measure") setText("#cad-status", "cad.app.status.pickFirst");
  else if (tool === "pan") setText("#cad-status", "cad.app.status.pan");
  else setText("#cad-status", "cad.app.status.selectTool");
}

function setCadViewBox() {
  const box = state.cadViewBox;
  $("#drawing").setAttribute("viewBox", `${box.x} ${box.y} ${box.width} ${box.height}`);
  $("#cad-zoom").textContent = `${Math.round(900 / box.width * 100)}%`;
}

function fitCad() {
  const drawing = $("#drawing");
  const groups = [...drawing.querySelectorAll(":scope > g[data-layer]")];
  const boxes = groups.map((group) => {
    try { return group.getBBox(); } catch { return null; }
  }).filter((box) => box && (box.width > 0 || box.height > 0));
  if (!boxes.length) {
    state.cadViewBox = { x: 0, y: 0, width: 900, height: 620 };
    setCadViewBox();
    return;
  }
  const minX = Math.min(...boxes.map((box) => box.x));
  const minY = Math.min(...boxes.map((box) => box.y));
  const maxX = Math.max(...boxes.map((box) => box.x + box.width));
  const maxY = Math.max(...boxes.map((box) => box.y + box.height));
  const margin = Math.max(maxX - minX, maxY - minY) * 0.045;
  let x = minX - margin, y = minY - margin;
  let width = Math.max(1, maxX - minX + margin * 2);
  let height = Math.max(1, maxY - minY + margin * 2);
  const rect = drawing.getBoundingClientRect();
  const targetAspect = rect.width > 0 && rect.height > 0 ? rect.width / rect.height : 900 / 620;
  if (width / height < targetAspect) {
    const expandedWidth = height * targetAspect;
    x -= (expandedWidth - width) / 2;
    width = expandedWidth;
  } else {
    const expandedHeight = width / targetAspect;
    y -= (expandedHeight - height) / 2;
    height = expandedHeight;
  }
  state.cadViewBox = { x, y, width, height };
  setCadViewBox();
}

function svgLocation(event) {
  const svg = $("#drawing");
  const point = svg.createSVGPoint();
  point.x = event.clientX; point.y = event.clientY;
  return point.matrixTransform(svg.getScreenCTM().inverse());
}

function planLocation(svgPointValue) {
  if (!state.preview) return { x: 0, y: 0 };
  const [, , scale] = svgPoint({ x_mm: 0, y_mm: 0 }, state.preview.width_mm, state.preview.height_mm);
  return { x: Math.round((svgPointValue.x - 56) / scale), y: Math.round((svgPointValue.y - 56) / scale) };
}

function updateMeasurement() {
  const layer = $("#cad-measure-layer");
  if (!layer) return;
  if (state.measurePoints.length < 2) { layer.innerHTML = ""; return; }
  const [a, b] = state.measurePoints;
  const distance = Math.hypot(b.plan.x - a.plan.x, b.plan.y - a.plan.y);
  layer.innerHTML = `<line class="cad-measure-line" x1="${a.svg.x}" y1="${a.svg.y}" x2="${b.svg.x}" y2="${b.svg.y}"/><circle cx="${a.svg.x}" cy="${a.svg.y}" r="4" fill="#A8402E"/><circle cx="${b.svg.x}" cy="${b.svg.y}" r="4" fill="#A8402E"/><text class="cad-measure-label" x="${(a.svg.x + b.svg.x) / 2}" y="${(a.svg.y + b.svg.y) / 2 - 8}" text-anchor="middle">${distance.toFixed(0)} mm</text>`;
  setText("#cad-status", "cad.app.status.measured", { distance: distance.toFixed(0) });
}

function handleCadPointerDown(event) {
  const location = svgLocation(event);
  if (state.cadTool === "pan" || event.button === 1) {
    state.drag = { clientX: event.clientX, clientY: event.clientY, box: { ...state.cadViewBox } };
    $("#cad-stage").classList.add("dragging");
    event.currentTarget.setPointerCapture(event.pointerId);
    return;
  }
  if (state.cadTool === "measure") {
    if (state.measurePoints.length === 2) state.measurePoints = [];
    state.measurePoints.push({ svg: { x: location.x, y: location.y }, plan: planLocation(location) });
    if (state.measurePoints.length === 1) setText("#cad-status", "cad.app.status.pickSecond");
    updateMeasurement();
    return;
  }
  const element = event.target.closest("[data-object-id]");
  if (!element) return;
  $(".cad-selected")?.classList.remove("cad-selected");
  element.classList.add("cad-selected");
  state.cadSelected = element.dataset.objectId;
  renderCadProperties(state.cadObjects.get(state.cadSelected));
  setText("#cad-status", "cad.app.status.selected", { id: state.cadSelected });
}

function handleCadPointerMove(event) {
  const location = svgLocation(event);
  const plan = planLocation(location);
  $("#cad-coordinate").textContent = `X ${plan.x} · Y ${plan.y}`;
  if (!state.drag) return;
  const rect = $("#drawing").getBoundingClientRect();
  const dx = (event.clientX - state.drag.clientX) * state.drag.box.width / rect.width;
  const dy = (event.clientY - state.drag.clientY) * state.drag.box.height / rect.height;
  state.cadViewBox.x = state.drag.box.x - dx;
  state.cadViewBox.y = state.drag.box.y - dy;
  setCadViewBox();
}

function handleCadPointerUp() {
  state.drag = null;
  $("#cad-stage").classList.remove("dragging");
}

function handleCadWheel(event) {
  event.preventDefault();
  const location = svgLocation(event);
  const factor = event.deltaY > 0 ? 1.12 : 0.89;
  const box = state.cadViewBox;
  const nextWidth = Math.min(2600, Math.max(180, box.width * factor));
  const nextHeight = nextWidth * 620 / 900;
  const rx = (location.x - box.x) / box.width;
  const ry = (location.y - box.y) / box.height;
  state.cadViewBox = { x: location.x - rx * nextWidth, y: location.y - ry * nextHeight, width: nextWidth, height: nextHeight };
  setCadViewBox();
}

const settingsState = { meta: null, agent: null, rules: null };

function settingsFeedback(message, isError = false) {
  const el = $("#settings-feedback");
  if (!el) return;
  setRawText(el, message || "");
  el.classList.toggle("error", isError);
}

function settingsFeedbackFn(render, isError = false) {
  const el = $("#settings-feedback");
  if (!el) return;
  setTextFn(el, render);
  el.classList.toggle("error", isError);
}

function renderAgentInfo(info) {
  const box = $("#agent-info");
  settingsState.agent = info || null;
  if (!box) return;
  const modeLabel = info.mode === "mock" ? t("settings.app.agent.mode.mock") : t("settings.app.agent.mode.external");
  const rows = [
    [t("settings.app.agent.row.mode"), modeLabel],
    [t("settings.app.agent.row.agent"), info.agent_label || t("settings.app.agent.value.notConfigured")],
    [t("settings.app.agent.row.source"), info.source || "-"],
    [t("settings.app.agent.row.baseUrl"), info.base_url || "-"],
    [t("settings.app.agent.row.appId"), info.app_id || "-"],
    [t("settings.app.agent.row.vision"), info.vision_enabled ? t("settings.app.agent.value.visionEnabled") : t("settings.app.agent.value.visionDisabled")],
    [t("settings.app.agent.row.credentials"), info.credentials_available ? t("settings.app.agent.value.credentialsConfigured") : t("settings.app.agent.value.notConfigured")],
  ];
  box.innerHTML = rows.map(([key, value]) => `<div class="settings-row info-row"><span class="settings-key">${escapeHtml(key)}</span><span class="settings-val">${escapeHtml(value)}</span></div>`).join("");
}

function renderCustomRules(data) {
  const list = $("#custom-rule-list");
  settingsState.rules = data || null;
  if (!list) return;
  const rules = data.rules || [];
  if (!rules.length) {
    list.innerHTML = `<p class="settings-empty">${escapeHtml(t("settings.app.rules.empty"))}</p>`;
    return;
  }
  const outcomeLabel = (outcome) => {
    if (outcome === "ask") return t("settings.app.rules.outcome.ask");
    if (outcome === "fail") return t("settings.app.rules.outcome.fail");
    return outcome;
  };
  list.innerHTML = rules.map((rule) => {
    const fieldLabel = data.fields?.[rule.field] || rule.field;
    const condition = rule.kind === "hint"
      ? t("settings.app.rules.hintCondition")
      : t("settings.app.rules.condition", { field: fieldLabel, operator: rule.operator, value: rule.value, outcome: outcomeLabel(rule.outcome) });
    return `<div class="settings-row rule-row">
      <span class="rule-main"><b>${escapeHtml(rule.title)}</b><small>${escapeHtml(condition)} · ${escapeHtml(severityLabel(rule.severity))}</small></span>
      <span class="settings-actions"><button type="button" class="secondary" data-rule-delete="${escapeHtml(rule.id)}">${escapeHtml(t("settings.app.rules.delete"))}</button></span>
    </div>`;
  }).join("");
}

async function loadSettings() {
  settingsFeedback("");
  try {
    const [meta, rules, agentInfo] = await Promise.all([
      api("/v1/settings/meta"),
      api("/v1/settings/rules"),
      api("/v1/system/agent"),
    ]);
    settingsState.meta = meta;
    renderAgentInfo(agentInfo);
    renderCustomRules(rules);
    $("#rule-field").innerHTML = Object.entries(meta.rule_fields || {})
      .map(([value, label]) => `<option value="${escapeHtml(value)}">${escapeHtml(label)}</option>`)
      .join("");
    $("#rule-operator").innerHTML = (meta.operators || [])
      .map((value) => `<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`)
      .join("");
  } catch (error) {
    settingsFeedback(error.message || String(error), true);
  }
}

function openSettings() {
  $("#settings-dialog").showModal();
  loadSettings();
  loadVisionAgent();
}

async function probeAgent() {
  settingsFeedbackFn(() => t("settings.app.agent.probing"));
  try {
    const result = await api("/v1/system/agent/probe", { method: "POST" });
    if (result.ok) {
      settingsFeedbackFn(() => (result.app_version
        ? t("settings.app.agent.probeOkWithVersion", { label: result.agent_label, version: result.app_version })
        : t("settings.app.agent.probeOk", { label: result.agent_label })));
    } else {
      settingsFeedbackFn(() => t("settings.app.agent.probeFailed", { error: result.error || t("settings.app.agent.unknownError") }), true);
    }
  } catch (error) {
    settingsFeedback(error.message || String(error), true);
  }
}

/* ---------- v0.4.0: update notice · external vision agent status · asset loading badge ---------- */

function showUpdateNotice() {
  const stack = $("#toast-stack");
  if (!stack || $("#update-toast")) return;
  const notice = document.createElement("button");
  notice.type = "button";
  notice.id = "update-toast";
  notice.className = "toast update-toast";
  notice.title = t("app.app.update.title");
  notice.innerHTML = `<span class="update-toast-body"><i data-lucide="refresh-cw"></i><span>${escapeHtml(t("app.app.update.action"))}</span></span>`;
  notice.addEventListener("click", () => {
    notice.disabled = true;
    notice.setAttribute("aria-busy", "true");
    location.reload();
  });
  stack.appendChild(notice);
  refreshIcons();
}

function setupServiceWorkerUpdates() {
  if (!("serviceWorker" in navigator)) return;
  const container = navigator.serviceWorker;
  // First install: the controller starts empty; the controllerchange fired by clients.claim() is not an "update" and must not show a notice.
  let awaitingFirstClaim = !container.controller;
  let registration = null;
  container.addEventListener("controllerchange", () => {
    if (awaitingFirstClaim) {
      awaitingFirstClaim = false;
      return;
    }
    showUpdateNotice();
  });
  const watchRegistration = (reg) => {
    if (!reg) return;
    reg.addEventListener("updatefound", () => {
      const worker = reg.installing;
      if (!worker) return;
      worker.addEventListener("statechange", () => {
        if (worker.state === "installed" && container.controller) showUpdateNotice();
      });
    });
    if (reg.waiting && container.controller) showUpdateNotice();
  };
  container.register("/sw.js").then((reg) => {
    registration = reg;
    watchRegistration(reg);
  }).catch(() => {});
  window.addEventListener("pageshow", (event) => {
    if (event.persisted && registration) registration.update().catch(() => {});
  });
}

const assetsStatusState = { loaded: 0, total: 0, failed: 0, pending: 0, source: "procedural", detail: null };

function applyAssetsStatus(detail) {
  const badge = $("#assets-status");
  if (!badge || !detail || typeof detail !== "object") return;
  assetsStatusState.detail = detail;
  const count = (value) => {
    const number = Number(value);
    return Number.isFinite(number) && number > 0 ? Math.round(number) : 0;
  };
  const total = count(detail.total);
  const loaded = Math.min(count(detail.loaded), total || count(detail.loaded));
  const failedRaw = count(detail.failed);
  const failed = Math.min(failedRaw, Math.max(0, (total || loaded + failedRaw) - loaded));
  const pending = detail.pending === undefined ? Math.max(0, total - loaded - failed) : count(detail.pending);
  const source = ["gltf", "hybrid", "procedural"].includes(detail.source)
    ? detail.source
    : (loaded > 0 ? "gltf" : "procedural");
  Object.assign(assetsStatusState, { loaded, total, failed, pending, source });

  let state = "fallback";
  let text = t("assets.app.status.fallbackLabel");
  let hint = t("assets.app.status.fallbackHint");
  const settled = pending === 0 && (total === 0 || loaded + failed >= total);
  if (source === "procedural") {
    if (total > 0 && failed > 0) hint = t("assets.app.status.fallbackFailedHint", { failed: formatNumber(failed), total: formatNumber(total) });
  } else if (!settled) {
    state = "loading";
    text = t("assets.app.status.loadingLabel", { loaded: formatNumber(loaded), total: formatNumber(total) });
    hint = t("assets.app.status.loadingHint", { loaded: formatNumber(loaded), failed: formatNumber(failed), pending: formatNumber(pending) });
  } else if (source === "hybrid" || failed > 0) {
    state = "hybrid";
    text = t("assets.app.status.hybridLabel", { loaded: formatNumber(loaded), total: formatNumber(total) });
    hint = t("assets.app.status.hybridHint", { loaded: formatNumber(loaded), failed: formatNumber(failed) });
  } else {
    state = "ready";
    text = t("assets.app.status.readyLabel", { loaded: formatNumber(loaded), total: formatNumber(total) });
    hint = t("assets.app.status.readyHint");
  }
  badge.hidden = false;
  badge.dataset.state = state;
  badge.dataset.assetsSource = source;
  badge.textContent = text;
  badge.title = hint;
}

function initAssetsStatus() {
  // workbench.js reports GLTF loading progress through window events; the badge stays hidden until an event arrives.
  window.addEventListener("rd:assets-status", (event) => applyAssetsStatus(event.detail));
}

const VISION_PROBE_TIMEOUT_MS = 190000;
const VISION_MODE_LABELS = {
  disabled: () => t("settings.app.vision.mode.disabled"),
  external: () => t("settings.app.vision.mode.external"),
  openai_compatible: () => t("settings.app.vision.mode.openaiCompatible"),
  mock: () => t("settings.app.vision.mode.mock"),
};
const VISION_PROBE_ERROR_LABELS = {
  disabled: () => t("settings.app.vision.probeError.disabled"),
  not_configured: () => t("settings.app.vision.probeError.notConfigured"),
  auth_failed: () => t("settings.app.vision.probeError.authFailed"),
  rate_limited: () => t("settings.app.vision.probeError.rateLimited"),
  timeout: () => t("settings.app.vision.probeError.timeout"),
  network_error: () => t("settings.app.vision.probeError.networkError"),
  upstream_error: () => t("settings.app.vision.probeError.upstreamError"),
  invalid_output: () => t("settings.app.vision.probeError.invalidOutput"),
  vision_unavailable: () => t("settings.app.vision.probeError.visionUnavailable"),
  image_too_large: () => t("settings.app.vision.probeError.imageTooLarge"),
  image_fetch_failed: () => t("settings.app.vision.probeError.imageFetchFailed"),
  invalid_input: () => t("settings.app.vision.probeError.invalidInput"),
  internal_error: () => t("settings.app.vision.probeError.internalError"),
};
const visionState = { advertised: null, reachable: false, data: null, probing: false, view: "idle", probe: null };
let visionAdvertisedPromise = null;

function visionEndpointAdvertised() {
  // Probe the same-origin OpenAPI first: skip the request when the endpoint is not live, avoiding guaranteed 404 network errors in the console.
  if (!visionAdvertisedPromise) {
    visionAdvertisedPromise = fetch("/openapi.json", { cache: "no-store", headers: { Accept: "application/json" } })
      .then((response) => (response.ok ? response.json() : null))
      .then((schema) => Boolean(schema && schema.paths && Object.prototype.hasOwnProperty.call(schema.paths, "/v1/system/vision-agent")))
      .catch(() => false);
  }
  return visionAdvertisedPromise;
}

async function fetchJsonWithTimeout(path, options = {}, timeoutMs = 8000) {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(path, {
      cache: "no-store",
      ...options,
      headers: { Accept: "application/json", ...(options.headers || {}) },
      signal: controller.signal,
    });
    let body = null;
    try { body = await response.json(); } catch { body = null; }
    return { ok: response.ok, status: response.status, body };
  } catch {
    return { ok: false, status: 0, body: null };
  } finally {
    window.clearTimeout(timer);
  }
}

function safeDisplayText(value, limit = 160) {
  if (typeof value !== "string" && typeof value !== "number") return "";
  return String(value).replace(/\s+/g, " ").trim().slice(0, limit);
}

function normalizeVisionAgent(raw) {
  const data = raw && typeof raw === "object" ? raw : {};
  const mode = safeDisplayText(data.mode, 40).toLowerCase() || "disabled";
  const enabled = Boolean(data.enabled);
  return {
    mode,
    enabled,
    available: Boolean(data.available ?? data.vision_available) && enabled,
    credentials_configured: Boolean(data.credentials_configured),
    label: safeDisplayText(data.label, 80),
    model: safeDisplayText(data.model, 80),
    error: safeDisplayText(data.error, 240),
  };
}

function setVisionNote(text, tone = "") {
  const note = $("#vision-note");
  if (!note) return;
  note.textContent = text || "";
  note.hidden = !text;
  if (tone) note.dataset.tone = tone; else delete note.dataset.tone;
}

function renderVisionCard(data, reachable) {
  const card = $("#vision-card");
  const fields = $("#vision-fields");
  const status = $("#vision-status");
  const statusText = $("#vision-status-text");
  if (!card || !fields || !status || !statusText) return;
  visionState.view = "ready";
  const info = reachable && data ? data : null;
  const mode = info ? info.mode : "disabled";
  const isMock = Boolean(info && mode === "mock");
  const enabled = Boolean(info && info.enabled);
  const available = Boolean(info && info.available);
  const credentials = Boolean(info && info.credentials_configured);
  const notConfigured = t("settings.app.vision.value.notConfigured");
  const rows = info
    ? [
        { key: visionFieldLabel("mode"), value: VISION_MODE_LABELS[mode] ? VISION_MODE_LABELS[mode]() : mode, tone: enabled ? "" : "muted" },
        { key: visionFieldLabel("displayName"), value: info.label || "—", tone: info.label ? "" : "muted" },
        { key: visionFieldLabel("model"), value: info.model || "—", mono: Boolean(info.model), tone: info.model ? "" : "muted" },
        {
          key: visionFieldLabel("availability"),
          value: available ? (isMock ? t("settings.app.vision.value.availableMock") : t("settings.app.vision.value.available")) : (enabled ? t("settings.app.vision.value.unavailableIncomplete") : t("settings.app.vision.value.unavailableDisabled")),
          tone: available ? (isMock ? "info" : "ok") : (enabled ? "warn" : "muted"),
        },
        { key: visionFieldLabel("credentials"), value: credentials ? t("settings.app.vision.value.configured") : notConfigured, tone: credentials ? "ok" : "muted" },
      ]
    : [
        { key: visionFieldLabel("mode"), value: notConfigured, tone: "muted" },
        { key: visionFieldLabel("displayName"), value: notConfigured, tone: "muted" },
        { key: visionFieldLabel("model"), value: notConfigured, tone: "muted" },
        { key: visionFieldLabel("availability"), value: t("settings.app.vision.value.visionOffByDefault"), tone: "muted" },
        { key: visionFieldLabel("credentials"), value: notConfigured, tone: "muted" },
      ];
  fields.innerHTML = rows.map((row) => `<div class="vision-field"><dt>${escapeHtml(row.key)}</dt><dd${row.tone ? ` data-tone="${row.tone}"` : ""}${row.mono ? ' class="mono"' : ""}>${escapeHtml(row.value)}</dd></div>`).join("");

  if (!info) {
    card.dataset.state = "unconfigured";
    status.dataset.tone = "neutral";
    statusText.textContent = t("settings.app.vision.status.fallback");
    setVisionNote(t("settings.app.vision.note.unconfigured"), "muted");
  } else if (isMock && available) {
    card.dataset.state = "mock";
    status.dataset.tone = "info";
    statusText.textContent = t("settings.app.vision.status.mock");
    setVisionNote(t("settings.app.vision.note.mock"), "info");
  } else if (available) {
    card.dataset.state = "ok";
    status.dataset.tone = "ok";
    statusText.textContent = t("settings.app.vision.status.available");
    setVisionNote("", "");
  } else if (enabled) {
    card.dataset.state = "warn";
    status.dataset.tone = "warn";
    statusText.textContent = credentials ? t("settings.app.vision.status.enabledUnavailable") : t("settings.app.vision.status.needsConfig");
    setVisionNote(info.error || (credentials ? t("settings.app.vision.note.configuredUnavailable") : t("settings.app.vision.note.enabledIncomplete")), "warn");
  } else {
    card.dataset.state = "unconfigured";
    status.dataset.tone = "neutral";
    statusText.textContent = t("settings.app.vision.status.fallback");
    setVisionNote("", "");
  }
}

function visionFieldLabel(name) {
  switch (name) {
    case "mode": return t("settings.app.vision.field.mode");
    case "displayName": return t("settings.app.vision.field.displayName");
    case "model": return t("settings.app.vision.field.model");
    case "availability": return t("settings.app.vision.field.availability");
    case "credentials": return t("settings.app.vision.field.credentials");
    default: return name;
  }
}

function renderVisionLoading() {
  const card = $("#vision-card");
  if (!card) return;
  visionState.view = "loading";
  card.dataset.state = "loading";
  const status = $("#vision-status");
  const statusText = $("#vision-status-text");
  if (status) status.dataset.tone = "neutral";
  if (statusText) statusText.textContent = t("settings.app.vision.value.loading");
  setVisionNote("", "");
  const fields = $("#vision-fields");
  if (fields) fields.innerHTML = ["mode", "displayName", "model", "availability", "credentials"].map((name) => `<div class="vision-field"><dt>${escapeHtml(visionFieldLabel(name))}</dt><dd data-tone="muted">${escapeHtml(t("settings.app.vision.value.loading"))}</dd></div>`).join("");
}

async function loadVisionAgent() {
  const card = $("#vision-card");
  if (!card) return;
  const result = $("#vision-probe-result");
  if (result) { setRawText(result, ""); delete result.dataset.tone; }
  visionState.probe = null;
  visionState.data = null;
  visionState.reachable = false;
  renderVisionLoading();

  const advertised = await visionEndpointAdvertised();
  visionState.advertised = advertised;
  if (!advertised) {
    renderVisionCard(null, false);
    return;
  }
  const response = await fetchJsonWithTimeout("/v1/system/vision-agent", {}, 8000);
  if (response.ok && response.body && typeof response.body === "object") {
    visionState.data = normalizeVisionAgent(response.body);
    visionState.reachable = true;
  } else {
    visionState.data = null;
    visionState.reachable = false;
  }
  renderVisionCard(visionState.data, visionState.reachable);
}

function setVisionProbeResultView(view) {
  const el = $("#vision-probe-result");
  if (!el) return;
  setTextFn(el, view.render);
  if (view.tone) el.dataset.tone = view.tone; else delete el.dataset.tone;
}

function describeVisionProbe(response) {
  if (!response.ok && response.status === 0) {
    return { tone: "danger", render: () => t("settings.app.vision.probe.unreachable") };
  }
  if (!response.ok) {
    return { tone: "danger", render: () => t("settings.app.vision.probe.httpError", { status: response.status }) };
  }
  const body = response.body && typeof response.body === "object" ? response.body : {};
  const mode = safeDisplayText(body.mode, 40).toLowerCase();
  const label = safeDisplayText(body.label, 80);
  const model = safeDisplayText(body.model, 80);
  const error = safeDisplayText(body.error, 200);
  const latency = Number(body.latency_ms);
  if (body.ok === true) {
    return {
      tone: mode === "mock" ? "info" : "ok",
      render: () => {
        const latencyText = Number.isFinite(latency) && latency >= 0 ? t("settings.app.vision.probe.latency", { latency: formatNumber(Math.round(latency)) }) : "";
        if (mode === "mock") return t("settings.app.vision.probe.mockOk", { latency: latencyText });
        const name = label || model || t("settings.app.vision.probe.externalVisionAgent");
        if (model && model !== name) return t("settings.app.vision.probe.okWithModel", { name, model, latency: latencyText });
        return t("settings.app.vision.probe.ok", { name, latency: latencyText });
      },
    };
  }
  const code = safeDisplayText(body.error_code, 40);
  if (code === "disabled" || code === "not_configured") {
    return { tone: "warn", render: () => (error ? t("settings.app.vision.probe.unconfiguredWithError", { error }) : t("settings.app.vision.probe.unconfigured")) };
  }
  return {
    tone: "danger",
    render: () => {
      const reason = VISION_PROBE_ERROR_LABELS[code] ? VISION_PROBE_ERROR_LABELS[code]() : t("settings.app.vision.probe.failed");
      return error ? t("settings.app.vision.probe.unavailableWithError", { reason, error }) : t("settings.app.vision.probe.unavailable", { reason });
    },
  };
}

async function probeVisionAgent() {
  const button = $("#vision-probe");
  const label = button?.querySelector("span");
  if (!button || visionState.probing) return;
  if (!visionState.reachable) {
    const unconfigured = { tone: "warn", render: () => t("settings.app.vision.probe.unconfigured") };
    visionState.probe = unconfigured;
    setVisionProbeResultView(unconfigured);
    return;
  }
  visionState.probing = true;
  button.disabled = true;
  button.dataset.busy = "true";
  if (label) setText(label, "settings.app.vision.probe.testing");
  const connecting = { tone: "", render: () => t("settings.app.vision.probe.connecting") };
  visionState.probe = connecting;
  setVisionProbeResultView(connecting);
  try {
    const response = await fetchJsonWithTimeout("/v1/system/vision-agent/probe", { method: "POST" }, VISION_PROBE_TIMEOUT_MS);
    const outcome = describeVisionProbe(response);
    visionState.probe = outcome;
    setVisionProbeResultView(outcome);
  } finally {
    visionState.probing = false;
    button.disabled = false;
    delete button.dataset.busy;
    if (label) setText(label, "settings.app.vision.probe.button");
  }
}

async function saveCustomRule(event) {
  event.preventDefault();
  const payload = {
    kind: $("#rule-kind").value,
    title: $("#rule-title").value.trim(),
    field: $("#rule-field").value,
    operator: $("#rule-operator").value,
    value: $("#rule-value").value.trim(),
    severity: $("#rule-severity").value,
    outcome: $("#rule-outcome").value,
    message: $("#rule-message").value.trim(),
  };
  try {
    await api("/v1/settings/rules", { method: "POST", body: JSON.stringify(payload) });
    settingsFeedbackFn(() => t("settings.app.rules.feedback.saved"));
    $("#rule-title").value = "";
    $("#rule-value").value = "";
    $("#rule-message").value = "";
    await loadSettings();
    if (state.project) await selectProject(state.activeId);
  } catch (error) {
    settingsFeedback(error.message || String(error), true);
  }
}

async function sendMessage(event) {
  event.preventDefault();
  const input = $("#message-input"), text = input.value.trim();
  if (!text || !state.project) return;
  setComposerBusy(true);
  try {
    const result = await api(`/v1/projects/${state.activeId}/message-tasks`, {
      method: "POST",
      body: JSON.stringify({ text, base_spec_version: state.project.spec.spec_version }),
    });
    input.value = "";
    state.processTask = result.task;
    state.processEvents = result.events;
    renderProcessTrace();
    scheduleProcessPoll(result.task.id);
  } catch (error) {
    setComposerBusy(false);
    showError(error);
  }
}

async function createProject(event) {
  event.preventDefault();
  const brief = $("#project-brief").value.trim();
  if (!brief) return;
  const submit = $("#new-project-form .primary"); submit.disabled = true; setText(submit, "project.app.action.compiling");
  try {
    const project = await api("/v1/projects", { method: "POST", body: JSON.stringify({ text: brief }) });
    $("#new-project-dialog").close(); $("#project-brief").value = ""; state.activeId = project.spec.project_id;
    await loadProjects(); await selectProject(state.activeId);
  } catch (error) { showError(error); }
  finally { submit.disabled = false; setText(submit, "project.app.action.create"); }
}

function formatValue(value) {
  if (value === null) return t("app.app.value.unset");
  if (Array.isArray(value)) return value.join(t("app.app.listSeparator"));
  if (typeof value === "object") return Object.values(value).filter((item) => item !== null && (!Array.isArray(item) || item.length)).map((item) => (Array.isArray(item) ? item.join(t("app.app.listSeparator")) : item)).join(" – ") || t("app.app.value.unset");
  return String(value);
}

function formatTime(value) { return formatDate(value, { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }); }
function formatClock(value) { return formatDate(value, { hour: "2-digit", minute: "2-digit", second: "2-digit" }); }
function formatBytes(value) { if (value < 1024) return `${value} B`; if (value < 1048576) return `${(value / 1024).toFixed(1)} KB`; return `${(value / 1048576).toFixed(1)} MB`; }
function escapeHtml(value) { return String(value).replace(/[&<>'"]/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" })[character]); }

$("#open-settings").addEventListener("click", openSettings);
$("#custom-rule-form").addEventListener("submit", saveCustomRule);
$("#agent-probe").addEventListener("click", probeAgent);
$("#vision-probe")?.addEventListener("click", probeVisionAgent);
$$('[data-settings-tab]').forEach((button) => button.addEventListener("click", () => {
  const tab = button.dataset.settingsTab;
  $$('[data-settings-tab]').forEach((item) => item.setAttribute("aria-selected", String(item === button)));
  $("#settings-agent").hidden = tab !== "agent";
  $("#settings-rules").hidden = tab !== "rules";
}));
$("#custom-rule-list").addEventListener("click", async (event) => {
  const button = event.target.closest("[data-rule-delete]");
  if (!button) return;
  try {
    await api(`/v1/settings/rules/${button.dataset.ruleDelete}`, { method: "DELETE" });
    settingsFeedbackFn(() => t("settings.app.rules.feedback.deleted"));
    await loadSettings();
    if (state.project) await selectProject(state.activeId);
  } catch (error) {
    settingsFeedback(error.message || String(error), true);
  }
});
$("#new-project").addEventListener("click", () => $("#new-project-dialog").showModal());
$("#open-import").addEventListener("click", openImportDialog);
$("#open-export").addEventListener("click", openExportDialog);
$("#import-drawing-form").addEventListener("submit", uploadDrawingFiles);
$("#export-drawing-form").addEventListener("submit", exportDrawing);
$("#drawing-files").addEventListener("change", renderSelectedDrawingFiles);
$$('[data-close-dialog]').forEach((button) => button.addEventListener("click", () => $(`#${button.dataset.closeDialog}`).close()));
const fileDrop = $("#file-drop");
fileDrop.addEventListener("dragover", (event) => { event.preventDefault(); fileDrop.classList.add("dragging"); });
fileDrop.addEventListener("dragleave", () => fileDrop.classList.remove("dragging"));
fileDrop.addEventListener("drop", (event) => {
  event.preventDefault();
  fileDrop.classList.remove("dragging");
  $("#drawing-files").files = event.dataTransfer.files;
  renderSelectedDrawingFiles();
});
$("#new-project-form").addEventListener("submit", createProject);
$("#composer").addEventListener("submit", sendMessage);
function updateTraceToggleLabels(collapsed) {
  const toggle = $("#trace-toggle");
  if (!toggle) return;
  claimElement(toggle);
  const label = collapsed ? t("a11y.app.trace.expand") : t("a11y.app.trace.collapse");
  toggle.setAttribute("aria-label", label);
  toggle.setAttribute("title", label);
}
$("#trace-toggle").addEventListener("click", () => {
  const panel = $("#process-trace"), collapsed = panel.classList.toggle("collapsed");
  $("#trace-toggle").setAttribute("aria-expanded", String(!collapsed));
  updateTraceToggleLabels(collapsed);
});
$("#message-input").addEventListener("keydown", (event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); $("#composer").requestSubmit(); } });
function closeProjectRail() {
  $(".project-rail").classList.remove("open");
  document.body.classList.remove("rail-open");
}

function closeWorkspaceDocks() {
  $$(".workspace-dock.open").forEach((dock) => dock.classList.remove("open"));
  document.body.classList.remove("dock-open");
}

$("#mobile-projects").addEventListener("click", () => {
  const open = $(".project-rail").classList.toggle("open");
  document.body.classList.toggle("rail-open", open);
});
$("#rail-scrim")?.addEventListener("click", closeProjectRail);
$$("[data-dock-scrim]").forEach((button) => button.addEventListener("click", closeWorkspaceDocks));
$$('[data-workspace]').forEach((button) => button.addEventListener("click", () => switchWorkspace(button.dataset.workspace)));
$$('[data-cad-view]').forEach((button) => button.addEventListener("click", () => {
  state.cadView = button.dataset.cadView;
  $$('[data-cad-view]').forEach((item) => item.classList.toggle("active", item === button));
  compileCad();
}));
$$('[data-mep-filter]').forEach((button) => button.addEventListener("click", () => setMepFilter(button.dataset.mepFilter)));
$$('[data-cad-tool]').forEach((button) => button.addEventListener("click", () => setCadTool(button.dataset.cadTool)));
$("[data-cad-action='fit']").addEventListener("click", fitCad);
$$('[data-blender-view]').forEach((button) => button.addEventListener("click", () => {
  if (button.dataset.blenderView === "walk") blender.toggleWalkMode();
  else if (button.dataset.blenderView === "fit") blender.fitView();
  else blender.setView(button.dataset.blenderView);
}));
$("#blender-camera-view").addEventListener("change", (event) => blender.setCameraView(event.target.value));
$$('[data-blender-toggle]').forEach((button) => button.addEventListener("click", () => {
  button.classList.toggle("active");
  if (button.dataset.blenderToggle === "walls") blender.setWallsTransparent(button.classList.contains("active"));
  else if (button.dataset.blenderToggle === "floor") blender.setFloorSlabVisible(button.classList.contains("active"));
  else if (button.dataset.blenderToggle === "snap") blender.setSnapToWall(button.classList.contains("active"));
  else blender.setMepVisible(button.classList.contains("active"));
}));
$("#render-effects").addEventListener("click", renderBlenderEffects);
$("#open-render-gallery")?.addEventListener("click", () => renderEffectGallery(true));
$("#close-render-gallery").addEventListener("click", () => { $("#render-gallery").hidden = true; });
$$('[data-dock-tab]').forEach((button) => button.addEventListener("click", () => switchDockTab(button.dataset.dockTab)));
$$('[data-case-style]').forEach((button) => button.addEventListener("click", () => setCaseStyle(button.dataset.caseStyle)));
$$('[data-env-preset]').forEach((button) => button.addEventListener("click", () => applyEnvironmentPreset(button.dataset.envPreset)));
$$('[data-action="toggle-cad-dock"]').forEach((button) => button.addEventListener("click", () => {
  const open = $("#cad-dock").classList.toggle("open");
  document.body.classList.toggle("dock-open", open);
}));
$$('[data-action="toggle-blender-dock"]').forEach((button) => button.addEventListener("click", () => {
  const open = $("#blender-dock").classList.toggle("open");
  document.body.classList.toggle("dock-open", open);
}));
const drawing = $("#drawing");
drawing.addEventListener("pointerdown", handleCadPointerDown);
drawing.addEventListener("pointermove", handleCadPointerMove);
drawing.addEventListener("pointerup", handleCadPointerUp);
drawing.addEventListener("pointercancel", handleCadPointerUp);
drawing.addEventListener("wheel", handleCadWheel, { passive: false });
let cadResizeFrame = null;
new ResizeObserver(() => {
  if (state.workspace !== "cad" || !state.preview) return;
  if (cadResizeFrame) cancelAnimationFrame(cadResizeFrame);
  cadResizeFrame = requestAnimationFrame(() => {
    cadResizeFrame = null;
    fitCad();
  });
}).observe($("#cad-stage"));
$("#render-weather").addEventListener("change", () => blender.applyEnvironment({ weather: $("#render-weather").value }));
const FOCUS_NAMES = {
  cold_water: () => t("workbench.app.mepFocus.coldWater"), hot_water: () => t("workbench.app.mepFocus.hotWater"), drainage: () => t("workbench.app.mepFocus.drainage"),
  power: () => t("workbench.app.mepFocus.power"), weak_current: () => t("workbench.app.mepFocus.weakCurrent"), gas: () => t("workbench.app.mepFocus.gas"),
};
function mepFocusLabel(system) {
  return FOCUS_NAMES[system] ? FOCUS_NAMES[system]() : system;
}
$$('[data-mep-focus]').forEach((button) => button.addEventListener("click", () => {
  const system = button.dataset.mepFocus || null;
  blender.setSystemFocus(system);
  $$('[data-mep-focus]').forEach((chip) => chip.classList.toggle("active", chip === button));
  state.blenderOverride = system ? () => t("workbench.app.mepFocus.status", { system: mepFocusLabel(system) }) : () => t("workbench.app.mepFocus.all");
  setTextFn("#blender-status", state.blenderOverride);
}));
$$('[data-add-asset]').forEach((button) => button.addEventListener("click", () => addCatalogAssetToScene(button.dataset.addAsset, button.dataset.assetName)));
$("#custom-furniture-form").addEventListener("submit", submitCustomFurniture);
$("#open-custom-furniture")?.addEventListener("click", () => $("#custom-furniture-dialog").showModal());
$('[data-close-dialog="custom-furniture-dialog"]')?.addEventListener("click", () => $("#custom-furniture-dialog").close());
$("#quality-fix-btn").addEventListener("click", refineLayout);
$("#variants-gen-btn").addEventListener("click", generateVariants);
$("#mobile-workspace")?.addEventListener("click", () => {
  closeProjectRail();
  $(".preview-panel").classList.add("active-mobile");
  document.body.classList.add("workspace-open");
  requestAnimationFrame(() => {
    if (state.workspace === "blender") blender.resize();
    else fitCad();
  });
});
$("#close-mobile-workspace")?.addEventListener("click", () => {
  closeWorkspaceDocks();
  $(".preview-panel").classList.remove("active-mobile");
  document.body.classList.remove("workspace-open");
});

/* ---------- Runtime locale switch: re-render from state, never refetch or reload ---------- */
function captureClarifyDrafts() {
  const drafts = {};
  for (const id of ["area-min", "area-max", "floor-height-value", "floor-height-unit", "bath-count", "bath-locations"]) {
    const el = document.getElementById(id);
    if (el) drafts[id] = el.value;
  }
  return drafts;
}

function restoreClarifyDrafts(drafts) {
  for (const [id, value] of Object.entries(drafts)) {
    const el = document.getElementById(id);
    if (el) el.value = value;
  }
}

function refreshUpdateNotice() {
  const notice = $("#update-toast");
  if (!notice) return;
  notice.title = t("app.app.update.title");
  const label = notice.querySelector(".update-toast-body > span");
  if (label) label.textContent = t("app.app.update.action");
}

function rerenderForLocale() {
  try {
    // Sidebar and project header.
    renderProjects();
    if (state.project) renderProjectHeader();

    // Conversation, memory, workflow, findings, clarifications, process trace, quality and variants.
    if (Array.isArray(state.messages)) renderMessages(state.messages);
    if (Array.isArray(state.memories)) renderMemory(state.memories);
    if (state.workflowShown) renderWorkflow(state.workflowShown);
    if (Array.isArray(state.findings)) renderFindings(state.findings);
    const drafts = captureClarifyDrafts();
    if (Array.isArray(state.clarifyQuestions)) renderClarifications(state.clarifyQuestions);
    restoreClarifyDrafts(drafts);
    if (state.processTask) renderProcessTrace();
    if (state.qualityReport) renderQuality(state.qualityReport);
    if (Array.isArray(state.variants)) renderVariants(state.variants);

    // CAD: rebuild localized SVG text and properties while keeping view box, selection, tool, filter and layers.
    if (state.preview) compileCad({ preserveView: true });
    else renderCadProperties(null);

    // Blender: workbench.js refreshes its own userData on locale change; re-render the shell around it.
    if (Array.isArray(state.sceneObjects)) renderSceneOutliner(state.sceneObjects);
    renderBlenderProperties(state.blenderSelected);

    // Drawings, asset library, case library, render dock and gallery.
    if (Array.isArray(state.drawingFiles)) {
      renderDrawingFiles();
      renderReferenceImages();
      renderSelectedDrawingFiles();
    }
    if (Array.isArray(state.drawingExports)) renderDrawingExports();
    renderCadAnalysis();
    renderAssetLibrary();
    renderCaseLibrary();
    renderRenderDock();
    const gallery = $("#render-gallery");
    if (gallery) renderEffectGallery(!gallery.hidden);

    // Settings dialog and vision card.
    if (settingsState.agent) renderAgentInfo(settingsState.agent);
    if (settingsState.rules) renderCustomRules(settingsState.rules);
    if (visionState.view === "loading") renderVisionLoading();
    else if (visionState.view === "ready") renderVisionCard(visionState.data, visionState.reachable);
    if (visionState.probe) setVisionProbeResultView(visionState.probe);

    // Asset loading badge, update notice, trace toggle, then every registered status/feedback node.
    if (assetsStatusState.detail) applyAssetsStatus(assetsStatusState.detail);
    refreshUpdateNotice();
    const tracePanel = $("#process-trace");
    updateTraceToggleLabels(Boolean(tracePanel && tracePanel.classList.contains("collapsed")));
    refreshLocalizedText();
  } catch (error) {
    console.error("[i18n] app re-render failed", error);
  }
}

onLocaleChange(() => rerenderForLocale());

setupServiceWorkerUpdates();
const versionChip = $("#app-version");
if (versionChip) versionChip.textContent = `v${APP_VERSION}`;
if (new URLSearchParams(location.search).get("settings") === "1") {
  openSettings();
}
loadCases();
setCadTool("select");
refreshIcons();
loadProjects().catch(showError);
