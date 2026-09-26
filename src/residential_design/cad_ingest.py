from __future__ import annotations

import base64
import hashlib
import json
import math
import re
import subprocess
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from collections.abc import Iterable

from PIL import Image, ImageDraw
from shapely.geometry import LineString, box

from .autocad import find_oda_converter_executable
from .models import (
    CadBlockSummary,
    CadCandidateSceneIR,
    CadIngestion,
    CadLayerMapping,
    CadLayerSummary,
    CadPreviewEntity,
    CadSceneIR,
    CadSemanticResult,
    CadViewportCandidate,
    Point2D,
    ProjectDrawingFile,
)


MAX_CANDIDATES = 6
MAX_RAW_ENTITIES = 150_000
MAX_ENTITIES_PER_CANDIDATE = 50_000
MAX_POINTS_PER_ENTITY = 240
MAX_BLOCK_DEPTH = 5
CONTACT_SHEET_COLUMNS = 2
CONTACT_SHEET_CELL_SIZE = (760, 570)
CONTACT_SHEET_LABEL_HEIGHT = 34


@dataclass(frozen=True)
class ParsedCadIngestion:
    ingestion: CadIngestion
    scene_ir: CadSceneIR
    dxf_path: Path
    preview_paths: dict[str, Path]
    semantic_manifest: dict[str, object]


@dataclass(frozen=True)
class _RawEntity:
    identifier: str
    layer: str
    block_name: str | None
    entity_type: str
    points: tuple[tuple[float, float], ...]
    closed: bool

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        xs = [point[0] for point in self.points]
        ys = [point[1] for point in self.points]
        return min(xs), min(ys), max(xs), max(ys)


@dataclass(frozen=True)
class _CandidateBounds:
    identifier: str
    label: str
    layout_name: str
    min_x: float
    min_y: float
    max_x: float
    max_y: float
    entity_count: int


