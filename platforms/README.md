# 平台入口

当前可运行的跨平台形态是 **Web/PWA**：`src/residential_design/web` 一套响应式界面，覆盖 Windows、macOS、Linux、Android、iOS/iPadOS 和 HarmonyOS 手机/平板/折叠屏。安装方式、Tauri/Capacitor/ArkWeb 外壳和更新通道见 [平台与打包](../docs/platforms.md)。

| 平台 | 当前可用 | 原生外壳 |
| --- | --- | --- |
| Windows | 浏览器 / PWA | Tauri 2（WebView2） |
| macOS | 浏览器 / PWA | Tauri 2（WKWebView） |
| Linux | 浏览器 / PWA | Tauri 2（WebKitGTK） |
| Android 手机/平板 | 浏览器 / PWA；已构建并安装 debug APK | 原生 WebView 外壳（`platforms/android`） |
| iOS/iPadOS | Safari / 主屏幕；WebKit iPhone 视口已测试 | Capacitor（需要 macOS + Xcode） |
| HarmonyOS 手机/平板/折叠屏 | 浏览器 / PWA | ArkWeb `Web` 组件（需要 DevEco SDK/签名） |

Android 已在本机模拟器 `rd_api35` 上安装、启动、打开 CAD/Blender 和插件工作台并截图验证。APK 位于 `platforms/android/build/rd-android-debug.apk`，使用 debug keystore；正式发布需替换 release keystore。

iOS Simulator 需要 macOS + Xcode，当前执行环境是 Windows，`xcrun/simctl` 不存在；macOS 原生 `.app` 同样需要 macOS。HarmonyOS DevEco Studio 已安装，但 HarmonyOS SDK/模拟器需要华为开发者账号与首次下载，当前没有可用的 SDK 和已登录账号；因此这三项不能声称已在本机模拟器运行。具体步骤和测试清单见各平台 README。
