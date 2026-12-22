"""对接单交付物（docs/handoff）的完整性测试。

验证 Word / PDF / Markdown 三份对接单、两个 CSV 模板与真实商品 meta 模板都可用；
其中 meta 模板会把占位符替换成合成测试值后直接送进导入器的 _normalize_meta，
确保对方照模板填写后能被真实入库管线接受。
"""

from __future__ import annotations

import csv
import importlib.util
import json
import re
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HANDOFF = ROOT / "docs" / "handoff"
TEMPLATES = HANDOFF / "templates"
TODAY = "2026-12-22"


def _load_importer():
    name = "import_real_asset_under_test_handoff"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "import_real_asset.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _docx_text(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        xml = archive.read("word/document.xml").decode("utf-8")
    return re.sub(r"<[^>]+>", "", xml)


def test_handoff_documents_exist_and_are_complete():
    markdown = (HANDOFF / "v0.4.0-真实资产与外部接口对接单.md").read_text(encoding="utf-8")
    for needle in (
        "ZX-RD-HO-001",
        "H1",
        "H2",
        "H3",
        "H4",
        "H5",
        "allowed_commercial_use",
        "allowed_derivative",
        "DESIGN_GAUSSIAN_PROVIDER_URL",
        "DESIGN_SOURCING_PROVIDER",
        "bind_catalog_ids",
        "delivery_manifest.csv",
        "退回常见原因",
        "双方确认",
    ):
        assert needle in markdown, needle

    docx_files = list(HANDOFF.glob("*.docx"))
    assert len(docx_files) == 1
    text = _docx_text(docx_files[0])
    for needle in (
        "真实资产与外部接口",
        "ZX-RD-HO-001",
        "H1",
        "H5",
        "DESIGN_GAUSSIAN_PROVIDER_URL",
        "双方确认",
        "delivery_manifest.csv",
    ):
        assert needle in text, needle
    assert len(text) > 8000

    pdf_files = list(HANDOFF.glob("*.pdf"))
    assert len(pdf_files) == 1
    raw = pdf_files[0].read_bytes()
    assert raw.startswith(b"%PDF") and len(raw) > 100_000
    assert raw.rstrip().endswith(b"%%EOF")
    assert b"/Pages" in raw
    assert (HANDOFF / "README.md").is_file()
    assert (HANDOFF / "build_handoff_docx.py").is_file()


def test_csv_templates_have_expected_headers_and_utf8_bom():
    flooring = TEMPLATES / "flooring_pbr_intake_template.csv"
    raw = flooring.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(raw.decode("utf-8-sig").splitlines()))
    for column in (
        "地板ID(小写字母数字下划线)",
        "品牌",
        "型号",
        "albedo文件",
        "normal文件",
        "roughness文件",
        "授权到期日",
    ):
        assert column in rows[0], column
    assert len(rows) == 2 and len(rows[1]) == len(rows[0])

    manifest = TEMPLATES / "delivery_manifest_template.csv"
    raw_manifest = manifest.read_bytes()
    assert raw_manifest.startswith(b"\xef\xbb\xbf")
    manifest_rows = list(csv.reader(raw_manifest.decode("utf-8-sig").splitlines()))
    for column in ("编号(H1/H2/H3/H4/H5)", "asset_id或floor_id", "文件名", "SHA256", "授权到期日"):
        assert column in manifest_rows[0], column
    assert len(manifest_rows) == 2 and len(manifest_rows[1]) == len(manifest_rows[0])


def test_meta_template_is_importable_once_placeholders_are_filled(tmp_path):
    importer = _load_importer()
    template = json.loads((TEMPLATES / "real_product_meta.template.json").read_text(encoding="utf-8"))
    filled = json.loads(json.dumps(template))
    filled.update(
        {
            "asset_id": "taobao_handoff_template_test",
            "shop_name": "测试店铺（合成夹具）",
            "product_title": "测试三人位布艺沙发",
            "sku_code": "SKU-TEST-0001",
            "product_url": "https://item.taobao.com/item.htm?id=100000000001",
            "authorized_by": "测试授权人（合成夹具）",
            "authorized_at": "2026-12-20",
            "capture_date": "2026-12-22",
            "license": "测试授权：仅限本项目使用（合成夹具）",
            "authorization_note": "pytest 夹具",
            "authorization_evidence": ["evidence/授权书.pdf"],
        }
    )
    filled["license_scope"]["expires_at"] = "2099-12-31"
    (tmp_path / "evidence").mkdir()
    (tmp_path / "evidence" / "授权书.pdf").write_bytes(b"%PDF-1.4 test fixture")

    normalized = importer._normalize_meta(
        filled,
        stem="sofa",
        auto=False,
        today=TODAY,
        meta_dir=tmp_path,
        limits=importer.DEFAULT_LIMITS,
    )
    fields = normalized["fields"]
    assert fields["asset_id"] == "taobao_handoff_template_test"
    assert fields["source_type"] == "taobao_real_product" and fields["is_taobao"] is True
    assert fields["authorization_status"] == "user_supplied_authorized"
    assert fields["license_scope"]["allowed_commercial_use"] is True
    assert fields["license_scope"]["allowed_derivative"] is True
    assert fields["dimensions_mm"] == {"width": 2400.0, "depth": 950.0, "height": 820.0}
    assert fields["pivot"]["mode"] == "bottom_center"
    assert fields["bind_catalog_ids"] == [] and fields["bind_categories"] == []
    assert fields["review_status"] == "auto_validated" and fields["status"] == "auto_validated"
    assert normalized["warnings"] == []


def test_meta_template_placeholders_are_rejected_until_replaced(tmp_path):
    importer = _load_importer()
    template = json.loads((TEMPLATES / "real_product_meta.template.json").read_text(encoding="utf-8"))
    with pytest.raises(importer.AssetError):
        importer._normalize_meta(
            template,
            stem="sofa",
            auto=False,
            today=TODAY,
            meta_dir=tmp_path,
            limits=importer.DEFAULT_LIMITS,
        )
