from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from residential_design.api import app
from residential_design.config import Settings
from residential_design.plugins import (
    Capability,
    PluginContext,
    PluginRunRequest,
    PluginStatus,
    UserAssetLibrary,
    build_registry,
)
from residential_design.sourcing import (
    DEFAULT_REQUEST_STORE_PATH,
    EXTERNAL_PROVENANCE,
    MODELING_STATUS_TRANSITIONS,
    SNAPSHOT_PROVENANCE,
    HttpSearchConnector,
    InvalidModelingTransitionError,
    MockSourcingConnector,
    ModelingRequestCreate,
    ModelingRequestNotFoundError,
    ModelingRequestStore,
    ProductCandidate,
    RawSearchHit,
    SourcingConfigError,
    SourcingProviderError,
    SourcingQuery,
    SourcingSettings,
    SourcingStoreError,
    build_search_connector,
    candidate_from_search_hit,
    compute_evidence_hash,
    create_modeling_request,
    extract_color,
    extract_dimensions_mm,
    extract_material,
    extract_model_code,
    extract_price_cny,
    load_brand_catalog,
    parse_search_payload,
    redact_secrets,
    resolve_sourcing_settings,
    search_candidates,
    transition_modeling_request,
)


def _settings(tmp_path: Path, **overrides: Any) -> SourcingSettings:
    values: dict[str, Any] = {
        "sourcing_provider": "disabled",
        "sourcing_request_store_path": tmp_path / "sourcing_requests.json",
        "gaussian_provider_url": None,
        "photogrammetry_provider_url": None,
    }
    values.update(overrides)
    return SourcingSettings(_env_file=None, **values)


def _context(tmp_path: Path, settings: Any) -> PluginContext:
    return PluginContext(settings=settings, library=UserAssetLibrary(tmp_path / "user_assets.json"))


# ---------------------------------------------------------------------------
# Seed catalogue
# ---------------------------------------------------------------------------


def test_seed_catalog_is_honest_public_snapshot():
    catalog = load_brand_catalog()
    assert catalog.snapshot_date == "2026-12-22"
    assert "公开检索快照" in catalog.notice and "价格、库存、促销与尺寸会变化" in catalog.notice
    assert "授权" in catalog.authorization_notice
    assert len(catalog.items) >= 6
    ids = [item.id for item in catalog.items]
    assert len(ids) == len(set(ids))
    for item in catalog.items:
        assert item.retrieved_at == "2026-12-22"
        assert item.authorization_status == "public_reference_only"
        assert item.provenance == SNAPSHOT_PROVENANCE
        assert item.asset_status in {"not_modeled", "reference_3d_model_page"}
        assert item.source_url and item.source_url.startswith("https://")
        assert item.vendor_gltf_url is None and item.glb_url is None
        assert item.confidence > 0
        assert item.confidence <= 0.85  # snapshot evidence, never live-verified certainty
        assert item.stock_status in {"unknown", "in_stock_snapshot"}
        assert item.verification_status
        assert item.evidence_snippet
        assert item.evidence_hash == compute_evidence_hash(
            item.source_url, item.title, item.dimensions_mm, item.evidence_snippet
        )
        assert len(item.evidence_hash) == 64

    h314 = catalog.by_id("seed_yeswood_h314r01")
    assert h314 is not None
    assert h314.model_code == "H314R01"
    assert h314.price_cny == 1045.0
    assert h314.price_type == "internal_purchase_price"
    assert h314.stock_status == "unknown"
    assert h314.verification_status == "page_reachable_dynamic_content"
    assert h314.confidence == 0.78
    assert h314.dimensions_mm is not None
    assert (h314.dimensions_mm.width, h314.dimensions_mm.depth, h314.dimensions_mm.height) == (
        1604,
        854,
        762,
    )
    assert h314.source_url == "https://mall.yeswood.com/item/H314R01"

    sofa = catalog.by_id("seed_yeswood_viza_sofa2880")
    assert sofa is not None
    assert sofa.price_cny == 11324.0
    assert sofa.price_type == "snapshot_price"
    assert sofa.verification_status == "redirected_unverified"
    assert (sofa.dimensions_mm.width, sofa.dimensions_mm.depth, sofa.dimensions_mm.height) == (
        2880,
        980,
        950,
    )

    kuka = catalog.by_id("seed_kuka_jester_by700")
    assert kuka is not None and kuka.model_code == "BY.700"
    assert (kuka.dimensions_mm.width, kuka.dimensions_mm.depth, kuka.dimensions_mm.height) == (
        2007,
        1016,
        889,
    )

    derucci = catalog.by_id("seed_derucci_jd_100302269421")
    assert derucci is not None and derucci.price_cny is None
    assert derucci.dimensions_mm.width == 2720
    assert derucci.dimensions_mm.depth is None and derucci.dimensions_mm.height is None
    assert any("pending" in note for note in derucci.notes)

    linshi = catalog.by_id("seed_linshi_f09853")
    assert linshi is not None and linshi.confidence == 0.55
    assert (linshi.dimensions_mm.width, linshi.dimensions_mm.depth, linshi.dimensions_mm.height) == (
        1700,
        950,
        830,
    )

    y98 = catalog.by_id("seed_yeswood_y98r01")
    assert y98 is not None and y98.asset_status == "reference_3d_model_page"
    assert y98.dimensions_mm.width == 1100
    assert [variant["width_mm"] for variant in y98.specifications["variants"]] == [1100, 1300]

    flooring = [item for item in catalog.items if item.category == "flooring"]
    assert len(flooring) >= 8
    for item in flooring:
        assert item.dimensions_mm is None
        if item.id != "seed_nature_4608":
            assert item.specifications.get("spec_mm")
        assert item.authorization_status == "public_reference_only"
        assert item.price_type is None and item.price_cny is None
    nature_4608 = catalog.by_id("seed_nature_4608")
    assert nature_4608 is not None and "spec_mm" not in nature_4608.specifications
    assert nature_4608.verification_status == "source_unreachable_timeout"
    verified_flooring = [item for item in flooring if item.verification_status == "page_parameters_confirmed"]
    assert len(verified_flooring) >= 6
    weq = catalog.by_id("seed_powerdekor_weq9955y_cd")
    assert weq is not None and weq.specifications["construction"] == "多层实木复合"
    assert weq.specifications["wood_species"] == "白蜡木"
    assert weq.specifications["surface_process"] == "拉丝套色"
    assert weq.specifications["environmental_grade"] == "E0"
    zhenjing = catalog.by_id("seed_der_zhenjing3")
    assert zhenjing is not None and zhenjing.model_code is None
    assert zhenjing.specifications["surface_process"] == "手刮、拉丝"
    assert zhenjing.specifications["series"] == "臻境3号"


# ---------------------------------------------------------------------------
# Local search
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_local_search_yeswood_dining_table_h314r01(tmp_path):
    query = SourcingQuery(brand="源氏木语", category="餐桌", model_code="H314R01")
    results = await search_candidates(query, connector=None, settings=_settings(tmp_path))
    assert [item.id for item in results] == ["seed_yeswood_h314r01"]
    top = results[0]
    assert top.brand == "源氏木语"
    assert top.model_code == "H314R01"
    assert top.dimensions_mm.width == 1604
    assert top.dimensions_mm.depth == 854
    assert top.dimensions_mm.height == 762
    assert top.price_cny == 1045.0
    assert top.provenance == SNAPSHOT_PROVENANCE
    assert top.authorization_status == "public_reference_only"


