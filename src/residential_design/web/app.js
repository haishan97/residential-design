import { BlenderWorkbench } from "/assets/workbench.js";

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
        : body.detail?.message || body.detail?.code || `请求失败 (${response.status})`,
    );
  }
  return response.json();
};

initAssetsStatus();
const blender = new BlenderWorkbench($("#blender-canvas"), {
  onSelect: renderBlenderProperties,
  onAssetMove: commitAssetTransform,
  onAssetBlocked: () => showToast("目标位置与其他家具重叠，已放回原位。", "error", 2600),
  onSceneChange: (objects, stats) => {
    renderSceneOutliner(objects);
    $("#scene-count").textContent = objects.length;
    $("#scene-stats").textContent = `Objects ${stats.objects} · Tris ${stats.triangles.toLocaleString("zh-CN")}`;
    const openings = state.preview?.construction.openings || [];
    const eligible = openings.filter((opening) => opening.eligible_for_blender !== false).length;
    $("#blender-status").textContent = `场景就绪 · 门窗校核 ${eligible}/${openings.length} · ${state.preview?.render.wall_height_mm || 0} mm 层高`;
  },
});

const FALLBACK_FINISHES = ["#8f8f8b", "#6e4326", "#1f2124", "#d9cbb4", "#b0664a", "#60766b"];
const WALL_PALETTE = [
  ["#E8E2D6", "暖白"], ["#B4BFA8", "豆绿"], ["#CFB3A5", "陶土粉"],
  ["#D6D6D2", "浅灰"], ["#B8C8D4", "雾蓝"], ["#EFE6D4", "奶油"],
];
const MOVABLE_FURNITURE = new Set([
  "sofa", "bed", "table", "chair", "table_lamp", "cabinet", "tv", "tv_cabinet", "ac", "案例库家具",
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
    showToast("家具位置已更新。", "success", 2000);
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
  return identifier.startsWith("#") ? `自定义色 ${identifier}` : identifier;
}

function colorChipStyle(identifier) {
  const material = (state.catalog?.materials || []).find((item) => item.id === identifier);
  if (material?.base_color) return material.base_color;
  if (identifier.startsWith("#")) return identifier;
  return "#777";
}

const RULE_TITLES = {
  "INPUT.REQUIRED": "必填需求项核对",
  "INPUT.BATHROOM.COUNT_MATCH": "卫生间数量与位置条目一致性",
  "MEP.FRIDGE.DEDICATED_CIRCUIT": "冰箱独立回路建议",
  "MEP.GAS.OPEN_KITCHEN.ALARM": "开放式厨房燃气报警校核",
  "LAYOUT.SOFA.VIEWING_DISTANCE": "客厅视距与朝向",
  "LAYOUT.CIRCULATION.WALKWAY": "客厅通行净宽校核",
  "LAYOUT.BED.SIDE_CLEARANCE": "卧室床边通行净距",
  "LAYOUT.DINING.KITCHEN_DISTANCE": "餐厨动线距离",
  "GUARD.TEXT.HIGH_RISK": "高风险表述复核",
  "GUARD.TEXT.PROMPT_INJECTION": "输入内容安全校验",
  "GUARD.TEXT.AREA.CONFLICT": "面积信息一致性",
  "GUARD.TEXT.AREA.RANGE": "面积取值合理性",
  "GUARD.TEXT.FLOOR_HEIGHT.CONFLICT": "层高信息一致性",
  "GUARD.TEXT.FLOOR_HEIGHT.RANGE": "层高取值合理性",
  "GUARD.TEXT.DOOR_WIDTH.RANGE": "门洞宽度取值合理性",
  "GUARD.CONTEXT.STRUCTURE.UNGROUNDED": "结构形式依据不足",
  "GUARD.CONTEXT.BUILDING_CONDITION.UNGROUNDED": "房屋状态依据不足",
  "GUARD.CONTEXT.AREA.ORDER": "面积区间顺序",
  "GEO.ROOM.MIN_VERTICES": "房间边界几何有效性",
  "GEO.ROOM.VALID_POLYGON": "房间边界几何有效性",
  "GEO.ROOM.MIN_DIMENSION": "房间最小尺度",
  "GEO.ROOM.ASPECT_RATIO": "房间长宽比",
  "GEO.DOOR.WITHIN_HOST": "门洞与宿主墙段匹配",
  "PROCESS.RENOVATION.SOURCE_DRAWING": "存量房现状图纸依据",
  "PROCESS.FLOOR.FINISH_SLAB_SEPARATION": "地面构造分层完整性",
  "CN.RES.CLEAR_HEIGHT.LIVING": "起居室净高校核",
  "CN.RES.CLEAR_HEIGHT.WET": "湿区净高校核",
  "CN.RES.DOOR.OPENING.MIN": "门洞净宽候选值校核",
  "CN.RES.WINDOW.SILL.GUARD": "外窗窗台防护高度",
  "CN.WATER.DRAIN.DN110.SLOPE": "排水横管坡度校核",
  "CN.WATER.DRAIN.DN50.SLOPE": "排水支管坡度校核",
  "CN.WATER.TRAP.SEAL": "存水弯水封深度",
  "CN.ELECTRIC.CIRCUIT.KITCHEN": "厨房回路配置校核",
  "CN.GAS.OPEN_KITCHEN.ALARM": "开放式厨房燃气报警校核",
  "CANDIDATE.CN.RES.CLEAR_HEIGHT": "净高候选阈值复核",
  "CANDIDATE.CN.RES.DOOR.DEFAULT_HEIGHT": "默认门洞高度复核",
  "CANDIDATE.CN.RES.ENTRY_DOOR": "入户门洞尺寸复核",
  "CANDIDATE.CN.RES.WINDOW.SILL": "窗台高度候选阈值复核",
  "CANDIDATE.CN.RES.WINDOW.SILL_GUARD": "窗台防护候选阈值复核",
  "CANDIDATE.CN.RES.DOOR.DIMENSIONS": "门洞尺寸复核",
  "CANDIDATE.CN.RES.DOOR.DRAFT_MIN": "门洞尺寸候选最小值复核",
  "CANDIDATE.CN.RES.ENTRY_DOOR.INVALID_DIMENSION": "入户门洞尺寸有效性",
  "CANDIDATE.CN.RES.ENTRY_DOOR.MIN": "入户门洞净开尺寸复核",
  "PRACTICE.MEP.ROUTE_COORDINATION": "管线综合避让校核",
  "PRACTICE.WATER.MANIFOLD": "给水分水器设置建议",
};
const EVIDENCE_LABELS = {
  locations: "位置条目", count: "数量", refrigerator_intent: "冰箱需求", breaker_a: "建议回路电流 A",
  distance_mm: "视距 mm", facing: "朝向电视墙", min_mm: "下限 mm", max_mm: "上限 mm",
  locations_count: "位置条目数", location_count: "位置条目数", required_count: "应填条目数",
  phrase: "命中表述", professional_review: "需专业复核", required_fields: "必填信息", reason: "原因", missing: "缺失项",
};
const SEVERITY_LABELS = { warning: "警告", must: "必须", suggestion: "建议", info: "提示" };

function ruleTitle(ruleId) {
  if (RULE_TITLES[ruleId]) return RULE_TITLES[ruleId];
  const prefix = String(ruleId || "").split(".")[0];
  return {
    GUARD: "输入校核", CANDIDATE: "候选规范复核", CN: "规范校核", GEO: "几何有效性",
    LAYOUT: "布局体检", MEP: "机电校核", INPUT: "需求完整性", PROCESS: "流程依据校核", PRACTICE: "工程实践校核",
  }[prefix] || ruleId;
}

function findingTone(finding) {
  if (finding.outcome === "pass") return "pass";
  if (finding.outcome === "ask") return "warn";
  if (finding.outcome === "warn" || finding.outcome === "info" || ["suggestion", "info"].includes(finding.severity)) return "info";
  return finding.severity === "warning" ? "warn" : "danger";
}

function findingBadge(finding, tone) {
  if (tone === "pass") return "已通过";
  if (finding.outcome === "ask") return "待确认";
  if (finding.severity === "warning") return "建议复核";
  if (finding.severity === "suggestion" || finding.severity === "info") return "提示";
  return "必须复核";
}

function evidenceText(values) {
  return Object.entries(values || {}).map(([key, value]) => {
    const label = EVIDENCE_LABELS[key] || key;
    if (typeof value === "boolean") return `${label}：${value ? "是" : "否"}`;
    if (Array.isArray(value)) return `${label}：${value.join("、")}`;
    return `${label}：${value}`;
  }).join(" · ");
}

function findingMarkup(finding) {
  const tone = findingTone(finding);
  const icon = tone === "pass" ? "circle-check" : tone === "danger" ? "circle-alert" : tone === "warn" ? "triangle-alert" : "info";
  const actual = evidenceText(finding.actual);
  const expected = evidenceText(finding.expected);
  const evidence = tone !== "pass" && (actual || expected)
    ? `<div class="finding-evidence">${actual ? `<span class="evidence-chip">实际 · ${escapeHtml(actual)}</span>` : ""}${expected ? `<span class="evidence-chip">期望 · ${escapeHtml(expected)}</span>` : ""}</div>`
    : "";
  return `<article class="finding-row ${tone}">
    <span class="finding-icon"><i data-lucide="${icon}"></i></span>
    <div class="finding-body">
      <header class="finding-head"><b>${escapeHtml(ruleTitle(finding.rule_id))}</b><span class="finding-badge">${findingBadge(finding, tone)}</span></header>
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
  const visible = [...(findings || [])].sort((left, right) => Number(left.outcome === "pass") - Number(right.outcome === "pass"));
  band.hidden = visible.length === 0;
  const pending = visible.filter((finding) => finding.outcome === "ask").length;
  const review = visible.filter((finding) => finding.outcome !== "pass" && finding.outcome !== "ask").length;
  const passed = visible.length - pending - review;
  const summary = [review ? `${review} 项需复核` : "", pending ? `${pending} 项待确认` : ""].filter(Boolean).join(" · ") || `${passed} 项已通过`;
  $("#findings-count").textContent = summary;
  const overview = $("#findings-overview");
  if (overview) {
    const checked = state.project?.validation?.checked_rule_count;
    const parts = [];
    if (checked) parts.push(`共校验 ${checked} 条规则`);
    parts.push(review ? `${review} 项需复核` : pending ? `${pending} 项待确认` : "无需复核项");
    if (review && pending) parts.push(`${pending} 项待确认`);
    if (passed) parts.push(`${passed} 项建议已通过`);
    overview.textContent = `${parts.join(" · ")}。`;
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
  band.hidden = false;
  const score = Number(report.aesthetic?.score ?? 0);
  const scoreEl = $("#quality-score");
  const level = score >= 80 ? "优秀" : score >= 60 ? "良好" : "待优化";
  scoreEl.className = score >= 80 ? "score-good" : score >= 60 ? "score-mid" : "score-low";
  scoreEl.innerHTML = `<strong>${score.toFixed(0)}</strong><span class="score-unit">/ 100</span><em class="score-level">${level}</em>`;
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
    : `<p class="quality-ok"><i data-lucide="circle-check"></i><span>动线与视距检查全部通过。</span></p>`;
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
      showToast("未发现需要修正的布局问题。", "info");
    } else {
      showToast(`已自动修正 ${moved} 处布局，评分 ${report.final_score.toFixed(0)} 分。`, "success");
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
    band.hidden = false;
    $("#variants-list").innerHTML = "";
    $("#variants-count").textContent = "";
  }
}

function renderVariants(variants) {
  const band = $("#variants-band");
  const list = $("#variants-list");
  if (!band || !list) return;
  band.hidden = false;
  $("#variants-count").textContent = variants?.length ? `${variants.length} 套` : "";
  list.innerHTML = variants?.length
    ? variants.map((variant) => `
    <div class="variant-row">
      <div class="variant-head">
        <b>${escapeHtml(variant.label)}</b>
        <span class="variant-score">${variant.score.toFixed(1)} 分</span>
      </div>
      <p class="variant-desc">${escapeHtml(variant.description)}</p>
      <div class="variant-actions">
        <span class="variant-wall" style="background:${escapeHtml(variant.wall_color_hex)}" title="墙面色"></span>
        <button type="button" class="variant-apply" data-apply-variant="${escapeHtml(variant.variant_id)}">采用此方案</button>
      </div>
    </div>`).join("")
    : `<p class="variants-empty">尚未生成候选方案。系统会基于当前户型给出三种风格与配色方向，并按构图评分排序。</p>`;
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
    showToast("已生成风格候选，评分排序完成。", "success");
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
    showToast("方案已应用，配色与布局已生效。", "success");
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
  const open = (questions || []).filter((q) => q.category === "required");
  band.hidden = open.length === 0;
  $("#clarify-count").textContent = `${open.length} 项`;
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
        <label>最小 ㎡<input type="number" min="5" max="2000" step="1" id="area-min" placeholder="85"></label>
        <label>最大 ㎡<input type="number" min="5" max="2000" step="1" id="area-max" placeholder="95"></label>
        <button type="button" class="primary clarify-submit" data-question="${escapeHtml(question.id)}" data-kind="area_range">确认</button>
      </div>`;
    } else if (question.id === "required.floor_height") {
      body = `<div class="clarify-inputs">
        <label>层高<input type="number" min="2" max="6" step="0.01" id="floor-height-value" placeholder="2.8"></label>
        <label>单位<select id="floor-height-unit"><option value="m">米</option><option value="mm">毫米</option></select></label>
        <button type="button" class="primary clarify-submit" data-question="${escapeHtml(question.id)}" data-kind="floor_height">确认</button>
      </div>`;
    } else if (question.id === "required.bathrooms") {
      body = `<div class="clarify-inputs">
        <label>数量<input type="number" min="0" max="10" step="1" id="bath-count" value="1"></label>
        <label>位置（顿号分隔）<input type="text" id="bath-locations" placeholder="主卫：主卧；公卫：公区"></label>
        <button type="button" class="primary clarify-submit" data-question="${escapeHtml(question.id)}" data-kind="bathrooms">确认</button>
      </div>`;
    }
    return `<article class="clarify-card" data-question-id="${escapeHtml(question.id)}">
      <header><b>${escapeHtml(question.prompt)}</b><span class="clarify-blocking">必答</span></header>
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
    showToast("已确认，规格已更新。", "success", 2400);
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
      showToast("面积范围无效：需要 5–2000 ㎡，且最小 ≤ 最大。", "error");
      return;
    }
    submitClarification(questionId, { min_m2: minValue, max_m2: maxValue });
  } else if (kind === "floor_height") {
    const value = Number($("#floor-height-value").value);
    const unit = $("#floor-height-unit").value;
    const valid = unit === "m" ? value >= 2 && value <= 6 : value >= 2000 && value <= 6000;
    if (!valid) {
      showToast("层高无效：2–6 米（或 2000–6000 毫米）。", "error");
      return;
    }
    submitClarification(questionId, { value, unit });
  } else if (kind === "bathrooms") {
    const count = Number($("#bath-count").value);
    const locations = $("#bath-locations").value
      .split(/[、,，;；\s]+/).map((item) => item.trim()).filter(Boolean);
    if (!(count >= 0 && count <= 10)) {
      showToast("卫生间数量无效（0–10）。", "error");
      return;
    }
    if (count > 0 && !locations.length) {
      showToast("请填写卫生间位置（如：主卧、公区）。", "error");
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
  showToast(`操作未完成：${error.message}`, "error", 6000);
}

const ENV_PRESETS = {
  daylight: { weather: "sunny", daylight: true, ceiling_lights: false, accent_lights: false },
  golden: { weather: "cloudy", daylight: true, ceiling_lights: false, accent_lights: true },
  night: { weather: "night", daylight: false, ceiling_lights: true, accent_lights: true },
  studio: { weather: "cloudy", daylight: true, ceiling_lights: true, accent_lights: false },
};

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
  $("#blender-status").textContent = `实时视口环境已切换：${{ daylight: "日光", golden: "黄昏", night: "夜景", studio: "工程查看" }[preset]}`;
}

function projectLabel(project) {
  const status = project.status === "ready"
    ? { text: "已通过", tone: "ok" }
    : project.status === "attention"
      ? { text: "需复核", tone: "warn" }
      : { text: project.open_question_count ? `待完善 · ${project.open_question_count} 项待澄清` : "待完善", tone: "info" };
  return `<span class="project-icon"><i data-lucide="house"></i></span><span><b>${escapeHtml(project.name)}</b><small><i class="state-dot ${status.tone}"></i><span>v${project.latest_spec_version} · ${escapeHtml(status.text)}</span></small></span>`;
}

function renderProjects() {
  const list = $("#project-list");
  const count = $("#project-count");
  if (count) count.textContent = state.projects.length ? String(state.projects.length).padStart(2, "0") : "";
  list.innerHTML = state.projects.length
    ? state.projects.map((project) => `<button class="project-item ${project.project_id === state.activeId ? "active" : ""}" data-project="${project.project_id}"${project.project_id === state.activeId ? ' aria-current="true"' : ""}>${projectLabel(project)}</button>`).join("")
    : `<div class="project-empty"><b>尚无项目</b>点击上方「新建项目」，用一段需求描述开始。</div>`;
  list.querySelectorAll("[data-project]").forEach((button) => button.addEventListener("click", () => selectProject(button.dataset.project)));
  refreshIcons();
}

async function loadProjects(selectNewest = false) {
  setProjectStatus("连接中…", "neutral");
  state.projects = await api("/v1/projects");
  if (state.activeId && !state.projects.some((item) => item.project_id === state.activeId)) {
    state.activeId = null;
  }
  if (selectNewest && state.projects[0]) state.activeId = state.projects[0].project_id;
  renderProjects();
  if (!state.activeId && state.projects[0]) {
    await selectProject(state.projects[0].project_id);
  } else if (!state.activeId) {
    $("#project-title").textContent = "尚未创建项目";
    setProjectStatus("待创建", "neutral");
    const engine = $("#engine-state");
    engine.textContent = "规则引擎";
    delete engine.dataset.tone;
    $("#preview-updated").textContent = "待生成";
    $("#workflow-panel").hidden = true;
    $("#quality-band").hidden = true;
    $("#variants-band").hidden = true;
    renderMemory([]);
    renderMessages([]);
    renderClarifications([]);
    renderFindings([]);
  }
}

async function addCatalogAssetToScene(assetId, assetName) {
  if (!state.project) {
    showToast("请先创建或选择项目。", "error");
    return;
  }
  try {
    const result = await api(`/v1/projects/${state.activeId}/message-tasks`, {
      method: "POST",
      body: JSON.stringify({ text: `增加${assetName}`, base_spec_version: state.project.spec.spec_version }),
    });
    state.processTask = result.task;
    state.processEvents = result.events;
    renderProcessTrace();
    scheduleProcessPoll(result.task.id);
    showToast(`已提交「增加${assetName}」，确定性引擎编译中…`, "info");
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
    showToast("尺寸无效：宽 300–5000、深 200–3000、高 200–2600 mm。", "error");
    return;
  }
  const submit = $("#custom-furniture-form .primary");
  submit.disabled = true;
  submit.textContent = "解析参考图…";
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
    showToast(`已生成「${record.name}」（${record.extraction.category}），可在场景中拖拽调整。`, "success", 5000);
    await selectProject(state.activeId);
  } catch (error) {
    showError(error);
  } finally {
    submit.disabled = false;
    submit.textContent = "生成并放入场景";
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
  state.project = null;
  state.preview = null;
  state.workflow = null;
  renderProjects();
  document.body.classList.add("loading");
  $(".project-rail").classList.remove("open");
  document.body.classList.remove("rail-open");
  try {
    setProjectStatus("加载中…", "neutral");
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

function setProjectStatus(text, tone = "neutral") {
  const el = $("#project-status");
  if (!el) return;
  el.textContent = text;
  el.dataset.tone = tone;
}

function renderProjectHeader() {
  const summary = state.projects.find((item) => item.project_id === state.activeId);
  $("#project-title").textContent = summary?.name || "住宅设计项目";
  const validation = state.project.validation;
  if (validation.outcome === "pass") setProjectStatus("已通过", "ok");
  else if (validation.outcome === "fail") setProjectStatus("需复核", "warn");
  else setProjectStatus("待完善", "neutral");
  $("#memory-version").textContent = `规格 v${state.project.spec.spec_version}`;
  const findings = validation.findings || [];
  const pending = findings.filter((finding) => finding.outcome === "ask").length;
  const review = findings.filter((finding) => finding.outcome !== "pass" && finding.outcome !== "ask").length;
  const engine = $("#engine-state");
  const engineSummary = [review ? `${review} 项需复核` : "", pending ? `${pending} 项待确认` : ""].filter(Boolean).join(" · ");
  engine.textContent = `${validation.checked_rule_count} 条规则 · ${engineSummary || "全部通过"}`;
  engine.dataset.tone = review ? "warn" : pending ? "accent" : "ok";
}

function renderMessages(messages) {
  $("#message-count").textContent = `${messages.length} 条记录`;
  $("#messages").innerHTML = messages.length
    ? messages.map((message) => `<article class="message ${message.role}"><div class="bubble">${escapeHtml(message.content)}</div><div class="message-meta"><span class="message-role">${message.role === "user" ? "需求方" : "设计助手"}</span><time>规格 v${message.spec_version || "—"} · ${formatTime(message.created_at)}</time></div></article>`).join("")
    : `<div class="empty-state">本项目还没有对话，可在下方描述设计需求开始。</div>`;
  $("#messages").scrollTop = $("#messages").scrollHeight;
}

function processStatusText(task) {
  if (task.status === "complete") return `已完成 · 规格 v${task.result_spec_version}`;
  if (task.status === "failed") return "本轮未提交";
  if (task.status === "running") return "正在完善建筑设计";
  return "等待执行";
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
    ? `已完成 · 当前规格 v${currentVersion}`
    : processStatusText(task);
  $("#process-model").textContent = hasDeterministicRevision
    ? `${task.model || "外接智能体"} + 确定性规则引擎`
    : task.model || "正在连接外接智能体";
  const eventMarkup = state.processEvents.map((event) => {
    const icon = event.status === "running" ? "loader-circle" : event.status === "complete" ? "circle-check" : event.status === "failed" ? "triangle-alert" : "circle";
    return `<li class="process-event ${event.status}" data-stage="${event.stage}"><i data-lucide="${icon}"></i><div><b>${escapeHtml(event.title)}</b><p>${escapeHtml(event.detail)}</p></div><time>${formatClock(event.updated_at)}</time></li>`;
  });
  if (hasDeterministicRevision) {
    const mepSummary = state.preview
      ? `当前编译结果为 ${state.preview.mep.points.length} 个水电点位、${state.preview.mep.routes.length} 条管线。`
      : "";
    eventMarkup.push(`<li class="process-event complete" data-stage="deterministic_revision"><i data-lucide="circle-check"></i><div><b>确定性修订已提交</b><p>CAD 源图证据、工程假设和全量规则校验已写入规格 v${currentVersion}；${mepSummary}本步骤未调用外接智能体。</p></div><time>${formatClock(state.project.spec.created_at)}</time></li>`);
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
      showToast("本轮更新已提交，规格已重新编译。", "success", 2400);
      await loadProjects();
      await selectProject(projectId);
    } else if (task.status === "failed") {
      const detail = state.processEvents.findLast?.((event) => event.status === "failed");
      showToast(detail ? `本轮未提交：${detail.detail}` : "本轮未提交，规格保持原版本。", "error", 5200);
    }
  } catch (error) {
    setComposerBusy(false);
    showError(error);
  }
}

const MEMORY_KEY_LABELS = {
  door_height_mm: "门洞高度", window_sill_height_mm: "窗台高度", socket_height_mm: "插座高度", switch_height_mm: "开关高度",
};
const MEMORY_ENUM_LABELS = {
  frame: "框架结构", shear_wall: "剪力墙结构", brick_concrete: "砖混结构", steel: "钢结构",
  new: "新房", existing: "存量房", closed: "封闭式厨房", open: "开放式厨房", semi_open: "半开放式厨房",
};

function memoryValueText(item) {
  const value = item.value;
  if (value === null || value === undefined) return "未设置";
  if (typeof value === "object" && !Array.isArray(value) && "min_m2" in value) {
    const min = Number(value.min_m2), max = Number(value.max_m2);
    const fmt = (number) => (Number.isInteger(number) ? String(number) : number.toFixed(1));
    return min === max ? `${fmt(min)} ㎡` : `${fmt(min)}–${fmt(max)} ㎡`;
  }
  if (typeof value === "object" && !Array.isArray(value) && "count" in value) {
    const locations = (value.locations || []).join("、");
    return `${value.count} 间${locations ? ` · ${locations}` : ""}`;
  }
  if (typeof value === "string") return MEMORY_ENUM_LABELS[value] || value;
  if (Array.isArray(value)) return value.map((entry) => MEMORY_ENUM_LABELS[entry] || entry).join("、");
  if (/_mm$/.test(item.semantic_key || "") || /_mm$/.test(item.label || "")) return `${value} mm`;
  return String(value);
}

function renderMemory(memories) {
  const groups = [["fact", "用户事实"], ["assumption", "当前假设"], ["decision", "已确认决策"], ["pending", "待澄清项"]];
  const active = (memories || []).filter((item) => item.status === "active");
  const level = (item) => (String(item.semantic_key || "").startsWith("/project_context/") ? 0 : 1);
  $("#memory-grid").innerHTML = groups.map(([kind, label]) => {
    const items = active.filter((item) => item.category === kind).sort((left, right) => (kind === "assumption" ? level(left) - level(right) : 0));
    const rows = items.length
      ? kind === "pending"
        ? `<div class="memory-items memory-notes">${items.map((item) => `<div class="memory-note"><p class="memory-note-title">${escapeHtml(item.label)}</p>${item.value ? `<p class="memory-note-why">${escapeHtml(memoryValueText(item))}</p>` : ""}</div>`).join("")}</div>`
        : `<div class="memory-items">${items.map((item) => `<div class="memory-item"><span class="memory-key">${escapeHtml(MEMORY_KEY_LABELS[item.label] || item.label)}</span><span class="memory-val">${escapeHtml(memoryValueText(item))}</span></div>`).join("")}</div>`
      : `<p class="memory-empty">暂无</p>`;
    return `<div class="memory-group" data-kind="${kind}"><header><h3>${label}</h3><span class="memory-count">${items.length}</span></header>${rows}</div>`;
  }).join("");
}

function workflowStatusText(status) {
  return { complete: "已完成", in_progress: "进行中", blocked: "待处理", ready: "待开始" }[status] || status;
}

function renderWorkflow(workflow) {
  const panel = $("#workflow-panel");
  if (!panel || !workflow) return;
  panel.hidden = false;
  const overall = {
    complete: { text: "全部完成", tone: "ok" },
    in_progress: { text: "进行中", tone: "accent" },
    blocked: { text: "有待处理事项", tone: "warn" },
  }[workflow.overall_status] || { text: workflow.overall_status, tone: "neutral" };
  const statusEl = $("#workflow-status");
  statusEl.textContent = overall.text;
  statusEl.dataset.tone = overall.tone;
  $("#workflow-next").textContent = workflow.next_action;
  $("#workflow-stages").innerHTML = workflow.stages.map((item, index) => `
    <article class="workflow-stage ${item.status}${item.blocking ? " blocking" : ""}">
      <div class="workflow-stage-rail"><div class="workflow-stage-index">${index + 1}</div></div>
      <div class="workflow-stage-body"><div class="workflow-stage-head"><b>${escapeHtml(item.label)}</b><span class="stage-status">${workflowStatusText(item.status)}</span></div>
      <p>${escapeHtml(item.summary)}</p><small><span class="stage-next">${escapeHtml(item.next_action)}</span><span class="stage-evidence">证据 ${item.evidence_count}</span></small></div>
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
  $("#reference-count").textContent = `${references.length} 张`;
  $("#reference-list").innerHTML = references
    .map(
      (item) => `<a href="${item.download_url}" target="_blank" rel="noopener" title="${escapeHtml(item.original_name)}"><img src="${item.download_url}" alt="${escapeHtml(item.original_name)}" loading="lazy"><span>${escapeHtml(item.original_name)}</span></a>`
    )
    .join("");
}

