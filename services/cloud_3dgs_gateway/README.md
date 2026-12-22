# 云端 3DGS 重建 Provider 网关（技术部）

本目录实现 `handoff/技术部/云端3DGS重建服务对接规范.md`（ZX-TECH-3DGS-001）第 3 节冻结的项目侧契约，并把上游厂商的三段式异步任务适配成项目侧可消费的同步接口。

> **状态（2026-12-22）**：网关代码、通用厂商适配器、KIRI Engine 3DGS 试点适配器、部署模板与自动化测试已交付。**生产环境尚未部署，也没有采购任何厂商账号**；因此目前没有可交给项目组的公网地址与令牌。`mock` 后端只用于本地契约联调，返回一个合成三角面，不是真实重建，生产配置会拒绝它。

## 1. 关键兼容性结论

项目侧冻结的输入是 **3–8 张照片 + 120 s 同步返回 + GLB**。核对厂商公开文档后：

| 厂商 | 输入下限 | 3DGS / GLB | 同步性 | 结论 |
| --- | --- | --- | --- | --- |
| KIRI Engine 3DGS API | **20–300 张** JPG/PNG/TIF | `isMesh=1` 可另生成 mesh，文档列出 GLB/GLTF 等格式 | 异步任务，需轮询/回调 | 已实现试点适配器；**3–8 张无法调用** |
| Polycam Reconstruction API | `numKeyframes` **至少 20**，且 splat 模式要求 `session.zip` 内含 Polycam 格式 `frames.json`（相机位姿） | splat 产物为 `.splat`/`.ply`，GLB 是 mesh 导出，不是原生 splat | 异步任务，需确认/轮询 | 需要相机位姿与 Enterprise 开通，当前不适合直接接 |
| 通用三段式契约 | 可配置 | 要求厂商返回 `result.glb_url` | 异步提交 + 轮询 | 已实现 `generic` 适配器 |

因此：**在契约仍为 3–8 张、120 s 同步的前提下，真实厂商无法通过 T4/T5 生产验收**。本地测试通过只证明网关的鉴权、校验、加密、轮询、转存、签名下载和插件联调链路正确，不证明真实重建质量或时延。建议项目侧评审 v1.1：照片数量提高到 20–50 张（上限 300），改为异步任务 + 轮询/回调，或另行批准更长超时。

## 2. 目录

| 路径 | 作用 |
| --- | --- |
| `app.py` | FastAPI 应用、路由、错误信封、安全响应头、清理任务 |
| `service.py` | 同步编排：校验 → 规范化 → 加密暂存 → 提交厂商 → 轮询 → 下载校验 → 转存 → 返回 |
| `vendors.py` | `GenericHttpVendor`、`KiriVendor`、`MockVendor`、SSRF 安全的产物下载 |
| `images.py` | data URL 校验、像素/字节上限、EXIF 去除、长边 ≤ 2048 的 JPEG 规范化 |
| `glb.py` | GLB 2.0 容器校验、三角面预算、ZIP 内 GLB 提取 |
| `crypto.py` | AES-256-GCM 落盘加密；HKDF 派生签名密钥；HMAC-SHA256 签名 URL |
| `storage.py` | SQLite 元数据 + 加密文件存储、过期清理、按请求删除 |
| `auth.py` | Bearer Token 常量时间校验、租户限流、并发槽 |
| `config.py` | `GATEWAY_*` 环境变量与生产启动自检 |
| `deploy/` | Caddy TLS 反向代理示例、systemd 单元 |

## 3. 接口

### 3.1 `POST /v1/reconstructions`

请求头：`Authorization: Bearer <token>`、`Content-Type: application/json`。请求体与 ZX-TECH-3DGS-001 §3.1 一致。

成功 200：

```json
{
  "glb_url": "https://<gateway>/v1/artifacts/<id>/sofa_7f3a.glb?exp=<unix>&sig=<hmac>",
  "license": "User-Provided-1.0",
  "point_count": 250000,
  "confidence": 0.86,
  "attribution": "用户拍摄照片；云端 3DGS 重建（<厂商名>）",
  "commercial_use": false,
  "redistributable": false
}
```

