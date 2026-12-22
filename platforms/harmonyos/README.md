# HarmonyOS（手机 / 平板 / 折叠屏）

## 现状

PWA 已在 390×844、1024×768 和横屏尺寸通过 Playwright 测试；HarmonyOS 原生壳需要 DevEco Studio + HarmonyOS SDK + 华为开发者签名，当前 Windows 环境未安装这些工具，不能伪称已在 HarmonyOS 模拟器运行。

## ArkWeb 外壳

1. DevEco Studio 新建 Stage 模型 ArkTS 工程，`module.json5` 声明网络权限：

```json5
"requestPermissions": [
  { "name": "ohos.permission.INTERNET" }
]
```

2. 页面使用 `Web` 组件加载Residential Design服务：

```ts
import { webview } from '@kit.ArkWeb';

@Entry
@Component
struct Index {
  controller: webview.WebviewController = new webview.WebviewController();

  build() {
    Column() {
      Web({ src: 'http://192.168.1.20:8000/', controller: this.controller })
        .javaScriptAccess(true)
        .domStorageAccess(true)
        .fileAccess(true)
        .onPageEnd(() => {
          // 可注入返回键/安全区适配
        })
    }
    .width('100%')
    .height('100%')
  }
}
```

3. 开发期用电脑局域网 IP；生产改为 HTTPS。真机需在 `module.json5` 配置签名证书，DevEco 自动签名需要华为账号。
4. 文件选择/相机：ArkWeb 支持标准 `<input type=file>`；如需原生相机，可在 ArkTS 侧选择图片后以 base64 注入表单。

## 三端合一

手机、平板、折叠屏共用同一套响应式 Web 页面，不维护三套 UI。建议在 ArkWeb 中启用：

- 安全区域适配（页面已使用 `viewport-fit=cover`）；
- 返回键映射到 `controller.accessBackward()` / 页面历史；
- 下载监听（图纸/更新包）；
- 横竖屏与折叠态切换时保持 Web 状态。

官方文档：https://developer.huawei.com/consumer/cn/doc/harmonyos-guides/arkweb-introduction

## 测试清单

- 手机/平板/折叠屏展开与折叠三种宽度。
- 主工作台项目列表、CAD、Blender、插件工作台。
- 图片上传/相机、文件下载。
- 返回键、键盘遮挡、安全区。
- 断网/弱网时 API 错误提示，不白屏。