function renderDrawingFiles() {
  const list = $("#drawing-file-list");
  $("#drawing-file-count").textContent = `${state.drawingFiles.length} 个文件`;
  list.innerHTML = state.drawingFiles.length
    ? state.drawingFiles.map((item) => {
      const ingestion = state.cadIngestions.find((candidate) => candidate.file_id === item.id);
      const status = ingestion ? { processing: "解析中", ready: "待确认", confirmed: "已采用", failed: "解析失败" }[ingestion.status] : "未解析";
      const action = item.kind === "dwg"
        ? ingestion
          ? `<button type="button" data-show-cad="${ingestion.id}">${ingestion.status === "confirmed" ? "查看" : "候选"}</button>`
          : `<button type="button" data-ingest-file="${item.id}">解析</button>`
        : "";
      return `<div class="artifact-row"><i data-lucide="${artifactIcon(item)}"></i><span><b>${escapeHtml(item.original_name)}</b><small>${item.discipline === "floor_plan" ? "平面图" : item.discipline === "reference_render" ? "效果图参考" : "施工图 / 大样"} · ${formatBytes(item.size_bytes)} · ${formatTime(item.created_at)}${item.kind === "dwg" ? ` · ${status}` : ""}</small></span><span class="artifact-actions">${action}<a href="${item.download_url}" title="下载原文件">下载</a></span></div>`;
    }).join("")
    : `<div class="artifact-empty">本项目尚未导入图纸资料</div>`;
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
  panel.innerHTML = `<div class="dialog-section-head"><b>CAD 解析候选</b><span>${escapeHtml(ingestion.model || "确定性解析")}</span></div>
    <p class="cad-analysis-summary">${escapeHtml(semantic?.drawing_summary || ingestion.error || "等待语义分析")}</p>
    <div class="cad-candidates">${ingestion.candidates.map((candidate) => `<label class="cad-candidate"><input type="radio" name="cad-candidate" value="${candidate.id}" ${candidate.id === selected ? "checked" : ""} ${ingestion.status === "confirmed" ? "disabled" : ""}><img src="${candidate.preview_url}" alt="${escapeHtml(candidate.label)}"><span><b>${escapeHtml(candidate.label)}</b><small>${candidate.width_mm.toLocaleString("zh-CN")} × ${candidate.height_mm.toLocaleString("zh-CN")} mm · ${candidate.entity_count.toLocaleString("zh-CN")} 实体${candidate.geometry_truncated ? " · 已达候选上限" : ""}${candidate.id === semantic?.recommended_candidate_id ? " · 模型推荐" : ""}</small></span></label>`).join("")}</div>
    <p class="cad-analysis-meta">模型空间 ${ingestion.model_entity_count.toLocaleString("zh-CN")} · 展开几何 ${(ingestion.parsed_entity_count || ingestion.model_entity_count).toLocaleString("zh-CN")} · 块引用 ${(ingestion.insert_count || 0).toLocaleString("zh-CN")} · 图层映射 ${semantic?.layer_mappings.length || 0} 项 · ${Object.entries(mappingCounts).map(([key, value]) => `${key} ${value}`).join(" · ") || "暂无映射"}</p>
    ${ingestion.geometry_truncated ? `<p class="cad-analysis-warning">展开几何已达到 ${ingestion.parsed_entity_count.toLocaleString("zh-CN")} 条内部上限；顶层实体已优先保留，块展开为部分结果，正式采用前必须复核。</p>` : ""}
    ${(semantic?.warnings || []).length ? `<p class="cad-analysis-warning">${(semantic.warnings || []).map(escapeHtml).join(" · ")}</p>` : ""}
    <div class="cad-confirm-row"><span>确认后写入规格新版本，坐标保持 ODA/ezdxf 原值。</span><button type="button" class="primary" id="confirm-cad" ${ingestion.status === "confirmed" ? "disabled" : ""}>${ingestion.status === "confirmed" ? "已确认采用" : "确认并采用"}</button></div>`;
  $("#confirm-cad")?.addEventListener("click", confirmCadCandidate);
}

