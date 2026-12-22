import ezdxf
from pypdf import PdfReader

from residential_design.autocad import (
    _select_sheet_layout,
    build_a3_dxf,
    build_a3_pdf,
    build_dxf,
    convert_dxf_to_dwg,
    find_autocad_executable,
    find_oda_converter_executable,
)
from residential_design.models import (
    ConstructionPreview,
    MepPreview,
    ProjectContext,
    ProjectPreview,
    ProjectSpec,
    RenderPreview,
)
from residential_design.preview import build_preview


def test_autocad_detection_and_dxf_layers(tmp_path):
    executable = find_autocad_executable()
    if executable is not None:
        assert executable.name.lower() in {"acad.exe", "acad162_icon.exe"}
    preview = build_preview(ProjectSpec(source_text="cad", project_context=ProjectContext(area_min_m2=90)))
    path = build_dxf(preview, tmp_path / "floorplan.dxf")
    doc = ezdxf.readfile(path)
    layers = {layer.dxf.name for layer in doc.layers}
    assert {"A-WALL", "A-ROOM", "A-OPENING", "P-COLD", "P-HOT", "P-DRAIN", "E-POWER", "E-WEAK", "G-GAS"} <= layers
    assert len(doc.modelspace()) >= 40


def test_a3_dxf_and_pdf_have_full_sheet_layout(tmp_path):
    preview = build_preview(
        ProjectSpec(
            source_text="a3",
            project_context=ProjectContext(area_min_m2=105, area_max_m2=105),
        )
    )
    dxf_path, dxf_scale = build_a3_dxf(preview, tmp_path / "a3-plan.dxf", "105sqm")
    doc = ezdxf.readfile(dxf_path)
    audit = doc.audit()
    assert not audit.errors
    assert {"A3-PLAN", "A3-MEP"} <= {layout.name for layout in doc.layouts}
    layout = doc.layouts.get("A3-PLAN")
    assert len(layout.query("VIEWPORT")) >= 2
    assert len(layout.query("LWPOLYLINE")) >= 2
    dimstyle = doc.dimstyles.get("GB-ARCH")
    assert dimstyle.dxf.dimtxt == 3.5
    assert dimstyle.dxf.dimscale == dxf_scale
    assert doc.styles.get("GB-CHS").dxf.font == "simsun.ttf"
    plan_viewport = next(viewport for viewport in layout.query("VIEWPORT") if viewport.dxf.id != 1)
    assert {"P-COLD", "P-HOT", "P-DRAIN", "E-POWER", "E-WEAK", "G-GAS"} <= set(plan_viewport.frozen_layers)
    mep_viewport = next(
        viewport
        for viewport in doc.layouts.get("A3-MEP").query("VIEWPORT")
        if viewport.dxf.id != 1
    )
    assert {"A-STRUCT", "A-DIMS", "A-FURN", "A-IMPORT", "A-TEXT"} <= set(mep_viewport.frozen_layers)

    pdf_path, pdf_scale = build_a3_pdf(preview, tmp_path / "a3-plan.pdf", "105sqm")
    reader = PdfReader(pdf_path)
    # # Page 1 = architecture plan, page 2 = MEP composite (plumbing + electrical).
    assert len(reader.pages) == 2
    page = reader.pages[0]
    assert round(float(page.mediabox.width) * 25.4 / 72) == 420
    assert round(float(page.mediabox.height) * 25.4 / 72) == 297
    mep_page_text = reader.pages[1].extract_text()
    assert "住宅水电综合图" in mep_page_text
    assert f"M-{preview.spec_version:03d}" in mep_page_text
    assert dxf_scale == pdf_scale == 50


def test_portrait_import_uses_preferred_1_to_100_rotated_layout():
    preview = ProjectPreview(
        project_id="portrait",
        spec_version=1,
        width_mm=19_000,
        height_mm=25_200,
        construction=ConstructionPreview(rooms=[], walls=[], openings=[]),
        mep=MepPreview(points=[], routes=[]),
        render=RenderPreview(wall_height_mm=3000, rooms=[]),
    )

    assert _select_sheet_layout(preview) == (100, True)


def test_oda_converts_a3_dxf_to_real_dwg_when_available(tmp_path):
    if find_oda_converter_executable() is None:
        return
    preview = build_preview(
        ProjectSpec(source_text="dwg", project_context=ProjectContext(area_min_m2=90))
    )
    dxf_path, _ = build_a3_dxf(preview, tmp_path / "a3-plan.dxf", "90sqm")
    dwg_path = convert_dxf_to_dwg(dxf_path, tmp_path / "a3-plan.dwg")
    assert dwg_path.stat().st_size > 10_000
    assert dwg_path.read_bytes()[:4] == b"AC10"