def parse_dwg(
    record: ProjectDrawingFile,
    source_path: Path,
    output_dir: Path,
    *,
    ingestion_id: str,
) -> ParsedCadIngestion:
    import ezdxf

    if record.kind != "dwg":
        raise RuntimeError("CAD ingestion currently requires a DWG source file")
    output_dir.mkdir(parents=True, exist_ok=True)
    dxf_path = _convert_dwg_to_dxf(source_path, output_dir)
    dxf_sha256 = hashlib.sha256(dxf_path.read_bytes()).hexdigest()
    document = ezdxf.readfile(dxf_path)
    auditor = document.audit()
    modelspace = document.modelspace()
    unit_factor = _millimetre_factor(document.header.get("$INSUNITS", 4))
    raw_entities = _extract_entities(modelspace)
    if not raw_entities:
        raise RuntimeError("DXF contains no supported 2D line geometry")

    layer_types: dict[str, Counter[str]] = defaultdict(Counter)
    for entity in raw_entities:
        layer_types[entity.layer][entity.entity_type] += 1
    layer_summaries = [
        CadLayerSummary(
            name=layer,
            entity_count=sum(types.values()),
            entity_types=dict(types.most_common()),
        )
        for layer, types in sorted(
            layer_types.items(), key=lambda item: sum(item[1].values()), reverse=True
        )
    ]
    text_samples = _extract_text_samples(document)
    block_summaries = _summarize_blocks(document)
    bounds = _viewport_candidates(document, raw_entities)
    preview_paths: dict[str, Path] = {}
    scene_candidates: list[CadCandidateSceneIR] = []
    candidates: list[CadViewportCandidate] = []
    for index, candidate_bounds in enumerate(bounds[:MAX_CANDIDATES], start=1):
        entities = _candidate_entities(raw_entities, candidate_bounds, unit_factor)
        if not entities:
            continue
        candidate_id = f"view_{index}"
        preview_path = output_dir / f"{candidate_id}.png"
        _render_candidate(entities, preview_path)
        preview_paths[candidate_id] = preview_path
        width_mm = max(1, round((candidate_bounds.max_x - candidate_bounds.min_x) * unit_factor))
        height_mm = max(1, round((candidate_bounds.max_y - candidate_bounds.min_y) * unit_factor))
        candidates.append(
            CadViewportCandidate(
                id=candidate_id,
                label=candidate_bounds.label,
                layout_name=candidate_bounds.layout_name,
                min_x=candidate_bounds.min_x,
                min_y=candidate_bounds.min_y,
                max_x=candidate_bounds.max_x,
                max_y=candidate_bounds.max_y,
                width_mm=width_mm,
                height_mm=height_mm,
                entity_count=len(entities),
                geometry_truncated=len(entities) >= MAX_ENTITIES_PER_CANDIDATE,
                preview_url=(
                    f"/v1/projects/{record.project_id}/cad-ingestions/{ingestion_id}"
                    f"/candidates/{candidate_id}/preview"
                ),
            )
        )
        scene_candidates.append(
            CadCandidateSceneIR(candidate_id=candidate_id, entities=entities)
        )
    if not candidates:
        raise RuntimeError("No usable paper-space viewport or model-space candidate was found")

    ingestion = CadIngestion(
        id=ingestion_id,
        project_id=record.project_id,
        file_id=record.id,
        source_sha256=record.sha256,
        dxf_sha256=dxf_sha256,
        status="processing",
        dxf_version=document.dxfversion,
        audit_errors=len(auditor.errors),
        audit_fixes=len(auditor.fixes),
        model_entity_count=len(modelspace),
        parsed_entity_count=len(raw_entities),
        geometry_truncated=len(raw_entities) >= MAX_RAW_ENTITIES,
        insert_count=sum(block.insert_count for block in block_summaries),
        layer_count=len(document.layers),
        layers=layer_summaries[:160],
        blocks=block_summaries[:120],
        text_samples=text_samples[:240],
        candidates=candidates,
    )
    scene_ir = CadSceneIR(ingestion_id=ingestion_id, candidates=scene_candidates)
    manifest = {
        "source": {
            "filename": record.original_name,
            "sha256": record.sha256,
            "dxf_version": document.dxfversion,
            "audit_errors": len(auditor.errors),
        },
        "candidates": [
            {
                "id": candidate.id,
                "label": candidate.label,
                "layout": candidate.layout_name,
                "width_mm": candidate.width_mm,
                "height_mm": candidate.height_mm,
                "entity_count": candidate.entity_count,
                "geometry_truncated": candidate.geometry_truncated,
                "image_order": index,
            }
            for index, candidate in enumerate(candidates, start=1)
        ],
        "layers": [layer.model_dump(mode="json") for layer in layer_summaries[:120]],
        "blocks": [block.model_dump(mode="json") for block in block_summaries[:80]],
        "text_samples": text_samples[:200],
    }
    return ParsedCadIngestion(
        ingestion=ingestion,
        scene_ir=scene_ir,
        dxf_path=dxf_path,
        preview_paths=preview_paths,
        semantic_manifest=manifest,
    )


def candidate_image_data_urls(parsed: ParsedCadIngestion) -> list[str]:
    """Return one compact, labelled contact sheet for the vision request."""
    candidates = parsed.ingestion.candidates
    if not candidates:
        return []
    columns = min(CONTACT_SHEET_COLUMNS, len(candidates))
    rows = math.ceil(len(candidates) / columns)
    cell_width, cell_height = CONTACT_SHEET_CELL_SIZE
    sheet = Image.new(
        "RGB",
        (columns * cell_width, rows * (cell_height + CONTACT_SHEET_LABEL_HEIGHT)),
        "#eef1ef",
    )
    draw = ImageDraw.Draw(sheet)
    for index, candidate in enumerate(candidates):
        column = index % columns
        row = index // columns
        x = column * cell_width
        y = row * (cell_height + CONTACT_SHEET_LABEL_HEIGHT)
        with Image.open(parsed.preview_paths[candidate.id]) as source:
            preview = source.convert("RGB")
            preview.thumbnail((cell_width - 12, cell_height - 12))
            offset_x = x + (cell_width - preview.width) // 2
            offset_y = y + CONTACT_SHEET_LABEL_HEIGHT + (cell_height - preview.height) // 2
            sheet.paste(preview, (offset_x, offset_y))
        draw.rectangle(
            (x, y, x + cell_width - 1, y + cell_height + CONTACT_SHEET_LABEL_HEIGHT - 1),
            outline="#65716b",
            width=2,
        )
        draw.text(
            (x + 12, y + 10),
            f"{candidate.id} | {candidate.layout_name}",
            fill="#151b18",
        )
    contact_sheet_path = parsed.dxf_path.parent / "candidate-contact-sheet.png"
    sheet.save(contact_sheet_path, format="PNG", optimize=True)
    payload = base64.b64encode(contact_sheet_path.read_bytes()).decode("ascii")
    return [f"data:image/png;base64,{payload}"]


