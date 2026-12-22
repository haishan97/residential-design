# 品牌驱动选品（Brand Sourcing）与 3D 建模请求登记

> 版本：v0.4.0 · 快照日期：2026-12-22 · 状态：默认离线（seed + mock 测试），外部搜索与 3D 重建 provider 均为可选、默认关闭。

## 1. 能力边界（先看这一节）

**已实现**

- 内置 21 条真实商品的公开检索快照目录（`src/residential_design/data/brand_catalog.json`），覆盖餐桌、沙发、床、茶几、衣柜、地板，品牌含源氏木语、源氏木语×维莎、顾家家居、慕思、林氏木业、圣象、大自然家居、德尔地板。
- 按 `brand / category / model_code / keyword / budget_max_cny / platforms / limit` 在本地 seed 中做结构化 + 关键词模糊匹配、预算与平台过滤、排序。
- 可选外部搜索连接器 `HttpSearchConnector`：可配置 GET/POST，适配 Serper / Tavily / SearXNG / generic JSON 形态；只读取搜索 API 返回的标题、链接、摘要、价格，不直接访问淘宝、京东、酷家乐或品牌官网页面。
- 从搜索结果摘要中**确定性抽取**价格、尺寸（mm/cm/m）、材质、颜色、型号；抽取不到一律 `null`，不猜测。
- 内置插件 `brand-sourcing`（`GET /v1/plugins` 可列出；`POST /v1/plugins/brand-sourcing/run` 可执行），返回结构化候选与中文摘要，可选为候选登记建模请求。
- 4 个 API：目录只读、候选搜索、建模请求创建/登记、建模请求列表。
- 建模请求持久化到 runtime JSON（默认 `data/runtime/sourcing_requests.json`，可由 `DESIGN_SOURCING_REQUEST_STORE_PATH` 配置），进程内线程安全 + 原子替换写；带显式状态机。

**明确未做 / 不会做**

- **不会生成真实 3D 模型。** 未配置厂商 glTF/GLB、3DGS 或摄影测量能力时，只登记 `status=needs_provider, method=parametric_placeholder` 的待建模请求，`message` 明确写“需厂商模型/摄影测量/3DGS 重建，当前未生成真实3D模型”。`parametric_placeholder` 只是“可按公开尺寸参数生成占位外观”的待建模标记，不等于真实商品模型，更不写入资产库。
- 即使配置了 `DESIGN_GAUSSIAN_PROVIDER_URL` / `DESIGN_PHOTOGRAMMETRY_PROVIDER_URL`，当前也只登记“待提交”（`status=needs_provider, provider_configured=true, submitted=false, job_id=null`），不会声称已提交任务或已生成模型。
- **没有真实调用过淘宝、京东、Serper、Tavily、SearXNG 或任何第三方搜索 API。** 默认 `DESIGN_SOURCING_PROVIDER=disabled`；`mock` 是带 `[MOCK]` / `mock` 标记的离线测试数据；`http` 适配层仅用 `httpx.MockTransport` 做过协议级单测，未用真实 API key 实测。淘宝/京东页面有反爬与登录限制，后端不直接依赖或抓取它们。
- **没有浏览器 worker。** 预留了 `SearchConnector` 协议（`async search(query) -> list[ProductCandidate]`），未来可接默认关闭的真实浏览器 worker 或官方开放平台 API。
- **没有抓取酷家乐私有 3D 模型文件。** 品牌模型库页面仅作为 `asset_status=reference_3d_model_page` 的参考来源登记；它们不是已授权、已入库的资产。
- 不把公开商品页上的图片、模型、商标视为可复用素材；`image_urls` 当前 seed 均为空数组。

## 2. 模块与入口

| 位置 | 作用 |
| --- | --- |
| `src/residential_design/sourcing.py` | 模型、目录加载、抽取规则、连接器、合并排序、建模请求创建/状态机/存储 |
| `src/residential_design/data/brand_catalog.json` | seed 目录（公开检索快照，schema_version 1.0） |
| `src/residential_design/plugins/builtin/brand_sourcing.py` | 内置插件 `brand-sourcing` |
| `src/residential_design/plugins/base.py` | 新增 `Capability.BRAND_SOURCING = "brand_sourcing"` |
| `src/residential_design/plugins/builtin/__init__.py` | 注册 `BrandSourcingPlugin` |
| `src/residential_design/api.py` | 仅新增 `/v1/sourcing/*` 路由、依赖与 Sourcing 路径专用 400 校验处理；未改既有路由逻辑 |
| `tests/test_brand_sourcing.py` | 28 个离线单测/集成测试（不联网） |
| `docs/sourcing/brand-sourcing.md` | 本文档 |

## 3. 数据模型

### 3.1 `SourcingQuery`

```json
{
  "brand": "源氏木语",
  "category": "餐桌",
  "model_code": "H314R01",
  "room": "餐厅",
  "style": "现代",
  "keyword": "岩板",
  "budget_max_cny": 5000,
  "platforms": ["official"],
  "limit": 10
}
```

- 至少提供 `brand / category / model_code / keyword` 之一；`room/style` 是软提示，只进入外部搜索文本，不做硬过滤。
- `limit` 1–50（默认 10）；`budget_max_cny` 必须 > 0。
- `platforms` 接受 `taobao/tmall/jd/official/kujiale/pchouse` 或中文别名（淘宝/京东/天猫/官网/酷家乐/太平洋家居网）。
- 预算过滤：候选有已知单件价格且超过上限才排除；**价格未知的候选保留**（不会把未知当 0 元或低价）。
- 平台过滤：按 `source_platform` 匹配；`official` 匹配 `*_official` 与 `*_mall`（品牌官网/官方商城）。

### 3.2 `ProductCandidate`

