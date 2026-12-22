from residential_design.cad_ingest import _heuristic_category
from residential_design.models import CadPreviewEntity, Point2D
from residential_design.preview import _is_nonprinting_cad_entity


def entity(layer: str, block: str | None) -> CadPreviewEntity:
    return CadPreviewEntity(
        id="cad_1",
        source_layer=layer,
        source_block=block,
        category="other",
        points=[Point2D(x_mm=0, y_mm=0), Point2D(x_mm=100, y_mm=100)],
    )


def test_only_confirmed_dense_floor_pattern_is_nonprinting():
    assert _is_nonprinting_cad_entity(entity("P-FLOOR", "64365243fdsfdsfd"))
    assert not _is_nonprinting_cad_entity(entity("P-FLOOR", None))
    assert not _is_nonprinting_cad_entity(entity("P-WALL", "64365243fdsfdsfd"))


def test_dimension_layer_takes_priority_over_wall_token():
    assert _heuristic_category("P-WALL-DIM") == "dimension"
    assert _heuristic_category("P-WALL") == "wall"