@pytest.mark.asyncio
async def test_local_search_kuka_sofa_hits_jester(tmp_path):
    query = SourcingQuery(brand="顾家", category="沙发")
    results = await search_candidates(query, connector=None, settings=_settings(tmp_path))
    ids = [item.id for item in results]
    assert ids[0] == "seed_kuka_jester_by700"
    assert "seed_kuka_by166" in ids
    assert results[0].model_code == "BY.700"
    assert results[0].dimensions_mm.width == 2007
    # No non-Kuka sofas leak into the result set.
    assert all("顾家" in (item.brand or "") for item in results)


@pytest.mark.asyncio
async def test_fuzzy_keyword_budget_platform_and_no_result(tmp_path):
    settings = _settings(tmp_path)

    by_keyword = await search_candidates(
        SourcingQuery(brand="源氏木语", keyword="岩板 餐桌"), settings=settings
    )
    assert [item.id for item in by_keyword] == ["seed_yeswood_h314r01"]

    by_material = await search_candidates(SourcingQuery(keyword="山毛榉"), settings=settings)
    assert [item.id for item in by_material] == ["seed_yeswood_y98r01"]

    by_category = await search_candidates(SourcingQuery(brand="圣象", category="地板"), settings=settings)
    assert len(by_category) == 4
    assert all(item.category == "flooring" for item in by_category)

    by_lower_code = await search_candidates(SourcingQuery(model_code="sfr06"), settings=settings)
    assert [item.id for item in by_lower_code] == ["seed_der_sfr06"]

    by_bed = await search_candidates(SourcingQuery(category="床"), settings=settings)
    assert [item.id for item in by_bed] == ["seed_yeswood_y342b09"]

    by_wardrobe = await search_candidates(SourcingQuery(category="衣柜", brand="源氏木语"), settings=settings)
    assert [item.id for item in by_wardrobe] == ["seed_yeswood_y56e01"]

    by_platform = await search_candidates(
        SourcingQuery(brand="慕思", category="沙发", platforms=["京东"]), settings=settings
    )
    assert [item.id for item in by_platform] == ["seed_derucci_jd_100302269421"]

    assert await search_candidates(SourcingQuery(brand="不存在的品牌", category="沙发"), settings=settings) == []
    assert await search_candidates(SourcingQuery(keyword="不存在商品xyz"), settings=settings) == []

    # Known price above budget is excluded; unknown price is kept (not guessed).
    budget = await search_candidates(
        SourcingQuery(brand="源氏木语", category="餐桌", budget_max_cny=1000), settings=settings
    )
    assert [item.id for item in budget] == ["seed_yeswood_y98r01"]

    limited = await search_candidates(SourcingQuery(keyword="地板", limit=3), settings=settings)
    assert len(limited) == 3


def test_query_validation_requires_criteria_and_bounds():
    with pytest.raises(ValidationError):
        SourcingQuery(room="客厅", style="现代")
    with pytest.raises(ValidationError):
        SourcingQuery(brand="源氏木语", limit=0)
    with pytest.raises(ValidationError):
        SourcingQuery(brand="源氏木语", limit=51)
    with pytest.raises(ValidationError):
        SourcingQuery(brand="源氏木语", budget_max_cny=-1)
    query = SourcingQuery(brand="  源氏木语  ", category=" 餐桌 ", platforms="淘宝,京东")
    assert query.brand == "源氏木语"
    assert query.platforms == ["taobao", "jd"]


# ---------------------------------------------------------------------------
# External connector: merge / dedupe / rank, parsing, HTTP adapter
# ---------------------------------------------------------------------------


def _external_candidate(**overrides: Any) -> ProductCandidate:
    values: dict[str, Any] = {
        "id": "ext_custom",
        "brand": "源氏木语",
        "title": "源氏木语 岩板餐桌 H314R01 加长版",
        "model_code": "H314R01L",
        "category": "dining_table",
        "price_cny": 1299.0,
        "dimensions_mm": {"width": 1800, "depth": 900, "height": 760},
        "source_platform": "taobao",
        "source_url": "https://www.taobao.com/list/item/external-new.htm",
        "retrieved_at": "2026-12-22T09:00:00Z",
        "confidence": 0.38,
        "authorization_status": "user_authorization_required",
        "provenance": EXTERNAL_PROVENANCE,
        "asset_status": "not_modeled",
    }
    values.update(overrides)
    return ProductCandidate(**values)


@pytest.mark.asyncio
async def test_mock_connector_merge_dedupe_and_rank(tmp_path):
    duplicate = _external_candidate(
        id="ext_duplicate_h314",
        title="源氏木语 H314R01 岩板餐桌",
        model_code="H314R01",
        price_cny=None,
        dimensions_mm=None,
        source_url="https://mall.yeswood.com/item/H314R01?utm_source=mock&spm=abc",
        confidence=0.4,
    )
    new_external = _external_candidate()
    connector = MockSourcingConnector(candidates=[duplicate, new_external])
    query = SourcingQuery(brand="源氏木语", category="餐桌")
    results = await search_candidates(query, connector=connector, settings=_settings(tmp_path))
    ids = [item.id for item in results]
    assert ids == ["seed_yeswood_h314r01", "seed_yeswood_y98r01", "ext_custom"]
    assert ids.count("ext_duplicate_h314") == 0
    top = results[0]
    assert top.provenance == SNAPSHOT_PROVENANCE
    assert top.price_cny == 1045.0
    assert top.dimensions_mm.width == 1604
    assert results[-1].provenance == EXTERNAL_PROVENANCE
    assert results[-1].authorization_status == "user_authorization_required"

    # External-only hit for a keyword the seed catalogue does not contain.
    only_external = await search_candidates(
        SourcingQuery(keyword="加长版"), connector=connector, settings=_settings(tmp_path)
    )
    assert [item.id for item in only_external] == ["ext_custom"]

    # External duplicate of a seed model by brand+model is merged, not doubled.
    dup_by_model = _external_candidate(
        id="ext_dup_model",
        title="源氏木语 H314R01 岩板餐桌（另一条外部结果）",
        model_code="H314R01",
        source_url="https://another.example.org/listing/999",
    )
    results2 = await search_candidates(
        SourcingQuery(brand="源氏木语", category="餐桌", model_code="H314R01"),
        connector=MockSourcingConnector(candidates=[dup_by_model]),
        settings=_settings(tmp_path),
    )
    assert [item.id for item in results2] == ["seed_yeswood_h314r01"]


@pytest.mark.asyncio
async def test_mock_connector_default_is_marked_mock(tmp_path):
    connector = MockSourcingConnector(retrieved_at="2026-12-22T10:00:00Z")
    query = SourcingQuery(brand="源氏木语", category="餐桌", model_code="H314R01")
    results = await search_candidates(query, connector=connector, settings=_settings(tmp_path))
    assert results[0].id == "seed_yeswood_h314r01"
    external = [item for item in results if item.provenance == EXTERNAL_PROVENANCE]
    assert len(external) == 1
    assert external[0].source_platform == "mock"
    assert external[0].confidence == 0.05
    assert external[0].title.startswith("[MOCK]")
    assert external[0].price_cny is None and external[0].dimensions_mm is None
    assert any("Mock 测试数据" in note for note in external[0].notes)


@pytest.mark.asyncio
async def test_mock_connector_error_propagates(tmp_path):
    connector = MockSourcingConnector(error=SourcingProviderError("模拟外部搜索失败"))
    with pytest.raises(SourcingProviderError, match="模拟外部搜索失败"):
        await search_candidates(SourcingQuery(brand="源氏木语"), connector=connector, settings=_settings(tmp_path))