| 字段 | 说明 |
| --- | --- |
| `id` | seed 为 `seed_*`；外部抽取为 `ext_<sha1(url|title)[:12]>` |
| `brand`, `title`, `model_code`, `sku`, `category` | 品牌/标题/型号/SKU/品类。品类规范值：`dining_table` `coffee_table` `sofa` `wardrobe` `bed` `flooring` |
| `price_cny`, `price_type`, `price_unit`, `currency` | `price_type` 区分价格性质：`internal_purchase_price`（内购价）、`snapshot_price`（检索摘要价，可能活动价）、`search_snippet_price`（外部摘要抽取）、`null`（无价格） |
| `stock_status` | `unknown`（默认）、`in_stock_snapshot`（仅摘要明确写库存充足时）；库存会变 |
| `dimensions_mm` | 家具外形 `{width, depth, height}`（mm），单轴可 `null`；无尺寸或地板（板材规格不是家具三围）时为 `null` |
| `specifications` | 品类特定结构化规格：地板含 `spec_mm/length_mm/width_mm/thickness_mm/wood_species/surface_process/construction/series/environmental_grade/...`；餐桌多规格在 `variants`；床的宽×长规格在 `可选规格_mm` |
| `material`, `color`, `style`, `room` | 材质/颜色/风格/房间；未知为 `null` |
| `source_platform`, `source_url`, `image_urls` | 来源平台、来源 URL、图片 URL（seed 为空） |
| `retrieved_at` | 快照日期或抽取时间（seed 为 `2026-12-22`；外部为 UTC ISO 时间戳） |
| `confidence` | 0–1 快照置信度，见 §5 评分口径；外部自动抽取上限 0.50，Mock 0.05 |
| `verification_status` | 本次 URL 复核状态：`page_parameters_confirmed` / `page_title_confirmed` / `page_reachable_dynamic_content` / `page_reachable_token_not_in_html` / `page_reachable_list_not_in_static_html` / `redirected_unverified` / `source_unreachable_cert_expired` / `source_unreachable_timeout` / `external_unverified` |
| `evidence_snippet` | 公开检索摘要留档文本（外部候选为搜索 API 返回的 snippet，最长 4000 字符） |
| `evidence_hash` | 对 `source_url + title + dimensions_mm + evidence_snippet` 的 SHA-256（十六进制 64 位），见下 |
| `authorization_status` | seed：`public_reference_only`；外部/用户提供：`user_authorization_required`；不表示已获授权 |
| `provenance` | seed：`public_search_snapshot`；外部：`external_search_unverified`；用户内联：`user_supplied` |
| `asset_status` | `not_modeled`（默认）或 `reference_3d_model_page`（仅表示有品牌模型库参考页面，未抓取模型文件） |
| `vendor_gltf_url`, `glb_url` | 可选厂商模型地址；seed 全部为 `null` |
| `notes` | 人类可读说明：价格性质、缺失字段、来源限制、授权提醒等 |

**`evidence_hash` 规范**：将 `source_url.strip()`、`title.strip()`、`json.dumps(dimensions.model_dump() or None, sort_keys=True, separators=(",", ":"))`、`snippet.strip()` 四段用 `\n` 连接后做 UTF-8 SHA-256。它是快照留档的防篡改校验，不是数字签名，也不证明商家页面当前仍显示这些值。`compute_evidence_hash()` 可复算；单测逐条校验 seed 哈希。

### 3.3 `ModelingRequest`

```json
{
  "id": "mr_0123456789ab",
  "candidate_id": "seed_yeswood_h314r01",
  "status": "needs_provider",
  "method": "parametric_placeholder",
  "provider": null,
  "created_at": "2026-12-22T01:00:00Z",
  "updated_at": "2026-12-22T01:00:00Z",
  "message": "需厂商模型/摄影测量/3DGS 重建，当前未生成真实3D模型；仅登记待建模请求。parametric_placeholder 仅表示可按公开尺寸生成占位外观，不代表真实商品模型。",
  "submitted": false,
  "job_id": null,
  "provider_configured": false,
  "candidate_title": "源氏木语 H314R01 岩板餐桌（南洋金檀木-胡桃色/岩板纯黑）",
  "candidate_brand": "源氏木语",
  "candidate_model_code": "H314R01",
  "source_url": "https://mall.yeswood.com/item/H314R01",
  "authorization_status": "public_reference_only",
  "asset_status": "not_modeled",
  "notes": ["商品图/3D 模型版权归品牌方或原作者，建模、入库与展示前需取得商家或用户授权。"]
}
```

- `status`：`queued | needs_provider | processing | ready | failed`
- `method`：`vendor_gltf | photogrammetry | 3dgs | parametric_placeholder`
- `provider`：`vendor | gaussian_provider | photogrammetry_provider | null`
- 请求中不保存任何 provider token / API key；测试断言响应与落盘文件均不含 token。

## 4. API 契约

所有请求/响应均为 JSON。`/v1/sourcing/*` 的 schema 校验失败返回 **400**（其他既有路由仍保持 FastAPI 默认 422，不受影响）。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/v1/sourcing/catalog` | 只读返回 `BrandCatalog`（seed 快照；不触发外部刷新）。目录不可读/配置错误 → 503 |
| POST | `/v1/sourcing/search` | 请求体 `SourcingQuery` → `list[ProductCandidate]`。本地 seed + 可选外部连接器；外部搜索失败 → 503（不返回猜测数据） |
| POST | `/v1/sourcing/model-requests` | 请求体 `{"candidate_id": "..."}` 或 `{"candidate": {ProductCandidate}}`（二选一）→ `ModelingRequest`。未知 `candidate_id` → 404；两者都给/都不给/字段无效 → 400；存储不可写 → 503 |
| GET | `/v1/sourcing/model-requests` | 返回 `list[ModelingRequest]`，默认最新在前；查询参数 `candidate_id`、`status`、`limit`（1–500，默认 100）。存储损坏 → 503 |

**说明**

- `candidate_id` 只能引用 seed 目录中的候选。外部搜索结果未被服务端缓存，若要为外部候选登记建模请求，请把该候选对象原样作为 `candidate` 内联提交。
- 写操作（POST）与既有 API 一致：若部署时设置了 `DESIGN_API_TOKEN`，中间件会要求 `Authorization: Bearer <token>`。
- 响应中不会出现搜索 API key、provider token；错误信息经 `redact_secrets()` 脱敏。

示例：

```bash
curl -s http://127.0.0.1:8000/v1/sourcing/catalog

curl -s -X POST http://127.0.0.1:8000/v1/sourcing/search \
  -H "Content-Type: application/json" \
  -d '{"brand":"源氏木语","category":"餐桌","model_code":"H314R01"}'

curl -s -X POST http://127.0.0.1:8000/v1/sourcing/model-requests \
  -H "Content-Type: application/json" \
  -d '{"candidate_id":"seed_yeswood_h314r01"}'

