# 平台与打包

## 结论：一套 Web/PWA 内核，按平台加外壳

`src/residential_design/web` 是唯一的界面代码，服务端通过 FastAPI 同时提供 API 和静态资源。响应式布局覆盖桌面、平板、手机和折叠屏；同一套页面可以：

- 直接在浏览器使用；
- 安装为 PWA（Windows/macOS/Linux/Android/iOS/HarmonyOS 浏览器）；
- 用 Tauri 2 包成 Windows/macOS/Linux 桌面应用；
- 用 Capacitor 包成 iOS/Android 应用；
- 用 HarmonyOS ArkWeb `Web` 组件包成鸿蒙应用。

后端仍然是本地或内网的 Python 服务。原生外壳只负责窗口、权限、文件选择、相机和更新，不复制业务逻辑。

## PWA 安装矩阵

| 平台 | 浏览器 | 安装方式 | 备注 |
| --- | --- | --- | --- |
| Windows | Edge / Chrome | 地址栏安装图标或菜单「安装应用」 | WebView2/Chromium 内核，支持窗口化 |
| macOS | Safari 17+ / Chrome | Safari「文件 → 添加到程序坞」；Chrome 安装图标 | Safari 的 PWA 能力随系统版本变化 |
| Linux | Chrome / Chromium | 地址栏安装图标 | 需要桌面环境支持 |
| Android | Chrome / Edge | 菜单「安装应用 / 添加到主屏幕」 | 支持 standalone、快捷方式 |
| iOS / iPadOS | Safari | 分享 → 「添加到主屏幕」 | 不支持 `beforeinstallprompt`，用页面提示 |
| HarmonyOS | 华为浏览器 / Chromium 内核浏览器 | 菜单「添加到桌面」 | 手机、平板、折叠屏共用响应式布局 |

PWA 的 `manifest.webmanifest` 提供 192/512/maskable 图标、`start_url=/`、`scope=/` 和插件工作台快捷方式；`sw.js` 缓存应用壳，不缓存 `/v1/` API 响应。离线时只能打开已缓存的界面，设计数据、模型调用和在线素材仍需联网。

本地开发必须通过 `http://127.0.0.1:8000` 或 `http://localhost:8000` 打开；直接双击 HTML 没有同源 API，也无法注册 Service Worker。局域网设备访问时使用 `http://<电脑局域网IP>:8000`，并设置 `DESIGN_API_TOKEN`；生产环境必须上 HTTPS。

## 桌面：Tauri 2

适合 Windows 10/11、macOS 12+、主流 Linux。Tauri 使用系统 WebView（Windows WebView2、macOS WKWebView、Linux WebKitGTK），安装包比 Electron 小。

建议目录：

```text
platforms/tauri/
  src-tauri/
    Cargo.toml
    tauri.conf.json
    src/main.rs
```

开发配置要点：

```json
{
  "productName": "Residential Design",
  "identifier": "com.rd.residential",
  "build": {
    "devUrl": "http://127.0.0.1:8000",
    "frontendDist": "../../src/residential_design/web"
  },
  "app": {
    "windows": [{ "title": "住宅设计工作台", "width": 1440, "height": 900 }],
    "security": { "csp": null }
  }
}
```

流程：

1. 先启动后端 `.\scripts\start.ps1`；
2. `cargo tauri dev` 加载 `devUrl`；
3. 发布时把 `frontendDist` 指向构建后的静态目录，`cargo tauri build`；
4. 安装包放入 `dist/`，更新清单的 `windows/macos/linux` artifact 指向真实安装包；
5. 后端地址通过启动参数或设置页配置，不要把模型 key 打进前端。

注意：Tauri 的 `frontendDist` 只包含静态文件，API 仍请求本机/内网服务；如果希望“下载即用”，需要把 Python 后端作为 sidecar 打包，并在安装包里附带运行时。当前仓库提供源码和发布脚本，sidecar 打包属于部署阶段工作。

## Android：原生 WebView 外壳（已构建）

`platforms/android` 提供一个最小 WebView 外壳，已在本机 `rd_api35` 模拟器安装运行：