def test_price_regex_extraction():
    assert extract_price_cny("内购价 ¥1045") == 1045.0
    assert extract_price_cny("到手价：￥1,299.50") == 1299.5
    assert extract_price_cny("价格 2399元") == 2399.0
    assert extract_price_cny("活动价 ¥ 1,045 元") == 1045.0
    assert extract_price_cny("RMB 3,499") == 3499.0
    assert extract_price_cny("CNY: 899.00") == 899.0
    assert extract_price_cny("暂无价格，登录查看") is None
    assert extract_price_cny("¥0") is None
    assert extract_price_cny("") is None


def test_dimension_regex_extraction_mm_cm_m_and_refusal_to_guess():
    dims = extract_dimensions_mm("规格 1604×854×762mm")
    assert dims is not None and (dims.width, dims.depth, dims.height) == (1604, 854, 762)
    assert dims.is_complete

    dims = extract_dimensions_mm("1604*854*762 mm")
    assert (dims.width, dims.depth, dims.height) == (1604, 854, 762)

    dims = extract_dimensions_mm("1.78×1.01×0.94m")
    assert (dims.width, dims.depth, dims.height) == (1780, 1010, 940)

    dims = extract_dimensions_mm("宽160cm 深85.4cm 高76.2cm")
    assert (dims.width, dims.depth, dims.height) == (1600, 854, 762)

    dims = extract_dimensions_mm("2880x980x950MM")
    assert (dims.width, dims.depth, dims.height) == (2880, 980, 950)

    dims = extract_dimensions_mm("1.6m×85cm×760mm")
    assert (dims.width, dims.depth, dims.height) == (1600, 850, 760)

    # No unit -> refuse to guess mm vs cm.
    assert extract_dimensions_mm("1604×854×762") is None
    assert extract_dimensions_mm('79"×40"×35"') is None
    assert extract_dimensions_mm("910×125×12/0.6mm") is None
    assert extract_dimensions_mm("没有尺寸信息") is None


def test_material_color_model_code_extraction():
    assert extract_material("白蜡木 多层实木复合地板") == "白蜡木"
    assert extract_material("岩板餐桌") == "岩板"
    assert extract_color("米白色 三人位") == "米白色"
    assert extract_color("灰蓝 / 奶白 仿皮布") == "灰蓝"
    assert extract_model_code("源氏木语 H314R01 岩板餐桌") == "H314R01"
    assert extract_model_code("林氏木业 F09853 布艺沙发") == "F09853"
    assert extract_model_code("顾家 Jester BY.700 三人座") == "BY.700"
    assert extract_model_code("h314r01 餐桌", hint="H314R01") == "H314R01"
    assert extract_model_code("别的商品", hint="H314R01") is None
    assert extract_model_code("没有型号 3D 模型") is None


def test_parse_search_payload_serper_tavily_searxng_generic():
    serper = {
        "organic": [
            {
                "title": "源氏木语 H314R01 岩板餐桌",
                "link": "https://mall.yeswood.com/item/H314R01",
                "snippet": "规格 1604×854×762mm 内购价 ¥1045",
                "source": "源氏内购商城",
                "price": "¥1045",
            },
            {"title": "坏链接", "link": "javascript:alert(1)", "snippet": "x"},
        ]
    }
    hits = parse_search_payload(serper, "serper")
    assert len(hits) == 1
    assert hits[0].price == 1045.0 and hits[0].source == "源氏内购商城"

    tavily = {
        "results": [
            {
                "title": "顾家 Jester BY.700 三人座",
                "url": "https://www.kukahome.com.hk/mobile/en/products/product_details.html?pcd=1&mid=270",
                "content": "尺寸 79×40×35，布艺，价格待询",
            }
        ]
    }
    hits = parse_search_payload(tavily, "tavily")
    assert len(hits) == 1 and hits[0].link.endswith("mid=270")
    query = SourcingQuery(brand="顾家", category="沙发")
    candidate = candidate_from_search_hit(hits[0], query, retrieved_at="2026-12-22T08:00:00Z")
    assert candidate.brand == "顾家家居"
    assert candidate.model_code == "BY.700"
    assert candidate.category == "sofa"
    assert candidate.dimensions_mm is None  # unit-less inches were not guessed
    assert candidate.price_cny is None
    assert candidate.provenance == EXTERNAL_PROVENANCE
    assert candidate.authorization_status == "user_authorization_required"
    assert candidate.confidence <= 0.5
    assert candidate.source_platform == "kuka_official"

    searxng = {"results": [{"title": "圣象地板", "url": "https://www.powerdekor.com.cn/107/pn7/", "content": "地板"}]}
    hits = parse_search_payload(searxng, "searxng")
    assert len(hits) == 1 and hits[0].source is None

    generic_list = [{"name": "示例", "href": "https://example.com/p/1", "description": "说明"}]
    hits = parse_search_payload(generic_list, "generic")
    assert len(hits) == 1 and hits[0].title == "示例"

    with pytest.raises(SourcingProviderError):
        parse_search_payload({"unexpected": []}, "generic")
    with pytest.raises(SourcingProviderError):
        parse_search_payload("not-json-object", "generic")


def test_external_candidate_extracts_values_and_keeps_missing_null():
    hit = RawSearchHit(
        title="源氏木语 H314R01 岩板餐桌 南洋金檀木 胡桃色",
        link="https://mall.yeswood.com/item/H314R01?utm_source=search",
        snippet="总宽160cm 总深85.4cm 总高76.2cm，岩板，内购价 ¥1045",
    )
    query = SourcingQuery(brand="源氏木语", category="餐桌", model_code="H314R01")
    candidate = candidate_from_search_hit(hit, query, retrieved_at="2026-12-22T08:00:00Z")
    assert candidate.brand == "源氏木语"
    assert candidate.category == "dining_table"
    assert candidate.model_code == "H314R01"
    assert candidate.price_cny == 1045.0
    assert (candidate.dimensions_mm.width, candidate.dimensions_mm.depth, candidate.dimensions_mm.height) == (
        1600,
        854,
        762,
    )
    assert candidate.material == "岩板"
    assert candidate.color == "胡桃色"
    assert candidate.source_platform == "yeswood_mall"
    assert candidate.confidence == 0.43  # 0.30 + price 0.05 + dims 0.05 + model 0.03
    assert candidate.price_type == "search_snippet_price"
    assert candidate.stock_status == "unknown"
    assert candidate.verification_status == "external_unverified"
    assert candidate.evidence_snippet == hit.snippet
    assert candidate.evidence_hash == compute_evidence_hash(
        candidate.source_url, candidate.title, candidate.dimensions_mm, candidate.evidence_snippet
    )
    assert candidate.provenance == EXTERNAL_PROVENANCE
    assert candidate.authorization_status == "user_authorization_required"
    assert candidate.asset_status == "not_modeled"

    sparse = RawSearchHit(title="某品牌 沙发", link="https://shop.example.com/item/1", snippet="暂无报价与尺寸")
    bare = candidate_from_search_hit(sparse, SourcingQuery(category="沙发"), retrieved_at="2026-12-22T08:00:00Z")
    assert bare.price_cny is None and bare.dimensions_mm is None and bare.material is None
    assert bare.price_type is None and bare.stock_status == "unknown"
    assert bare.evidence_hash == compute_evidence_hash(
        bare.source_url, bare.title, bare.dimensions_mm, bare.evidence_snippet
    )
    assert bare.confidence == 0.3
    assert bare.brand is None