async function analyzeCadFile(fileId, button) {
  const feedback = $("#import-feedback");
  feedback.classList.remove("error");
  button.disabled = true;
  button.textContent = "ODA 解析中";
  try {
    const ingestion = await api(`/v1/projects/${state.activeId}/files/${fileId}/cad-ingestions`, { method: "POST" });
    state.cadIngestions = await api(`/v1/projects/${state.activeId}/cad-ingestions`);
    state.selectedCadIngestion = ingestion;
    renderDrawingFiles();
    renderCadAnalysis();
    feedback.textContent = `DXF 审计完成：${ingestion.model_entity_count.toLocaleString("zh-CN")} 个模型空间实体，展开 ${(ingestion.parsed_entity_count || ingestion.model_entity_count).toLocaleString("zh-CN")} 条几何和 ${(ingestion.insert_count || 0).toLocaleString("zh-CN")} 个块引用，已生成 ${ingestion.candidates.length} 个候选视口。`;
  } catch (error) {
    feedback.textContent = error.message;
    feedback.classList.add("error");
    button.disabled = false;
    button.textContent = "重试解析";
  }
}

async function confirmCadCandidate() {
  const ingestion = state.selectedCadIngestion;
  const selected = $('#cad-analysis input[name="cad-candidate"]:checked');
  if (!ingestion || !selected || !state.project) return;
  const button = $("#confirm-cad"), feedback = $("#import-feedback");
  button.disabled = true;
  button.textContent = "写入规格中";
  try {
    await api(`/v1/projects/${state.activeId}/cad-ingestions/${ingestion.id}/confirm`, {
      method: "POST",
      body: JSON.stringify({ candidate_id: selected.value, base_spec_version: state.project.spec.spec_version }),
    });
    feedback.textContent = "候选视口和图层映射已确认，CAD Scene IR 已切换为源图几何。";
    await loadProjects();
    await selectProject(state.activeId);
  } catch (error) {
    feedback.textContent = error.message;
    feedback.classList.add("error");
    button.disabled = false;
    button.textContent = "确认并采用";
  }
}

