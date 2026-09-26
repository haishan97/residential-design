from residential_design.catalog import load_asset_catalog


def test_catalog_ids_are_unique_and_asset_materials_exist():
    catalog = load_asset_catalog()
    material_ids = [item["id"] for item in catalog["materials"]]
    asset_ids = [item["id"] for item in catalog["assets"]]

    assert len(material_ids) == len(set(material_ids))
    assert len(asset_ids) == len(set(asset_ids))
    assert all(asset["material_id"] in material_ids for asset in catalog["assets"])
    assert any(asset["category"] == "door" for asset in catalog["assets"])
    assert any(asset["category"] == "sofa" for asset in catalog["assets"])