@pytest.mark.asyncio
async def test_http_connector_serper_style_with_mock_transport(tmp_path):
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["method"] = request.method
        seen["url"] = str(request.url)
        seen["headers"] = dict(request.headers)
        seen["body"] = json.loads(request.content.decode())
        return httpx.Response(
            200,
            json={
                "organic": [
                    {
                        "title": "源氏木语 H314R01 岩板餐桌 规格 1604×854×762mm",
                        "link": "https://mall.yeswood.com/item/H314R01?utm_source=serper",
                        "snippet": "岩板餐桌 内购价 ¥1045",
                        "source": "源氏内购商城",
                    }
                ]
            },
        )

    connector = HttpSearchConnector(
        url="https://google.serper.dev/search",
        api_key="serper-secret-key-123456",
        transport=httpx.MockTransport(handler),
        retry_backoff_seconds=0,
    )
    assert connector.resolved_adapter == "serper"
    assert "serper-secret-key-123456" not in repr(connector)
    query = SourcingQuery(brand="源氏木语", category="餐桌", model_code="H314R01")
    candidates = await connector.search(query)
    assert seen["method"] == "POST"
    assert seen["headers"]["x-api-key"] == "serper-secret-key-123456"
    assert "源氏木语" in seen["body"]["q"] and "H314R01" in seen["body"]["q"] and "餐桌" in seen["body"]["q"]
    assert seen["body"]["num"] == 10
    assert len(candidates) == 1
    external = candidates[0]
    assert external.provenance == EXTERNAL_PROVENANCE
    assert external.price_cny == 1045.0
    assert external.dimensions_mm.width == 1604
    assert external.source_url.endswith("utm_source=serper")

    # Merging the same item into the seed catalogue dedupes by normalized URL.
    merged = await search_candidates(query, connector=connector, settings=_settings(tmp_path))
    assert [item.id for item in merged] == ["seed_yeswood_h314r01"]
    assert merged[0].provenance == SNAPSHOT_PROVENANCE


@pytest.mark.asyncio
async def test_http_connector_tavily_searxng_and_generic_post():
    captured: list[dict[str, Any]] = []

    def tavily_handler(request: httpx.Request) -> httpx.Response:
        captured.append(
            {
                "method": request.method,
                "auth": request.headers.get("authorization"),
                "body": json.loads(request.content.decode()),
            }
        )
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "title": "慕思 钢琴键豆腐块 真皮沙发 三人位",
                        "url": "https://item.m.jd.com/product/100302269421.html",
                        "content": "米白色 真皮 三人位 2.72m 价格待询",
                    }
                ]
            },
        )

    tavily = HttpSearchConnector(
        url="https://api.tavily.com/search",
        api_key="tvly-secret-key-abcdef",
        transport=httpx.MockTransport(tavily_handler),
        retry_backoff_seconds=0,
    )
    assert tavily.resolved_adapter == "tavily"
    results = await tavily.search(SourcingQuery(brand="慕思", category="沙发", keyword="真皮"))
    assert captured[0]["method"] == "POST"
    assert captured[0]["auth"] == "Bearer tvly-secret-key-abcdef"
    assert captured[0]["body"]["max_results"] == 10
    assert len(results) == 1
    assert results[0].source_platform == "jd"
    assert results[0].material == "真皮"
    assert results[0].dimensions_mm is None and results[0].price_cny is None
    assert "慕思" in results[0].brand

    def searx_handler(request: httpx.Request) -> httpx.Response:
        captured.append({"method": request.method, "params": dict(request.url.params)})
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "title": "德尔地板 阿维尼翁之曲 SFR06 地热实木地板",
                        "url": "https://der.com.cn/index.php/product/detail/180.html",
                        "content": "900×116×18mm 栎木 地热实木",
                    }
                ]
            },
        )

    searx = HttpSearchConnector(
        url="https://searx.example.org/search",
        transport=httpx.MockTransport(searx_handler),
        retry_backoff_seconds=0,
    )
    assert searx.resolved_adapter == "searxng"
    results = await searx.search(SourcingQuery(brand="德尔", category="地板", model_code="SFR06"))
    assert captured[1]["method"] == "GET"
    assert captured[1]["params"]["format"] == "json"
    assert "德尔" in captured[1]["params"]["q"]
    assert len(results) == 1
    assert results[0].model_code == "SFR06"
    assert results[0].source_platform == "der_official"
    assert results[0].dimensions_mm is None  # plank spec is not furniture W/D/H

    def generic_handler(request: httpx.Request) -> httpx.Response:
        captured.append(
            {
                "method": request.method,
                "auth": request.headers.get("authorization"),
                "body": json.loads(request.content.decode()),
            }
        )
        return httpx.Response(
            200,
            json={"items": [{"title": "源氏木语 Y92J04 实木茶几", "url": "https://mall.yeswood.com/item/Y92J04", "snippet": "本站价 ¥758.00"}]},
        )

    generic = HttpSearchConnector(
        url="https://search.internal.example/api/search",
        api_key="internal-secret-key-987654",
        adapter="generic",
        method="POST",
        model="search-v2",
        transport=httpx.MockTransport(generic_handler),
        retry_backoff_seconds=0,
    )
    results = await generic.search(SourcingQuery(brand="源氏木语", category="茶几"))
    assert captured[2]["method"] == "POST"
    assert captured[2]["auth"] == "Bearer internal-secret-key-987654"
    assert captured[2]["body"]["model"] == "search-v2"
    assert "源氏木语" in captured[2]["body"]["query"]
    assert len(results) == 1
    assert results[0].price_cny == 758.0


@pytest.mark.asyncio
async def test_http_connector_retries_redaction_and_config_errors():
    calls = {"count": 0}

    def flaky(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(503, json={"error": "busy"})
        return httpx.Response(
            200,
            json={"results": [{"title": "源氏木语 Y98R01 餐桌", "url": "https://mall.yeswood.com/item/Y98R01", "content": "山毛榉"}]},
        )

    connector = HttpSearchConnector(
        url="https://search.example.com/v1",
        api_key="generic-secret-key-abcdef",
        transport=httpx.MockTransport(flaky),
        max_retries=1,
        retry_backoff_seconds=0,
    )
    results = await connector.search(SourcingQuery(brand="源氏木语", model_code="Y98R01"))
    assert calls["count"] == 2 and len(results) == 1

    def always_503(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "down"})

    failing = HttpSearchConnector(
        url="https://search.example.com/v1",
        transport=httpx.MockTransport(always_503),
        max_retries=2,
        retry_backoff_seconds=0,
    )
    with pytest.raises(SourcingProviderError, match="HTTP 503"):
        await failing.search(SourcingQuery(brand="源氏木语"))

    secret = "generic-secret-key-very-private"
    leaked = {"count": 0}

    def exploding(request: httpx.Request) -> httpx.Response:
        leaked["count"] += 1
        raise httpx.ConnectError(f"connection failed api_key={secret} Authorization: Bearer {secret}")

    broken = HttpSearchConnector(
        url="https://search.example.com/v1",
        api_key=secret,
        transport=httpx.MockTransport(exploding),
        max_retries=1,
        retry_backoff_seconds=0,
    )
    with pytest.raises(SourcingProviderError) as excinfo:
        await broken.search(SourcingQuery(brand="源氏木语"))
    message = str(excinfo.value)
    assert secret not in message
    assert "***" in message
    assert leaked["count"] == 2
    assert secret not in repr(broken)

    unauthorized_calls = {"count": 0}

    def unauthorized(request: httpx.Request) -> httpx.Response:
        unauthorized_calls["count"] += 1
        return httpx.Response(401, json={"error": "invalid key"})

    bad_key = HttpSearchConnector(
        url="https://google.serper.dev/search",
        api_key="serper-invalid-key-123",
        transport=httpx.MockTransport(unauthorized),
        max_retries=3,
        retry_backoff_seconds=0,
    )
    with pytest.raises(SourcingProviderError, match="HTTP 401"):
        await bad_key.search(SourcingQuery(brand="源氏木语"))
    assert unauthorized_calls["count"] == 1  # 401 is not retried

    with pytest.raises(SourcingConfigError):
        HttpSearchConnector(url="ftp://example.com/search")
    with pytest.raises(SourcingConfigError):
        HttpSearchConnector(url="https://user:pass@example.com/search")
    with pytest.raises(SourcingConfigError):
        HttpSearchConnector(url="https://google.serper.dev/search", adapter="serper")
    with pytest.raises(SourcingConfigError):
        HttpSearchConnector(url="https://api.tavily.com/search", adapter="tavily")
    # A key-looking string is accepted at construction; it is redacted if echoed in errors.
    with_key = HttpSearchConnector(url="https://api.tavily.com/search", adapter="tavily", api_key="tvly-real-looking-key")
    assert "tvly-real-looking-key" not in repr(with_key)