curl -s "http://127.0.0.1:8000/v1/sourcing/model-requests?candidate_id=seed_yeswood_h314r01&limit=20"
```

## 5. 置信度与排序口径

`confidence` 是“公开快照字段完整度 + 来源可核验程度”的保守评分，**不是**实时页面核验概率，也不代表可直接商用。

| 区间 | 含义 |
| --- | --- |
| 0.80–0.85 | 品牌官网/官方商城页面，本次复核 HTTP 200 且型号/规格/木种/工艺等参数在页面确认；或官方页面参数完整 |
| 0.65–0.78 | 官方页面/官方商城，但页面为脚本动态渲染只能核对标题、或关键字段缺失、或需单位换算（如 1.78 m→1780 mm） |
| 0.55–0.65 | 第三方产品库、品牌模型库参考页，或官方页面仅标题可确认 / 复核时不可达（证书过期、重定向、超时） |
| 0.30–0.50 | 外部搜索摘要自动抽取（`external_search_unverified`）；Mock 固定 0.05 |

- seed 快照最高 0.84（圣象/大自然/德尔官网参数逐项核对），不再使用 0.92 这类无依据高分。
- 外部搜索候选：基础 0.30；有价格 +0.05；三维尺寸完整 +0.05；抽到型号 +0.03；上限 0.50；Mock 固定 0.05。
- 排序键（降序）：① 型号精确匹配（2）/ 型号部分匹配或标题含型号（1）；② 品牌匹配（精确 2 / 包含 1）；③ `confidence`；④ 完整度（价格 1.0 + 每个已知尺寸轴 0.5 + 材质 0.25 + 颜色 0.25 + 图片 0.25 + 来源 URL 0.25 + 型号 0.25）；⑤ `id` 字典序升序保证稳定。
- 合并：本地 seed 在前，外部结果在后；按规则去重并补齐缺失字段（不覆盖已有更高可信值）。外部重复项不会把 seed 的 `provenance` 或价格改掉。

**去重规则（`_same_product`）**

1. 同一 `id`；或
2. 同品牌（规范化后）且同型号（去除非字母数字、忽略大小写）；或
3. 规范化 URL 相同（去 `www.`、去 `utm_*`/`spm`/`scm` 等跟踪参数、query 排序、去 fragment），且两者的型号不冲突（至少一方缺型号，或型号相同）；或
4. 规范化标题相同（≥8 字符）且型号不冲突。

> 关键点：同一官网列表页承载多个不同型号（如圣象工程页含 WEQ9955Y-CD / WHQ8164L-CD / EAL5074L-CD，酷家乐源氏木语品牌库含 S0173 / Y17H01 / Y56E01）时，因型号不同**不会**被 URL 去重误合并。该规则由单测覆盖。

## 6. 外部搜索连接器

### 6.1 配置（环境变量 / `.env`，前缀 `DESIGN_`）

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `DESIGN_SOURCING_PROVIDER` | `disabled` | `disabled` 仅本地 seed；`mock` 离线占位（明确标记非真实）；`http` 启用外部搜索连接器 |
| `DESIGN_SOURCING_SEARCH_URL` | 空 | `http` 模式必填，必须是 http(s) URL，不允许内嵌用户名/密码 |
| `DESIGN_SOURCING_API_KEY` | 空 | 搜索 API key（`SecretStr`）；也兼容读取 `DESIGN_SOURCING_SEARCH_API_KEY`。Serper/Tavily 适配器必填 |
| `DESIGN_SOURCING_SEARCH_ADAPTER` | `auto` | `auto | serper | tavily | searxng | generic`；`auto` 按主机名/路径识别（serper → serper，tavily → tavily，searx → searxng，其余 generic） |
| `DESIGN_SOURCING_SEARCH_METHOD` | `auto` | `auto | GET | POST`；`auto` 时 Serper/Tavily 用 POST，SearXNG/generic 用 GET |
| `DESIGN_SOURCING_SEARCH_MODEL` | 空 | 可选，随请求体发送的模型名（仅对支持的端点有意义） |
| `DESIGN_SOURCING_TIMEOUT_SECONDS` | `10.0` | 请求超时（0–120 秒） |
| `DESIGN_SOURCING_MAX_RETRIES` | `1` | 对 429/500/502/503/504 与超时/传输错误的重试次数（0–5）；401/403 等不重试 |
| `DESIGN_SOURCING_RETRY_BACKOFF_SECONDS` | `0.25` | 指数退避基数（`base * 2**attempt`） |
| `DESIGN_SOURCING_REQUEST_STORE_PATH` | `data/runtime/sourcing_requests.json` | 建模请求 runtime JSON 路径 |
| `DESIGN_SOURCING_CATALOG_PATH` | 空（用包内 seed） | 可选覆盖目录路径（运维/测试） |
| `DESIGN_GAUSSIAN_PROVIDER_URL` | 空 | 已配置时 `create_modeling_request` 登记 `method=3dgs, provider=gaussian_provider` 待提交 |
| `DESIGN_GAUSSIAN_PROVIDER_TOKEN` | 空 | 只用于将来提交任务，当前不发送、不落盘、不回显 |
| `DESIGN_GAUSSIAN_MODEL` | 空 | 可选模型名，仅写入 message 说明 |
| `DESIGN_PHOTOGRAMMETRY_PROVIDER_URL` | 空 | 未配置 gaussian 时，登记 `method=photogrammetry, provider=photogrammetry_provider` 待提交 |
| `DESIGN_PHOTOGRAMMETRY_PROVIDER_TOKEN` | 空 | 同上，不发送、不落盘 |
| `DESIGN_PHOTOGRAMMETRY_MODEL` | 空 | 可选模型名 |

> `Settings`（`config.py`）已有 `gaussian_provider_url` / `gaussian_provider_token` 字段；`resolve_sourcing_settings()` 同时接受 `SourcingSettings`、主 `Settings`、dict 或 `None`。Sourcing 专属的 `sourcing_*` 字段从环境变量读取，主 `Settings` 不需要改动。

### 6.1.1 如何开通真实联网搜索

仓库不附带任何搜索 API Key，默认只使用本地 21 条公开快照。启用联网搜索任选一种：

**Serper（Google 搜索结果 API，推荐）**

1. 打开 <https://serper.dev>，用邮箱或 GitHub 注册；新账号有免费额度。
2. 登录后在 Dashboard 的 API Key 页面复制 Key。
3. 写入本地 `.env`（不要提交到 Git）：

```dotenv
DESIGN_SOURCING_PROVIDER=http
DESIGN_SOURCING_SEARCH_ADAPTER=serper
DESIGN_SOURCING_SEARCH_URL=https://google.serper.dev/search
DESIGN_SOURCING_API_KEY=你的Key
```

4. 重启服务后调用 `POST /v1/sourcing/search`，候选结果会带真实来源链接与搜索提供方标记。

**Tavily（面向 AI 应用的搜索 API）**

1. 打开 <https://tavily.com> 注册，在控制台复制 `tvly-...` Key。
2. 写入本地 `.env`：

```dotenv
DESIGN_SOURCING_PROVIDER=http
DESIGN_SOURCING_SEARCH_ADAPTER=tavily
DESIGN_SOURCING_SEARCH_URL=https://api.tavily.com/search
DESIGN_SOURCING_API_KEY=tvly-你的Key
```

**SearXNG（自建或公开实例，通常无需 Key）**

- 部署 SearXNG 并开启 JSON 输出；`.env` 设 `DESIGN_SOURCING_SEARCH_ADAPTER=searxng`、`DESIGN_SOURCING_SEARCH_URL=https://你的实例/search`，`DESIGN_SOURCING_API_KEY` 可留空。

说明：连接器只读取搜索 API 返回的标题、链接、摘要与价格，不直接抓取淘宝、京东或品牌官网页面；索引范围与调用频率受各服务条款约束。未配置 Key 时保持 `DESIGN_SOURCING_PROVIDER=disabled`，本地快照与建模请求登记仍可正常使用。

