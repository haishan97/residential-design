# 穿模审计 · 160㎡ 代表项目（3 卫）

- schema: `clipping-audit/v1` · version `0.4.0` · curtain rule `workbench`
- 审计对象：墙 25 · 洞口 8 · 家具资产 15（落地 13 / 壁挂 2） · 派生软装与灯具 29 · 吊顶 6 · 灯具 6

## 汇总

| 指标 | 数值 |
|---|---|
| 违规总数 | 0 |
| S1 / S2 / S3 | 0 / 0 / 0 |
| preview.py 责任 S1/S2 | 0 |
| 外部渲染器待修复 S1/S2 | 0 |
| 真穿模 S1/S2 合计 | 0 |
| 设计性叠放白名单 | 13 |
| 白名单登记表 | `docs/qa/clipping-whitelist-v0.4.0.json`（version 0.4.0，未登记类别 0） |

## 逐房间结果

| 房间 | 资产 | 软装/灯具 | 吊顶 | 违规 | S1 | S2 | S3 | 白名单 | 结论 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 客餐厅 | 6 | 15 | 2 | 0 | 0 | 0 | 0 | 9 | 0 违规 |
| 厨房 | 1 | 2 | 1 | 0 | 0 | 0 | 0 | 1 | 0 违规 |
| 天井 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 违规 |
| 公卫 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 违规 |
| 次卫2 | 2 | 2 | 1 | 0 | 0 | 0 | 0 | 1 | 0 违规 |
| 主卫 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 违规 |
| 次卧 | 1 | 2 | 1 | 0 | 0 | 0 | 0 | 1 | 0 违规 |
| 主卧 | 1 | 8 | 1 | 0 | 0 | 0 | 0 | 1 | 0 违规 |

### 客餐厅

本房间 **0 项违规**（S1 = 0，S2 = 0，S3 = 0）。

设计性叠放 / 白名单（不计入违规）：

| 对象 | 类别 | 面积 mm² | 责任方 | 到期 | 理由 / 说明 |
|---|---|---:|---|---|---|
| fixture_zone_1:trim ↔ ceiling_asset_room_living_sofa | `downlight_trim_recessed` | 20989 | workbench.js addLightFixture | v0.5.0 | 筒灯灯杯顶面嵌入吊顶底面 6.0 mm（≤10 mm，嵌入式安装，S3 记录不阻断） |
| fixture_zone_2:trim ↔ ceiling_asset_room_living_dining | `downlight_trim_recessed` | 41281 | workbench.js addLightFixture | v0.5.0 | 筒灯灯杯顶面嵌入吊顶底面 6.0 mm（≤10 mm，嵌入式安装，S3 记录不阻断） |
| plant_asset_room_living_sofa ↔ decor_side_table_asset_room_living_sofa | `plant_on_side_table` | 50504 | workbench.js addSideTableVignette | v0.5.0 | 多肉盆栽坐落在边几台面上（底面 550.7 mm = 台面顶 550.7 mm，投影完全在台面内） |
| rug_asset_room_living_dining ↔ door_kitchen | `rug_in_door_approach` | 177225 | workbench.js addDecorations / preview.py asset placement | v0.5.0 | 平铺地毯为可行走软质地面层，延伸入门扇/通行净空区 177225 mm²（不阻挡门扇，非穿模） |
| rug_asset_room_living_dining ↔ asset_room_living_dining | `rug_under_furniture` | 1620000 | workbench.js addDecorations / preview.py asset placement | v0.5.0 | 六人位黑胡桃餐桌 · 1.8m 压在地毯上（设计性叠放，地毯厚 34 mm，家具落地脚正常压毯） |
| rug_asset_room_living_sofa ↔ asset_room_living_coffee | `rug_under_furniture` | 701280 | workbench.js addDecorations / preview.py asset placement | v0.5.0 | 罗马洞石茶几 · 1.2m 压在地毯上（设计性叠放，地毯厚 34 mm，家具落地脚正常压毯） |
| rug_asset_room_living_sofa ↔ asset_room_living_sofa | `rug_under_furniture` | 1832640 | workbench.js addDecorations / preview.py asset placement | v0.5.0 | 三人位低靠背亚麻沙发 · 2.4m 压在地毯上（设计性叠放，地毯厚 34 mm，家具落地脚正常压毯） |
| decor_side_table_asset_room_living_sofa ↔ rug_asset_room_living_sofa | `side_table_on_rug` | 18936 | workbench.js addSideTableVignette | v0.5.0 | 边几落地腿压在地毯上（设计性叠放，重叠 18937 mm²） |
| asset_room_living_tv:bracket ↔ wall_4 | `tv_wall_bracket_anchor` | 5800 | preview.py wall-mounted TV placement / workbench.js addCatalogAsset(tv) | v0.5.0 | 电视壁挂支架按安装锚入墙体 12.5 mm（设计性锚固，非穿模） |