def apply_semantic_result(
    scene_ir: CadSceneIR, semantic: CadSemanticResult
) -> CadSceneIR:
    mapping = {
        item.layer_name.casefold(): item.category for item in semantic.layer_mappings
    }
    candidates: list[CadCandidateSceneIR] = []
    for candidate in scene_ir.candidates:
        entities = [
            entity.model_copy(
                update={
                    "category": mapping.get(
                        entity.source_layer.casefold(), entity.category
                    )
                }
            )
            for entity in candidate.entities
        ]
        candidates.append(candidate.model_copy(update={"entities": entities}))
    return scene_ir.model_copy(update={"candidates": candidates})


def scene_candidate(scene_ir: CadSceneIR, candidate_id: str) -> CadCandidateSceneIR:
    for candidate in scene_ir.candidates:
        if candidate.candidate_id == candidate_id:
            return candidate
    raise KeyError(candidate_id)


def _convert_dwg_to_dxf(source_path: Path, output_dir: Path) -> Path:
    converter = find_oda_converter_executable()
    if converter is None:
        raise RuntimeError("未找到 ODA File Converter，无法解析 DWG。")
    source_path = source_path.resolve()
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            str(converter),
            str(source_path.parent),
            str(output_dir),
            "ACAD2018",
            "DXF",
            "0",
            "1",
            source_path.name,
        ],
        cwd=str(output_dir),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
        check=False,
    )
    generated = output_dir / f"{source_path.stem}.dxf"
    if not generated.is_file() or generated.stat().st_size == 0:
        excerpt = (result.stdout + "\n" + result.stderr)[-1600:].strip()
        raise RuntimeError(f"ODA DWG to DXF conversion failed: {excerpt}")
    return generated