### 6.2 请求/响应形态（按各服务公开文档的常见 JSON 形态实现，未实测）

| 适配器 | 方法（auto） | 鉴权 | 请求 | 解析结果键 |
| --- | --- | --- | --- | --- |
| Serper | POST | `X-API-KEY: <key>` | `{"q": "...", "num": N, "gl": "cn", "hl": "zh-cn"}`（可选 `model`） | `organic[]`：`title/link/snippet/source/price/imageUrl` |
| Tavily | POST | `Authorization: Bearer <key>` | `{"query": "...", "max_results": N, "search_depth": "basic", "include_answer": false, "include_raw_content": false}` | `results[]`：`title/url/content` |
| SearXNG | GET | 可选 `Authorization: Bearer` | query：`q, format=json, language=zh-CN` | `results[]`：`title/url/content/engine` |
| generic | GET 或 POST（可配） | 可选 `Authorization: Bearer` | GET：`q, limit`；POST JSON：`q, query, limit`（可选 `model`） | 顶层数组，或 `organic/results/items/data/value` 列表 |

- 查询文本由 `brand + model_code + category + keyword + style + room` 去重拼接。
- 返回条目统一转为 `RawSearchHit(title, link, snippet, source, price, image_url)`；非 http(s) 链接（如 `javascript:`）直接丢弃；无结果列表的未知响应形态抛 `SourcingProviderError`。
- **脱敏**：API key 只放请求头，不放 URL；`repr(connector)` 不显示 key；错误信息经 `redact_secrets()` 去掉显式 key 值、`api_key=...`/`Authorization: ...` 片段和 `tvly-...`/`sk-...` 形态 token。单测用 `httpx.MockTransport` 模拟 503 重试、401 不重试、连接异常回显 key 被替换为 `***`。
- **未实测声明**：以上协议按常见 JSON 形态实现并用 MockTransport 做单元测试；没有使用真实 Serper/Tavily/SearXNG key 做过线上联调。首次接入真实 key 时建议先用一个低 `limit` 查询观察返回结构，再按需在 `parse_search_payload` 增加字段映射。

### 6.3 淘宝 / 京东 / 品牌官网 / 家居公司官网搜索策略

1. **不直接抓取受限页面。** 淘宝、天猫、京东商品页有反爬、登录、验证码与地域重定向；后端不依赖它们，也不尝试绕过。
2. **通过可配置搜索 API 获取公开索引摘要。** 搜索 query 使用“品牌 + 型号 + 品类/关键词”，例如 `源氏木语 H314R01 餐桌`；结果按 `platforms` 过滤到 `taobao/tmall/jd/*_official` 等来源。平台过滤是结果后置过滤，不在搜索请求里拼 `site:`。
3. **品牌官网 / 家居公司官网。** 公开产品参数页适合核对型号、规格、木种、表面工艺、系列与环保等级（如圣象工程产品页、大自然产品页、德尔产品详情页）。这些页面的产品图/3D 模型/贴图仍需品牌授权。
4. **酷家乐等品牌模型库。** 仅作为“存在品牌 3D 模型渠道”的参考来源登记（`asset_status=reference_3d_model_page`），不抓取私有模型文件；建模请求不会把它当现成模型。
5. **外部搜索结果只是线索。** `provenance=external_search_unverified`、`authorization_status=user_authorization_required`、`confidence≤0.50`，需人工打开来源页复核。价格、库存、尺寸以商家实时页面为准。
6. **未来扩展。** `SearchConnector` 协议可接默认关闭的真实浏览器 worker（仅访问公开页面、遵守 robots/条款、不登录受限账号）或官方开放平台 API（需平台资质与 key）。

## 7. 商品字段抽取规则（外部摘要）

所有抽取函数都是确定性的；**抽不到就是 `None`，不猜、不补默认值**。

| 字段 | 规则 |
| --- | --- |
| 价格 `price_cny` | 依次匹配：带标签价格（到手价/内购价/活动价/售价/现价/本站价/券后价/价格/报价 + 可选 `¥￥` + 数字）；`¥/￥` 前缀数字；`RMB/CNY` 前缀；数字 + `元/块`。支持千分位逗号与小数；值必须 0 < price < 1e9，`¥0` 视为无价格。若搜索 API 条目直接给出 `price/price_cny/offer_price` 数值或价格串则优先使用。外部抽取的 `price_type="search_snippet_price"`。 |
| 尺寸 `dimensions_mm` | 三数模式 `A×B×C`（分隔符 `× x X * ✕`，可带单位 mm/cm/m/毫米/厘米/米）；单位可跟在各数后，或只出现一次作为整组默认单位（如 `1604×854×762mm`、`1.78×1.01×0.94m`）。也支持带标签 `宽/深/高`、`width/depth/height`（或独立 W/D/H）。换算：1 m=1000 mm，1 cm=10 mm，1 mm=1 mm，四舍五入到整数 mm。**整组完全没有单位 → `None`**（`1604×854×762` 不猜 mm 还是 cm；`79"×40"×35"` 英寸不猜）。`910×125×12/0.6mm` 这类带斜杠写法不会被误读。 |
| 地板规格 | 若标题/摘要被识别为 `flooring`，三数数字不填入 `dimensions_mm`，而是存入 `specifications.plank_spec_mm`（板材长×宽×厚），`dimensions_mm=null`。 |
| 材质 `material` | 关键词最早出现优先（同位置取最长）：实木多层/多层实木复合/实木复合/纯实木/实木/岩板/真皮/仿皮/科技布/布艺/棉麻/山毛榉/白蜡木/胡桃木/樱桃木/水曲柳/橡胶木/橡木/栎木/松木/颗粒板/密度板/玻璃/金属等。只返回一个最相关关键词，可能不完整。 |
| 颜色 `color` | 关键词最早出现优先：米白/奶白/灰蓝/梨白/胡桃色/原木色/纯黑/白/黑/灰/燕麦/焦糖等。 |
| 型号 `model_code` | 若查询提供 `model_code`，仅当其在标题/摘要中逐字出现（忽略大小写）时返回查询值；否则用正则匹配大写字母开头、含数字、长度 4–24 的编码形态（如 `H314R01`、`F09853`、`BY.700`、`SFR06` 类；`3D` 等不匹配）。不猜测、不改写。 |
| 品牌 `brand` | 内置品牌别名表（源氏木语/源氏木语×维莎/顾家家居/慕思/林氏木业/圣象/大自然家居/德尔地板）；若查询品牌在文本中出现则归一为规范名，否则匹配已知别名；都不中则 `None`（未知品牌查询逐字出现在文本时保留查询值）。 |
| 品类 `category` | 关键词别名：餐桌/饭桌→`dining_table`；茶几/咖啡桌/茶台→`coffee_table`；沙发/三人位/三人座→`sofa`；衣柜/衣橱→`wardrobe`；实木床/双人床/床架/大床/床→`bed`；木地板/地板→`flooring`。识别不到为 `None`。 |
| 来源平台 `source_platform` | 按链接主机名：taobao.com→taobao，tmall.com→tmall，jd.com→jd，yeswood.com→yeswood_mall，kukahome.com(.hk)→kuka_official，kujiale.com→kujiale，pchouse.com.cn→pchouse，powerdekor.com.cn→powerdekor_official，nature-cn.cn→nature_official，der.com.cn→der_official，其他为去 `www.` 的主机名；`example.invalid` 标记为 `mock`。 |
| 授权/溯源 | 外部候选固定 `authorization_status="user_authorization_required"`、`provenance="external_search_unverified"`、`asset_status="not_modeled"`、`verification_status="external_unverified"`、`stock_status="unknown"`。 |

