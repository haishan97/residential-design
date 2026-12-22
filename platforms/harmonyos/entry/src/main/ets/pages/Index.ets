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
          // Production: use HTTPS and keep the service URL configurable.
        })
    }
    .width('100%')
    .height('100%')
  }
}
