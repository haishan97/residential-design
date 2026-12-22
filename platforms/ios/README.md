# iOS / iPadOS

## 现状

界面本身是响应式 PWA，已在 390×844、430×932 等 iPhone 视口和 1024×768 平板视口通过 Playwright 测试。真正的 iOS Simulator 需要 macOS + Xcode；当前执行环境是 Windows，`xcrun simctl` 不存在，因此不能伪称已在 iOS Simulator 中运行。

## 在 macOS 上构建

1. 安装 Xcode（App Store）并打开一次接受许可：

```bash
sudo xcode-select -s /Applications/Xcode.app/Contents/Developer
xcodebuild -version
xcrun simctl list devices
```

2. 安装 Capacitor：

```bash
npm install @capacitor/core @capacitor/cli
npx cap init "Residential Design" com.rd.residential --web-dir=../residential-design/src/residential_design/web
npx cap add ios
npx cap sync ios
npx cap open ios
```

3. 在 Xcode 选择 iPhone 模拟器运行；开发期把 `capacitor.config.json` 的 `server.url` 指向电脑服务：

```json
{
  "appId": "com.rd.residential",
  "appName": "Residential Design",
  "webDir": "../residential-design/src/residential_design/web",
  "server": { "url": "http://127.0.0.1:8000", "cleartext": true }
}
```

4. 命令行构建/安装（示例）：

```bash
xcodebuild -workspace ios/App/App.xcworkspace -scheme App \
  -sdk iphonesimulator -configuration Debug -derivedDataPath build
xcrun simctl boot "iPhone 15"
xcrun simctl install booted build/Build/Products/Debug-iphonesimulator/App.app
xcrun simctl launch booted com.rd.residential
```

生产必须 HTTPS，并移除 `cleartext`；iOS ATS 不要为图方便长期放开明文。官方文档：https://developer.apple.com/documentation/xcode/running-your-app-in-simulator-or-on-a-device

## 测试清单

- 启动后加载主工作台；项目列表可滚动；新建项目。
- 打开 CAD / Blender 工作台；返回对话；底部安全区不被遮挡。
- 上传平面图/商品图（相册权限）；拍照/选图。
- 旋转横屏、iPad 分屏；键盘弹出时输入框可见。
- PWA「添加到主屏幕」后 standalone 启动。
