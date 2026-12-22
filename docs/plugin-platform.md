# 插件平台

插件平台把“照片重建、平面图识别、商品建模、在线素材”统一成可替换能力，避免把模型调用和文件格式写死在主工作台里。

## 能力

| capability | 插件 | 输入 | 输出 | 外部依赖 |
| --- | --- | --- | --- | --- |
| `plan_from_description` | `plan-from-description` | 面积、房间、朝向、入户、水电燃气 | 平面图 + 3 套区域划分 + 房间表 | 无（确定性规则） |
| `plan_from_image` | `plan-from-image` | 海报/手绘平面图、可选总宽 | 归一化平面图 + 房间 | 视觉模型 |
| `product_to_model` | `product-to-model` | 商品图/家电照片/木板实拍或品牌型号 + 尺寸 | 参数化近似资产、缩略图、材质/置信度 | 视觉或文本模型；无 provider 时用类别默认值 |
| `capture_to_asset` | `capture-to-asset` | 3–8 张环绕照片 + 尺寸 | 高斯模型资产或占位资产 | 公网 3DGS provider |
| `asset_provider` | `licensed-asset-provider` | 关键词/类别 | 在线 GLB 资产 + 许可/署名 | 无（读取许可登记表） |

插件返回 `status`：

- `completed`：完成；
- `needs_input`：缺少信息，返回 `questions`；
- `needs_provider`：能力需要外部 provider，未配置；
- `failed`：执行失败，返回错误与 warnings。

## API

```text
GET  /v1/plugins
POST /v1/plugins/{plugin_id}/run
GET  /v1/assets/remote?query=&category=
GET  /v1/library/assets?query=&category=
POST /v1/library/assets
DELETE /v1/library/assets/{asset_id}
GET  /v1/licenses/summary
GET  /v1/licenses/assets?kind=&commercial_only=
GET  /v1/system/update?current=&platform=
```

`POST /run` 请求：

```json
{
  "payload": { "text": "90 平方米两室，朝南，入户在西侧，水管在东侧" },
  "project_id": null,
  "provider": null,
  "model": null
}
```

追问后再次提交时，把答案合并到 payload 的 `answers` 对象：

```json
{
  "payload": {
    "text": "90 平方米两室",
    "answers": {
      "orientation": "south",
      "entry": "west",
      "water": "east",
      "power": "玄关",
      "gas": "厨房"
    }
  }
}
```

> **2026-12-21 架构更新**：内置视觉/文本模型 provider 与三种 Wire API 适配已全部移除。`plan-from-image` 在未配置外接视觉智能体时明确返回 `needs_provider`；`product-to-model` 当前按类别默认尺寸生成参数化近似并标注 `needs_verification`。后续接入独立视觉智能体时，只需在插件适配层实现外接智能体调用，不再恢复项目内置模型 API。详见 [项目开发手册](development-manual.md) §6.8。

## 许可

- 启动时 `LicenseRegistry.assert_catalog_licensed()` 校验内置资产/材质；未登记会阻止启动。
- 允许的许可 ID 见 `src/residential_design/plugins/licensing.py`；每条记录包含 `commercial_use`、`redistributable`、`attribution`、`source`、`url`。
- 在线资产登记在 `data/remote_assets.json`，当前为 Khronos glTF Sample Assets 的 CC0/CC BY 模型；CC BY 必须保留署名。
- 用户上传/拍摄内容使用 `User-Provided-1.0`，默认不可商用、不可再分发。
- 内置演示目录使用 `Project-Internal-Demo-1.0`，只用于本地演示；商业部署必须替换。
- 新增素材必须同时更新 `data/asset_licenses.json`（或远程登记表），否则测试/启动会失败。

## 本地用户家具库

- 默认路径 `data/runtime/user_assets.json`，与内置目录分离。
- 原子写入（临时文件 + rename），异步锁避免并发覆盖；最多 500 条。
- 资产 ID 以 `user_` 前缀；写入时校验许可 ID。
- 字段包括 `name/category/width_mm/depth_mm/height_mm/material/finish/spec/thumbnail_data_url/license`。
- 缩略图是压缩后的 data URL，只保存在本地；不要把用户图片提交到 Git。

## 新增插件

1. 在 `plugins/builtin/` 新建类，实现 `manifest` 与 `async run(request, context)`；
2. `manifest.capabilities` 使用 `Capability` 枚举，声明 `provider_required`、`license`、`provider_hint`；
3. 在 `plugins/registry.py` 的 `build_registry()` 注册；
4. 返回 `PluginRunResult`，缺少信息时用 `questions`，不要伪造结果；
5. 为插件补测试：manifest、正常路径、缺信息、provider 缺失、许可；
6. 若新增外部 URL 请求，复用 `plugins/net.py` 的公网 URL 校验，禁止 localhost/私有地址；
7. 若新增素材，登记许可并跑 `pytest`。

## 3DGS provider 协议

`capture-to-asset` 向 `DESIGN_GAUSSIAN_PROVIDER_URL` 发送：

```json
{
  "photos": ["data:image/jpeg;base64,..."],
  "name": "客厅主沙发",
  "width_mm": 2000,
  "depth_mm": 900,
  "height_mm": 780
}
```

期望响应：

```json
{
  "glb_url": "https://cdn.example.com/asset.glb",
  "point_count": 120000,
  "license": "CC0-1.0",
  "attribution": "provider name",
  "commercial_use": true,
  "redistributable": false,
  "confidence": 0.86
}
```

`glb_url` 必须是公网 HTTPS；本地 provider 会被 URL 守卫拒绝。未配置 provider 时返回占位资产并明确标注，不会声称已生成高斯模型。

## 更新清单

`dist/update_manifest.json`：

```json
{
  "version": "0.2.0",
  "released_at": "2026-12-01",
  "notes": "插件工作台",
  "mandatory": false,
  "platforms": {
    "web": {
      "url": "/downloads/rd-web-0.2.0.zip",
      "sha256": "<64 hex>",
      "size_bytes": 123456
    }
  }
}
```

`GET /v1/system/update?current=0.1.0&platform=web` 只有在版本更新且该平台存在 artifact 时返回 `update_available=true`。URL 只允许 `https://` 或 `/downloads/`。