def test_redact_secrets_and_provider_builder():
    text = redact_secrets(
        "GET https://x.example/search?api_key=abc123&q=sofa Authorization: Bearer tok_987654321 tvly-abcdef123456",
        ["another-secret"],
    )
    assert "abc123" not in text
    assert "tok_987654321" not in text
    assert "tvly-abcdef123456" not in text
    assert "api_key=***" in text

    assert build_search_connector({"sourcing_provider": "disabled"}) is None
    assert isinstance(build_search_connector({"sourcing_provider": "mock"}), MockSourcingConnector)
    # The main Settings object carries no sourcing provider; env/config decides that part.
    assert build_search_connector(Settings(agent_mode="mock")) is None
    with pytest.raises(SourcingConfigError, match="DESIGN_SOURCING_SEARCH_URL"):
        build_search_connector({"sourcing_provider": "http"})
    built = build_search_connector(
        {
            "sourcing_provider": "http",
            "sourcing_search_url": "https://api.tavily.com/search",
            "sourcing_api_key": "tvly-key-1234567890",
            "sourcing_search_adapter": "tavily",
        }
    )
    assert isinstance(built, HttpSearchConnector)
    assert built.resolved_adapter == "tavily"
    resolved = resolve_sourcing_settings({"sourcing_provider": "mock", "gaussian_provider_url": "https://g.example/v1"})
    assert resolved.sourcing_provider == "mock"
    assert resolved.gaussian_provider_url == "https://g.example/v1"
    assert DEFAULT_REQUEST_STORE_PATH.as_posix() == "data/runtime/sourcing_requests.json"


# ---------------------------------------------------------------------------
# Modelling requests
# ---------------------------------------------------------------------------


def test_modeling_request_without_provider_is_explicit_placeholder(tmp_path):
    settings = _settings(tmp_path)
    catalog = load_brand_catalog()
    candidate = catalog.by_id("seed_yeswood_h314r01")
    request = create_modeling_request(candidate, settings)
    assert request.candidate_id == "seed_yeswood_h314r01"
    assert request.status == "needs_provider"
    assert request.method == "parametric_placeholder"
    assert request.provider is None
    assert request.provider_configured is False
    assert request.submitted is False
    assert request.job_id is None
    assert "需厂商模型/摄影测量/3DGS 重建，当前未生成真实3D模型" in request.message
    assert "parametric_placeholder" in request.message
    assert request.authorization_status == "public_reference_only"
    assert any("授权" in note for note in request.notes)
    # Candidate metadata is not silently promoted to a real model.
    assert candidate.asset_status == "not_modeled"

    path = tmp_path / "sourcing_requests.json"
    assert path.exists()
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["requests"][0]["id"] == request.id
    assert payload["requests"][0]["status"] == "needs_provider"
    stored = ModelingRequestStore(path).list()
    assert [item.id for item in stored] == [request.id]


def test_modeling_request_vendor_gltf_validation_and_precedence(tmp_path):
    settings = _settings(tmp_path)
    candidate = load_brand_catalog().by_id("seed_kuka_jester_by700")

    valid = candidate.model_copy(update={"vendor_gltf_url": "https://vendor.example.com/models/jester.glb"})
    request = create_modeling_request(valid, settings)
    assert request.status == "queued"
    assert request.method == "vendor_gltf"
    assert request.provider == "vendor"
    assert request.provider_configured is True
    assert request.submitted is False
    assert "等待导入与校验" in request.message and "尚未导入" in request.message

    # glb_url alias with query string still resolves to a .gltf path.
    via_glb = candidate.model_copy(
        update={"glb_url": "https://cdn.vendor.example/model/scene.gltf?sign=abc", "vendor_gltf_url": None}
    )
    assert create_modeling_request(via_glb, settings, persist=False).method == "vendor_gltf"

    # Invalid / non-glTF vendor URLs are ignored, never reported as vendor models.
    for bad in ("javascript:alert(1)", "ftp://vendor.example.com/a.glb", "https://vendor.example.com/a.fbx"):
        invalid = candidate.model_copy(update={"vendor_gltf_url": bad})
        fallback = create_modeling_request(invalid, settings, persist=False)
        assert fallback.status == "needs_provider"
        assert fallback.method == "parametric_placeholder"
        assert any("已忽略" in note for note in fallback.notes)

    # Vendor model wins over a configured reconstruction provider.
    gaussian = _settings(tmp_path, gaussian_provider_url="https://gauss.example.com/recon")
    preferred = create_modeling_request(valid, gaussian, persist=False)
    assert preferred.method == "vendor_gltf" and preferred.status == "queued"


def test_modeling_request_with_gaussian_or_photogrammetry_configured(tmp_path):
    candidate = load_brand_catalog().by_id("seed_yeswood_h314r01")

    gaussian = _settings(
        tmp_path,
        gaussian_provider_url="https://gauss.example.com/recon",
        gaussian_provider_token="gauss-secret-token-xyz",
        gaussian_model="gauss-v2",
    )
    request = create_modeling_request(candidate, gaussian)
    assert request.status == "needs_provider"
    assert request.method == "3dgs"
    assert request.provider == "gaussian_provider"
    assert request.provider_configured is True
    assert request.submitted is False
    assert request.job_id is None
    assert "待提交" in request.message
    assert "尚未生成真实 3D 模型" in request.message
    assert "gauss-v2" in request.message
    serialized = request.model_dump_json()
    assert "gauss-secret-token-xyz" not in serialized
    assert "gauss-secret-token-xyz" not in (tmp_path / "sourcing_requests.json").read_text(encoding="utf-8")

    photo = _settings(
        tmp_path,
        photogrammetry_provider_url="https://photo.example.com/reconstruct",
        photogrammetry_model="recon-v1",
    )
    photo_request = create_modeling_request(candidate, photo, persist=False)
    assert photo_request.status == "needs_provider"
    assert photo_request.method == "photogrammetry"
    assert photo_request.provider == "photogrammetry_provider"
    assert photo_request.provider_configured is True
    assert photo_request.submitted is False
    assert "待提交" in photo_request.message

    both = _settings(
        tmp_path,
        gaussian_provider_url="https://gauss.example.com/recon",
        photogrammetry_provider_url="https://photo.example.com/reconstruct",
    )
    assert create_modeling_request(candidate, both, persist=False).method == "3dgs"

    invalid = _settings(tmp_path, gaussian_provider_url="not-a-url")
    fallback = create_modeling_request(candidate, invalid, persist=False)
    assert fallback.method == "parametric_placeholder"
    assert fallback.provider_configured is False
    assert any("DESIGN_GAUSSIAN_PROVIDER_URL" in note and "已忽略" in note for note in fallback.notes)

    # The main Settings object (which already owns gaussian_provider_url) also works.
    main_settings = Settings(agent_mode="mock", gaussian_provider_url="https://gauss.example.com/recon")
    from_main = create_modeling_request(candidate, main_settings, persist=False)
    assert from_main.method == "3dgs" and from_main.status == "needs_provider"

    # reference_3d_model_page candidates are still not real assets.
    y98 = load_brand_catalog().by_id("seed_yeswood_y98r01")
    y98_request = create_modeling_request(y98, _settings(tmp_path), persist=False)
    assert y98_request.method == "parametric_placeholder"
    assert any("reference_3d_model_page" in note for note in y98_request.notes)