## 8. 授权与合规边界

- seed 全部条目：`authorization_status="public_reference_only"`、`provenance="public_search_snapshot"`、`retrieved_at="2026-12-22"`。这是**公开检索快照**，不是授权素材，也不是实时报价/库存承诺。
- `public_reference_only` 只表示“该信息来自公开可检索页面，可用于内部选品参考与后续联系品牌方”。它**不**授予以下权利：复制/商用商品图、使用品牌 3D 模型或贴图、抓取酷家乐私有模型文件、批量转载页面内容、以品牌名义宣传。
- 商品图、3D 模型、贴图、商标版权归品牌方或原作者。要建模、入库、展示、渲染效果图或商业发布，需取得**商家或用户授权**；厂商 glTF/GLB 也需核对许可范围与授权链。
- 外部搜索结果默认 `user_authorization_required`；它们只作检索线索，不直接进入资产库或方案渲染。
- 不自动抓取淘宝、京东、酷家乐私有模型等受限/登录页面；不使用绕过验证码、登录或反爬的手段。
- API key、provider token 使用 `SecretStr`/环境变量，不写入目录、请求 JSON、日志或响应；错误信息脱敏。
- `evidence_hash` 是快照留档的完整性校验（防误改），不是法律证据或签名；`confidence` 是工程排序分，不是合规结论。

## 9. 建模流水线

### 9.1 决策顺序（`create_modeling_request(candidate, settings)`）

1. **厂商模型优先**：若 `vendor_gltf_url` 或 `glb_url` 是有效的 http(s) 且路径以 `.gltf`/`.glb` 结尾 → `status="queued"`, `method="vendor_gltf"`, `provider="vendor"`, `provider_configured=true`, `submitted=false`。message 明确“已登记厂商 glTF/GLB 模型地址，等待导入与校验；当前尚未导入资产库，也未生成真实 3D 模型”。无效地址（`javascript:`、`ftp://`、`.fbx` 等）被忽略并在 `notes` 说明，然后继续向下判断。
2. **3DGS**：未登记厂商模型但配置了有效的 `DESIGN_GAUSSIAN_PROVIDER_URL` → `status="needs_provider"`, `method="3dgs"`, `provider="gaussian_provider"`, `provider_configured=true`, `submitted=false`, `job_id=null`。message 说明“请求已登记待提交，当前未实际提交任务，尚未生成真实 3D 模型”。
3. **摄影测量**：未配置 gaussian 但配置了有效的 `DESIGN_PHOTOGRAMMETRY_PROVIDER_URL` → `status="needs_provider"`, `method="photogrammetry"`, `provider="photogrammetry_provider"`，同样仅登记待提交。
4. **否则待建模**：`status="needs_provider"`, `method="parametric_placeholder"`, `provider=null`, `provider_configured=false`, `submitted=false`。message：“需厂商模型/摄影测量/3DGS 重建，当前未生成真实3D模型；仅登记待建模请求。parametric_placeholder 仅表示可按公开尺寸生成占位外观，不代表真实商品模型。”

> 若 `asset_status="reference_3d_model_page"`（酷家乐等参考页），`notes` 会额外说明“仅存在品牌模型库参考页面；未抓取私有模型文件，不能直接入库”，仍按上述规则登记待建模，不会假装已有模型。

### 9.2 状态机

```
queued         ──▶ processing ──▶ ready
   │                   │
   ├──────────────▶ ready (导入校验通过后可直接 ready)
   └──▶ failed ◀───────┘
needs_provider ──▶ processing ──▶ ready
   │                   │
   └──▶ failed ◀───────┘
ready / failed 为终态
```

| 当前状态 | 允许迁移到 |
| --- | --- |
| `queued` | `processing`, `ready`, `failed` |
| `needs_provider` | `processing`, `failed` |
| `processing` | `ready`, `failed` |
| `ready` | 无（终态） |
| `failed` | 无（终态） |

- 迁移由 `ModelingRequestStore.transition(request_id, new_status, ...)` 或便捷函数 `transition_modeling_request(request_id, new_status, settings, ...)` 执行；`processing` 默认置 `submitted=true`，可记录 `job_id`/`provider`/`message`，`updated_at` 刷新。
- 非法迁移抛 `InvalidModelingTransitionError`；请求不存在抛 `ModelingRequestNotFoundError`；均不会改动已落盘记录。未知状态值同样拒绝。
- **只有真正提交/完成任务的 worker 才应调用 `processing`/`ready`**；登记阶段永远停留在 `queued` 或 `needs_provider`。当前没有真实 worker，所以不会出现自动 `processing`/`ready`。
- 单测覆盖：`needs_provider→ready/queued` 拒绝、`needs_provider→processing→ready`、`processing→needs_provider/queued` 拒绝、终态不可再迁移、`needs_provider→failed`、`queued→processing→ready`、未知 id、失败迁移不写盘、每步重读落盘 JSON 验证。

### 9.3 持久化

- 默认 `data/runtime/sourcing_requests.json`（`data/runtime/` 已在 `.gitignore`，不提交运行数据）；`DESIGN_SOURCING_REQUEST_STORE_PATH` 可改；测试全部使用 `tmp_path`。
- 文件结构：`{"schema_version":"1.0","updated_at":"...Z","requests":[ModelingRequest,...]}`。
- 写策略：按解析后的绝对路径维护 `threading.Lock`（进程内线程安全）；每次追加/迁移都在锁内读最新文件 → 修改 → 写同目录临时文件 → `flush + fsync` → `os.replace` 原子替换。8 线程 × 4 次并发写入测试得到 32 条唯一记录。
- 损坏文件（非法 JSON、缺 `requests` 列表、无效记录）抛 `SourcingStoreError`，API 返回 503，**不覆盖原文件**（单测验证原字节保持不变）。
- 限制：锁是进程内的，不提供跨进程文件锁；多 worker 部署时应改为 SQLite/外部存储或单写进程。

