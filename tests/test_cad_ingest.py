import base64
from io import BytesIO
from types import SimpleNamespace

import ezdxf
from PIL import Image

from residential_design.cad_ingest import (
    _entity_points,
    _extract_entities,
    _summarize_blocks,
    candidate_image_data_urls,
)
from residential_design.models import CadViewportCandidate


def test_block_references_are_expanded_with_transforms_and_source_trace():
    document = ezdxf.new("R2018")
    document.layers.add("FURN")
    block = document.blocks.new("CHAIR")
    block.add_line((0, 0), (10, 0), dxfattribs={"layer": "0"})
    block.add_circle((5, 5), 2, dxfattribs={"layer": "FURN"})
    document.modelspace().add_blockref(
        "CHAIR", (100, 200), dxfattribs={"layer": "A-FURN"}
    )

    entities = _extract_entities(document.modelspace())
    blocks = _summarize_blocks(document)

    assert len(entities) == 2
    assert entities[0].layer == "A-FURN"
    assert entities[0].block_name == "CHAIR"
    assert entities[0].points == ((100.0, 200.0), (110.0, 200.0))
    assert entities[1].layer == "FURN"
    assert blocks[0].name == "CHAIR"
    assert blocks[0].insert_count == 1
    assert blocks[0].definition_entity_count == 2


def test_degenerate_curve_does_not_abort_the_entire_drawing():
    class DegenerateEllipse:
        def dxftype(self):
            return "ELLIPSE"

        def flattening(self, *, distance, segments):
            raise ZeroDivisionError("Not a line.")

    assert _entity_points(DegenerateEllipse()) == []


def test_candidate_images_are_sent_as_one_labelled_contact_sheet(tmp_path):
    candidates = []
    preview_paths = {}
    for index in range(1, 4):
        candidate_id = f"view_{index}"
        path = tmp_path / f"{candidate_id}.png"
        Image.new("RGB", (1200, 900), (240 - index, 240, 240)).save(path)
        preview_paths[candidate_id] = path
        candidates.append(
            CadViewportCandidate(
                id=candidate_id,
                label=f"View {index}",
                layout_name="Plan",
                min_x=0,
                min_y=0,
                max_x=10_000,
                max_y=8_000,
                width_mm=10_000,
                height_mm=8_000,
                entity_count=100,
                preview_url=f"/{candidate_id}",
            )
        )
    parsed = SimpleNamespace(
        ingestion=SimpleNamespace(candidates=candidates),
        preview_paths=preview_paths,
        dxf_path=tmp_path / "source.dxf",
    )

    urls = candidate_image_data_urls(parsed)

    assert len(urls) == 1
    payload = base64.b64decode(urls[0].split(",", 1)[1])
    with Image.open(BytesIO(payload)) as sheet:
        assert sheet.width == 1520
        assert sheet.height == 1208
    assert (tmp_path / "candidate-contact-sheet.png").is_file()
