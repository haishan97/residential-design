# Residential Design运行手册

面向本机部署、内网演示和小规模上线。默认拓扑是单个 FastAPI 进程 + SQLite + 本地用户资产库；语义理解依赖外部语义智能体，3D 重建 provider 是可选外部依赖。

## 1. 运行前检查

- Windows 10/11、macOS 或 Linux；Python 3.11–3.14。
- 首次安装：

```powershell
.\scripts\bootstrap.ps1
```

- 检查环境：

```powershell
.\scripts\test.ps1          # ruff + pytest
.\scripts\start.ps1 -Mock   # 不调用模型，验证界面/API
```

- 打开 `http://127.0.0.1:8000/`（主工作台）和 `http://127.0.0.1:8000/plugins`（插件工作台）。
- 健康检查：`GET /health` 会实际查询 SQLite；数据库不可用时返回 503。

## 2. 配置

配置来源优先级：进程环境变量 > 项目 `.env` > 代码默认值。`.env` 不进入 Git，也不要写进发布包。

### 2.1 外接语义智能体（外部语义智能体平台）

```env
DESIGN_AGENT_MODE=external
DESIGN_SEMANTIC_AGENT_BASE_URL=https://agent-platform.example.com/api/proxy/api/v1
DESIGN_SEMANTIC_AGENT_APP_ID=<已发布智能体 APPID>
DESIGN_SEMANTIC_AGENT_API_KEY=<平台「发布 → API 密钥」创建的永久密钥>
DESIGN_SEMANTIC_AGENT_USER_ID=residential-design-backend
DESIGN_SEMANTIC_AGENT_LABEL=住宅设计语义服务智能体
DESIGN_SEMANTIC_AGENT_TIMEOUT_SECONDS=180
DESIGN_SEMANTIC_AGENT_MAX_RETRIES=1
DESIGN_SEMANTIC_AGENT_VISION_ENABLED=false
DESIGN_SEMANTIC_AGENT_VERIFY_TLS=true
```

- 项目已删除全部内置模型 API 客户端、ccSwitch/ZCode 凭据发现与页面模型密钥管理；唯一语义入口是外部智能体平台上已发布的「住宅设计语义服务智能体」。
- 不要把真实 key 写入 `.env.example`、源码、测试、文档或日志；只放在本机 `.env` 或密钥服务注入的环境变量。
- `DESIGN_AGENT_MODE=mock` 只用于离线开发；mock 结果不是设计事实。
- 智能体发布/渠道发布步骤、导入包构建、API 协议与故障排查见 [项目开发手册](../development-manual.md) 与 [智能体说明](../../.env.example)。
- 当前智能体为文本模型，不读图片；`DESIGN_SEMANTIC_AGENT_VISION_ENABLED=false` 时图片任务走确定性启发式/`needs_provider`，不会伪造识别结果。

### 2.2 插件 provider

```env
DESIGN_GAUSSIAN_PROVIDER_URL=https://capture.example.com/v1/splat
DESIGN_GAUSSIAN_PROVIDER_TOKEN=<从密钥服务注入>
```

服务端只允许公网 `http/https`，并拒绝 localhost、环回、私有、链路本地、保留和组播地址；请求前会解析 DNS。未配置 provider 时，照片重建插件保存缩略图、尺寸和占位几何，并标注“占位/需复核”。

### 2.3 数据路径

```env
DESIGN_DATABASE_PATH=data/runtime/residential-design.db
DESIGN_USER_ASSET_PATH=data/runtime/user_assets.json
DESIGN_USER_CONFIG_PATH=data/runtime/user_config.json
DESIGN_UPDATE_MANIFEST_PATH=dist/update_manifest.json
```

用户家具库与内置演示目录分开；内置目录不会被用户上传覆盖。`user_config.json` 现在只保存 UI 添加的自定义规则/提示；旧版本遗留的 `models`/`active_model_id`（可能含 API Key）读取时忽略、下次保存时丢弃，建议上线前清理旧文件中的模型段。

### 2.4 外接智能体与规则管理

主工作台右上角齿轮打开「智能体与规则」：

- 「外接智能体」标签只读展示运行模式、智能体名称、来源标识、平台地址、APPID、视觉能力与凭据状态；「测试外接智能体」调用 `POST /v1/system/agent/probe`。连接信息只在 `.env` 配置，页面不提供也不回显密钥。
- 自定义规则是声明式字段/运算符/阈值检查，提示是每次校验都会显示的经验条目；两者都写入 `user_config.json`，不需要重启服务。
- 规则/提示不会执行任意代码；只允许白名单字段和运算符。

### 2.4 访问保护

```env
DESIGN_API_TOKEN=<随机长令牌>
```

设置后所有 POST/PUT/DELETE 需要 `Authorization: Bearer <token>`；GET 只读放行。服务默认只绑定 `127.0.0.1`，不要直接暴露到公网。若通过反向代理开放，至少启用 TLS、令牌和请求体大小限制，并保持 CORS 白名单（不要与 `*` 和令牌同时使用）。

## 3. 启动与停止

### Windows 本机

```powershell
.\scripts\start.ps1
```

### Docker

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f rd
```

容器内没有宿主机的 `.env`，因此需要通过 compose 环境变量或挂载的 env 文件显式提供 `DESIGN_SEMANTIC_AGENT_APP_ID`、`DESIGN_SEMANTIC_AGENT_API_KEY` 等外接智能体配置；容器需能访问 `https://agent-platform.example.com`。仅作离线界面验证时可设 `DESIGN_AGENT_MODE=mock`。数据目录挂载到 `./data`，更新包挂载到 `./dist`。