## 10. 内置插件契约 `brand-sourcing`

`GET /v1/plugins` 返回的 manifest：

```json
{
  "id": "brand-sourcing",
  "name": "品牌选品与建模请求",
  "version": "0.1.0",
  "capabilities": ["brand_sourcing"],
  "provider_required": false,
  "license": "Project-Internal-1.0"
}
```

调用：`POST /v1/plugins/brand-sourcing/run`，请求体 `{"payload": {...}}`。

**输入**（`extra="forbid"`，未知字段校验失败）：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `brand` | string | 条件 | 品牌，如 源氏木语 / 顾家 / 慕思 / 圣象 |
| `category` | string | 条件 | 餐桌/沙发/茶几/床/衣柜/地板 或规范值 |
| `model_code` | string | 条件 | 型号，如 H314R01 / BY.700 / SFR06 |
| `keyword` | string | 条件 | 自由关键词，空格分词后全部命中（品牌/材质/颜色/规格等） |
| `room`, `style` | string | 否 | 软提示，只进外部搜索文本 |
| `budget_max_cny` | number>0 | 否 | 预算上限；已知单价超限过滤，价格未知保留 |
| `platforms` | string[] | 否 | 平台过滤 |
| `limit` | integer 1–50 | 否 | 默认 10 |
| `request_modeling` | boolean | 否 | 默认 `false`；为 `true` 时对返回的每个候选调用 `create_modeling_request` 并持久化 |

`brand/category/model_code/keyword` 至少一项。

**状态与输出**

- 缺少全部选品条件 → `status="needs_input"`，带一个 `query` 文本问题，不执行搜索。
- 输入校验失败（如 `limit=0`、负预算、未知字段）→ `status="failed"`，`output.errors=[{loc,msg,type}]`，不执行搜索/不写盘。
- 搜索成功（含 0 结果）→ `status="completed"`，`output` 字段：
  - `query`：规范化查询
  - `candidates`：`ProductCandidate` 列表
  - `total`
  - `source_counts`：`{seed_snapshot, external_unverified, other}`
  - `summary`：中文摘要（含前 3 个候选的品牌/标题/价格/尺寸/来源标记；明确“未生成真实 3D 模型”或“已登记 N 条建模请求（仅登记，未生成真实 3D 模型）”）
  - `modeling_requested`、`model_requests`
- 外部搜索失败 / 配置错误 / 存储失败 → `status="failed"`，`output.message` 与 `output.error` 说明原因，`candidates` 为空或不完整时明确标注，不用猜测数据补位。
- `warnings` 始终提醒：seed 为 2026-12-22 公开检索快照、外部结果未核验、商品图/模型需授权；`request_modeling=true` 时提醒仅登记未生成真实模型；出现 Mock 数据时明确警告非真实商品。

## 11. 接入内置语义智能体 / 后续 tool-calling

当前版本内置语义智能体（`agents.py`）尚未改动；插件与 API 已按“可被工具调用”的形态准备好：

1. **工具声明**：从 `BrandSourcingPlugin.manifest.config.inputs` 生成 function/tool 的 JSON Schema；描述中强调“仅返回公开参考候选；需要建模时只登记请求，不生成真实模型”。
2. **意图映射**：用户在对话中说“我要源氏木语的岩板餐桌，型号 H314R01”时，语义智能体抽取 `{"brand":"源氏木语","category":"餐桌","model_code":"H314R01"}`；只说“顾家沙发”时 `{"brand":"顾家","category":"沙发"}`；只说型号时 `{"model_code":"BY.700"}`。抽取不确定时保留 `keyword` 原文，不臆造型号。
3. **执行**：调用 `POST /v1/plugins/brand-sourcing/run`（或进程内 `registry.run("brand-sourcing", ...)`）；候选返回后由智能体用自然语言复述：价格性质（内购价/摘要价）、缺失字段（pending/null）、来源链接、`confidence`、授权状态与快照日期。
4. **确认后再登记建模**：用户明确选择某个候选后，再调用 `POST /v1/sourcing/model-requests`（seed 用 `candidate_id`，外部候选用内联 `candidate`）；返回的 `status/method/message` 原样告知用户。`parametric_placeholder` 必须描述为“待建模登记，尚未生成真实模型”。
5. **权限与安全**：工具调用层不暴露 API key；外部搜索由服务端配置决定；对受限页面不做浏览器自动登录或抓取。
6. **后续**：在 `agents.py` 增加 sourcing tool schema、参数校验与多轮澄清（例如“预算多少？要哪个品类？”）；或由外部发布的语义智能体通过 HTTP 调用上述 API。

## 12. Seed 商品清单（2026-12-22 公开检索快照）

> 所有条目 `authorization_status=public_reference_only`、`provenance=public_search_snapshot`、`retrieved_at=2026-12-22`；价格/库存/促销会变，以官方页面为准。URL 复核为 2026-12-22 开发期顺序轻量 HTTP GET（非浏览器），结果逐条列在“复核/备注”。完整字段与 `evidence_hash` 见 `brand_catalog.json`。

### 12.1 家具（13 条）

