from __future__ import annotations

import asyncio
import math
import os
import re
import subprocess
from datetime import date
from pathlib import Path

from .models import ProjectPreview


CAD_LAYERS = {
    "A-WALL": 7,
    "A-ROOM": 3,
    "A-OPENING": 5,
    "A-DOOR": 1,
    "A-WINDOW": 4,
    "A-FURN": 8,
    "A-STRUCT": 2,
    "A-IMPORT": 9,
    "P-COLD": 4,
    "P-HOT": 1,
    "P-DRAIN": 8,
    "E-POWER": 30,
    "E-WEAK": 6,
    "G-GAS": 70,
    "A-TITLE": 7,
    "A-TEXT": 7,
    "A-DIMS": 8,
    "A-VPORT": 9,
}

CAD_LINEWEIGHTS = {
    "A-WALL": 50,
    "A-STRUCT": 70,
    "A-DOOR": 25,
    "A-WINDOW": 25,
    "A-FURN": 18,
    "A-IMPORT": 13,
    "A-DIMS": 18,
    "A-TEXT": 18,
    "A-TITLE": 35,
    "A-VPORT": 9,
}

DRAWING_STANDARDS = "GB/T 50001-2017  GB/T 50104-2010"
PREFERRED_SCALES = (20, 25, 50, 100, 150, 200)

A3_WIDTH_MM = 420.0
A3_HEIGHT_MM = 297.0


def find_autocad_executable() -> Path | None:
    explicit = os.environ.get("AUTOCAD_EXECUTABLE")
    if explicit:
        candidate = Path(explicit).expanduser()
        return candidate.resolve() if candidate.is_file() else None
    roots = (Path(r"C:\Program Files\Autodesk"), Path(r"C:\Program Files\Autodesk\AutoCAD 2014"), Path(r"E:\CAD2013\AutoCAD 2013"))
    for root in roots:
        if root.is_dir():
            matches = list(root.glob("**/acad.exe"))
            if matches:
                return matches[0].resolve()
    # Autodesk's legacy installer shortcut remains a useful launch target.
    for shortcut_target in (
        Path(r"E:\CAD2013\AutoCAD 2013\acad.exe"),
        Path(r"C:\WINDOWS\Installer\{5783F2D7-D001-0000-0102-0060B0CE6BBA}\Acad162_icon.exe"),
    ):
        if shortcut_target.is_file():
            return shortcut_target.resolve()
    return None


def find_accoreconsole_executable() -> Path | None:
    explicit = os.environ.get("AUTOCAD_CORE_CONSOLE")
    if explicit:
        candidate = Path(explicit).expanduser()
        return candidate.resolve() if candidate.is_file() else None
    acad = find_autocad_executable()
    if acad is not None:
        candidate = acad.with_name("accoreconsole.exe")
        if candidate.is_file():
            return candidate.resolve()
    for candidate in (
        Path(r"E:\CAD2013\AutoCAD 2013\accoreconsole.exe"),
        Path(r"C:\Program Files\Autodesk\AutoCAD 2014\accoreconsole.exe"),
    ):
        if candidate.is_file():
            return candidate.resolve()
    return None