function renderDrawingExports() {
  const list = $("#drawing-export-list");
  $("#drawing-export-count").textContent = `${state.drawingExports.length} 个文件`;
  list.innerHTML = state.drawingExports.length
    ? state.drawingExports.slice(0, 8).map((item) => `<div class="artifact-row"><i data-lucide="${artifactIcon(item)}"></i><span><b>${escapeHtml(item.filename)}</b><small>${item.sheet} · ${item.scale} · v${item.spec_version} · ${formatBytes(item.size_bytes)}</small></span><a href="${item.download_url}" title="下载导出文件">下载</a></div>`).join("")
    : `<div class="artifact-empty">尚未生成正式图纸</div>`;
  refreshIcons();
}

function renderSelectedDrawingFiles() {
  const files = [...$("#drawing-files").files];
  $("#selected-files").textContent = files.length
    ? files.map((file) => `${file.name} (${formatBytes(file.size)})`).join(" · ")
    : "尚未选择文件";
}

async function openImportDialog() {
  if (!state.project) return;
  $("#import-feedback").textContent = "";
  renderDrawingFiles();
  renderCadAnalysis();
  $("#import-drawing-dialog").showModal();
}

async function openExportDialog() {
  if (!state.project) return;
  $("#export-feedback").textContent = "";
  $("#export-spec-version").textContent = `v${state.project.spec.spec_version}`;
  try {
    state.autocadInfo = await api("/v1/system/autocad");
  } catch (error) {
    state.autocadInfo = { dwg_export_available: false };
  }
  const dwgInput = $('#dwg-format-option input[value="dwg"]');
  dwgInput.disabled = !state.autocadInfo.dwg_export_available;
  $("#dwg-format-note").textContent = state.autocadInfo.dwg_export_available
    ? `通过 ${state.autocadInfo.dwg_converter === "oda" ? "ODA 27.1" : "AutoCAD Core"} 转换`
    : "需安装 Windows x64 ODA Converter";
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
    feedback.textContent = "请先选择至少一个图纸文件。";
    feedback.classList.add("error");
    return;
  }
  submit.disabled = true;
  submit.textContent = `正在上传 0/${files.length}`;
  try {
    for (let index = 0; index < files.length; index += 1) {
      submit.textContent = `正在上传 ${index + 1}/${files.length}`;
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
    feedback.textContent = `已将 ${files.length} 个图纸文件保存到当前项目。`;
  } catch (error) {
    feedback.textContent = error.message;
    feedback.classList.add("error");
  } finally {
    submit.disabled = false;
    submit.textContent = "上传到项目";
  }
}