def _extract_entities(modelspace) -> list[_RawEntity]:
    entities: list[_RawEntity] = []

    def append_entity(
        entity,
        identifier: str,
        *,
        inherited_layer: str | None = None,
        block_name: str | None = None,
        depth: int = 0,
    ) -> None:
        if len(entities) >= MAX_RAW_ENTITIES:
            return
        kind = entity.dxftype()
        if kind in {"INSERT", "DIMENSION"} and depth < MAX_BLOCK_DEPTH:
            try:
                virtual_entities = list(entity.virtual_entities())
            except (AttributeError, TypeError, ValueError):
                virtual_entities = []
            nested_block = (
                str(entity.dxf.name)[:255] if kind == "INSERT" else block_name
            )
            entity_layer = str(getattr(entity.dxf, "layer", "0") or "0")[:255]
            for child_index, child in enumerate(virtual_entities, start=1):
                child_layer = str(getattr(child.dxf, "layer", "0") or "0")[:255]
                effective_layer = (
                    (inherited_layer or entity_layer)
                    if child_layer == "0"
                    else child_layer
                )
                append_entity(
                    child,
                    f"{identifier}.{child_index}",
                    inherited_layer=effective_layer,
                    block_name=nested_block,
                    depth=depth + 1,
                )
            return
        points = _entity_points(entity)
        if len(points) < 2:
            return
        if not all(math.isfinite(value) for point in points for value in point):
            return
        if len(points) > MAX_POINTS_PER_ENTITY:
            step = max(1, len(points) // MAX_POINTS_PER_ENTITY)
            points = points[::step]
            if points[-1] != _entity_points(entity)[-1]:
                points.append(_entity_points(entity)[-1])
        entity_layer = str(getattr(entity.dxf, "layer", "0") or "0")[:255]
        entities.append(
            _RawEntity(
                identifier=identifier,
                layer=inherited_layer or entity_layer,
                block_name=block_name,
                entity_type=entity.dxftype(),
                points=tuple(points),
                closed=bool(getattr(entity, "closed", False)),
            )
        )

    indexed_entities = list(enumerate(modelspace, start=1))
    for expand_references in (False, True):
        for index, entity in indexed_entities:
            is_reference = entity.dxftype() in {"INSERT", "DIMENSION"}
            if is_reference != expand_references:
                continue
            append_entity(entity, f"src_{index}")
            if len(entities) >= MAX_RAW_ENTITIES:
                break
        if len(entities) >= MAX_RAW_ENTITIES:
            break
    return entities


def _entity_points(entity) -> list[tuple[float, float]]:
    kind = entity.dxftype()
    try:
        if kind == "LINE":
            return [
                (float(entity.dxf.start.x), float(entity.dxf.start.y)),
                (float(entity.dxf.end.x), float(entity.dxf.end.y)),
            ]
        if kind == "LWPOLYLINE":
            return [(float(x), float(y)) for x, y in entity.get_points("xy")]
        if kind == "POLYLINE" and entity.is_2d_polyline:
            return [
                (float(vertex.dxf.location.x), float(vertex.dxf.location.y))
                for vertex in entity.vertices
            ]
        if kind in {"ARC", "CIRCLE"}:
            center = entity.dxf.center
            radius = float(entity.dxf.radius)
            start = float(entity.dxf.start_angle) if kind == "ARC" else 0.0
            end = float(entity.dxf.end_angle) if kind == "ARC" else 360.0
            if end <= start:
                end += 360
            count = max(12, min(72, round((end - start) / 6)))
            return [
                (
                    float(center.x) + radius * math.cos(math.radians(start + (end - start) * i / count)),
                    float(center.y) + radius * math.sin(math.radians(start + (end - start) * i / count)),
                )
                for i in range(count + 1)
            ]
        if kind in {"SPLINE", "ELLIPSE"}:
            return [
                (float(point.x), float(point.y))
                for point in entity.flattening(distance=5.0, segments=8)
            ]
        if kind == "SOLID":
            return [
                (float(entity.dxf.vtx0.x), float(entity.dxf.vtx0.y)),
                (float(entity.dxf.vtx1.x), float(entity.dxf.vtx1.y)),
                (float(entity.dxf.vtx3.x), float(entity.dxf.vtx3.y)),
                (float(entity.dxf.vtx2.x), float(entity.dxf.vtx2.y)),
                (float(entity.dxf.vtx0.x), float(entity.dxf.vtx0.y)),
            ]
    except (AttributeError, TypeError, ValueError, ArithmeticError, RuntimeError):
        return []
    return []


def _extract_text_samples(document) -> list[str]:
    values: list[str] = []
    spaces: Iterable = [
        document.modelspace(),
        *(block for block in document.blocks if not block.name.startswith("*")),
    ]
    for space in spaces:
        for entity in space:
            if entity.dxftype() == "INSERT":
                for attribute in getattr(entity, "attribs", []):
                    _append_text_sample(values, attribute)
                continue
            if entity.dxftype() not in {"TEXT", "MTEXT", "ATTRIB", "ATTDEF"}:
                continue
            _append_text_sample(values, entity)
    return values


def _append_text_sample(values: list[str], entity) -> None:
    try:
        value = entity.plain_text()
    except (AttributeError, TypeError):
        value = getattr(entity.dxf, "text", "")
    value = re.sub(r"\\[A-Za-z][^;]*;|[{}]", "", str(value))
    value = re.sub(r"\s+", " ", value).strip()
    if value and value not in values:
        values.append(value[:240])


def _summarize_blocks(document) -> list[CadBlockSummary]:
    insert_counts: Counter[str] = Counter()
    insert_layers: dict[str, set[str]] = defaultdict(set)
    for insert in document.modelspace().query("INSERT"):
        name = str(insert.dxf.name or "")[:255]
        if not name:
            continue
        insert_counts[name] += 1
        insert_layers[name].add(str(insert.dxf.layer or "0")[:255])
    summaries: list[CadBlockSummary] = []
    for name, count in insert_counts.most_common():
        try:
            definition_count = len(document.blocks.get(name))
        except (KeyError, TypeError):
            definition_count = 0
        summaries.append(
            CadBlockSummary(
                name=name,
                insert_count=count,
                definition_entity_count=definition_count,
                source_layers=sorted(insert_layers[name]),
            )
        )
    return summaries


def _viewport_candidates(document, entities: list[_RawEntity]) -> list[_CandidateBounds]:
    candidates: list[_CandidateBounds] = []
    seen: set[tuple[int, int, int, int]] = set()
    for layout in document.layouts:
        if layout.name == "Model":
            continue
        for viewport in layout.query("VIEWPORT"):
            if int(viewport.dxf.status or 0) < 2 or float(viewport.dxf.height or 0) <= 0:
                continue
            view_height = float(viewport.dxf.view_height or 0)
            aspect = float(viewport.dxf.width) / float(viewport.dxf.height)
            view_width = view_height * aspect
            if not (3_000 <= view_width <= 250_000 and 3_000 <= view_height <= 250_000):
                continue
            if not (0.25 <= aspect <= 8):
                continue
            center = viewport.dxf.view_center_point
            min_x, max_x = float(center.x) - view_width / 2, float(center.x) + view_width / 2
            min_y, max_y = float(center.y) - view_height / 2, float(center.y) + view_height / 2
            key = (round(min_x / 250), round(min_y / 250), round(max_x / 250), round(max_y / 250))
            if key in seen:
                continue
            seen.add(key)
            count = sum(1 for entity in entities if _bounds_intersect(entity.bounds, (min_x, min_y, max_x, max_y)))
            if count < 20:
                continue
            candidates.append(
                _CandidateBounds(
                    identifier=f"viewport_{viewport.dxf.id}",
                    label=f"{layout.name} · 视口 {viewport.dxf.id}",
                    layout_name=layout.name,
                    min_x=min_x,
                    min_y=min_y,
                    max_x=max_x,
                    max_y=max_y,
                    entity_count=count,
                )
            )
    if not candidates:
        min_x = min(entity.bounds[0] for entity in entities)
        min_y = min(entity.bounds[1] for entity in entities)
        max_x = max(entity.bounds[2] for entity in entities)
        max_y = max(entity.bounds[3] for entity in entities)
        candidates.append(
            _CandidateBounds(
                identifier="model_extents",
                label="Model · 全图范围",
                layout_name="Model",
                min_x=min_x,
                min_y=min_y,
                max_x=max_x,
                max_y=max_y,
                entity_count=len(entities),
            )
        )

    def score(candidate: _CandidateBounds) -> tuple[float, int]:
        width = candidate.max_x - candidate.min_x
        height = candidate.max_y - candidate.min_y
        aspect = width / max(height, 1)
        plan_shape = 4.0 if 0.55 <= aspect <= 1.9 else 0.0
        plan_size = 3.0 if 8_000 <= width <= 60_000 and 8_000 <= height <= 60_000 else 0.0
        density = min(4.0, math.log10(max(candidate.entity_count, 1)))
        return plan_shape + plan_size + density, candidate.entity_count

    return sorted(candidates, key=score, reverse=True)


def _candidate_entities(
    entities: list[_RawEntity], candidate: _CandidateBounds, unit_factor: float
) -> list[CadPreviewEntity]:
    clip_box = box(candidate.min_x, candidate.min_y, candidate.max_x, candidate.max_y)
    result: list[CadPreviewEntity] = []
    for source in entities:
        if not _bounds_intersect(
            source.bounds,
            (candidate.min_x, candidate.min_y, candidate.max_x, candidate.max_y),
        ):
            continue
        try:
            clipped = LineString(source.points).intersection(clip_box)
        except Exception:
            continue
        for part_index, coordinates in enumerate(_line_coordinates(clipped), start=1):
            points = [
                Point2D(
                    x_mm=round((x - candidate.min_x) * unit_factor),
                    y_mm=round((y - candidate.min_y) * unit_factor),
                )
                for x, y in coordinates
            ]
            points = _deduplicate_points(points)
            if len(points) < 2:
                continue
            result.append(
                CadPreviewEntity(
                    id=f"{source.identifier}_{part_index}",
                    source_layer=source.layer,
                    source_block=source.block_name,
                    category=_heuristic_category(source.layer),
                    points=points,
                    closed=source.closed and len(coordinates) > 2,
                )
            )
            if len(result) >= MAX_ENTITIES_PER_CANDIDATE:
                return result
    return result


def _line_coordinates(geometry) -> list[list[tuple[float, float]]]:
    if geometry.is_empty:
        return []
    if geometry.geom_type in {"LineString", "LinearRing"}:
        return [[(float(x), float(y)) for x, y in geometry.coords]]
    if geometry.geom_type in {"MultiLineString", "GeometryCollection"}:
        result: list[list[tuple[float, float]]] = []
        for part in geometry.geoms:
            result.extend(_line_coordinates(part))
        return result
    return []


def _deduplicate_points(points: list[Point2D]) -> list[Point2D]:
    result: list[Point2D] = []
    for point in points:
        if not result or point != result[-1]:
            result.append(point)
    return result


def _render_candidate(entities: list[CadPreviewEntity], output_path: Path) -> None:
    width, height, margin = 1200, 900, 24
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    max_x = max(point.x_mm for entity in entities for point in entity.points)
    max_y = max(point.y_mm for entity in entities for point in entity.points)
    scale = min((width - 2 * margin) / max(max_x, 1), (height - 2 * margin) / max(max_y, 1))
    colors = {
        "wall": "#161d1a",
        "structure": "#2b3330",
        "door": "#b74f3b",
        "window": "#2f7fa8",
        "dimension": "#8a918e",
        "furniture": "#9aa6a0",
        "fixture": "#67766f",
        "annotation": "#a7adaa",
        "other": "#c1c7c4",
        "ignore": "#e6e9e7",
        "room_label": "#3f4a45",
    }
    for entity in entities:
        points = [
            (margin + point.x_mm * scale, height - margin - point.y_mm * scale)
            for point in entity.points
        ]
        draw.line(points, fill=colors[entity.category], width=2 if entity.category in {"wall", "structure"} else 1)
        if entity.closed and len(points) > 2:
            draw.line([points[-1], points[0]], fill=colors[entity.category], width=1)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path, format="PNG", optimize=True)