def find_oda_converter_executable() -> Path | None:
    explicit = os.environ.get("ODA_FILE_CONVERTER")
    if explicit:
        candidate = Path(explicit).expanduser()
        return candidate.resolve() if candidate.is_file() else None
    roots = (
        Path(r"C:\Program Files\ODA"),
        Path(r"C:\Program Files\ODAFileConverter"),
        Path(r"C:\Program Files (x86)\ODA"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "ODA",
    )
    for root in roots:
        if root.is_dir():
            matches = list(root.glob("**/ODAFileConverter.exe"))
            if matches:
                return matches[0].resolve()
    return None


def _select_sheet_layout(preview: ProjectPreview) -> tuple[int, bool]:
    drawing_width, drawing_height = 365.0, 225.0
    for denominator in PREFERRED_SCALES:
        if (
            preview.width_mm / denominator <= drawing_width
            and preview.height_mm / denominator <= drawing_height
        ):
            return denominator, False
        if (
            preview.height_mm / denominator <= drawing_width
            and preview.width_mm / denominator <= drawing_height
        ):
            return denominator, True
    return 250, preview.height_mm > preview.width_mm


def _select_scale(preview: ProjectPreview) -> int:
    return _select_sheet_layout(preview)[0]


def _setup_cad_document(doc, scale: int) -> None:
    for name, color in CAD_LAYERS.items():
        layer = doc.layers.get(name) if name in doc.layers else doc.layers.add(name=name)
        layer.dxf.color = color
        layer.dxf.lineweight = CAD_LINEWEIGHTS.get(name, 18)
    if "GB-CHS" not in doc.styles:
        doc.styles.new("GB-CHS", dxfattribs={"font": "simsun.ttf"})
    if "GB-ARCH" in doc.dimstyles:
        dimstyle = doc.dimstyles.get("GB-ARCH")
    else:
        dimstyle = doc.dimstyles.new("GB-ARCH")
    dimstyle.dxf.dimscale = scale
    dimstyle.dxf.dimtxt = 3.5
    dimstyle.dxf.dimasz = 2.5
    dimstyle.dxf.dimexo = 1.5
    dimstyle.dxf.dimexe = 2.0
    dimstyle.dxf.dimgap = 1.0
    dimstyle.dxf.dimdec = 0
    dimstyle.dxf.dimtad = 1


def _populate_modelspace(doc, preview: ProjectPreview, *, include_mep: bool) -> None:
    from ezdxf.enums import TextEntityAlignment

    modelspace = doc.modelspace()

    def xy(point):
        return (point.x_mm, point.y_mm)

    imported = bool(preview.construction.cad_entities)
    if imported:
        layer_by_category = {
            "wall": "A-WALL",
            "structure": "A-STRUCT",
            "door": "A-DOOR",
            "window": "A-WINDOW",
            "dimension": "A-DIMS",
            "furniture": "A-FURN",
            "fixture": "A-FURN",
            "annotation": "A-TEXT",
        }
        for entity in preview.construction.cad_entities:
            layer = layer_by_category.get(entity.category, "A-IMPORT")
            modelspace.add_lwpolyline(
                [xy(point) for point in entity.points],
                close=entity.closed,
                dxfattribs={"layer": layer},
            )
    else:
        for room in preview.construction.rooms:
            modelspace.add_lwpolyline(
                [xy(point) for point in room.boundary],
                close=True,
                dxfattribs={"layer": "A-ROOM"},
            )
            xs = [point.x_mm for point in room.boundary]
            ys = [point.y_mm for point in room.boundary]
            center = (sum(xs) / len(xs), sum(ys) / len(ys))
            modelspace.add_text(
                room.name,
                dxfattribs={"layer": "A-TEXT", "height": 180, "style": "GB-CHS"},
            ).set_placement(center, align=TextEntityAlignment.MIDDLE_CENTER)
        for wall in preview.construction.walls:
            modelspace.add_line(
                xy(wall.start), xy(wall.end), dxfattribs={"layer": "A-WALL"}
            )
        for opening in preview.construction.openings:
            x, y = xy(opening.position)
            width = opening.width_mm
            if opening.rotation_deg % 180 == 0:
                start, end = (x - width / 2, y), (x + width / 2, y)
            else:
                start, end = (x, y - width / 2), (x, y + width / 2)
            modelspace.add_line(start, end, dxfattribs={"layer": "A-OPENING"})
    offset = 500
    modelspace.add_linear_dim(
        base=(preview.width_mm / 2, -offset),
        p1=(0, 0),
        p2=(preview.width_mm, 0),
        angle=0,
        dimstyle="GB-ARCH",
        dxfattribs={"layer": "A-DIMS"},
    ).render()
    modelspace.add_linear_dim(
        base=(-offset, preview.height_mm / 2),
        p1=(0, 0),
        p2=(0, preview.height_mm),
        angle=90,
        dimstyle="GB-ARCH",
        dxfattribs={"layer": "A-DIMS"},
    ).render()
    if not include_mep:
        return
    system_layers = {
        "cold_water": "P-COLD",
        "hot_water": "P-HOT",
        "drainage": "P-DRAIN",
        "power": "E-POWER",
        "weak_current": "E-WEAK",
        "gas": "G-GAS",
    }
    for route in preview.mep.routes:
        modelspace.add_lwpolyline(
            [xy(point) for point in route.points],
            dxfattribs={"layer": system_layers[route.system]},
        )
    for point in preview.mep.points:
        layer = system_layers[point.system]
        x, y = xy(point.position)
        source_light = (
            point.provenance == "source_drawing"
            and point.id.startswith("mep_source_light_")
        )
        modelspace.add_circle(
            (x, y), 35 if source_light else 55, dxfattribs={"layer": layer}
        )
        if source_light:
            continue
        modelspace.add_text(
            f"{point.label} H{point.elevation_mm}",
            dxfattribs={"layer": layer, "height": 90, "style": "GB-CHS"},
        ).set_placement((x + 80, y + 80))


def _add_a3_paperspace(
    doc,
    preview: ProjectPreview,
    project_name: str,
    scale: int,
    rotate_plan: bool,
    *,
    layout_name: str = "A3-PLAN",
    drawing_title: str = "住宅平面施工图",
    drawing_number_prefix: str = "A",
    frozen_layers: tuple[str, ...] = (),
) -> None:
    layout = doc.layouts.new(layout_name)
    layout.page_setup(
        size=(A3_WIDTH_MM, A3_HEIGHT_MM),
        margins=(0, 0, 0, 0),
        units="mm",
        rotation=0,
        name="A3 full bleed",
        device="DWG To PDF.pc3",
    )
    layout.add_lwpolyline(
        [(5, 5), (415, 5), (415, 292), (5, 292)],
        close=True,
        dxfattribs={"layer": "A-TITLE", "lineweight": 35},
    )
    layout.add_lwpolyline(
        [(25, 10), (410, 10), (410, 287), (25, 287)],
        close=True,
        dxfattribs={"layer": "A-TITLE", "lineweight": 18},
    )
    title_left, title_bottom, title_right, title_top = 230, 10, 410, 50
    layout.add_lwpolyline(
        [
            (title_left, title_bottom),
            (title_right, title_bottom),
            (title_right, title_top),
            (title_left, title_top),
        ],
        close=True,
        dxfattribs={"layer": "A-TITLE"},
    )
    for y in (20, 30, 40):
        layout.add_line(
            (title_left, y), (title_right, y), dxfattribs={"layer": "A-TITLE"}
        )
    for x in (270, 320, 365):
        layout.add_line(
            (x, title_bottom), (x, title_top), dxfattribs={"layer": "A-TITLE"}
        )
    labels = (
        (232, 42, "项目"),
        (272, 42, project_name[:22]),
        (232, 32, "图名"),
        (272, 32, drawing_title),
        (232, 22, "比例"),
        (272, 22, f"1:{scale}"),
        (322, 22, "图幅 A3"),
        (367, 22, f"规格 v{preview.spec_version}"),
        (232, 12, "单位 mm"),
        (272, 12, date.today().isoformat()),
        (322, 12, "图号"),
        (367, 12, f"{drawing_number_prefix}-{preview.spec_version:03d}"),
    )
    for x, y, text in labels:
        layout.add_text(
            text,
            dxfattribs={"layer": "A-TEXT", "height": 2.5, "style": "GB-CHS"},
        ).set_placement((x, y))
    layout.add_text(
        drawing_title,
        dxfattribs={"layer": "A-TEXT", "height": 5.0, "style": "GB-CHS"},
    ).set_placement((27, 282))
    layout.add_text(
        f"制图依据  {DRAWING_STANDARDS}",
        dxfattribs={"layer": "A-TEXT", "height": 2.5, "style": "GB-CHS"},
    ).set_placement((27, 18))
    layout.add_text(
        "尺寸单位 mm，标高单位 m；施工前须现场复核。",
        dxfattribs={"layer": "A-TEXT", "height": 2.5, "style": "GB-CHS"},
    ).set_placement((27, 13))
    viewport_width, viewport_height = 365.0, 225.0
    viewport = layout.add_viewport(
        center=(207.5, 167.5),
        size=(viewport_width, viewport_height),
        view_center_point=(preview.width_mm / 2, preview.height_mm / 2),
        view_height=viewport_height * scale,
        status=2,
        dxfattribs={"layer": "A-VPORT"},
    )
    if rotate_plan:
        viewport.dxf.view_twist_angle = math.radians(90)
    viewport.frozen_layers.extend(frozen_layers)


def build_dxf(preview: ProjectPreview, output_path: Path) -> Path:
    import ezdxf

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = ezdxf.new("R2013", setup=True)
    _setup_cad_document(doc, 1)
    _populate_modelspace(doc, preview, include_mep=True)
    doc.saveas(output_path)
    return output_path


def build_a3_dxf(
    preview: ProjectPreview, output_path: Path, project_name: str
) -> tuple[Path, int]:
    import ezdxf

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = ezdxf.new("R2013", setup=True)
    scale, rotate_plan = _select_sheet_layout(preview)
    _setup_cad_document(doc, scale)
    _populate_modelspace(doc, preview, include_mep=True)
    mep_layers = ("P-COLD", "P-HOT", "P-DRAIN", "E-POWER", "E-WEAK", "G-GAS")
    _add_a3_paperspace(
        doc,
        preview,
        project_name,
        scale,
        rotate_plan,
        frozen_layers=mep_layers,
    )
    _add_a3_paperspace(
        doc,
        preview,
        project_name,
        scale,
        rotate_plan,
        layout_name="A3-MEP",
        drawing_title="住宅水电综合图",
        drawing_number_prefix="M",
        frozen_layers=("A-STRUCT", "A-DIMS", "A-FURN", "A-IMPORT", "A-TEXT"),
    )
    doc.saveas(output_path)
    return output_path, scale


def build_a3_pdf(
    preview: ProjectPreview, output_path: Path, project_name: str
) -> tuple[Path, int]:
    from reportlab.lib.colors import HexColor, black
    from reportlab.lib.pagesizes import A3, landscape
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas

    output_path.parent.mkdir(parents=True, exist_ok=True)
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    width_pt, height_pt = landscape(A3)
    mm = width_pt / A3_WIDTH_MM
    drawing = canvas.Canvas(str(output_path), pagesize=(width_pt, height_pt))
    drawing.setTitle(f"{project_name} - A3 residential floor plan")
    drawing.setAuthor("Residential Design Deterministic Compiler")

    def line(x1, y1, x2, y2, width=0.25):
        drawing.setLineWidth(width * mm)
        drawing.line(x1 * mm, y1 * mm, x2 * mm, y2 * mm)

    drawing.setStrokeColor(black)
    drawing.rect(5 * mm, 5 * mm, 410 * mm, 287 * mm, stroke=1, fill=0)
    drawing.setLineWidth(0.35 * mm)
    drawing.rect(25 * mm, 10 * mm, 385 * mm, 277 * mm, stroke=1, fill=0)
    title_left, title_bottom, title_right, title_top = 230, 10, 410, 50
    drawing.rect(
        title_left * mm,
        title_bottom * mm,
        (title_right - title_left) * mm,
        (title_top - title_bottom) * mm,
        stroke=1,
        fill=0,
    )
    for y in (20, 30, 40):
        line(title_left, y, title_right, y)
    for x in (270, 320, 365):
        line(x, title_bottom, x, title_top)
    scale, rotate_plan = _select_sheet_layout(preview)
    drawing.setFont("STSong-Light", 2.5 * mm)
    title_fields = (
        (232, 42, "项目"),
        (272, 42, project_name[:20]),
        (232, 32, "图名"),
        (272, 32, "住宅平面施工图"),
        (232, 22, "比例"),
        (272, 22, f"1:{scale}"),
        (322, 22, "图幅 A3"),
        (367, 22, f"规格 v{preview.spec_version}"),
        (232, 12, "单位 mm"),
        (272, 12, date.today().isoformat()),
        (322, 12, "图号"),
        (367, 12, f"A-{preview.spec_version:03d}"),
    )
    for x, y, value in title_fields:
        drawing.drawString(x * mm, (y + 2.4) * mm, value)
    drawing.setFont("STSong-Light", 5.0 * mm)
    drawing.drawString(28 * mm, 280 * mm, "住宅平面施工图")
    drawing.setFont("STSong-Light", 2.5 * mm)
    drawing.drawRightString(408 * mm, 282 * mm, "现状复核平面 | 修改规格后须重新导出")
    drawing.drawString(28 * mm, 18 * mm, f"制图依据  {DRAWING_STANDARDS}")
    drawing.drawString(28 * mm, 13 * mm, "尺寸单位 mm，标高单位 m；施工前须现场复核。")

    area_left, area_bottom, area_width, area_height = 30, 55, 375, 220
    plan_width = (
        preview.height_mm / scale if rotate_plan else preview.width_mm / scale
    )
    plan_height = (
        preview.width_mm / scale if rotate_plan else preview.height_mm / scale
    )
    origin_x = area_left + (area_width - plan_width) / 2
    origin_y = area_bottom + (area_height - plan_height) / 2

    def plan_xy(point):
        if rotate_plan:
            x_mm = point.y_mm
            y_mm = preview.width_mm - point.x_mm
        else:
            x_mm = point.x_mm
            y_mm = point.y_mm
        return (
            (origin_x + x_mm / scale) * mm,
            (origin_y + y_mm / scale) * mm,
        )

    if preview.construction.cad_entities:
        colors = {
            "wall": "#111111",
            "structure": "#000000",
            "door": "#252525",
            "window": "#252525",
            "dimension": "#4f4f4f",
            "furniture": "#777777",
            "fixture": "#626262",
            "annotation": "#606060",
            "other": "#8a8a8a",
        }
        line_widths = {
            "structure": 0.50,
            "wall": 0.35,
            "door": 0.25,
            "window": 0.25,
            "dimension": 0.18,
            "furniture": 0.13,
            "fixture": 0.18,
            "annotation": 0.18,
            "other": 0.10,
        }
        for entity in preview.construction.cad_entities:
            drawing.setStrokeColor(HexColor(colors.get(entity.category, "#c1c7c4")))
            drawing.setLineWidth(line_widths.get(entity.category, 0.10) * mm)
            path = drawing.beginPath()
            first_x, first_y = plan_xy(entity.points[0])
            path.moveTo(first_x, first_y)
            for point in entity.points[1:]:
                path.lineTo(*plan_xy(point))
            if entity.closed:
                path.close()
            drawing.drawPath(path, stroke=1, fill=0)
    else:
        drawing.setFillColor(HexColor("#f4f7f5"))
        for room in preview.construction.rooms:
            path = drawing.beginPath()
            first_x, first_y = plan_xy(room.boundary[0])
            path.moveTo(first_x, first_y)
            for point in room.boundary[1:]:
                path.lineTo(*plan_xy(point))
            path.close()
            drawing.drawPath(path, stroke=0, fill=1)
        drawing.setFillColor(black)
        drawing.setStrokeColor(HexColor("#18241f"))
        drawing.setLineWidth(0.7 * mm)
        for wall in preview.construction.walls:
            drawing.line(*plan_xy(wall.start), *plan_xy(wall.end))
        drawing.setStrokeColor(HexColor("#bd5a43"))
        drawing.setLineWidth(0.35 * mm)
        for opening in preview.construction.openings:
            x, y = plan_xy(opening.position)
            half = opening.width_mm / scale * mm / 2
            if opening.rotation_deg % 180 == 0:
                drawing.line(x - half, y, x + half, y)
            else:
                drawing.line(x, y - half, x, y + half)
        drawing.setFillColor(black)
        drawing.setFont("STSong-Light", 7)
        for room in preview.construction.rooms:
            xs = [point.x_mm for point in room.boundary]
            ys = [point.y_mm for point in room.boundary]
            x = (origin_x + sum(xs) / len(xs) / scale) * mm
            y = (origin_y + sum(ys) / len(ys) / scale) * mm
            drawing.drawCentredString(x, y, room.name)

    horizontal_value = preview.height_mm if rotate_plan else preview.width_mm
    vertical_value = preview.width_mm if rotate_plan else preview.height_mm
    dimension_offset = 8
    dimension_y = (origin_y - dimension_offset) * mm
    drawing.setStrokeColor(black)
    drawing.setLineWidth(0.18 * mm)
    drawing.line(origin_x * mm, dimension_y, (origin_x + plan_width) * mm, dimension_y)
    drawing.line(origin_x * mm, origin_y * mm, origin_x * mm, dimension_y - 1 * mm)
    drawing.line((origin_x + plan_width) * mm, origin_y * mm, (origin_x + plan_width) * mm, dimension_y - 1 * mm)
    for x in (origin_x, origin_x + plan_width):
        drawing.line((x - 1.5) * mm, (origin_y - dimension_offset - 1.5) * mm, (x + 1.5) * mm, (origin_y - dimension_offset + 1.5) * mm)
    drawing.setFont("STSong-Light", 3.5 * mm)
    drawing.drawCentredString(
        (origin_x + plan_width / 2) * mm,
        dimension_y + 1.2 * mm,
        f"{horizontal_value}",
    )
    dimension_x = (origin_x - dimension_offset) * mm
    drawing.line(dimension_x, origin_y * mm, dimension_x, (origin_y + plan_height) * mm)
    drawing.line(origin_x * mm, origin_y * mm, dimension_x - 1 * mm, origin_y * mm)
    drawing.line(origin_x * mm, (origin_y + plan_height) * mm, dimension_x - 1 * mm, (origin_y + plan_height) * mm)
    for y in (origin_y, origin_y + plan_height):
        drawing.line((origin_x - dimension_offset - 1.5) * mm, (y - 1.5) * mm, (origin_x - dimension_offset + 1.5) * mm, (y + 1.5) * mm)
    drawing.saveState()
    drawing.translate(dimension_x + 1.2 * mm, (origin_y + plan_height / 2) * mm)
    drawing.rotate(90)
    drawing.drawCentredString(0, 0, f"{vertical_value}")
    drawing.restoreState()
    drawing.showPage()

    # ---- Page 2: MEP composite (plumbing + electrical) ----
    drawing.setStrokeColor(black)
    drawing.setLineWidth(0.25 * mm)
    drawing.rect(5 * mm, 5 * mm, 410 * mm, 287 * mm, stroke=1, fill=0)
    drawing.setLineWidth(0.35 * mm)
    drawing.rect(25 * mm, 10 * mm, 385 * mm, 277 * mm, stroke=1, fill=0)
    title_left, title_bottom, title_right, title_top = 230, 10, 410, 50
    drawing.rect(
        title_left * mm, title_bottom * mm,
        (title_right - title_left) * mm, (title_top - title_bottom) * mm,
        stroke=1, fill=0,
    )
    for y in (20, 30, 40):
        line(title_left, y, title_right, y)
    for x in (270, 320, 365):
        line(x, title_bottom, x, title_top)
    mep_title_fields = (
        (232, 42, "项目"),
        (272, 42, project_name[:20]),
        (232, 32, "图名"),
        (272, 32, "住宅水电综合图"),
        (232, 22, "比例"),
        (272, 22, f"1:{scale}"),
        (322, 22, "图幅 A3"),
        (367, 22, f"规格 v{preview.spec_version}"),
        (232, 12, "单位 mm"),
        (272, 12, date.today().isoformat()),
        (322, 12, "图号"),
        (367, 12, f"M-{preview.spec_version:03d}"),
    )
    for x, y, value in mep_title_fields:
        drawing.drawString(x * mm, (y + 2.4) * mm, value)
    drawing.setFont("STSong-Light", 5.0 * mm)
    drawing.drawString(28 * mm, 280 * mm, "住宅水电综合图")
    drawing.setFont("STSong-Light", 2.5 * mm)
    drawing.drawRightString(408 * mm, 282 * mm, "点位与路由为确定性参考设计 | 施工前须现场复核")
    drawing.drawString(28 * mm, 18 * mm, f"制图依据  {DRAWING_STANDARDS}")
    drawing.drawString(28 * mm, 13 * mm, "W=给水 D=排水 E=强电 EL=弱电 G=燃气；标高单位 mm。")

    # Light plan context so routes read against rooms and walls.
    drawing.setFillColor(HexColor("#f7f9f8"))
    for room in preview.construction.rooms:
        path = drawing.beginPath()
        path.moveTo(*plan_xy(room.boundary[0]))
        for point in room.boundary[1:]:
            path.lineTo(*plan_xy(point))
        path.close()
        drawing.drawPath(path, stroke=0, fill=1)
    drawing.setFillColor(black)
    drawing.setStrokeColor(HexColor("#9aa5a0"))
    drawing.setLineWidth(0.3 * mm)
    for wall in preview.construction.walls:
        drawing.line(*plan_xy(wall.start), *plan_xy(wall.end))
    drawing.setFont("STSong-Light", 6)
    for room in preview.construction.rooms:
        xs = [point.x_mm for point in room.boundary]
        ys = [point.y_mm for point in room.boundary]
        x = (origin_x + sum(xs) / len(xs) / scale) * mm
        y = (origin_y + sum(ys) / len(ys) / scale) * mm
        drawing.setFillColor(HexColor("#6f7a75"))
        drawing.drawCentredString(x, y, room.name)

    mep_colors = {
        "cold_water": "#2778c8",
        "hot_water": "#d64c3f",
        "drainage": "#606a65",
        "power": "#d7941c",
        "weak_current": "#6e58a5",
        "gas": "#278c65",
    }
    drawn_systems: set[str] = set()
    drawing.setLineWidth(0.5 * mm)
    for route in preview.mep.routes:
        if not route.points:
            continue
        drawing.setStrokeColor(HexColor(mep_colors.get(route.system, "#444444")))
        path = drawing.beginPath()
        path.moveTo(*plan_xy(route.points[0]))
        for point in route.points[1:]:
            path.lineTo(*plan_xy(point))
        drawing.drawPath(path, stroke=1, fill=0)
        drawn_systems.add(route.system)
    for mep_point in preview.mep.points:
        color = mep_colors.get(mep_point.system, "#444444")
        x, y = plan_xy(mep_point.position)
        drawing.setFillColor(HexColor(color))
        size = 1.6 * mm
        if mep_point.system in {"cold_water", "hot_water", "gas"}:
            drawing.circle(x, y, size, stroke=0, fill=1)
        elif mep_point.system == "drainage":
            drawing.rect(x - size, y - size, size * 2, size * 2, stroke=0, fill=1)
        else:
            drawing.rect(x - size * 0.8, y - size * 0.8, size * 1.6, size * 1.6, stroke=0, fill=1)
        drawn_systems.add(mep_point.system)

    # Legend (bottom-left of drawing area).
    legend_labels = {
        "cold_water": "冷水",
        "hot_water": "热水",
        "drainage": "排水",
        "power": "强电",
        "weak_current": "弱电",
        "gas": "燃气",
    }
    legend_x, legend_y = 32 * mm, 58 * mm
    drawing.setFillColor(black)
    drawing.setFont("STSong-Light", 3 * mm)
    drawing.drawString(legend_x, legend_y + 6 * mm, "图例")
    for index, system in enumerate(sorted(drawn_systems, key=lambda item: list(mep_colors).index(item))):
        row_x = legend_x + (index % 3) * 46 * mm
        row_y = legend_y - (index // 3) * 7 * mm
        drawing.setFillColor(HexColor(mep_colors[system]))
        drawing.rect(row_x, row_y - 1.2 * mm, 5 * mm, 3.2 * mm, stroke=0, fill=1)
        drawing.setFillColor(black)
        drawing.setFont("STSong-Light", 3 * mm)
        drawing.drawString(row_x + 6.5 * mm, row_y - 1 * mm, legend_labels.get(system, system))

    drawing.showPage()
    drawing.save()
    return output_path, scale


def convert_dxf_to_dwg(dxf_path: Path, dwg_path: Path) -> Path:
    oda = find_oda_converter_executable()
    if oda is not None:
        dwg_path.parent.mkdir(parents=True, exist_ok=True)
        result = subprocess.run(
            [
                str(oda),
                str(dxf_path.parent),
                str(dwg_path.parent),
                "ACAD2018",
                "DWG",
                "0",
                "1",
                dxf_path.name,
            ],
            cwd=str(dwg_path.parent),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
            check=False,
        )
        generated = dwg_path.parent / f"{dxf_path.stem}.dwg"
        if generated.is_file() and generated.stat().st_size > 0:
            if generated.resolve() != dwg_path.resolve():
                generated.replace(dwg_path)
            return dwg_path
        excerpt = (result.stdout + "\n" + result.stderr)[-1200:].strip()
        raise RuntimeError(f"ODA DWG conversion failed: {excerpt}")

    executable = find_accoreconsole_executable()
    if executable is None:
        raise RuntimeError(
            "未找到 DWG 转换器。请安装 ODA File Converter，或设置 AUTOCAD_CORE_CONSOLE。"
        )
    if "2013" in str(executable):
        raise RuntimeError(
            "已禁用不稳定的 AutoCAD 2013 Core Console。请安装 ODA File Converter "
            "或 64 位 AutoCAD 2024 及以上版本。"
        )
    dwg_path.parent.mkdir(parents=True, exist_ok=True)
    script_path = dwg_path.with_suffix(".scr")
    try:
        script_path.write_text(
            "_.FILEDIA\n0\n_.SAVEAS\n2013\n"
            f'"{dwg_path.as_posix()}"\n'
            "_.QUIT\n",
            encoding="ascii",
        )
    except UnicodeEncodeError as exc:
        raise RuntimeError(
            "AutoCAD Core Console 脚本要求输出路径为纯 ASCII；"
            "请将项目存储目录或 AUTOCAD 输出目录改到 ASCII 路径，"
            "或安装 ODA File Converter。"
        ) from exc
    result = subprocess.run(
        [str(executable), "/i", str(dxf_path), "/s", str(script_path)],
        cwd=str(dwg_path.parent),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=90,
        check=False,
    )
    if result.returncode != 0 or not dwg_path.is_file() or dwg_path.stat().st_size == 0:
        excerpt = (result.stdout + "\n" + result.stderr)[-1200:].strip()
        raise RuntimeError(f"AutoCAD DWG conversion failed: {excerpt}")
    return dwg_path


async def export_dxf(preview: ProjectPreview, output_root: Path) -> Path:
    output = output_root / _safe_id(preview.project_id) / f"v{preview.spec_version}" / "floorplan.dxf"
    return await asyncio.to_thread(build_dxf, preview, output)


async def open_in_autocad(path: Path) -> dict[str, object]:
    executable = find_autocad_executable()
    if executable is None:
        return {"ok": False, "error": "AutoCAD executable not found; set AUTOCAD_EXECUTABLE."}
    try:
        # argv list + shell=False: no shell interpretation of path contents.
        process = subprocess.Popen(
            [str(executable), str(path)], cwd=str(path.parent), shell=False
        )
    except OSError as exc:
        return {"ok": False, "executable": str(executable), "error": str(exc)}
    # Reap the launcher process so its handle is not leaked; AutoCAD itself
    # keeps running detached after the launcher exits.
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        pass
    process.poll()
    return {"ok": True, "executable": str(executable), "path": str(path)}


def _safe_id(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", value)[:80] or "project"