async function exportDrawing(event) {
  event.preventDefault();
  const format = $('#export-drawing-form input[name="export-format"]:checked').value;
  const feedback = $("#export-feedback"), submit = $("#generate-export");
  feedback.classList.remove("error");
  submit.disabled = true;
  submit.textContent = format === "dwg" ? "正在转换 DWG…" : "正在排版 PDF…";
  try {
    const artifact = await api(`/v1/projects/${state.activeId}/exports`, {
      method: "POST",
      body: JSON.stringify({ format }),
    });
    state.drawingExports = await api(`/v1/projects/${state.activeId}/exports`);
    renderDrawingExports();
    feedback.textContent = `已生成 ${artifact.filename}，${artifact.sheet}，比例 ${artifact.scale}。`;
    const link = document.createElement("a");
    link.href = artifact.download_url;
    link.download = artifact.filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
  } catch (error) {
    feedback.textContent = error.message;
    feedback.classList.add("error");
  } finally {
    submit.disabled = false;
    submit.textContent = "生成并下载";
  }
}

function svgPoint(point, width, height, pad = 56) {
  const scale = Math.min((900 - pad * 2) / width, (620 - pad * 2) / height);
  return [pad + point.x_mm * scale, pad + point.y_mm * scale, scale];
}

const CAD_LAYER_DEFS = {
  "A-ROOM": ["房间", "#CFC5B2"], "A-BASE": ["建筑底图", "#B8B0A0"], "A-WALL": ["墙体", "#1F1D1A"],
  "A-DOOR": ["门", "#B15F3F"], "A-WINDOW": ["窗", "#4B7D96"],
  "A-DIMS": ["尺寸标注", "#8A8375"], "A-FURN": ["家具/洁具", "#A79E8D"],
  "A-STRUCT": ["结构", "#3A3833"], "A-IMPORT": ["其他导入实体", "#C2BAAE"],
  "P-COLD": ["冷水", "#3D7EA6"],
  "P-HOT": ["热水", "#C05B4A"], "P-DRAIN": ["排水", "#7C8580"],
  "E-POWER": ["强电", "#C08A2E"], "E-WEAK": ["弱电", "#7D6BA8"],
  "G-GAS": ["燃气", "#3E9273"],
};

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
    return `<span><i style="background:${MEP_COLORS[system]}"></i>${escapeHtml(CAD_LAYER_DEFS[layer][0])}</span>`;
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
        const [label, color] = CAD_LAYER_DEFS[layer];
        const attrs = rememberCadObject(entity.id, { 图层: layer, 源图层: entity.source_layer, 类型: label, 分类: entity.category, 点数: entity.points.length });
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
    const attrs = rememberCadObject(room.id, { 图层: "A-ROOM", 类型: "房间", 名称: room.name, 用途: room.type, 面积: `${area.toFixed(2)} ㎡` });
    const roomFill = room.type === "courtyard" ? "#EEF1E6" : index % 2 ? "#FAF8F3" : "#F3F0E8";
    parts.push(`<g ${attrs}><polygon points="${points}" fill="${roomFill}" stroke="none"/><text x="${center[0]}" y="${center[1]}" text-anchor="middle" fill="#2B2A25" font-size="13" font-weight="650">${escapeHtml(room.name)}</text><text x="${center[0]}" y="${center[1] + 17}" text-anchor="middle" fill="#7B7568" font-size="9">${area.toFixed(1)} ㎡</text></g>`);
  });
  parts.push(`</g><g data-layer="A-WALL">`);
  construction.walls.forEach((wall) => {
    const [x1, y1, scale] = svgPoint(wall.start, width, height), [x2, y2] = svgPoint(wall.end, width, height);
    const length = Math.hypot(wall.end.x_mm - wall.start.x_mm, wall.end.y_mm - wall.start.y_mm);
    const attrs = rememberCadObject(wall.id, { 图层: "A-WALL", 类型: "墙体", 长度: `${length.toFixed(0)} mm`, 厚度: `${wall.width_mm} mm` });
    parts.push(`<line ${attrs} x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#1F1D1A" stroke-width="${Math.max(5, wall.width_mm * scale)}" stroke-linecap="square"/>`);
  });
  parts.push(`</g><g data-layer="A-DOOR">`);
  construction.openings.filter((opening) => opening.kind === "door").forEach((opening) => {
    const [x, y, scale] = svgPoint(opening.position, width, height), length = opening.width_mm * scale;
    const attrs = rememberCadObject(opening.id, { 图层: "A-DOOR", 类型: "门洞", 宽度: `${opening.width_mm} mm`, 旋转: `${opening.rotation_deg}°` });
    parts.push(`<path ${attrs} d="M${x} ${y} l${opening.rotation_deg ? 0 : length} ${opening.rotation_deg ? length : 0} M${x} ${y} A${length} ${length} 0 0 1 ${x + (opening.rotation_deg ? length : 0)} ${y + (opening.rotation_deg ? 0 : length)}" fill="none" stroke="#B15F3F" stroke-width="2" vector-effect="non-scaling-stroke"/>`);
  });
  parts.push(`</g><g data-layer="A-WINDOW">`);
  construction.openings.filter((opening) => opening.kind === "window").forEach((opening) => {
    const [x, y, scale] = svgPoint(opening.position, width, height), length = opening.width_mm * scale;
    const attrs = rememberCadObject(opening.id, { 图层: "A-WINDOW", 类型: "窗", 宽度: `${opening.width_mm} mm` });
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
      const attrs = rememberCadObject(route.id, { 图层: MEP_LAYERS[system], 类型: "管线/回路", 系统: system, 名称: route.label, 路由类型: route.route_kind, 回路: route.circuit_id || "-", 知识依据: (route.knowledge_refs || []).join("、") || "-", 来源: route.provenance === "source_drawing" ? "源图" : "规则建议", 置信度: `${Math.round(route.confidence * 100)}%`, 管径: route.diameter_mm ? `DN${route.diameter_mm}` : "-", 坡度: route.slope ?? "-" });
      const dash = route.provenance === "rule_generated" ? "9 4" : system === "weak_current" ? "7 5" : "none";
      parts.push(`<polyline ${attrs} points="${points}" fill="none" stroke="${MEP_COLORS[system]}" stroke-width="3" stroke-linejoin="round" stroke-dasharray="${dash}" vector-effect="non-scaling-stroke"/>`);
    });
    mep.points.filter((point) => point.system === system).forEach((point) => {
      const [x, y] = svgPoint(point.position, width, height);
      const attrs = rememberCadObject(point.id, { 图层: MEP_LAYERS[system], 类型: "点位", 点位类型: point.point_kind, 系统: system, 名称: point.label, 回路: point.circuit_id || "-", 知识依据: (point.knowledge_refs || []).join("、") || "-", 来源: point.provenance === "source_drawing" ? "源图" : "规则建议", 置信度: `${Math.round(point.confidence * 100)}%`, 标高: `${point.elevation_mm} mm` });
      parts.push(mepPointSymbol(point, x, y, MEP_COLORS[system], attrs));
    });
    parts.push(`</g>`);
  });
  parts.push(`<g id="cad-measure-layer"></g>`);
  return parts.join("");
}