def test_modeling_request_store_thread_safety_filters_and_corruption(tmp_path):
    settings = _settings(tmp_path)
    candidate = load_brand_catalog().by_id("seed_yeswood_h314r01")
    path = tmp_path / "sourcing_requests.json"
    store = ModelingRequestStore(path)
    assert store.list() == []

    def worker(index: int) -> str:
        local = candidate.model_copy(update={"id": f"seed_worker_{index % 4}"})
        return create_modeling_request(local, settings).id

    with ThreadPoolExecutor(max_workers=8) as pool:
        ids = list(pool.map(worker, range(32)))
    assert len(set(ids)) == 32
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert len(payload["requests"]) == 32
    assert payload["updated_at"]
    listed = store.list(limit=None)
    assert len(listed) == 32
    assert {item.id for item in listed} == set(ids)
    assert len(store.list(candidate_id="seed_worker_0")) == 8
    assert len(store.list(status="needs_provider")) == 32
    assert store.list(status="ready") == []
    newest = store.list(limit=5)
    assert len(newest) == 5
    assert store.get(ids[0]) is not None
    assert store.get("mr_missing") is None

    # persist=False must not write.
    before = len(store.list(limit=None))
    create_modeling_request(candidate, settings, persist=False)
    assert len(store.list(limit=None)) == before

    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(SourcingStoreError):
        ModelingRequestStore(corrupt).append(listed[0])
    assert corrupt.read_text(encoding="utf-8") == "{not valid json"


def test_modeling_request_state_machine_and_persistence(tmp_path):
    settings = _settings(tmp_path)
    catalog = load_brand_catalog()
    path = tmp_path / "sourcing_requests.json"
    store = ModelingRequestStore(path)
    assert MODELING_STATUS_TRANSITIONS["ready"] == ()
    assert MODELING_STATUS_TRANSITIONS["failed"] == ()

    candidate = catalog.by_id("seed_yeswood_h314r01")
    request = create_modeling_request(candidate, settings)
    assert request.status == "needs_provider" and request.submitted is False

    # needs_provider cannot jump straight to ready/queued, and unknown states are rejected.
    with pytest.raises(InvalidModelingTransitionError, match="needs_provider -> ready"):
        store.transition(request.id, "ready")
    with pytest.raises(InvalidModelingTransitionError):
        store.transition(request.id, "queued")
    with pytest.raises(InvalidModelingTransitionError, match="未知"):
        store.transition(request.id, "done")
    with pytest.raises(ModelingRequestNotFoundError):
        store.transition("mr_does_not_exist", "processing")
    # Failed transitions must not mutate the persisted record.
    assert store.get(request.id).status == "needs_provider"

    processing = transition_modeling_request(
        request.id,
        "processing",
        settings,
        job_id="job_gauss_0001",
        provider="gaussian_provider",
        message="已由重建 worker 提交 3DGS 任务 job_gauss_0001，处理中。",
    )
    assert processing.status == "processing"
    assert processing.submitted is True
    assert processing.job_id == "job_gauss_0001"
    assert processing.provider == "gaussian_provider"
    assert processing.created_at == request.created_at
    assert processing.updated_at and processing.updated_at >= request.created_at
    reloaded = store.get(request.id)
    assert reloaded is not None and reloaded.status == "processing" and reloaded.job_id == "job_gauss_0001"
    assert json.loads(path.read_text(encoding="utf-8"))["requests"][0]["status"] == "processing"

    # processing cannot go back to needs_provider/queued.
    with pytest.raises(InvalidModelingTransitionError, match="processing -> needs_provider"):
        store.transition(request.id, "needs_provider")
    with pytest.raises(InvalidModelingTransitionError, match="processing -> queued"):
        store.transition(request.id, "queued")

    ready = transition_modeling_request(
        request.id, "ready", settings, message="重建结果已校验并登记到资产库。"
    )
    assert ready.status == "ready" and ready.submitted is True
    assert ready.job_id == "job_gauss_0001"
    assert store.get(request.id).status == "ready"
    for terminal_target in ("processing", "failed", "needs_provider", "ready"):
        with pytest.raises(InvalidModelingTransitionError):
            store.transition(request.id, terminal_target)

    # needs_provider -> failed is allowed, and failed is terminal.
    second = create_modeling_request(catalog.by_id("seed_kuka_jester_by700"), settings)
    failed = transition_modeling_request(second.id, "failed", settings, message="provider 返回素材不足。")
    assert failed.status == "failed" and failed.submitted is False
    with pytest.raises(InvalidModelingTransitionError, match="failed -> processing"):
        store.transition(second.id, "processing")

    # vendor_gltf starts queued and may go queued -> processing -> ready.
    vendor_candidate = catalog.by_id("seed_kuka_jester_by700").model_copy(
        update={"vendor_gltf_url": "https://vendor.example.com/models/jester.glb"}
    )
    vendor_request = create_modeling_request(vendor_candidate, settings)
    assert vendor_request.status == "queued" and vendor_request.submitted is False
    vendor_processing = transition_modeling_request(vendor_request.id, "processing", settings)
    assert vendor_processing.status == "processing" and vendor_processing.submitted is True
    vendor_ready = transition_modeling_request(vendor_request.id, "ready", settings, message="glTF 已校验入库。")
    assert vendor_ready.status == "ready"
    statuses = {item.id: item.status for item in store.list(limit=None)}
    assert statuses == {request.id: "ready", second.id: "failed", vendor_request.id: "ready"}
    # Unknown request id on a separate store instance still reports not found.
    with pytest.raises(ModelingRequestNotFoundError):
        transition_modeling_request("mr_unknown", "failed", settings)


def test_modeling_request_create_validation():
    with pytest.raises(ValidationError):
        ModelingRequestCreate()
    with pytest.raises(ValidationError):
        ModelingRequestCreate(candidate_id="seed_yeswood_h314r01", candidate={"id": "x", "title": "x"})
    ok = ModelingRequestCreate(candidate={"id": "inline", "title": "用户提供的候选"})
    assert ok.candidate is not None and ok.candidate.id == "inline"


# ---------------------------------------------------------------------------
# Plugin
# ---------------------------------------------------------------------------