- `glb_url` 为网关自己的对象地址，签名有效期默认 30 天；下载时重新校验签名、过期时间、租户归属与删除状态。
- `license` 默认 `User-Provided-1.0`，不接受厂商返回值覆盖；`commercial_use`/`redistributable` 默认 `false`，只有部署配置显式开启才为 `true`。
- `point_count` 缺失为 `0`；`confidence` 缺失为 `0.8`（契约默认值，不是网关实测置信度）；大于 1 且不超过 100 时按百分数除以 100。
- 响应头 `X-Request-ID` 为本次请求编号，也是删除接口的路径参数。

错误信封：`{"error":"code","message":"...","request_id":"..."}`，不回显令牌、base64、商品名或上游响应体。

| HTTP | 典型 `error` | 说明 |
| --- | --- | --- |
| 400 | `invalid_photos` / `invalid_dimensions` / `invalid_json` / `insufficient_photos` | 照片不足/非法、尺寸非法等 |
| 401 | `unauthorized` | 缺失/错误令牌 |
| 403 | `invalid_signature` | 下载签名无效或过期 |
| 413 | `payload_too_large` | 请求体超过上限 |
| 415 | `unsupported_media_type` | 非 JSON |
| 429 | `rate_limited` / `too_many_concurrent` | 带 `Retry-After` |
| 502 | `reconstruction_failed` / `artifact_out_of_spec` / `artifact_not_glb` / `invalid_artifact_url` | 厂商失败或产物不合格，不写产物 |
| 503 | `reconstruction_unavailable` | 厂商 429/5xx/超时重试耗尽，带 `Retry-After` |
| 504 | `reconstruction_timeout` | 总时限（默认 112 s，早于项目侧 120 s）内未完成 |

### 3.2 其他路由

| 方法与路径 | 鉴权 | 用途 |
| --- | --- | --- |
| `GET /health` | 无 | `{"status":"ok"}` |
| `GET /v1/artifacts/{id}/{filename}?exp=&sig=` | 签名 URL | 下载 GLB；`Content-Type: model/gltf-binary` |
| `DELETE /v1/reconstructions/{request_id}` | Bearer | 删除原始照片与产物并撤销下载（幂等）；跨租户返回 404 |
| `GET /internal/uploads/{id}/{index}?exp=&sig=` | 短期签名 URL | 厂商拉取已规范化的 JPEG；成功后立即失效 |

当前同步模式不依赖厂商回调，因此未启用回调验签路由；`generic` 适配器通过轮询获取结果。

## 4. 数据与安全实现

- **入站认证**：只接受 `Authorization: Bearer`，SHA-256 摘要常量时间比较；支持多租户令牌。日志只记录租户 id、请求 id、耗时、状态、照片数量、产物字节数与三角面数，不记录 base64、令牌、商品名、签名 URL。
- **请求限制**：默认请求体 48 MiB、3–8 张、单张解码 ≤ 12 MiB、合计解码 ≤ 32 MiB、单图像素 ≤ 4000 万。规范化去除 EXIF，长边压到 ≤ 2048 px，统一 JPEG 质量 88。
- **落盘加密**：原始照片与 GLB 均以 AES-256-GCM 加密后写入磁盘，AAD 绑定 `upload:<id>:<index>` 或 `artifact:<id>`；SQLite 只存元数据。密钥只从 `GATEWAY_ENCRYPTION_KEY` 读取，生产环境缺失或格式错误直接拒绝启动。
- **签名 URL**：HMAC-SHA256 覆盖 `kind + ident + exp`，签名密钥由主密钥经 HKDF-SHA256 派生；签名 URL 只对指定对象有效，不携带厂商密钥。
- **原始照片生命周期**：正常成功、厂商失败、超时都在 `finally` 中立即删除照片；进程崩溃遗留的加密照片由启动后及周期清理任务按 `GATEWAY_UPLOAD_RETENTION_SECONDS`（默认 7 天）清除。厂商侧副本由其保留策略决定，需合同约束。
- **产物生命周期**：默认 30 天，过期后定时清理；`DELETE` 立即删除文件并标记记录。删除只覆盖网关本地存储，不自动删除厂商侧任务/产物。
- **SSRF**：厂商返回的 `glb_url` 仅允许 `https`，解析后拒绝环回、私网、链路本地、保留、多播、未指定地址；重定向逐跳重新校验且最多 3 次；产物下载不转发厂商 API Key。
- **配额**：每租户滑动窗口限流 + 并发槽；全局厂商并发槽默认 2（对齐 Polycam 默认并发上限；KIRI 配额以合同为准）。限流为进程内实现，生产建议单 worker 或后续接 Redis。