| id | 品牌 / 型号 | 品类 | 关键公开参数 | 价格（性质） | 来源 URL | confidence / 复核 |
| --- | --- | --- | --- | --- | --- | --- |
| `seed_yeswood_h314r01` | 源氏木语 H314R01 | 餐桌 | 岩板餐桌（南洋金檀木-胡桃色/岩板纯黑）；总宽160×深85.4×高76.2 cm；规格 1604×854×762 mm | ¥1045（`internal_purchase_price` 内购价，非公开零售参考价） | [mall.yeswood.com/item/H314R01](https://mall.yeswood.com/item/H314R01) | 0.78；HTTP 200 但页面脚本渲染、静态正文为空，字段来自公开检索摘要 |
| `seed_yeswood_viza_sofa2880` | 源氏木语×维莎（无型号） | 沙发 | 布艺沙发 2.88米大三人位，布艺梨白，2880×980×950 mm | ¥11324（`snapshot_price` 检索摘要价，可能活动价） | [淘宝商品页（公开检索给出的分享/列表链接）](https://www.taobao.com/list/item/bGppNzBvcnppUklCZlBmNWFtYlBwQT09.htm) | 0.60；HTTP 200 但重定向到 world.taobao.com 通用页，未确认具体商品页与 SKU；后端不抓取 |
| `seed_kuka_jester_by700` | 顾家家居 Jester BY.700 | 沙发 | 三人座，79"×40"×35"（约 2006.6×1016×889 mm，目录取整 2007×1016×889 mm），仿皮布，灰蓝/奶白 | null | [kukahome.com.hk 产品页](https://www.kukahome.com.hk/mobile/en/products/product_details.html?pcd=1&mid=270) | 0.70；复核时官网 HTTPS 证书过期，未读取页面，字段来自公开检索摘要 |
| `seed_derucci_jd_100302269421` | 慕思（无型号；京东商品 ID 100302269421） | 沙发 | 钢琴键豆腐块真皮沙发，米白色，三人位 2.72 m（宽约 2720 mm）；深度/高度 pending=null | null（摘要未公开） | [item.m.jd.com/product/100302269421.html](https://item.m.jd.com/product/100302269421.html) | 0.70；HTTP 200，页面标题与商品 ID 已确认；价格/深高未在可读内容获取 |
| `seed_linshi_f09853` | 林氏木业 F09853 | 沙发 | 布艺沙发，现代风格 L 型，1700×950×830 mm | null | [太平洋家居网产品页](https://m.pchouse.com.cn/product/item/217154.html) | 0.55；HTTP 200，标题/型号确认；第三方页面，尺寸待官方复核 |
| `seed_yeswood_y98r01` | 源氏木语 Y98R01 | 餐桌 | 丹麦系列，山毛榉；1100×700×750 mm 与 1300×750×750 mm 两规格（顶层记前者，`specifications.variants` 记全） | null | [酷家乐品牌模型页 3FO4KL5SAHCD](https://m.kujiale.com/pub/site/model/brandmodel/3FO4KL5SAHCD) | 0.66；HTTP 200，标题确认；`asset_status=reference_3d_model_page`，仅参考来源不抓模型 |
| `seed_kuka_by166` | 顾家家居 BY.166 | 沙发 | 布艺；尺寸/价格未获取 | null | [酷家乐模型页 3FO4FT724418](https://www.kujiale.com/model/3FO4FT724418) | 0.50；HTTP 200 但为通用模型库壳页，静态 HTML 未含 BY.166/布艺/顾家，型号仅来自检索摘要；`reference_3d_model_page` |
| `seed_kuka_8113_nl5157_1` | 顾家-8113 NL5157-1 | 沙发（双人沙发） | 1.78×1.01×0.94 m → 1780×1010×940 mm，灰色现代 | null | [酷家乐模型页 3FO4LRCAWYHV](https://www.kujiale.com/model/3FO4LRCAWYHV) | 0.65；HTTP 200，标题确认双人沙发/型号，页面含 1.78/灰色/现代；`reference_3d_model_page` |
| `seed_yeswood_s0173` | 源氏木语 S0173 | 沙发 | 麦迪真皮沙发；尺寸/价格未获取 | null | [源氏木语酷家乐品牌模型库列表](https://www.kujiale.com/decoproduct/model?query=源氏木语&brandid=3FO4K4VT64CO) | 0.50；HTTP 200、标题确认品牌模型库，但静态 HTML 未含型号 token，清单来自检索摘要；`reference_3d_model_page` |
| `seed_yeswood_y17h01` | 源氏木语 Y17H01 | 沙发 | 沙发；材质/尺寸/价格未获取 | null | 同上品牌模型库列表页 | 0.48；同 S0173 复核情况；`reference_3d_model_page` |
| `seed_yeswood_y56e01` | 源氏木语 Y56E01 | 衣柜 | 衣柜；材质/尺寸/价格未获取 | null | 同上品牌模型库列表页 | 0.48；同 S0173 复核情况；`reference_3d_model_page` |
| `seed_yeswood_y342b09` | 源氏木语 Y342B09 | 床 | 实木床（水曲柳原木色 高铺大板床）；宽×长规格 1350/1800 mm × 1900/2000 mm（非外形宽深高，`dimensions_mm=null`）；摘要称库存充足 | ¥1254.00（`internal_purchase_price` 内购商城“本站价”；是否起价未明确） | [mall.yeswood.com/item/Y342B09](https://mall.yeswood.com/item/Y342B09) | 0.68；HTTP 200 动态页，来自公开检索摘要；材质仅记“实木”（标题含橡木、SKU 含水曲柳原木色） |
| `seed_yeswood_y92j04` | 源氏木语 Y92J04 | 茶几 | 实木茶几（新中式圆形小茶台）；尺寸/具体木种/颜色未获取 | ¥758.00（`internal_purchase_price` 内购商城“本站价”） | [mall.yeswood.com/item/Y92J04](https://mall.yeswood.com/item/Y92J04) | 0.66；HTTP 200 动态页，来自公开检索摘要 |

### 12.2 地板品牌（8 条；板材规格不是家具外形尺寸）

> 地板条目的 `dimensions_mm` 一律 `null`；规格 `length_mm × width_mm × thickness_mm`、木种、表面工艺、系列、环保等级等存 `specifications`。这些是公开产品参数参考，**实际贴图/3D 模型需品牌授权**。

| id | 品牌 / 型号 | 品类/系列 | 公开规格与参数 | 来源 URL | confidence / 复核 |
| --- | --- | --- | --- | --- | --- |
| `seed_powerdekor_weq9955y_cd` | 圣象 WEQ9955Y-CD | 多层实木复合地板 | 910×125×12/0.6 mm；表面木种 白蜡木；表面工艺 拉丝套色；环保等级 E0 | [圣象工程产品 pn7](https://www.powerdekor.com.cn/107/pn7/) | 0.84；HTTP 200，页面逐项确认 |
| `seed_powerdekor_whq8164l_cd` | 圣象 WHQ8164L-CD（圣象定制） | 多层实木复合地板 | 499×288×15/1.2 mm；表面木种 栎木（枫丹白露）；表面工艺 拉丝套色；环保等级 E0 | [圣象工程产品 pn7](https://www.powerdekor.com.cn/107/pn7/) | 0.82；HTTP 200，页面逐项确认 |
| `seed_powerdekor_eal5074l_cd` | 圣象 EAL5074L-CD | 地板（页面段落未给系列/木种） | 1223×195×15 mm；表面工艺 木纹面；耐磨二级；环保等级 E0；木种/材质 null（不猜测） | [圣象工程产品 pn7](https://www.powerdekor.com.cn/107/pn7/) | 0.80；HTTP 200，页面确认型号/规格/工艺/耐磨/环保 |
| `seed_powerdekor_wfq9668l_cd` | 圣象 WFQ9668L-CD | 多层实木复合地板 | 1210×165×15/0.6 mm；表皮木种 栎木；表面工艺 拉丝套色；环保等级 E0 | [圣象工程产品 pn6](https://powerdekor.com.cn/107/pn6) | 0.82；HTTP 200，页面逐项确认 |
| `seed_nature_3739` | 大自然家居 温馨（无型号编码） | 实木地板 / 手作系列 | 910×153×18 mm；栎木（白橡）；铺装方式 工字拼；独特工艺 平面；适用地暖 是 | [nature-cn.cn/productview/3739.html](https://www.nature-cn.cn/productview/3739.html) | 0.84；HTTP 200，页面逐项确认（复核时证书校验异常，仅只读核对） |
| `seed_nature_4608` | 大自然家居 原装进口 橡木-本色（无型号编码） | 地板 | 摘要仅品名“原装进口 橡木-本色”；规格/系列/型号/价格未获取=null | [nature.nature-cn.cn/cp/info_12.aspx?itemid=4608](https://nature.nature-cn.cn/cp/info_12.aspx?itemid=4608) | 0.58；复核时连接超时，信息仅来自公开检索摘要，需人工复核 |
| `seed_der_zhenjing3` | 德尔地板 臻境3号（无型号编码） | 纯实木系列 | 910×124×18 mm；面层树种 栎木；表面工艺 手刮、拉丝；系列 臻境3号 | [der.com.cn/index.php/product/detail/272.html](https://der.com.cn/index.php/product/detail/272.html) | 0.84；HTTP 200，页面逐项确认 |
| `seed_der_sfr06` | 德尔地板 阿维尼翁之曲 SFR06 | 地热实木系列 | 900×116×18 mm；面层树种 栎木；表面工艺 手刮 | [der.com.cn/index.php/product/detail/180.html](https://der.com.cn/index.php/product/detail/180.html) | 0.84；HTTP 200，页面逐项确认 |

### 12.3 来源与 SKU 核验说明

- **已确认型号/参数**：圣象 WEQ9955Y-CD、WHQ8164L-CD、EAL5074L-CD、WFQ9668L-CD；大自然 温馨 手作系列；德尔 臻境3号、SFR06；酷家乐 NL5157-1；京东商品 ID 100302269421；太平洋家居网 F09853；酷家乐 Y98R01。
- **仅确认标题/品牌页**：源氏木语 H314R01、Y342B09、Y92J04 的官方内购商城 URL 返回 HTTP 200 但为脚本渲染，参数来自公开检索摘要；源氏木语酷家乐品牌模型库列表页 HTTP 200 但型号清单来自检索摘要。
- **未能在线确认**：淘宝沙发分享链接重定向到 `world.taobao.com` 通用页（未确认具体商品/SKU）；顾家香港官网证书过期；大自然 itemid=4608 超时；酷家乐 BY.166 页面静态 HTML 未含标识。这些条目的 `confidence` 已下调并在 `notes` 标注，不能当作已核验的 SKU 主数据使用。
- 目录中未提供型号编码的条目 `model_code=null`（如慕思京东商品、大自然 温馨、德尔 臻境3号等），未编造 SKU；地板系列名与产品编号严格按官网写法记录（如“WHQ8164L-CD（圣象定制）”“温馨”）。

## 13. 测试与验证

- `tests/test_brand_sourcing.py`：**28 passed**（离线；外部 HTTP 仅用 `httpx.MockTransport`，不发起真实网络请求）。
- 覆盖：seed 快照真实性/授权状态/`evidence_hash` 复算/价格性质；本地 seed 搜索（H314R01 尺寸 1604×854×762、顾家 Jester BY.700、模糊关键词/预算/平台/无结果/limit）；外部 Mock 合并去重排序（含同 URL 不同型号不误合并、同型号去重、Mock 标记）；价格与尺寸正则（mm/cm/m、¥/元/RMB、无单位拒绝猜测）；材质/颜色/型号抽取；Serper/Tavily/SearXNG/generic 解析与 MockTransport 请求形态；重试/401 不重试/脱敏；建模请求无 provider 占位、厂商 glTF 校验与优先级、gaussian/摄影测量待提交、token 不落盘、状态机合法/非法迁移与每步持久化、32 并发线程安全写、损坏文件不覆盖；插件 manifest/NEEDS_INPUT/FAILED/COMPLETED/摘要/建模登记/Mock/配置错误/外部失败；API 四条路由 200/400/404/503、插件列表、内联候选、状态查询过滤、损坏存储 503、非法配置 503。
- `tests/test_plugins.py` 与 `tests/test_plugin_api.py` 的插件数量/能力集合断言已同步为 6（加入 `brand-sourcing` / `BRAND_SOURCING`），并随本任务串行运行。
- ruff 检查本任务改动文件全部通过。
- 开发期对 seed 来源 URL 做了顺序轻量 HTTP GET 核对（非浏览器、非后端抓取），结果已写入各条目 `verification_status` 与 `notes`；**没有**用真实 key 调用 Serper/Tavily/SearXNG，也没有真实提交过 3DGS/摄影测量任务。

## 14. 需要用户/运营提供什么

1. **搜索 API（可选，启用外部搜索时）**：`DESIGN_SOURCING_PROVIDER=http`、`DESIGN_SOURCING_SEARCH_URL`、`DESIGN_SOURCING_API_KEY`（Serper/Tavily 或自建 SearXNG/generic 网关），以及适配器/方法/模型名（如与默认不同）。首次接入建议低 `limit` 试跑并核对返回 JSON 形态。
2. **素材授权**：要展示/渲染商品图、使用品牌 3D 模型或贴图，需品牌方/商家授权；酷家乐模型库页面不是可直接复用的模型文件。厂商 glTF/GLB 需提供合法 URL/文件与许可说明。
3. **3D 重建 provider（要真实建模时）**：`DESIGN_GAUSSIAN_PROVIDER_URL`（3DGS）或 `DESIGN_PHOTOGRAMMETRY_PROVIDER_URL`（摄影测量）及对应 token/模型名，并提供真实商品的多视角照片/视频或厂商模型；还需要一个实际提交任务并回写状态的 worker（当前仅登记待提交）。
4. **SKU/参数复核**：对 `verification_status` 非 `page_parameters_confirmed` 的条目（尤其淘宝沙发链接、顾家香港官网、BY.166、大自然 4608、动态渲染的内购商城页）建议人工打开官方页面复核型号、尺寸、价格与库存。

## 15. 未来工作

- 真实浏览器 worker（默认关闭，仅公开页面、遵守站点条款）与官方开放平台 API 接入。
- 用真实搜索 key 对 Serper/Tavily/SearXNG 做线上 smoke test，按实际返回扩展 `parse_search_payload` 字段映射与分页。
- 图片 URL 抽取后的授权下载、视觉识别材质/颜色/尺寸（需用户授权，不绕过防盗链）。
- 厂商 glTF/GLB 导入校验流水线（格式、大小、贴图、许可、去重、资产库登记）与 3DGS/摄影测量真实提交/轮询/回写 worker。
- 建模请求存储升级为 SQLite/外部存储以支持多进程与审计历史；状态迁移事件流水。
- 语义智能体 tool-calling 集成、多轮澄清（品类/预算/风格）与前端选品工作台展示（价格性质、缺失字段、来源、授权标签）。
- 扩充 seed（更多品牌、床垫、柜类、灯具等）并建立定期快照更新与价格历史；所有更新保持 provenance/evidence_hash 可追溯。
