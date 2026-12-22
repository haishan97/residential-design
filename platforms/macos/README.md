# macOS

## 现状

macOS 原生窗口需要 macOS + Xcode Command Line Tools + Rust/Tauri；当前执行环境是 Windows，不能生成或运行 `.app`/`.dmg`。Web/PWA 版本已在 Safari 尺寸和 WebKit 兼容性上做基础适配，但未在真实 macOS Safari 中执行。

## 在 macOS 上构建 Tauri 2

```bash
# 先安装 Xcode Command Line Tools
xcode-select --install
# Rust
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
# Node
brew install node
```

在仓库根目录创建 `platforms/macos/src-tauri`，使用 `docs/platforms.md` 中的 `tauri.conf.json`，然后：

```bash
cargo install tauri-cli --version "^2"
cd platforms/macos
cargo tauri dev
cargo tauri build
```

`frontendDist` 指向 `../../src/residential_design/web`；开发时 `devUrl` 指向 `http://127.0.0.1:8000`。后端仍是本地 Python 服务；若要做“下载即用”，需要把 Python 运行时作为 sidecar 一起签名打包。

## 测试清单

- 窗口缩放 1440×900、1024×768、390×844；菜单栏/标题栏不遮挡。
- 文件选择器上传图片；下载 A3 图纸/更新包。
- 外接显示器/Retina 缩放；深色模式。
- 断网时 PWA 壳仍可打开，API 显示明确错误。
- 签名/公证（notarization）后再分发。

官方文档：https://v2.tauri.app/start/
