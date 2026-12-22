# Android 原生外壳

这是最小 WebView 外壳，不是把 Python 后端塞进 APK。APK 打开后加载电脑上的Residential Design服务：

- 模拟器默认 `http://10.0.2.2:8000/`（Android 模拟器访问宿主机回环的别名）。
- 如果模拟器访问不到 `10.0.2.2`，可执行 `adb reverse tcp:8000 tcp:8000`，然后用 `--es url http://127.0.0.1:8000/` 启动。
- 真机可传 URL：

```bash
adb shell am start -n com.rd.residential/.MainActivity \
  --es url http://192.168.1.20:8000/
```

## 构建

需要 JDK 17、Android SDK（platform-tools、build-tools、platforms;android-35）。

```powershell
$env:JAVA_HOME = "C:\Users\<you>\AppData\Local\Android\downloads\jdk17\jdk-17.0.21.1+2"
$env:ANDROID_HOME = "C:\Users\<you>\AppData\Local\Android\Sdk"
.\platforms\android\build_apk.ps1
```

产物：`platforms/android/build/rd-android-debug.apk`。

脚本会生成一个本地调试 keystore（`debug.keystore`，密码 `rd-dev`）。它只用于开发安装；正式发布必须用你自己的 release keystore，并替换 `-Keystore/-StorePass/-KeyPass` 参数。不要提交 keystore。

## 安装与测试

```bash
adb install -r platforms/android/build/rd-android-debug.apk
adb shell am start -n com.rd.residential/.MainActivity
adb logcat -s chromium:V
```

- 文件选择：WebView 已接入 `onShowFileChooser`，可以上传平面图/商品图/照片；已在模拟器打开系统图片选择器验证。
- 返回键：先回网页历史，再退出应用。
- 本地 HTTP 仅用于开发；生产必须 HTTPS，并移除 `usesCleartextTraffic`。
- targetSdk 34：避免 Android 15 强制 edge-to-edge 导致状态栏遮挡；升级 target 35 时需要重新做 insets 适配。
- 如果模拟器访问不到 `10.0.2.2:8000`，确认服务绑定 `127.0.0.1` 或 `0.0.0.0`，以及 Windows 防火墙允许 emulator。
