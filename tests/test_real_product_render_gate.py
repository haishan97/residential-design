from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import httpx
import pytest

import residential_design.catalog as catalog_module
from residential_design.api import app

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "src" / "residential_design" / "web"


def _entry(asset_id: str, **overrides: object) -> dict:
    entry = {
        "schema": "residential-design.real-product-asset/1",
        "asset_id": asset_id,
        "source_type": "taobao_real_product",
        "platform": "taobao",
        "product_title": "测试夹具沙发",
        "sku_code": "SKU-TEST-0001",
        "product_url": "https://item.taobao.com/item.htm?id=100000000001",
        "price_cny": 6999.0,
        "authorization_status": "user_supplied_authorized",
        "authorization_evidence": [{"type": "file", "path": "secret/授权书.pdf"}],
        "authorized_by": "测试夹具负责人",
        "license_scope": {
            "allowed_commercial_use": True,
            "allowed_derivative": True,
            "allowed_redistribution": False,
            "territory": "CN",
            "expires_at": "2099-12-31",
        },
        "product_images": [{"path": "product_images/a.jpg", "copyright": "测试夹具"}],
        "status": "approved",
        "review_status": "approved",
        "reviewed_by": "测试审核人",
        "reviewed_at": "2026-12-22T00:00:00+08:00",
        "render_gate": {"eligible": True, "state": "approved", "reasons": []},
        "revocation": None,
        "dimensions_mm": {"width": 2400.0, "depth": 950.0, "height": 820.0},
        "pivot_check": {"aligned": True, "grounded": True},
        "bbox": {"min_mm": [-1200.0, 0.0, -475.0]},
        "workbench_hint": {"rotation_offset_deg": 0},
        "web_url": f"/assets/assets/real_products/{asset_id}/sofa.glb",
        "license": "测试夹具授权",
        "bind_catalog_ids": ["sofa_3seat_modern"],
        "bind_categories": ["sofa"],
    }
    entry.update(overrides)
    return entry


@pytest.mark.asyncio
async def test_real_product_endpoint_exposes_only_render_gate_fields(monkeypatch, tmp_path):
    manifest = {
        "schema": "residential-design.real-product-library/1",
        "status": "user_assets_registered",
        "counts": {"assets": 2, "approved": 1},
        "assets": {
            "taobao_sofa_fixture": _entry("taobao_sofa_fixture"),
            "taobao_revoked_fixture": _entry(
                "taobao_revoked_fixture",
                status="revoked",
                review_status="revoked",
                authorization_status="revoked",
                revocation={"revoked_at": "2026-12-22", "revoked_by": "operator", "reason": "test"},
                render_gate={"eligible": False, "state": "revoked", "reasons": ["revoked"]},
            ),
        },
        "web_binding": {"render_rule": "approved only"},
    }
    (tmp_path / "real_product_library.json").write_text(
        json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
    )
    monkeypatch.setattr(catalog_module, "DATA_ROOT", tmp_path)
    catalog_module.load_real_product_library.cache_clear()
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/v1/assets/real-products")
        assert response.status_code == 200
        body = response.json()
    finally:
        catalog_module.load_real_product_library.cache_clear()

    assert body["status"] == "user_assets_registered"
    assets = body["assets"]
    assert set(assets) == {"taobao_sofa_fixture", "taobao_revoked_fixture"}
    approved = assets["taobao_sofa_fixture"]
    assert approved["render_gate"]["eligible"] is True
    assert approved["expires_at"] == "2099-12-31"
    assert approved["bind_catalog_ids"] == ["sofa_3seat_modern"]
    assert approved["web_url"].startswith("/assets/assets/real_products/")
    for secret_key in ("authorization_evidence", "reviewed_by", "product_images", "authorized_by"):
        assert secret_key not in approved, secret_key
    assert assets["taobao_revoked_fixture"]["render_gate"]["eligible"] is False