```powershell
$env:JAVA_HOME = "<JDK17>"
$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
.\platforms\android\build_apk.ps1
adb install -r platforms\android\build\rd-android-debug.apk
adb shell am start -n com.rd.residential/.MainActivity --es url http://10.0.2.2:8000/
```

默认加载 `http://10.0.2.2:8000/`（模拟器访问宿主机）；真机用 `--es url http://<局域网IP>:8000/`。APK 使用 debug keystore，正式发布请替换 release keystore；targetSdk 34 以避免 Android 15 edge-to-edge 遮挡状态栏。

## iOS / Android：Capacitor

```bash
npm install @capacitor/core @capacitor/cli
npx cap init "Residential Design" com.rd.residential --web-dir=../residential-design/src/residential_design/web
npx cap add ios
npx cap add android
npx cap sync
npx cap open ios       # Xcode
npx cap open android   # Android Studio
```

开发期可以把 `server.url` 指向电脑的局域网地址：

```json
{
  "server": {
    "url": "http://192.168.1.20:8000",
    "cleartext": true
  }
}
```

发布前必须改为 HTTPS，并移除 `cleartext`。iOS 的 ATS 默认阻止明文 HTTP；仅本地调试可加例外，生产不要绕过。Android 需要 `INTERNET` 权限；相机/相册权限用于照片重建插件。

移动端注意：

- 手机屏幕用单列布局，插件列表横向滚动；
- 上传多张照片时限制单图 8 MB，避免内存峰值；
- 后端不在设备上时，设备与电脑必须同一网络，且设置 `DESIGN_API_TOKEN`；
- 原生壳可用 Capacitor Camera 替换 `<input type=file capture>`，但当前 Web 实现已能在移动浏览器选择相机/相册。

## HarmonyOS：ArkWeb 外壳

“三端合一”指手机、平板、折叠屏共用一套响应式 Web 页面，不维护三套 UI。ArkWeb 用 `Web` 组件加载：

- 开发：`http://<电脑IP>:8000/`；
- 生产：HTTPS 地址，或把 `web/` 静态资源放入 `rawfile` 并用 `$rawfile()` 加载（此时 API 仍需远程地址）。

`module.json5` 需要网络权限：

```json
"requestPermissions": [
  { "name": "ohos.permission.INTERNET" }
]
```

建议在 ArkWeb 中启用：

- DOM storage / JavaScript；
- 文件选择回调（照片上传）；
- 下载监听（导出图纸/更新包）；
- 安全区域适配（`viewport-fit=cover` 已启用）；
- 返回键映射到页面历史或关闭对话框。

鸿蒙原生相机/图库可通过 ArkTS 选择图片后以 base64 注入 Web 表单；当前 Web 版本已支持标准文件选择，先跑通 PWA 再替换为原生选择器。

## 更新通道

| 形态 | 更新方式 |
| --- | --- |
| 浏览器/PWA | `sw.js` 缓存壳 + `/v1/system/update` 检查 `update_manifest.json`；用户刷新后生效 |
| Tauri | Tauri Updater 或下载安装包；清单平台 artifact 指向真实包 |
| iOS | App Store / TestFlight；企业分发需签名 |
| Android | Google Play / 应用市场 / APK 侧载（需允许安装未知来源） |
| HarmonyOS | 应用市场 / 企业分发；ArkWeb 资源可热更新，但需遵守商店政策 |

`scripts/build_release.py` 生成 `dist/update_manifest.json`。桌面/移动平台当前写入源码包占位并在 `notes` 说明；真正发布前替换为签名后的安装包和对应 sha256。

## 安全边界

- 前端永远不保存模型 key；模型 key 只在后端环境变量/密钥服务中。
- 设备直连后端时使用 `DESIGN_API_TOKEN`；公网必须 TLS。
- 更新包必须校验 sha256；不要从不可信镜像下载。
- 原生壳不要关闭 TLS 校验、不要放宽 ATS/网络安全配置来“图方便”。
- 许可：内置演示素材不可商用；CC BY 资产保留署名；用户上传素材默认仅本地使用。