## 5. 配置

完整模板见 [gateway.env.example](gateway.env.example)。关键项：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `GATEWAY_ENVIRONMENT` | `production` | `production` 时拒绝 mock 与占位域名 |
| `GATEWAY_PUBLIC_BASE_URL` | 占位 | 公网 HTTPS 源站，用于生成签名 URL |
| `GATEWAY_ENCRYPTION_KEY` | 无 | 必填，base64 编码的 32 字节；用 `keygen` 生成 |
| `GATEWAY_CLIENTS` | 无 | JSON 数组：`id`、`token` 或 `token_sha256`、`rate_limit_per_minute`、`max_concurrent` |
| `GATEWAY_VENDOR` | `generic` | `generic` / `kiri` / `mock`（仅测试） |
| `GATEWAY_VENDOR_BASE_URL` | 空 | 通用厂商根地址；KIRI 留空用官方地址 |
| `GATEWAY_VENDOR_API_KEY` | 无 | 厂商密钥，仅存于环境变量/密钥管理 |
| `GATEWAY_VENDOR_LICENSE` | `User-Provided-1.0` | 只允许四种许可；不得伪造 CC0/CC-BY |
| `GATEWAY_ALLOW_COMMERCIAL_USE` / `GATEWAY_ALLOW_REDISTRIBUTION` | `false` | 只有授权书明确允许才可开启 |
| `GATEWAY_REQUEST_DEADLINE_SECONDS` | `112` | 必须早于项目侧 120 s 超时 |
| `GATEWAY_ARTIFACT_TTL_SECONDS` | `2592000` | 产物与签名默认 30 天 |
| `GATEWAY_VENDOR_DOWNLOAD_MAX_BYTES` | `134217728` | 厂商 ZIP 下载上限（KIRI 场景） |

## 6. 运行

### 6.1 自检与启动

```powershell
.\.venv\Scripts\python.exe -m services.cloud_3dgs_gateway keygen
.\.venv\Scripts\python.exe -m services.cloud_3dgs_gateway check
.\.venv\Scripts\python.exe -m services.cloud_3dgs_gateway serve --host 127.0.0.1 --port 8080
```

`check` 只校验环境变量；`serve` 关闭 uvicorn access log、禁用 Swagger/OpenAPI 文档，避免签名 URL 进入访问日志。生产环境放在 Caddy/Nginx 后终止 TLS，只暴露 443。

### 6.2 容器

```powershell
cd services\cloud_3dgs_gateway
Copy-Item gateway.env.example .env
# 填写真实配置后：
docker compose up -d --build
```

`.env` 含密钥，仓库 `.gitignore` 已忽略该文件，`.dockerignore` 也阻止它进入镜像构建上下文；仍建议用密钥管理或 Docker secret 注入，且不要把它复制到其他目录。

### 6.3 测试

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_cloud_3dgs_gateway.py -q
```

测试覆盖：健康检查、401/400/413/415/429/502/503/504、GLB 校验、ZIP 提取、通用厂商重试与字段映射、SSRF 拒绝、KIRI multipart/状态轮询/ZIP 转存（模拟响应）、加密落盘、签名过期、删除与跨租户隔离、日志脱敏、与 `capture-to-asset` 插件的本地端到端联调。KIRI 适配器只经过模拟响应测试，**上线前必须用真实 API Key 做一次冒烟测试**。

## 7. 生产上线检查清单

1. 技术部与法务完成厂商选型、数据处理协议（不得将用户照片用于训练）、保留期与删除条款。
2. 采购/预算审批后创建厂商账号，取得 API Key，存入密钥管理。
3. 准备公网域名、TLS 证书与主机，填写真实 `GATEWAY_PUBLIC_BASE_URL`，启动 `generic` 或 `kiri` 模式。
4. 用真实照片做 20–30 组冒烟测试，记录 P50/P95、失败率、产物尺寸/朝向/枢轴偏差；把实测数据写回 SLA。
5. 项目侧按 v1.1 调整照片数量与异步模式后，执行 T1–T8 生产验收，再写入 `.env`。
6. 配置日志/指标采集、磁盘容量与证书到期告警；明确告警联系人。