def _heuristic_category(layer: str) -> str:
    value = layer.casefold().replace("_", "-")
    rules = (
        (("dim", "尺寸", "标注"), "dimension"),
        (("wall", "墙", "partition"), "wall"),
        (("door", "门"), "door"),
        (("window", "win", "窗"), "window"),
        (("furn", "家具", "sofa", "bed"), "furniture"),
        (("toilet", "sanitary", "fixture", "洁具"), "fixture"),
        (("girder", "column", "beam", "struct", "柱", "梁", "结构"), "structure"),
        (("text", "anno", "字", "文字"), "annotation"),
    )
    for tokens, category in rules:
        if any(token in value for token in tokens):
            return category
    return "other"


def heuristic_semantic_result(manifest: dict[str, object]) -> CadSemanticResult:
    candidates = manifest.get("candidates", [])
    if not isinstance(candidates, list) or not candidates:
        raise RuntimeError("CAD semantic manifest has no candidates")
    recommended = str(candidates[0]["id"])
    mappings: list[CadLayerMapping] = []
    for layer in manifest.get("layers", []):
        if not isinstance(layer, dict):
            continue
        name = str(layer.get("name", ""))
        category = _heuristic_category(name)
        if category == "other":
            continue
        mappings.append(
            CadLayerMapping(
                layer_name=name,
                category=category,
                confidence=0.65,
                reason="按图层名称关键字确定，待人工确认。",
            )
        )
    texts = [str(value) for value in manifest.get("text_samples", [])]
    room_tokens = ("客厅", "餐厅", "卧室", "书房", "厨房", "卫生间", "阳台", "前室")
    rooms = [value for value in texts if any(token in value for token in room_tokens)][:24]
    return CadSemanticResult(
        recommended_candidate_id=recommended,
        confidence=0.55,
        drawing_summary="基于图层名称和纸空间视口生成的离线候选，尚未经过视觉模型复核。",
        layer_mappings=mappings[:120],
        detected_room_names=rooms,
        warnings=["当前使用确定性关键字回退，必须人工确认视口和图层映射。"],
    )


def _bounds_intersect(
    first: tuple[float, float, float, float],
    second: tuple[float, float, float, float],
) -> bool:
    return not (
        first[2] < second[0]
        or first[0] > second[2]
        or first[3] < second[1]
        or first[1] > second[3]
    )


def _millimetre_factor(insunits: int | float | str) -> float:
    try:
        value = int(insunits)
    except (TypeError, ValueError):
        return 1.0
    return {
        0: 1.0,
        1: 25.4,
        2: 304.8,
        4: 1.0,
        5: 10.0,
        6: 1_000.0,
        7: 1_000_000.0,
    }.get(value, 1.0)


def write_scene_ir(scene_ir: CadSceneIR, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".part")
    temporary.write_text(scene_ir.model_dump_json(), encoding="utf-8")
    temporary.replace(path)
    return path


def read_scene_ir(path: Path) -> CadSceneIR:
    return CadSceneIR.model_validate_json(path.read_text(encoding="utf-8"))


def semantic_manifest_json(manifest: dict[str, object]) -> str:
    return json.dumps(manifest, ensure_ascii=False, separators=(",", ":"))
