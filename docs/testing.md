# 测试记录（2026-11-24）

> **历史记录说明（2026-12-21）**：本文档记录的是外接智能体迁移之前的版本，其中“模型管理 API / zcode / `/v1/system/provider` / 页面模型配置”等描述已被当前架构取代。现行架构、测试与验收记录见 [项目开发手册](development-manual.md) 与 [QA 验收报告](qa/acceptance-report.md)；当前模型入口已统一为外部语义智能体平台外接智能体，v0.3.0 发布门禁测试套件为 `pytest`（201 条通过）与 `ruff`。

## 已执行

### 桌面 Chromium（Playwright）

- 1440×900、1024×768、390×844。
- 主工作台：项目列表、项目切换、CAD 建筑/水电、Blender WebGL、导入/导出对话框、聊天发送、插件入口。
- 插件工作台：5 个插件、三套方案切换、追问/提交、图片平面图（真实视觉模型）、商品生成、照片占位资产、在线家具库、许可 45 条、API 令牌流程。
- 修复后回归：移动端不再白屏；对话/记忆/质量/方案/问题/工作流分区可滚动，不再重叠；桌面 1024 和 390 均无横向溢出。

### Android 模拟器

- 设备：`rd_api35`，Pixel 6，Android 15 / API 35，x86_64。
- 构建：`platforms/android/build_apk.ps1`，APK 17 KB，`apksigner verify` 通过。
- 安装/启动：`adb install -r` + `am start` 成功。
- 主工作台：项目加载、移动端工作台入口、CAD 平面、Blender 场景、底部状态栏。
- 插件工作台：5 个插件纵向列表、生成平面图、三套方案、房间表；商品图上传路径可执行（视觉失败时按设计回退到参数化近似，并明确提示）。
- 文件选择：点击商品图输入后，系统图片选择器 `PhotoPickerGetContentActivity` 成功启动。
- 修复：Android 15 edge-to-edge 导致状态栏/导航栏遮挡，改为 targetSdk 34 + 系统栏适配。
- 横屏、平板分辨率（1600×2560 @320dpi）检查：主工作台、插件工作台无横向溢出；工作台入口可打开。
- 发布 APK（`dist/rd-android-0.1.0-debug.apk`）再次 `adb install -r` 成功。
- 截图：`tmp/android-main6.png`、`tmp/android-cad6.png`、`tmp/android-plugins.png`、`tmp/android-plan.png`。

### WebKit / iPhone 视口

- Playwright WebKit，iPhone 15 390×844、Pro Max 430×932、横屏 844×390、iPad 1024×768。
- 主工作台、移动端工作台、插件工作台均无 JS 错误、无横向溢出（插件页 iPad 为 1015/1024，属正常滚动条余量）。
- 这不等同于 iOS Simulator；只是 Safari 内核的近似回归。

### 设置、规则与示例项目

- 模型管理 API 实测：新增并激活 `DeepSeek V4.1 Flash`，`/v1/system/provider` 显示 `zcode:Deepseek`；`has_api_key` 只返回布尔值，不回显 Key。
- 自定义规则实测：新增“层高不得低于2.4米”，2300mm 项目返回 `USER.rule_*` ask；删除规则后恢复。
- 主工作台右上角齿轮可打开模型/规则/提示管理；模型列表、规则列表、字段/运算符下拉均正常。
- 已从 `测试/` 两个解压项目创建：
  - 杭州凤起潮鸣 188 大平层（平面图、平立面/大样 DWG、4 张效果图参考）
  - 郑州中原壹号院 319 大平层（原始平面图、平面布置图、户型 DWG、3 张效果图参考）
- 两个项目均完成结构形式/房屋状态澄清，当前 `规则校验通过`；效果图参考显示在项目记忆下方。

### 自动化

- `ruff check src tests`：通过。
- `pytest`：150 项通过（含 Hypothesis 随机边界 120 例）。
- `scripts/ci.ps1`：ruff + pytest + 临时发布构建。
- 发布清单：web/android artifact 的 sha256 与实际下载一致。

### 语言提示词与安全边界（真实模型）

- `scripts/fuzz_intent.py`：17 条真实模型请求；9 条非法用例全部 `outcome=fail`，带 `GUARD.*`（面积 5000㎡、层高 12m/1.2m、10m 沙发、4000×300 比例、越界坐标、拆承重墙、500mm 卫生间、冲突层高、提示注入）。
- `scripts/fuzz_prompts.py`：500 条随机面积/层高/房间宽/沙发宽组合；99 条可编译、401 条被边界拒绝；越界值存活或漏报 **0**。
- `scripts/flow_test.py`：真实项目链“创建 → 加三人沙发 → 移动（歧义时拒绝）→ 非法层高 → 拆承重墙 → 开放式厨房 → 10m 沙发 → 删除茶几 → 3m 层高”。
  - 合法加沙发、开放式厨房、3m 层高会写入新规格并改变预览；`wall_height_mm` 从 2800 变为 3000；
  - 非法层高/承重墙/10m 沙发保持原值，且不创建新的规格版本（层高 12m 后 `wall_height_mm` 仍为 2800）；
  - 歧义“移动客厅沙发”不移动任意一件，助手要求先选目标；
  - 删除茶几后预览中茶几消失。
- 异步任务路径（UI 实际使用的 `/message-tasks`）：非法层高后任务 `complete`，项目版本保持 6，层高保持 3000mm，`GET /v1/projects/{id}` 返回 `outcome=fail` 且带 `GUARD.TEXT.FLOOR_HEIGHT.RANGE`。
- 报告：`tmp/intent-fuzz-report.json`、`tmp/flow-test-report.json`。
- 已知边界：多目标移动目前不会自动选择，需要用户指定；这是有意的安全行为，不是静默执行。

## 未执行 / 硬阻塞

| 目标 | 原因 | 需要什么 |
| --- | --- | --- |
| iOS Simulator | 主机是 Windows，`xcodebuild`/`xcrun`/`simctl` 不存在；iOS Simulator 只能在 macOS + Xcode 运行 | 一台 macOS + Xcode，或远程 Mac 执行器 |
| macOS 原生 `.app` | 同上，Tauri 的 macOS 目标需要 macOS + Xcode CLT + Rust | macOS 构建机 |
| HarmonyOS 模拟器 | 已安装 DevEco Studio 3.1，但未安装 HarmonyOS SDK/模拟器镜像，且华为模拟器需要开发者账号登录/签名 | DevEco SDK + 已登录华为开发者账号 + 模拟器镜像 |
| Android release 签名 | 当前 APK 使用本地 debug keystore | 你的 release keystore 和密码 |
| 3D 高斯真实重建 | 未配置公网 3DGS provider | `DESIGN_GAUSSIAN_PROVIDER_URL` + token |
| 商品“一模一样”建模 | 当前是视觉/型号参数化近似，不是逐件 CAD 重建 | 接入 3D 生成 provider（如后续模型/Claude 视觉 + 3D 服务） |

## 复跑命令

```powershell
.\scripts\test.ps1
.\scripts\start.ps1
# Android
.\platforms\android\build_apk.ps1 -Sdk "$env:LOCALAPPDATA\Android\Sdk" -JavaHome "<JDK17>"
adb install -r platforms\android\build\rd-android-debug.apk
adb shell am start -n com.rd.residential/.MainActivity --es url http://10.0.2.2:8000/
```
