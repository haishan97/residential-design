from residential_design.catalog import load_asset_catalog, load_case_library


def test_catalog_ids_are_unique_and_asset_materials_exist():
    catalog = load_asset_catalog()
    material_ids = [item["id"] for item in catalog["materials"]]
    asset_ids = [item["id"] for item in catalog["assets"]]

    assert len(material_ids) == len(set(material_ids))
    assert len(asset_ids) == len(set(asset_ids))
    assert all(asset["material_id"] in material_ids for asset in catalog["assets"])
    assert any(asset["category"] == "door" for asset in catalog["assets"])
    assert any(asset["category"] == "sofa" for asset in catalog["assets"])


def test_case_library_is_complete_and_materials_exist():
    library = load_case_library()
    material_ids = {item["id"] for item in load_asset_catalog()["materials"]}
    style_ids = {item["id"] for item in library["styles"]}
    case_ids = [item["id"] for item in library["cases"]]

    assert len(case_ids) == len(set(case_ids))
    assert len(case_ids) >= 6
    for case in library["cases"]:
        assert case["style"] in style_ids
        assert set(case["palette"]) <= material_ids
        assert case["brief"].strip()
        assert case["area_min_m2"] <= case["area_max_m2"]
        assert case["composition"]
        assert case["highlights"]