def test_repo_manifest_has_one_approved_cc_by_sofa_and_no_taobao_claim():
    manifest = json.loads(
        (ROOT / "src" / "residential_design" / "data" / "real_product_library.json").read_text(
            encoding="utf-8"
        )
    )
    assert manifest["status"] == "user_assets_registered"
    assert set(manifest["assets"]) == {"wayfair_mercer41_frankie_velvet_sofa"}
    asset = manifest["assets"]["wayfair_mercer41_frankie_velvet_sofa"]
    assert asset["source_type"] == "cc_by_model"
    assert asset["authorization_status"] == "cc_by"
    assert asset["is_taobao"] is False
    assert asset["review_status"] == "approved"
    assert asset["render_gate"]["eligible"] is True
    assert asset["bind_catalog_ids"] == ["sofa_3seat_modern"]
    assert manifest["counts"]["render_eligible"] == 1
    assert manifest["counts"]["approved"] == 1
    assert manifest["counts"]["by_source_type"] == {"cc_by_model": 1}


def test_workbench_consumes_real_products_through_the_gate():
    source = (WEB / "workbench.js").read_text(encoding="utf-8")
    assert 'from "./real-products-gate.js"' in source
    assert 'fetch("/v1/assets/real-products"' in source
    assert "REAL_PRODUCT_BINDINGS" in source
    # Real product bindings must be resolved before the bundled CC0/procedural map.
    resolve = source[source.index("function resolveModelBinding(asset)") : source.index("function deriveModelSource")]
    assert resolve.index("REAL_PRODUCT_BINDINGS") < resolve.index("MODEL_LIBRARY")
    assert "loadModelTemplate(modelId, sourceUrl)" in source
    assert "request.binding.url" in source
    assert 'model_license: binding.license || "CC0-1.0"' in source


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for the JS gate truth table")
def test_real_product_gate_truth_table_in_node():
    gate_url = (WEB / "real-products-gate.js").as_uri()
    script = (
        f"import {{ isRealProductEligible, realProductBindings }} from {json.dumps(gate_url)};\n"
        "const base = {asset_id:'a',status:'approved',review_status:'approved',render_gate:{eligible:true},"
        "authorization_status:'user_supplied_authorized',revocation:null,"
        "web_url:'/assets/assets/real_products/a/a.glb',"
        "dimensions_mm:{width:2400,depth:950,height:820},pivot_check:{grounded:true},"
        "workbench_hint:{rotation_offset_deg:0},bind_catalog_ids:['sofa_3seat_modern'],"
        "bind_categories:['sofa'],license:'user-license'};\n"
        "const out = {\n"
        "  approved: isRealProductEligible(base,'2026-12-22'),\n"
        "  revoked: isRealProductEligible({...base,status:'revoked',authorization_status:'revoked'},'2026-12-22'),\n"
        "  gateClosed: isRealProductEligible({...base,render_gate:{eligible:false}},'2026-12-22'),\n"
        "  expired: isRealProductEligible({...base,expires_at:'2026-12-01'},'2026-12-22'),\n"
        "  notApproved: isRealProductEligible({...base,review_status:'auto_validated'},'2026-12-22'),\n"
        "  foreignUrl: isRealProductEligible({...base,web_url:'/assets/other.glb'},'2026-12-22'),\n"
        "  bindings: Object.keys(realProductBindings({assets:{a:base,b:{...base,asset_id:'b',status:'auto_validated',render_gate:{eligible:false}}}},'2026-12-22')).sort()\n"
        "};\n"
        "console.log(JSON.stringify(out));\n"
    )
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout.strip().splitlines()[-1])
    assert out["approved"] is True
    assert out["revoked"] is False
    assert out["gateClosed"] is False
    assert out["expired"] is False
    assert out["notApproved"] is False
    assert out["foreignUrl"] is False
    assert out["bindings"] == ["category:sofa", "sofa_3seat_modern"]


def test_gate_module_has_no_external_urls_and_no_audit_fields():
    source = (WEB / "real-products-gate.js").read_text(encoding="utf-8")
    assert not re.search(r"https?://", source)
    for audit_key in ("authorization_evidence", "reviewed_by", "product_images"):
        assert audit_key not in source