def test_plugin_manifest_registered():
    registry = build_registry()
    plugin = registry.get("brand-sourcing")
    assert plugin is not None
    manifest = plugin.manifest
    assert manifest.id == "brand-sourcing"
    assert manifest.name == "品牌选品与建模请求"
    assert Capability.BRAND_SOURCING in manifest.capabilities
    assert manifest.provider_required is False
    input_names = {item["name"] for item in manifest.config["inputs"]}
    assert {"brand", "category", "model_code", "keyword", "limit", "request_modeling"} <= input_names
    ids = {item.id for item in registry.manifests()}
    assert {"brand-sourcing", "product-to-model", "licensed-asset-provider"} <= ids


@pytest.mark.asyncio
async def test_plugin_run_local_search_summary_and_modeling_registration(tmp_path):
    registry = build_registry()
    settings = _settings(tmp_path)
    context = _context(tmp_path, settings)

    result = await registry.run(
        "brand-sourcing",
        PluginRunRequest(payload={"brand": "源氏木语", "category": "餐桌", "model_code": "H314R01"}),
        context,
    )
    assert result.status == PluginStatus.COMPLETED
    output = result.output
    assert output["total"] == 1
    assert output["candidates"][0]["id"] == "seed_yeswood_h314r01"
    assert output["candidates"][0]["dimensions_mm"] == {"width": 1604, "depth": 854, "height": 762}
    assert output["candidates"][0]["price_cny"] == 1045.0
    assert output["source_counts"] == {"seed_snapshot": 1, "external_unverified": 0, "other": 0}
    assert "找到 1 个候选" in output["summary"]
    assert "¥1045" in output["summary"]
    assert "1604×854×762 mm" in output["summary"]
    assert "未生成真实 3D 模型" in output["summary"]
    assert output["modeling_requested"] is False
    assert output["model_requests"] == []
    assert any("公开检索快照" in warning for warning in result.warnings)
    assert any("授权" in warning for warning in result.warnings)
    assert result.provider == "disabled"
    assert not (tmp_path / "sourcing_requests.json").exists()

    with_modeling = await registry.run(
        "brand-sourcing",
        PluginRunRequest(
            payload={
                "brand": "顾家",
                "category": "沙发",
                "limit": 2,
                "request_modeling": True,
            }
        ),
        context,
    )
    assert with_modeling.status == PluginStatus.COMPLETED
    assert with_modeling.output["total"] == 2
    assert with_modeling.output["modeling_requested"] is True
    requests = with_modeling.output["model_requests"]
    assert len(requests) == 2
    assert all(item["status"] == "needs_provider" for item in requests)
    assert all(item["method"] == "parametric_placeholder" for item in requests)
    assert all(item["submitted"] is False for item in requests)
    assert "仅登记，未生成真实 3D 模型" in with_modeling.output["summary"]
    stored = ModelingRequestStore(tmp_path / "sourcing_requests.json").list(limit=None)
    assert {item.id for item in stored} == {item["id"] for item in requests}