function compileCad() {
  if (!state.preview) return;
  state.cadObjects.clear();
  state.cadSelected = null;
  state.measurePoints = [];
  $("#drawing").innerHTML = state.cadView === "architecture" ? architectureSvg() : mepSvg();
  $("#mep-system-filter").hidden = state.cadView !== "mep";
  renderMepLegend();
  fitCad();
  renderCadLayers();
  renderCadProperties(null);
  $("#empty-state").classList.add("hidden");
  if (state.cadView === "architecture") {
    const openings = state.preview.construction.openings;
    const eligible = openings.filter((opening) => opening.eligible_for_blender !== false).length;
    $("#cad-status").textContent = `建筑模型空间 · 源门窗系统 ${openings.length} · 三维准入 ${eligible} · 暂缓 ${openings.length - eligible}`;
  } else {
    const sourcePoints = state.preview.mep.points.filter((point) => point.provenance === "source_drawing").length;
    const suggestedPoints = state.preview.mep.points.length - sourcePoints;
    $("#cad-status").textContent = `水电综合 · 源图 ${sourcePoints} 点 · 建议 ${suggestedPoints} 点 / ${state.preview.mep.routes.length} 管线`;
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
    const [label, color] = CAD_LAYER_DEFS[name];
    if (!(name in state.layerVisibility)) {
      state.layerVisibility[name] = state.cadView === "architecture"
        && state.preview?.construction.source === "cad_import"
        ? CAD_IMPORT_DEFAULT_VISIBILITY[name] !== false
        : true;
    }
    const checked = state.layerVisibility[name] !== false;
    return `<label class="layer-row"><input type="checkbox" data-layer-toggle="${name}" ${checked ? "checked" : ""}><span>${name}<small>${label}</small></span><i class="layer-swatch" style="background:${color}"></i></label>`;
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
  if (!data) return `<p>选择对象查看确定性 Scene IR 属性。</p>`;
  return Object.entries(data).filter(([key]) => !["id", "previousEmissive"].includes(key)).map(([key, value]) => `<div class="property-row"><span>${escapeHtml(key)}</span><span>${escapeHtml(value)}</span></div>`).join("");
}

function renderCadProperties(data) {
  $("#cad-properties").innerHTML = data ? propertyMarkup(data) : `<p>选择图元查看图层、尺寸与系统属性。</p>`;
}

function renderBlenderProperties(data) {
  const rows = data ? propertyMarkup(data) : `<p>选择场景对象查看属性。</p>`;
  let controls = "";
  if (data && data.category === "墙体") {
    controls = `<div class="property-controls"><b>墙漆配色</b><div class="swatch-row">${
      WALL_PALETTE.map(([hex, label]) =>
        `<button type="button" class="swatch" style="background:${hex}" title="${label}" data-wall-color="${hex}"></button>`).join("")
    }</div></div>`;
  } else if (data && MOVABLE_FURNITURE.has(data.category)) {
    const finishes = finishOptionsFor(data);
    controls = `<div class="property-controls">
      <b>位置微调</b>
      <div class="nudge-grid">
        <button type="button" data-nudge="-100,0" title="左移 100mm">←</button>
        <button type="button" data-nudge="0,-100" title="上移 100mm">↑</button>
        <button type="button" data-nudge="0,100" title="下移 100mm">↓</button>
        <button type="button" data-nudge="100,0" title="右移 100mm">→</button>
        <button type="button" data-rotate="-15" title="逆时针 15°">↺</button>
        <button type="button" data-rotate="15" title="顺时针 15°">↻</button>
      </div>
      ${finishes ? `<b>面料 / 材质</b><div class="swatch-row">${
        finishes.map((identifier) =>
          `<button type="button" class="swatch ${data.material_id === identifier ? "active" : ""}" style="background:${colorChipStyle(identifier)}" title="${finishLabel(identifier)}" data-finish="${identifier}"></button>`).join("")
      }</div>` : ""}
      <button type="button" class="secondary" data-reset-asset="${data.id}">恢复默认位置</button>
    </div>`;
  }
  $("#blender-properties").innerHTML = rows + controls;
  $$('[data-scene-object]').forEach((button) => button.classList.toggle("active", button.dataset.sceneObject === data?.id));
  $$('[data-wall-color]').forEach((button) => button.addEventListener("click", async () => {
    try {
      await api(`/v1/projects/${state.activeId}/walls/finish`, {
        method: "POST", body: JSON.stringify({ color_hex: button.dataset.wallColor }),
      });
      showToast("墙漆已更新。", "success", 2000);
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
      showToast(`已切换为${finishLabel(button.dataset.finish)}。`, "success", 2400);
      await refreshPreviewOnly();
    } catch (error) { showError(error); }
  }));
  $$('[data-reset-asset]').forEach((button) => button.addEventListener("click", async () => {
    try {
      await api(`/v1/projects/${state.activeId}/furniture/${button.dataset.resetAsset}/transform`, { method: "DELETE" });
      await refreshPreviewOnly();
      showToast("已恢复默认位置。", "info", 2000);
    } catch (error) { showError(error); }
  }));
}

function renderSceneOutliner(objects) {
  const icons = { "房间": "square-dashed", "墙体": "panels-top-left", "家具": "armchair", "固定家具": "archive", "案例库家具": "armchair", "门窗": "door-open", "楼梯": "layers-3", "吊顶": "panels-top-left", "灯具": "lightbulb", "MEP 管线": "workflow", "墙电点位": "zap", "水暖器件": "droplets", "软装": "flower-2" };
  const groups = new Map();
  objects.forEach((object) => {
    if (!groups.has(object.category)) groups.set(object.category, []);
    groups.get(object.category).push(object);
  });
  const priority = ["案例库家具", "水暖器件", "软装", "门窗", "吊顶", "灯具", "楼梯", "墙电点位", "房间", "MEP 管线", "墙体"];
  const rank = (category) => priority.includes(category) ? priority.indexOf(category) : 99;
  const ordered = [...groups.entries()].sort(([first], [second]) => rank(first) - rank(second));
  $("#scene-outliner").innerHTML = ordered.map(([category, items]) => {
    const visible = items.slice(0, category === "墙体" ? 36 : 80);
    const open = category === "案例库家具" ? " open" : "";
    const rows = visible.map((object) => `<button class="outliner-row" data-scene-object="${object.id}"><i data-lucide="${icons[object.category] || "box"}"></i><span>${escapeHtml(object.label)}</span><small>${escapeHtml(object.category)}</small></button>`).join("");
    const more = items.length > visible.length ? `<p class="outliner-more">其余 ${items.length - visible.length} 项保留在场景中</p>` : "";
    return `<details class="outliner-group"${open}><summary><i data-lucide="${icons[category] || "box"}"></i><span>${escapeHtml(category)}</span><small>${items.length}</small></summary><div>${rows}${more}</div></details>`;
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
      return `<div class="asset-row" title="${escapeHtml(asset.id)}"><i style="background:${escapeHtml(material?.base_color || "#777")}"></i><span><b>${escapeHtml(asset.name)}</b><small>${asset.width_mm} × ${asset.depth_mm} × ${asset.height_mm} mm · ${escapeHtml(materials.get(asset.material_id) || asset.material_id)}</small></span><button type="button" class="asset-add" data-add-asset="${escapeHtml(asset.id)}" data-asset-name="${escapeHtml(asset.name)}">加入</button></div>`;
    }).join("")
    : `<div class="artifact-empty">素材库未加载</div>`;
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
        ["层高", `${(item.floor_height_mm / 1000).toFixed(1)} m`],
        ["厨房", item.kitchen_type === "open" ? "开放式" : item.kitchen_type === "semi_open" ? "半开放式" : "封闭式"],
        ["卫浴", `${item.bathrooms?.[0]?.count || 1} 间`],
      ].map(([label, value]) => `<div><dt>${label}</dt><dd>${escapeHtml(value)}</dd></div>`).join("");
      const composition = (item.composition || []).map((entry) => `<li><b>×${entry.count}</b><span>${escapeHtml(entry.note)}</span></li>`).join("");
      return `<article class="case-card" data-case-id="${escapeHtml(item.id)}">
        <header class="case-card-head"><div><b>${escapeHtml(item.name)}</b><small>${escapeHtml(item.style_label)}</small></div><span class="case-area">${item.area_min_m2}–${item.area_max_m2} ㎡</span></header>
        <p class="case-summary">${escapeHtml(item.summary)}</p>
        <dl class="case-meta">${specs}</dl>
        <div class="case-section-label">空间配置</div>
        <ul class="case-composition">${composition}</ul>
        <div class="case-swatches"><span class="case-swatch-label">材质色板</span>${swatches}</div>
        <footer class="case-actions">
          <button type="button" class="case-apply" data-case-apply="${escapeHtml(item.id)}">作为新项目需求</button>
          <button type="button" data-case-copy="${escapeHtml(item.id)}">复制要点</button>
        </footer>
      </article>`;
    }).join("")
    : `<div class="artifact-empty">该风格暂无案例，可切换其他风格查看。</div>`;
  host.querySelectorAll("[data-case-apply]").forEach((button) => button.addEventListener("click", () => applyCase(button.dataset.caseApply)));
  host.querySelectorAll("[data-case-copy]").forEach((button) => button.addEventListener("click", () => copyCaseBrief(button.dataset.caseCopy)));
}

function applyCase(caseId) {
  const item = state.cases.find((entry) => entry.id === caseId);
  if (!item) return;
  $("#project-brief").value = item.brief;
  $("#new-project-dialog").showModal();
  showToast(`已载入案例「${item.name}」的需求要点，可继续补充后创建项目。`, "info");
}