### 厨房

本房间 **0 项违规**（S1 = 0，S2 = 0，S3 = 0）。

设计性叠放 / 白名单（不计入违规）：

| 对象 | 类别 | 面积 mm² | 责任方 | 到期 | 理由 / 说明 |
|---|---|---:|---|---|---|
| fixture_zone_5:trim ↔ ceiling_asset_room_kitchen_counter | `downlight_trim_recessed` | 20989 | workbench.js addLightFixture | v0.5.0 | 筒灯灯杯顶面嵌入吊顶底面 6.0 mm（≤10 mm，嵌入式安装，S3 记录不阻断） |

### 天井

本房间 **0 项违规**（S1 = 0，S2 = 0，S3 = 0）。

### 公卫

本房间 **0 项违规**（S1 = 0，S2 = 0，S3 = 0）。

### 次卫2

本房间 **0 项违规**（S1 = 0，S2 = 0，S3 = 0）。

设计性叠放 / 白名单（不计入违规）：

| 对象 | 类别 | 面积 mm² | 责任方 | 到期 | 理由 / 说明 |
|---|---|---:|---|---|---|
| fixture_zone_6:trim ↔ ceiling_asset_room_bath_2_wc | `downlight_trim_recessed` | 20989 | workbench.js addLightFixture | v0.5.0 | 筒灯灯杯顶面嵌入吊顶底面 6.0 mm（≤10 mm，嵌入式安装，S3 记录不阻断） |

### 主卫

本房间 **0 项违规**（S1 = 0，S2 = 0，S3 = 0）。

### 次卧

本房间 **0 项违规**（S1 = 0，S2 = 0，S3 = 0）。

设计性叠放 / 白名单（不计入违规）：

| 对象 | 类别 | 面积 mm² | 责任方 | 到期 | 理由 / 说明 |
|---|---|---:|---|---|---|
| fixture_zone_3:trim ↔ ceiling_asset_room_bed_1_bed | `downlight_trim_recessed` | 20989 | workbench.js addLightFixture | v0.5.0 | 筒灯灯杯顶面嵌入吊顶底面 6.0 mm（≤10 mm，嵌入式安装，S3 记录不阻断） |

### 主卧

本房间 **0 项违规**（S1 = 0，S2 = 0，S3 = 0）。

设计性叠放 / 白名单（不计入违规）：

| 对象 | 类别 | 面积 mm² | 责任方 | 到期 | 理由 / 说明 |
|---|---|---:|---|---|---|
| fixture_zone_4:trim ↔ ceiling_asset_room_bed_2_bed | `downlight_trim_recessed` | 20989 | workbench.js addLightFixture | v0.5.0 | 筒灯灯杯顶面嵌入吊顶底面 6.0 mm（≤10 mm，嵌入式安装，S3 记录不阻断） |

## 外部渲染器待修复缺陷（preview.py 无写权）

无。