@pytest.mark.asyncio
async def test_plugin_input_validation_and_provider_paths(tmp_path, monkeypatch):
    registry = build_registry()
    context = _context(tmp_path, _settings(tmp_path))

    missing = await registry.run("brand-sourcing", PluginRunRequest(payload={}), context)
    assert missing.status == PluginStatus.NEEDS_INPUT
    assert missing.questions and missing.questions[0].id == "query"
    assert missing.output["total"] == 0

    invalid_limit = await registry.run(
        "brand-sourcing", PluginRunRequest(payload={"brand": "源氏木语", "limit": 0}), context
    )
    assert invalid_limit.status == PluginStatus.FAILED
    assert invalid_limit.output["errors"][0]["loc"] == "limit"

    invalid_extra = await registry.run(
        "brand-sourcing",
        PluginRunRequest(payload={"brand": "源氏木语", "unsupported_field": "x"}),
        context,
    )
    assert invalid_extra.status == PluginStatus.FAILED
    assert any(item["loc"] == "unsupported_field" for item in invalid_extra.output["errors"])

    negative_budget = await registry.run(
        "brand-sourcing",
        PluginRunRequest(payload={"brand": "源氏木语", "budget_max_cny": -5}),
        context,
    )
    assert negative_budget.status == PluginStatus.FAILED

    no_hit = await registry.run(
        "brand-sourcing", PluginRunRequest(payload={"brand": "不存在品牌", "category": "沙发"}), context
    )
    assert no_hit.status == PluginStatus.COMPLETED
    assert no_hit.output["total"] == 0
    assert "未找到匹配的候选商品" in no_hit.output["summary"]

    # provider=mock is clearly labelled as non-real data.
    mock_context = _context(tmp_path, _settings(tmp_path, sourcing_provider="mock"))
    mocked = await registry.run(
        "brand-sourcing",
        PluginRunRequest(payload={"brand": "源氏木语", "category": "餐桌", "model_code": "H314R01"}),
        mock_context,
    )
    assert mocked.status == PluginStatus.COMPLETED
    assert mocked.output["total"] == 2
    assert mocked.output["source_counts"]["external_unverified"] == 1
    assert any("Mock" in warning for warning in mocked.warnings)
    mock_items = [c for c in mocked.output["candidates"] if c["source_platform"] == "mock"]
    assert len(mock_items) == 1 and mock_items[0]["confidence"] == 0.05
    assert any("非真实" in note or "Mock 测试数据" in note for note in mock_items[0]["notes"])

    # provider=http without a URL fails loudly (503 upstream; FAILED in plugin), never silently fabricates.
    http_context = _context(
        tmp_path,
        _settings(tmp_path, sourcing_provider="http", sourcing_search_url=None),
    )
    failed = await registry.run(
        "brand-sourcing", PluginRunRequest(payload={"brand": "源氏木语"}), http_context
    )
    assert failed.status == PluginStatus.FAILED
    assert "DESIGN_SOURCING_SEARCH_URL" in failed.output["error"]
    assert failed.output["total"] == 0

    # An external provider failure is surfaced, not replaced with guessed data.
    error_context = _context(tmp_path, _settings(tmp_path))
    from residential_design.sourcing import SourcingProviderError as ProviderError

    async def _run_with_error() -> Any:
        original = registry.get("brand-sourcing")
        assert original is not None
        return await original.run(
            PluginRunRequest(payload={"brand": "源氏木语", "category": "餐桌"}),
            _context(tmp_path, _settings(tmp_path, sourcing_provider="disabled")),
        )

    # Directly exercise the plugin's provider-error branch with a patched connector builder.
    import residential_design.plugins.builtin.brand_sourcing as plugin_module

    def failing_search(*args: Any, **kwargs: Any) -> Any:
        raise ProviderError("外部搜索服务返回 HTTP 503。")

    monkeypatch.setattr(plugin_module, "search_candidates", failing_search)
    errored = await registry.run(
        "brand-sourcing",
        PluginRunRequest(payload={"brand": "源氏木语", "category": "餐桌"}),
        error_context,
    )
    assert errored.status == PluginStatus.FAILED
    assert errored.output["message"] == "外部搜索连接器调用失败。"
    assert errored.output["total"] == 0
    assert "503" in errored.output["error"]
    await _run_with_error()


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sourcing_api_routes_end_to_end(tmp_path, monkeypatch):
    store_path = tmp_path / "api_sourcing_requests.json"
    monkeypatch.setenv("DESIGN_SOURCING_PROVIDER", "disabled")
    monkeypatch.setenv("DESIGN_SOURCING_REQUEST_STORE_PATH", str(store_path))
    monkeypatch.delenv("DESIGN_GAUSSIAN_PROVIDER_URL", raising=False)
    monkeypatch.delenv("DESIGN_PHOTOGRAMMETRY_PROVIDER_URL", raising=False)
    monkeypatch.delenv("DESIGN_SOURCING_SEARCH_URL", raising=False)
    monkeypatch.delenv("DESIGN_SOURCING_API_KEY", raising=False)
    monkeypatch.delenv("DESIGN_SOURCING_SEARCH_API_KEY", raising=False)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        catalog = await client.get("/v1/sourcing/catalog")
        assert catalog.status_code == 200
        body = catalog.json()
        assert body["snapshot_date"] == "2026-12-22"
        assert "公开检索快照" in body["notice"]
        items = {item["id"]: item for item in body["items"]}
        assert items["seed_yeswood_h314r01"]["dimensions_mm"] == {"width": 1604, "depth": 854, "height": 762}
        assert items["seed_yeswood_h314r01"]["authorization_status"] == "public_reference_only"
        assert items["seed_yeswood_h314r01"]["price_cny"] == 1045.0
        assert items["seed_yeswood_h314r01"]["price_type"] == "internal_purchase_price"
        assert len(items["seed_yeswood_h314r01"]["evidence_hash"]) == 64
        assert len(items) >= 6

        plugins = await client.get("/v1/plugins")
        assert plugins.status_code == 200
        plugin_ids = {item["id"] for item in plugins.json()}
        assert "brand-sourcing" in plugin_ids
        brand_manifest = next(item for item in plugins.json() if item["id"] == "brand-sourcing")
        assert "brand_sourcing" in brand_manifest["capabilities"]

        search = await client.post(
            "/v1/sourcing/search",
            json={"brand": "源氏木语", "category": "餐桌", "model_code": "H314R01"},
        )
        assert search.status_code == 200, search.text
        candidates = search.json()
        assert [item["id"] for item in candidates] == ["seed_yeswood_h314r01"]
        assert candidates[0]["dimensions_mm"]["width"] == 1604
        assert candidates[0]["price_cny"] == 1045.0
        assert candidates[0]["price_type"] == "internal_purchase_price"

        kuka = await client.post("/v1/sourcing/search", json={"brand": "顾家", "category": "沙发"})
        assert kuka.status_code == 200
        assert kuka.json()[0]["model_code"] == "BY.700"

        flooring = await client.post("/v1/sourcing/search", json={"category": "地板", "brand": "圣象"})
        assert flooring.status_code == 200
        assert len(flooring.json()) == 4
        assert all(item["dimensions_mm"] is None for item in flooring.json())

        bad_empty = await client.post("/v1/sourcing/search", json={})
        assert bad_empty.status_code == 400
        bad_limit = await client.post("/v1/sourcing/search", json={"brand": "源氏木语", "limit": 0})
        assert bad_limit.status_code == 400
        bad_type = await client.post("/v1/sourcing/search", json={"brand": 123})
        assert bad_type.status_code == 400

        created = await client.post("/v1/sourcing/model-requests", json={"candidate_id": "seed_yeswood_h314r01"})
        assert created.status_code == 200, created.text
        request_body = created.json()
        assert request_body["id"].startswith("mr_")
        assert request_body["candidate_id"] == "seed_yeswood_h314r01"
        assert request_body["status"] == "needs_provider"
        assert request_body["method"] == "parametric_placeholder"
        assert request_body["provider"] is None
        assert request_body["submitted"] is False
        assert "当前未生成真实3D模型" in request_body["message"]
        assert store_path.exists()

        listed = await client.get("/v1/sourcing/model-requests")
        assert listed.status_code == 200
        assert [item["id"] for item in listed.json()] == [request_body["id"]]
        filtered = await client.get(
            "/v1/sourcing/model-requests", params={"candidate_id": "seed_yeswood_h314r01", "status": "needs_provider"}
        )
        assert len(filtered.json()) == 1
        assert (await client.get("/v1/sourcing/model-requests", params={"candidate_id": "nope"})).json() == []

        missing = await client.post("/v1/sourcing/model-requests", json={"candidate_id": "seed_missing"})
        assert missing.status_code == 404
        both = await client.post(
            "/v1/sourcing/model-requests",
            json={"candidate_id": "seed_yeswood_h314r01", "candidate": {"id": "inline", "title": "inline"}},
        )
        assert both.status_code == 400
        neither = await client.post("/v1/sourcing/model-requests", json={})
        assert neither.status_code == 400

        inline = await client.post(
            "/v1/sourcing/model-requests",
            json={
                "candidate": {
                    "id": "inline_vendor_model",
                    "title": "用户提供的厂商模型候选",
                    "brand": "示例品牌",
                    "vendor_gltf_url": "https://vendor.example.com/models/demo.glb",
                }
            },
        )
        assert inline.status_code == 200, inline.text
        assert inline.json()["method"] == "vendor_gltf"
        assert inline.json()["status"] == "queued"
        assert inline.json()["provider"] == "vendor"

        # Gaussian provider configured via env -> registered as pending 3DGS, not generated.
        monkeypatch.setenv("DESIGN_GAUSSIAN_PROVIDER_URL", "https://gauss.example.com/recon")
        monkeypatch.setenv("DESIGN_GAUSSIAN_PROVIDER_TOKEN", "gauss-super-secret-token-xyz")
        gauss = await client.post("/v1/sourcing/model-requests", json={"candidate_id": "seed_kuka_jester_by700"})
        assert gauss.status_code == 200, gauss.text
        assert gauss.json()["status"] == "needs_provider"
        assert gauss.json()["method"] == "3dgs"
        assert gauss.json()["provider"] == "gaussian_provider"
        assert gauss.json()["submitted"] is False
        assert "gauss-super-secret-token-xyz" not in gauss.text
        assert "gauss-super-secret-token-xyz" not in store_path.read_text(encoding="utf-8")
        all_requests = (await client.get("/v1/sourcing/model-requests")).json()
        assert len(all_requests) == 3
        assert all_requests[0]["id"] == gauss.json()["id"]

        # provider=http without URL -> 503 configuration error, no secret echoed.
        monkeypatch.setenv("DESIGN_SOURCING_PROVIDER", "http")
        unconfigured = await client.post("/v1/sourcing/search", json={"brand": "源氏木语"})
        assert unconfigured.status_code == 503
        assert "DESIGN_SOURCING_SEARCH_URL" in unconfigured.json()["detail"]

        # Corrupt runtime store -> 503 on read and write, original bytes preserved.
        store_path.write_text("corrupted!", encoding="utf-8")
        broken_read = await client.get("/v1/sourcing/model-requests")
        assert broken_read.status_code == 503
        broken_write = await client.post("/v1/sourcing/model-requests", json={"candidate_id": "seed_yeswood_h314r01"})
        assert broken_write.status_code == 503
        assert store_path.read_text(encoding="utf-8") == "corrupted!"


@pytest.mark.asyncio
async def test_sourcing_api_invalid_config_returns_503(tmp_path, monkeypatch):
    monkeypatch.setenv("DESIGN_SOURCING_PROVIDER", "not-a-provider")
    monkeypatch.setenv("DESIGN_SOURCING_REQUEST_STORE_PATH", str(tmp_path / "requests.json"))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/v1/sourcing/catalog")
        assert response.status_code == 503
        assert "Sourcing 配置无效" in response.json()["detail"]
        search = await client.post("/v1/sourcing/search", json={"brand": "源氏木语"})
        assert search.status_code == 503