function copyCaseBrief(caseId) {
  const item = state.cases.find((entry) => entry.id === caseId);
  if (!item) return;
  navigator.clipboard?.writeText(item.brief).then(
    () => showToast("案例需求要点已复制到剪贴板。", "success"),
    () => showToast("剪贴板不可用，请手动复制。", "error"),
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
}

function renderRenderDock() {
  const host = $("#render-dock-gallery");
  const items = state.renderImages || [];
  $("#render-count").textContent = items.length;
  const versionOptions = (selected) => {
    const options = [`<option value="">—</option>`];
    if (items.length) options.push(`<option value="${state.project?.spec.spec_version}">v${state.project?.spec.spec_version}（当前）</option>`);
    for (const group of state.renderVersions || []) {
      options.push(`<option value="${group.spec_version}" ${String(group.spec_version) === String(selected) ? "selected" : ""}>v${group.spec_version}</option>`);
    }
    return options.join("");
  };
  const compareBar = state.renderVersions?.length
    ? `<div class="compare-bar"><span>版本对比</span>
        <select id="compare-a">${versionOptions(state.compareA)}</select>
        <select id="compare-b">${versionOptions(state.compareB)}</select>
      </div>
      <div class="compare-grid" id="compare-grid"></div>`
    : "";
  host.innerHTML = (items.length
    ? items.map((item) => `<figure class="render-result"><a href="${item.download_url}" target="_blank" rel="noopener"><img src="${item.download_url}" alt="${escapeHtml(item.label || item.id)}" loading="lazy"></a><figcaption><span>${escapeHtml(item.label || item.id)}</span><a href="${item.download_url}" download>PNG</a></figcaption></figure>`).join("")
    : `<div class="artifact-empty">当前规格版本尚未渲染出图，点击「渲染出图」生成。</div>`) + compareBar;

  const imagesForVersion = (v) => {
    if (String(v) === String(state.project?.spec.spec_version)) return items;
    const group = (state.renderVersions || []).find((entry) => String(entry.spec_version) === String(v));
    return group ? group.images : [];
  };
  const drawCompare = () => {
    const grid = $("#compare-grid");
    if (!grid) return;
    grid.innerHTML = [state.compareA, state.compareB].map((v) => {
      const images = v ? imagesForVersion(v) : [];
      const first = images[0];
      return first
        ? `<figure class="render-result"><img src="${first.download_url}" alt="v${v}"><figcaption><span>v${v} · ${escapeHtml(first.label || "")}</span></figcaption></figure>`
        : `<div class="artifact-empty">v${v || "—"} 无渲染图</div>`;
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
    drawCompare();
  }
}

function renderEffectGallery(show = false) {
  const gallery = $("#render-gallery");
  const items = state.renderImages || [];
  $("#render-gallery-items").innerHTML = items.length
    ? items.map((item) => `<figure class="render-result"><a href="${item.download_url}" target="_blank" rel="noopener"><img src="${item.download_url}" alt="${escapeHtml(item.label || item.id)}" loading="lazy"></a><figcaption><span>${escapeHtml(item.label || item.id)}</span><a href="${item.download_url}" download>下载 PNG</a></figcaption></figure>`).join("")
    : `<div class="artifact-empty">尚未生成当前规格版本的效果图</div>`;
  gallery.hidden = !show || !items.length;
}

async function renderBlenderEffects() {
  if (!state.project) return;
  const button = $("#render-effects");
  button.disabled = true;
  button.querySelector("span").textContent = "渲染中";
  const engine = $("#render-engine") ? $("#render-engine").value : "eevee";
  const engineLabel = engine === "cycles" ? "Cycles 路径追踪（写实）" : "EEVEE Next 实时";
  $("#blender-status").textContent = `Blender 5.2 正在生成 PBR 多机位效果图 · ${engineLabel}`;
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
    if (!result.ok) throw new Error(result.error || "Blender 渲染失败");
    state.renderImages = result.images || [];
    renderEffectGallery(true);
    renderRenderDock();
    switchDockTab("gallery");
    const weatherLabels = { sunny: "晴天", cloudy: "阴天", rainy: "雨天", night: "夜间" };
    $("#blender-status").textContent = `渲染完成 · ${weatherLabels[renderOptions.weather]} · ${engineLabel} · ${state.renderImages.length} 个机位 · v${result.spec_version}`;
    showToast(`Blender 渲染完成：${state.renderImages.length} 个机位已归档到图库。`, "success");
  } catch (error) {
    showError(error);
    $("#blender-status").textContent = "渲染未完成，请查看错误信息";
  } finally {
    button.disabled = false;
    button.querySelector("span").textContent = "渲染出图";
  }
}

function compileWorkbenches() {
  if (!state.preview) return;
  $("#preview-updated").textContent = `规格 v${state.preview.spec_version}`;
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
  $("#cad-status").textContent = tool === "measure" ? "指定第一点" : tool === "pan" ? "按住并拖动模型空间" : "选择图元查看属性";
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
  $("#cad-status").textContent = `测量结果 ${distance.toFixed(0)} mm · 再次点击开始新测量`;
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
    if (state.measurePoints.length === 1) $("#cad-status").textContent = "指定第二点";
    updateMeasurement();
    return;
  }
  const element = event.target.closest("[data-object-id]");
  if (!element) return;
  $(".cad-selected")?.classList.remove("cad-selected");
  element.classList.add("cad-selected");
  state.cadSelected = element.dataset.objectId;
  renderCadProperties(state.cadObjects.get(state.cadSelected));
  $("#cad-status").textContent = `已选择 ${state.cadSelected}`;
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

const settingsState = { meta: null };

function settingsFeedback(message, isError = false) {
  const el = $("#settings-feedback");
  el.textContent = message || "";
  el.classList.toggle("error", isError);
}

function renderAgentInfo(info) {
  const box = $("#agent-info");
  if (!box) return;
  const modeLabel = info.mode === "mock" ? "离线确定性替身（仅测试）" : "外接语义智能体";
  const rows = [
    ["运行模式", modeLabel],
    ["智能体", info.agent_label || "未配置"],
    ["来源标识", info.source || "-"],
    ["平台地址", info.base_url || "-"],
    ["APPID", info.app_id || "-"],
    ["视觉能力", info.vision_enabled ? "已启用（外部视觉模型）" : "未启用（图片任务使用确定性启发式）"],
    ["凭据", info.credentials_available ? "已配置（密钥仅保存在本机 .env，不在页面显示）" : "未配置"],
  ];
  box.innerHTML = rows.map(([key, value]) => `<div class="settings-row info-row"><span class="settings-key">${escapeHtml(key)}</span><span class="settings-val">${escapeHtml(value)}</span></div>`).join("");
}

function renderCustomRules(data) {
  const list = $("#custom-rule-list");
  const rules = data.rules || [];
  if (!rules.length) {
    list.innerHTML = '<p class="settings-empty">还没有自定义规则或提示。规则会在每次规格校验时执行，提示会作为经验条目显示。</p>';
    return;
  }
  const outcomeLabels = { ask: "请求确认", fail: "判定不通过" };
  list.innerHTML = rules.map((rule) => {
    const fieldLabel = data.fields?.[rule.field] || rule.field;
    const condition = rule.kind === "hint"
      ? "提示 · 每次校验显示"
      : `${fieldLabel} ${rule.operator} ${rule.value} → ${outcomeLabels[rule.outcome] || rule.outcome}`;
    return `<div class="settings-row rule-row">
      <span class="rule-main"><b>${escapeHtml(rule.title)}</b><small>${escapeHtml(condition)} · ${escapeHtml(SEVERITY_LABELS[rule.severity] || rule.severity)}</small></span>
      <span class="settings-actions"><button type="button" class="secondary" data-rule-delete="${escapeHtml(rule.id)}">删除</button></span>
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
  settingsFeedback("正在通过外接智能体执行最小语义探针…");
  try {
    const result = await api("/v1/system/agent/probe", { method: "POST" });
    settingsFeedback(
      result.ok
        ? `连接正常：${result.agent_label}${result.app_version ? `（${result.app_version}）` : ""}`
        : `连接失败：${result.error || "未知错误"}`,
      !result.ok,
    );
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
  notice.title = "刷新页面以加载新版本";
  notice.innerHTML = '<span class="update-toast-body"><i data-lucide="refresh-cw"></i><span>新版本已就绪 · 点击刷新</span></span>';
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

const assetsStatusState = { loaded: 0, total: 0, failed: 0, pending: 0, source: "procedural" };

function applyAssetsStatus(detail) {
  const badge = $("#assets-status");
  if (!badge || !detail || typeof detail !== "object") return;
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
  let text = "程序化回退";
  let hint = "当前场景使用程序化家具几何";
  const settled = pending === 0 && (total === 0 || loaded + failed >= total);
  if (source === "procedural") {
    if (total > 0 && failed > 0) hint = `高精度素材库 ${failed}/${total} 加载失败，已回退程序化几何`;
  } else if (!settled) {
    state = "loading";
    text = `高精度素材库 · 加载中 ${loaded}/${total}`;
    hint = `高精度素材库加载中：已完成 ${loaded}，失败 ${failed}，待加载 ${pending}`;
  } else if (source === "hybrid" || failed > 0) {
    state = "hybrid";
    text = `高精度素材库 · 部分回退 ${loaded}/${total}`;
    hint = `高精度素材库：${loaded} 件已加载，${failed} 件回退程序化几何`;
  } else {
    state = "ready";
    text = `高精度素材库 · 已就绪 ${loaded}/${total}`;
    hint = "高精度素材库已全部就绪";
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

const VISION_FALLBACK_TEXT = "未配置 · 视觉能力默认关闭";
const VISION_UNCONFIGURED_PROBE = "未配置外部多模态端点";
const VISION_PROBE_TIMEOUT_MS = 190000;
const VISION_MODE_LABELS = {
  disabled: "未启用（默认关闭）",
  external: "外接语义智能体",
  openai_compatible: "外接多模态端点（OpenAI 兼容）",
  mock: "离线测试替身（mock）",
};
const VISION_PROBE_ERROR_LABELS = {
  disabled: "视觉智能体未启用",
  not_configured: "视觉智能体配置不完整",
  auth_failed: "认证失败",
  rate_limited: "触发上游限流",
  timeout: "请求超时",
  network_error: "网络不可达",
  upstream_error: "上游服务异常",
  invalid_output: "返回内容无法解析",
  vision_unavailable: "视觉能力不可用",
  image_too_large: "测试图片超过大小限制",
  image_fetch_failed: "参考图拉取失败",
  invalid_input: "探针输入无效",
  internal_error: "服务内部错误",
};
const visionState = { advertised: null, reachable: false, data: null, probing: false };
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
  const info = reachable && data ? data : null;
  const mode = info ? info.mode : "disabled";
  const isMock = Boolean(info && mode === "mock");
  const enabled = Boolean(info && info.enabled);
  const available = Boolean(info && info.available);
  const credentials = Boolean(info && info.credentials_configured);
  const rows = info
    ? [
        { key: "运行模式", value: VISION_MODE_LABELS[mode] || mode, tone: enabled ? "" : "muted" },
        { key: "显示名称", value: info.label || "—", tone: info.label ? "" : "muted" },
        { key: "模型", value: info.model || "—", mono: Boolean(info.model), tone: info.model ? "" : "muted" },
        {
          key: "可用性",
          value: available ? (isMock ? "可用 · 仅测试（不读取真实图片）" : "可用") : (enabled ? "不可用（配置未完整）" : "不可用（默认关闭）"),
          tone: available ? (isMock ? "info" : "ok") : (enabled ? "warn" : "muted"),
        },
        { key: "凭据", value: credentials ? "已配置" : "未配置", tone: credentials ? "ok" : "muted" },
      ]
    : [
        { key: "运行模式", value: "未配置", tone: "muted" },
        { key: "显示名称", value: "未配置", tone: "muted" },
        { key: "模型", value: "未配置", tone: "muted" },
        { key: "可用性", value: "视觉能力默认关闭", tone: "muted" },
        { key: "凭据", value: "未配置", tone: "muted" },
      ];
  fields.innerHTML = rows.map((row) => `<div class="vision-field"><dt>${row.key}</dt><dd${row.tone ? ` data-tone="${row.tone}"` : ""}${row.mono ? ' class="mono"' : ""}>${escapeHtml(row.value)}</dd></div>`).join("");

  if (!info) {
    card.dataset.state = "unconfigured";
    status.dataset.tone = "neutral";
    statusText.textContent = VISION_FALLBACK_TEXT;
    setVisionNote("尚未检测到视觉智能体接口，视觉能力默认关闭；不影响文字对话、规则校验与确定性设计流程。", "muted");
  } else if (isMock && available) {
    card.dataset.state = "mock";
    status.dataset.tone = "info";
    statusText.textContent = "仅测试 · 离线替身";
    setVisionNote("离线测试替身：不读取真实图片，仅用于验证调用链。", "info");
  } else if (available) {
    card.dataset.state = "ok";
    status.dataset.tone = "ok";
    statusText.textContent = "可用";
    setVisionNote("", "");
  } else if (enabled) {
    card.dataset.state = "warn";
    status.dataset.tone = "warn";
    statusText.textContent = credentials ? "已启用 · 暂不可用" : "待配置";
    setVisionNote(info.error || (credentials ? "视觉智能体已配置但当前不可用。" : "视觉智能体已启用，但凭据或模型配置尚未完整。"), "warn");
  } else {
    card.dataset.state = "unconfigured";
    status.dataset.tone = "neutral";
    statusText.textContent = VISION_FALLBACK_TEXT;
    setVisionNote("", "");
  }
}

async function loadVisionAgent() {
  const card = $("#vision-card");
  if (!card) return;
  const result = $("#vision-probe-result");
  if (result) { result.textContent = ""; delete result.dataset.tone; }
  visionState.data = null;
  visionState.reachable = false;
  card.dataset.state = "loading";
  const status = $("#vision-status");
  const statusText = $("#vision-status-text");
  if (status) status.dataset.tone = "neutral";
  if (statusText) statusText.textContent = "读取中…";
  setVisionNote("", "");
  const fields = $("#vision-fields");
  if (fields) fields.innerHTML = ["运行模式", "显示名称", "模型", "可用性", "凭据"].map((key) => `<div class="vision-field"><dt>${key}</dt><dd data-tone="muted">读取中…</dd></div>`).join("");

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

function setVisionProbeResult(text, tone = "") {
  const el = $("#vision-probe-result");
  if (!el) return;
  el.textContent = text || "";
  if (tone) el.dataset.tone = tone; else delete el.dataset.tone;
}

function describeVisionProbe(response) {
  if (!response.ok && response.status === 0) {
    return { tone: "danger", text: "视觉智能体不可用：请求超时或无法连接本地服务" };
  }
  if (!response.ok) {
    return { tone: "danger", text: `视觉智能体不可用：服务返回 HTTP ${response.status}` };
  }
  const body = response.body && typeof response.body === "object" ? response.body : {};
  const mode = safeDisplayText(body.mode, 40).toLowerCase();
  const label = safeDisplayText(body.label, 80);
  const model = safeDisplayText(body.model, 80);
  const error = safeDisplayText(body.error, 200);
  const latency = Number(body.latency_ms);
  if (body.ok === true) {
    const latencyText = Number.isFinite(latency) && latency >= 0 ? ` · 延迟 ${Math.round(latency)} ms` : "";
    if (mode === "mock") return { tone: "info", text: `测试通过 · 离线替身可用（不读取真实图片）${latencyText}` };
    const name = label || model || "外接视觉智能体";
    return { tone: "ok", text: `视觉智能体可用 · ${name}${model && model !== name ? ` · ${model}` : ""}${latencyText}` };
  }
  const code = safeDisplayText(body.error_code, 40);
  if (code === "disabled" || code === "not_configured") {
    return { tone: "warn", text: `${VISION_UNCONFIGURED_PROBE}${error ? `：${error}` : ""}` };
  }
  const reason = VISION_PROBE_ERROR_LABELS[code] || "探针失败";
  return { tone: "danger", text: `视觉智能体不可用：${reason}${error ? ` · ${error}` : ""}` };
}

async function probeVisionAgent() {
  const button = $("#vision-probe");
  const label = button?.querySelector("span");
  if (!button || visionState.probing) return;
  if (!visionState.reachable) {
    setVisionProbeResult(VISION_UNCONFIGURED_PROBE, "warn");
    return;
  }
  visionState.probing = true;
  const original = label ? label.textContent : "";
  button.disabled = true;
  button.dataset.busy = "true";
  if (label) label.textContent = "测试中…";
  setVisionProbeResult("正在连接视觉智能体…（真实端点最长约 3 分钟）", "");
  try {
    const response = await fetchJsonWithTimeout("/v1/system/vision-agent/probe", { method: "POST" }, VISION_PROBE_TIMEOUT_MS);
    const outcome = describeVisionProbe(response);
    setVisionProbeResult(outcome.text, outcome.tone);
  } finally {
    visionState.probing = false;
    button.disabled = false;
    delete button.dataset.busy;
    if (label) label.textContent = original;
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
    settingsFeedback("规则/提示已保存，下次校验立即生效。");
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
  const submit = $("#new-project-form .primary"); submit.disabled = true; submit.textContent = "正在编译…";
  try {
    const project = await api("/v1/projects", { method: "POST", body: JSON.stringify({ text: brief }) });
    $("#new-project-dialog").close(); $("#project-brief").value = ""; state.activeId = project.spec.project_id;
    await loadProjects(); await selectProject(state.activeId);
  } catch (error) { showError(error); }
  finally { submit.disabled = false; submit.textContent = "创建并编译"; }
}

function formatValue(value) {
  if (value === null) return "未设置";
  if (Array.isArray(value)) return value.join("、");
  if (typeof value === "object") return Object.values(value).filter((item) => item !== null && (!Array.isArray(item) || item.length)).map((item) => Array.isArray(item) ? item.join("、") : item).join(" – ") || "未设置";
  return String(value);
}

function formatTime(value) { return new Intl.DateTimeFormat("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }).format(new Date(value)); }
function formatClock(value) { return new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit", second: "2-digit" }).format(new Date(value)); }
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
    settingsFeedback("规则/提示已删除。");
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
$("#trace-toggle").addEventListener("click", () => {
  const panel = $("#process-trace"), collapsed = panel.classList.toggle("collapsed");
  $("#trace-toggle").setAttribute("aria-expanded", String(!collapsed));
  $("#trace-toggle").setAttribute("aria-label", collapsed ? "展开执行记录" : "折叠执行记录");
  $("#trace-toggle").setAttribute("title", collapsed ? "展开执行记录" : "折叠执行记录");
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
$$('[data-blender-view]').forEach((button) => button.addEventListener("click", () => button.dataset.blenderView === "fit" ? blender.fitView() : blender.setView(button.dataset.blenderView)));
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
const FOCUS_NAMES = { cold_water: "给水", hot_water: "热水", drainage: "排水", power: "强电", weak_current: "网线/弱电", gas: "燃气" };
$$('[data-mep-focus]').forEach((button) => button.addEventListener("click", () => {
  const system = button.dataset.mepFocus || null;
  blender.setSystemFocus(system);
  $$('[data-mep-focus]').forEach((chip) => chip.classList.toggle("active", chip === button));
  $("#blender-status").textContent = system
    ? `管线聚焦：${FOCUS_NAMES[system]} — 其余构件已淡化，便于排查走线`
    : "显示全部构件与管线";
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