### 停止

- 本机：`Ctrl+C`。
- Docker：`docker compose down`（保留卷/数据）；不要在生产环境随手 `down -v`。

## 4. 健康检查与日志

```powershell
.\scripts\health.ps1
```

输出健康状态、插件数、许可条数、最新版本和是否有更新。

- 每个请求返回 `X-Request-ID`，日志包含方法、路径、状态码、耗时和 request_id。
- 启动日志会打印 SQLite 绝对路径和许可校验结果。
- 后台任务失败会记录 traceback；进程重启会把遗留的 `queued/running` 消息标记为失败。
- 不要记录模型 key、provider token 或完整上传图片。

## 5. 备份与恢复

```powershell
python scripts\backup.py --output backups
```

- 使用 SQLite Online Backup API 复制数据库，避免直接拷贝 WAL 文件造成不一致。
- 同时复制 `user_assets.json`。
- 恢复：停止服务，把备份的 `residential-design.db` 放回 `DESIGN_DATABASE_PATH`，把 `user_assets.json` 放回 `DESIGN_USER_ASSET_PATH`，再启动并运行 `health.ps1`。
- 备份目录不要提交到 Git；建议保留最近 7–30 天并异地保存。

## 6. 发布与更新

```powershell
python scripts\build_release.py --notes "插件工作台与 PWA"
```

产物：

- `dist/rd-web-<version>.zip`：PWA 静态资源；
- `dist/rd-source-<version>.zip`：完整源码（排除 `.env`、数据库、缓存）；
- `dist/update_manifest.json`：更新清单，`/v1/system/update` 读取它；
- `/downloads/` 静态挂载 `dist/`，清单中的 URL 使用 `/downloads/...`。

桌面/移动端发布流程：

1. 用 Tauri 2 构建 Windows/macOS/Linux 安装包；
2. 用 Capacitor 构建 iOS/Android 工程；
3. 用 ArkWeb 外壳构建 HarmonyOS 应用；
4. 将真实产物放入 `dist/`，把清单中对应平台的 `url`、`sha256`、`size_bytes` 替换为真实文件；
5. 重新生成/校验清单，再发布。

当前脚本为桌面/移动平台写入的是源码包占位，`notes` 会明确说明；不要把源码包伪装成可安装二进制。

### 回滚

- 应用：保留上一个版本的 `dist/rd-web-*.zip`，覆盖 `src/residential_design/web` 后重启。
- 数据：停止服务，恢复备份数据库；SQLite 结构变更必须配套迁移脚本，不要直接改线上表。
- 更新清单：保留上一份 `update_manifest.json`，回滚时一并恢复。

## 7. 许可与素材

- 启动时会校验内置目录的每条资产/材质是否在 `data/asset_licenses.json` 登记；未登记会阻止启动。
- 内置演示素材使用 `Project-Internal-Demo-1.0`，不可商用、不可再分发；商业使用前必须替换为已授权素材。
- 在线 Khronos 资产为 CC0-1.0 或 CC-BY-4.0；CC BY 必须保留作者署名，商业发布前再次核对。
- 用户上传的商品图/照片写入本地库时使用 `User-Provided-1.0`，仅本地使用；不会自动获得再分发权。
- 详细清单：`GET /v1/licenses/assets`，界面在插件工作台「许可清单」。

## 8. 常见故障

| 现象 | 排查 |
| --- | --- |
| `/plugins` 显示“后端未启动” | 确认 `start.ps1` 正在运行，且从 `http://127.0.0.1:8000/plugins` 打开，不要直接双击 HTML |
| 智能体 401/403，`NotEnabled.Warning: API service is disabled` | 平台「发布 → 渠道配置」打开 API 开关并点右上角「渠道发布」；确认 APPID 与永久 API Key 匹配；不要在日志中打印 key |
| 智能体回复为确定性摘要 | 查日志 `外接智能体回复生成失败`；检查网络/超时/平台版本；`/v1/system/agent/probe` 应返回 ok 与最新 `app_version` |
| 插件返回 `needs_provider` | 内置视觉模型已移除；图片类插件需另配外接视觉智能体或 3DGS provider，未配置时不会伪造结果 |
| 上传返回 413 | 检查反向代理/网关的请求体上限；单图前端限制 8 MB |
| 更新检查始终“最新” | 确认 `dist/update_manifest.json` 的 version 大于当前版本，且对应平台有 artifact |
| SQLite `database is locked` | 确认没有多个进程写同一个库；WAL 已启用，仍应避免 NFS/网络盘 |
| PWA 安装按钮不可用 | 需要 HTTPS 或 localhost；使用浏览器菜单“安装应用/添加到主屏幕” |

## 9. 上线检查清单

- [ ] `.env` 不在 Git/发布包中，密钥来自环境变量或密钥服务
- [ ] 平台智能体线上版本与 `POST /v1/system/agent/probe` 返回的 `app_version` 一致
- [ ] `DESIGN_API_TOKEN` 已设置，CORS 白名单不是 `*`
- [ ] TLS 终止在反向代理，服务本身只监听内网/回环
- [ ] `/health` 返回 200，数据库可读
- [ ] 许可清单已核对，商业素材已替换
- [ ] 备份任务已运行并验证恢复
- [ ] `scripts/ci.ps1` 通过
- [ ] 发布产物 sha256 与清单一致
- [ ] 更新/回滚流程演练过一次
