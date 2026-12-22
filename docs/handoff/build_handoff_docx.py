# -*- coding: utf-8 -*-
"""Build the v0.4.0 handoff/intake form (.docx) from a structured outline.

Run with a Python that has python-docx installed, e.g.:
    E:\\anaconda3\\python.exe docs\\handoff\\build_handoff_docx.py
"""
from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

OUT = Path(__file__).resolve().parent / "v0.4.0-真实资产与外部接口对接单.docx"
FONT = "Microsoft YaHei"
MONO = "Consolas"
INK = RGBColor(0x1D, 0x1C, 0x19)
BROWN = RGBColor(0x6B, 0x4A, 0x2F)
GREY = RGBColor(0x6E, 0x68, 0x5E)
HEADER_FILL = "EFE7DA"
NOTE_FILL = "FBF3E6"
CODE_FILL = "F5F1EA"


def set_run_font(run, size=10.5, bold=None, color=None, mono=False, italic=None):
    name = MONO if mono else FONT
    run.font.name = name
    run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if color is not None:
        run.font.color.rgb = color
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), FONT)
    rfonts.set(qn("w:ascii"), name)
    rfonts.set(qn("w:hAnsi"), name)


def shade(element_pr, fill):
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    element_pr.append(shd)


def cell_shade(cell, fill):
    shade(cell._tc.get_or_add_tcPr(), fill)


def cell_text(cell, text, *, size=9.5, bold=False, color=INK, mono=False, align=None):
    cell.text = ""
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_after = Pt(1)
    paragraph.paragraph_format.space_before = Pt(1)
    paragraph.paragraph_format.line_spacing = 1.15
    if align is not None:
        paragraph.alignment = align
    lines = str(text).replace("`", "").split("\n")
    for index, line in enumerate(lines):
        if index:
            paragraph.add_run().add_break()
        run = paragraph.add_run(line)
        set_run_font(run, size=size, bold=bold, color=color, mono=mono)


def add_table(doc, headers, rows, widths=None, *, size=9.5, header_size=9.5, first_col_bold=False):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    table._tbl.tblPr.append(layout)
    for i, head in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell_text(cell, head, size=header_size, bold=True, color=BROWN)
        cell_shade(cell, HEADER_FILL)
    for row in rows:
        cells = table.add_row().cells
        for i, value in enumerate(row):
            cell_text(cells[i], value, size=size, bold=(first_col_bold and i == 0))
    if widths:
        for row in table.rows:
            for i, width in enumerate(widths):
                row.cells[i].width = Cm(width)
    for row_index, row in enumerate(table.rows):
        tr_pr = row._tr.get_or_add_trPr()
        cant = OxmlElement("w:cantSplit")
        tr_pr.append(cant)
        if row_index == 0:
            header = OxmlElement("w:tblHeader")
            tr_pr.append(header)
    # small gap after the table
    gap = doc.add_paragraph()
    gap.paragraph_format.space_after = Pt(2)
    gap.paragraph_format.space_before = Pt(0)
    for run in gap.runs:
        run.font.size = Pt(4)
    return table


def heading(doc, text, level=1):
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(12 if level == 1 else 8)
    paragraph.paragraph_format.space_after = Pt(4)
    paragraph.paragraph_format.keep_with_next = True
    run = paragraph.add_run(text)
    set_run_font(run, size=14 if level == 1 else 11.5, bold=True, color=BROWN if level == 1 else INK)
    return paragraph


def body(doc, text, *, size=10.5, color=INK, bold=False, indent=None, space_after=4):
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(space_after)
    paragraph.paragraph_format.line_spacing = 1.28
    if indent is not None:
        paragraph.paragraph_format.left_indent = Cm(indent)
    # support **bold** segments; drop markdown backticks
    parts = str(text).replace("`", "").split("**")
    for index, part in enumerate(parts):
        if not part:
            continue
        run = paragraph.add_run(part)
        set_run_font(run, size=size, color=color, bold=(bold or index % 2 == 1))
    return paragraph


def bullet(doc, text, *, size=10.5, level=0):
    paragraph = doc.add_paragraph(style="List Bullet")
    paragraph.paragraph_format.space_after = Pt(2)
    paragraph.paragraph_format.line_spacing = 1.25
    paragraph.paragraph_format.left_indent = Cm(0.75 + 0.55 * level)
    parts = str(text).replace("`", "").split("**")
    for index, part in enumerate(parts):
        if not part:
            continue
        run = paragraph.add_run(part)
        set_run_font(run, size=size, bold=(index % 2 == 1))
    return paragraph


def numbered(doc, text, *, size=10.5):
    paragraph = doc.add_paragraph(style="List Number")
    paragraph.paragraph_format.space_after = Pt(2)
    paragraph.paragraph_format.line_spacing = 1.25
    parts = str(text).replace("`", "").split("**")
    for index, part in enumerate(parts):
        if not part:
            continue
        run = paragraph.add_run(part)
        set_run_font(run, size=size, bold=(index % 2 == 1))
    return paragraph


def code_block(doc, lines):
    for line in lines:
        paragraph = doc.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(0)
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.left_indent = Cm(0.3)
        paragraph.paragraph_format.line_spacing = 1.1
        shade(paragraph._p.get_or_add_pPr(), CODE_FILL)
        run = paragraph.add_run(line if line else " ")
        set_run_font(run, size=8.5, mono=True, color=INK)
    gap = doc.add_paragraph()
    gap.paragraph_format.space_after = Pt(4)
    gap.paragraph_format.space_before = Pt(0)


def note_box(doc, title, text):
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = table.rows[0].cells[0]
    cell_shade(cell, NOTE_FILL)
    cell.text = ""
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_after = Pt(2)
    paragraph.paragraph_format.space_before = Pt(2)
    paragraph.paragraph_format.line_spacing = 1.25
    run = paragraph.add_run(title + "  ")
    set_run_font(run, size=10, bold=True, color=BROWN)
    parts = str(text).replace("`", "").split("**")
    for index, part in enumerate(parts):
        if not part:
            continue
        run = paragraph.add_run(part)
        set_run_font(run, size=10, bold=(index % 2 == 1))
    # borders
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for edge in ("top", "left", "bottom", "right"):
        element = OxmlElement(f"w:{edge}")
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), "6")
        element.set(qn("w:color"), "D8C7A8")
        borders.append(element)
    tc_pr.append(borders)
    gap = doc.add_paragraph()
    gap.paragraph_format.space_after = Pt(2)


def add_page_number_footer(section):
    footer = section.footer
    paragraph = footer.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run("Residential Design · ZX-RD-HO-001 · v0.4.0 真实资产与外部接口对接单 · 第 ")
    set_run_font(run, size=8, color=GREY)
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    r = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.text = "1"
    r.append(t)
    fld.append(r)
    paragraph._p.append(fld)
    run2 = paragraph.add_run(" 页 / 共 ")
    set_run_font(run2, size=8, color=GREY)
    fld2 = OxmlElement("w:fldSimple")
    fld2.set(qn("w:instr"), "NUMPAGES")
    r2 = OxmlElement("w:r")
    t2 = OxmlElement("w:t")
    t2.text = "1"
    r2.append(t2)
    fld2.append(r2)
    paragraph._p.append(fld2)
    run3 = paragraph.add_run(" 页")
    set_run_font(run3, size=8, color=GREY)


def build():
    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.left_margin = Cm(2.0)
    section.right_margin = Cm(2.0)
    section.top_margin = Cm(1.9)
    section.bottom_margin = Cm(1.8)
    add_page_number_footer(section)

    normal = doc.styles["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(10.5)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    normal.paragraph_format.space_after = Pt(4)

    # ---------------- cover / title ----------------
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(0)
    run = p.add_run("Residential Design · v0.4.0")
    set_run_font(run, size=11, bold=True, color=GREY)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(2)
    run = p.add_run("真实资产与外部接口 对接单")
    set_run_font(run, size=22, bold=True, color=BROWN)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(10)
    run = p.add_run("Handoff / Intake Sheet · 请按单交付，贵部门无需了解内部代码")
    set_run_font(run, size=10, color=GREY)

    add_table(
        doc,
        ["项目", "内容"],
        [
            ["文档编号 / 版本", "ZX-RD-HO-001 / v1.0（2026-12-22）"],
            ["发起方", "Residential Design 项目组（研发）"],
            ["接收部门 / 对接人", "____________________________ / ________________"],
            ["期望回传日期", "____________________________"],
            ["回传方式", "共享目录 E:\\residential-design\\incoming\\ 或项目负责人指定的网盘 / 加密压缩包"],
            ["配套模板", "templates/real_product_meta.template.json、flooring_pbr_intake_template.csv、delivery_manifest_template.csv"],
            ["相关规范", "docs/assets/real-product-asset-spec.md、docs/assets/README.md、docs/assets/flooring-library.md、docs/sourcing/brand-sourcing.md、.env.example、.env.example"],
        ],
        widths=[4.0, 13.0],
        size=9.5,
        first_col_bold=True,
    )

    note_box(
        doc,
        "一句话说明：",
        "v0.4.0 的入库校验、渲染门禁、WebGL / Blender 渲染与品牌选品界面都已就绪并通过测试；**2026-12-22 已先行接入 1 件 CC-BY-4.0 的 Wayfair 真实商品沙发模型（SKU MCRF6337）并打通 WebGL + Blender 替换**，但淘宝/天猫等品牌真实素材与外部服务凭据仍需贵部门按单交付。本单列明每一项要交付什么、格式规格、验收标准，以及我方收到后会做什么。",
    )

    # ---------------- 1 overview ----------------
    heading(doc, "一、对接总览")
    add_table(
        doc,
        ["编号", "事项", "需要交付的东西", "优先级", "不交付的影响", "我方接收后动作"],
        [
            ["H1", "真实商品 3D 资产（核心）", "每件商品：授权 GLB/GLTF + 贴图 + meta.json + 授权证据 +（可选）商品图", "高", "当前仅 1 件 CC-BY Wayfair 沙发（绑定 sofa_3seat_modern）；淘宝/天猫及其他品类仍为空，继续显示程序化 / CC0 家具", "入库校验 → 人工审核授权 → --approve → 渲染门禁生效，工作台与 Blender 自动替换"],
            ["H2", "品牌地板 PBR 样本", "每款：albedo / normal / roughness 贴图 + 样本信息 + 授权", "高", "地板只能用 6 套 CC0 占位贴图，品牌地板仅为文字参考", "接入地板库，WebGL 与 Blender 同步铺装并出对比图"],
            ["H3", "3DGS / 摄影测量能力", "三选一：重建好的 mesh glTF；或公网重建 provider；或 splat 文件 + 参考渲染图", "中", "不能自动“照片 → 3D”，只能导入现成网格", "配置 provider / 导入文件并验证重建流程"],
            ["H4", "外部搜索 API", "Serper / Tavily / SearXNG 任一：服务地址 + API Key（加密渠道）", "中", "品牌选品只能查本地 21 条公开快照，不能联网实时搜索", "写入 .env，实测“品牌 + 型号”搜索并核对候选来源"],
            ["H5", "视觉模型端点（可选）", "OpenAI 兼容 base_url、model、api_key", "低", "视觉智能体保持 disabled，图片识别走规则 / 占位", "配置 DESIGN_VISION_AGENT_*，跑 /v1/vision/status 与探针"],
        ],
        widths=[1.25, 2.1, 3.5, 1.4, 3.4, 4.35],
        size=8.5,
    )
    body(doc, "说明：**H1、H2 是“写实生产级”的硬前提**；H3、H4、H5 是增强项，可分批交付。每批交付请附 delivery_manifest.csv（asset_id、文件名、SHA-256、授权到期日）。", size=10)

    # ---------------- 2 H1 ----------------
    heading(doc, "二、H1 真实商品 3D 资产（核心）")
    heading(doc, "2.1 每件商品交付清单", level=2)
    code_block(
        doc,
        [
            "incoming/H1/<asset_id>/",
            "├── model.glb                # 或 model.gltf + .bin + textures/（glTF 2.0）",
            "├── meta.json                # 元数据，按 real_product_meta.template.json 填写",
            "├── evidence/                # 授权证据（授权书 PDF / 邮件截图 / 聊天记录导出，至少 1 份）",
            "└── images/                  # 可选：商品图（每张需注明版权与许可）",
        ],
    )
    bullet(doc, "`<asset_id>` 命名：3–64 位小写字母 / 数字 / 下划线，以字母开头，例如 taobao_sofa_yeswood_h314r01。")
    bullet(doc, "模型来源可以是：厂商提供的 GLB/GLTF（vendor_glb）、摄影测量（photogrammetry）、3D 扫描（3d_scan）、人工建模（manual_model）。")
    bullet(doc, "**不要**用程序化几何、渲染截图或网上未授权下载的模型冒充真实商品资产；系统会按 source_type 与授权字段校验并拒绝不合规素材。")

    heading(doc, "2.2 模型硬性规格", level=2)
    add_table(
        doc,
        ["项目", "要求", "系统校验方式"],
        [
            ["格式", "glTF 2.0：.glb 或 .gltf（外部 .bin / 贴图用相对路径随包提供）", "文件头 / JSON 解析 / 资源引用检查"],
            ["单位", "模型按 glTF 规范用米建模；meta.json 中尺寸用毫米", "声明尺寸与包围盒实测比对"],
            ["坐标轴", "up_axis = \"+Y\"；front_axis 为 +Z / -Z / +X / -X 之一（工作台约定正面朝 -Z）", "轴声明与朝向偏移"],
            ["原点 / 落地", "建议 pivot.mode = \"bottom_center\"：底部中心在原点，Y=0 落地", "落地容差 25 mm、居中容差 50 mm"],
            ["尺寸区间", "每轴 1–6000 mm；声明尺寸与实测误差 ≤ max(50 mm, 15%)", "超差退回"],
            ["三角面数", "上限 500,000；建议 ≤150,000，超过 150,000 建议同时提供 LOD", "三角面统计"],
            ["文件大小", "单模型 ≤64 MB；整包（含贴图）≤128 MB；单张贴图 ≤24 MB；贴图 ≤32 张", "大小统计"],
            ["材质", "PBR metallic-roughness：baseColor（sRGB）、normal、ORM / roughness / metallic", "材质槽与贴图检查"],
            ["贴图清晰度", "建议每张 ≥1024 px；记录在 texture_resolution", "记录并展示"],
        ],
        widths=[2.6, 9.2, 5.2],
        size=9,
        first_col_bold=True,
    )
    body(doc, "最常见的退回原因：尺寸实测与声明偏差较大、原点悬空、贴图丢失、面数超限（见第六节）。", size=9.5, color=GREY)

    heading(doc, "2.3 授权要求（缺一不可，系统强制）", level=2)
    add_table(
        doc,
        ["字段", "要求", "示例"],
        [
            ["authorization_status", "淘宝 / 天猫等真实商品必须为 user_supplied_authorized", "user_supplied_authorized"],
            ["authorization_evidence", "非空：证据文件相对路径（随包提供）或文字说明；建议授权书 / 聊天记录 / 购买凭证", "[\"evidence/授权书.pdf\"]"],
            ["license_scope.allowed_commercial_use", "必须 true", "true"],
            ["license_scope.allowed_derivative", "必须 true（转 glTF、减面、烘焙属于衍生）", "true"],
            ["license_scope.allowed_redistribution", "按实际填写（内部使用通常 false）", "false"],
            ["license_scope.territory / expires_at", "地域与到期日（YYYY-MM-DD，过期不渲染）", "CN / 2028-12-31"],
            ["authorized_by / authorized_at", "授权人 / 授权单位，授权日期", "XX 家居品牌授权代表 / 2026-12-20"],
            ["license", "非空文本，说明授权范围", "品牌书面授权，仅限本项目效果图与内部展示"],
            ["product_images[]", "可选；每张需 file、role（thumbnail/gallery/reference）、copyright、credit、license_scope.allowed_commercial_use", "见模板"],
        ],
        widths=[4.6, 8.2, 4.2],
        size=9,
        first_col_bold=True,
    )
    bullet(doc, "我方**不会**代替贵部门确认授权；未附授权证据的素材会在入库时被拒绝。")
    bullet(doc, "授权到期或被撤回后，系统会在下次加载时自动停止渲染并回退程序化 / CC0 资产（--revoke）。")
    bullet(doc, "当前清单为 user_assets_registered：已批准 wayfair_mercer41_frankie_velvet_sofa（Wayfair Mercer41 Frankie Velvet 86\" Recessed Arm Sofa Bed，SKU MCRF6337，CC-BY-4.0，Champagne 变体，2,188×1,023×788 mm，4,196 三角面），绑定 sofa_3seat_modern，WebGL 与 Blender 均已实测替换；其余 13 项需求仍待授权素材。不伪造任何淘宝 / 京东商品模型。")

    heading(doc, "2.4 meta.json 字段表（模板见 templates/real_product_meta.template.json）", level=2)
    add_table(
        doc,
        ["字段", "必填", "说明 / 允许值"],
        [
            ["asset_id", "是", "3–64 位小写字母 / 数字 / 下划线，字母开头"],
            ["source_type", "是", "taobao_real_product / measured_scan / photogrammetry / cc0_scan / cc_by_model（CC-BY 真实商品模型）"],
            ["platform", "淘宝天猫必填（或由链接推断）", "taobao / tmall"],
            ["shop_name / product_title / sku_code / product_url", "淘宝天猫必填", "product_url 须为真实 item.taobao.com / detail.tmall.com 链接"],
            ["price_cny", "淘宝天猫必填（可 null）", "非负数，元"],
            ["authorization_status / authorization_evidence / license_scope / authorized_by / authorized_at / license", "是", "见 2.3；CC-BY 模型用 authorization_status=cc_by，license 必须写明 CC-BY 并保留署名与衍生变更"],
            ["authorization_note", "否", "授权补充说明"],
            ["product_images", "否（默认 []）", "见 2.3；图片相对 meta.json 所在目录"],
            ["capture_date", "是", "YYYY-MM-DD，实拍 / 模型获取日期"],
            ["conversion_method", "是", "vendor_glb / photogrammetry / 3d_scan / manual_model"],
            ["unit / up_axis / front_axis", "是", "mm / +Y / -Z（或 +Z、+X、-X）"],
            ["dimensions_mm", "是", "{width, depth, height}，毫米，正数（W=左右、D=前后、H=上下）"],
            ["pivot", "是", "{mode: bottom_center | center | authored, x_mm, y_mm, z_mm}"],
            ["notes", "否", "备注"],
            ["bind_catalog_ids", "否", "要替换的目录资产 id 列表，例如 [\"sofa_3seat_modern\"]"],
            ["bind_categories", "否", "按品类兜底替换，例如 [\"sofa\"]；不确定时留空，由我方审核时补填"],
        ],
        widths=[4.8, 2.8, 9.4],
        size=8.5,
        first_col_bold=True,
    )

    heading(doc, "2.5 我方接收后的命令与门禁（供了解）", level=2)
    code_block(
        doc,
        [
            "# 1) 入库校验（不通过会给出具体字段 / 文件原因）",
            ".\\venv\\Scripts\\python.exe scripts\\import_real_asset.py --input incoming\\H1\\<asset_id>\\model.glb --meta incoming\\H1\\<asset_id>\\meta.json",
            "# 2) 人工审核授权证据后批准（只有 approved + render_gate.eligible 才会渲染）",
            ".\\venv\\Scripts\\python.exe scripts\\import_real_asset.py --approve <asset_id> --reviewer <审核人>",
            "# 3) 校验现有清单",
            ".\\venv\\Scripts\\python.exe scripts\\import_real_asset.py --validate-only",
            "# 4) 如需撤回",
            ".\\venv\\Scripts\\python.exe scripts\\import_real_asset.py --revoke <asset_id> --reason \"授权到期 / 撤回\"",
        ],
    )
    body(doc, "入库后先为 auto_validated（不渲染），人工批准后才进入工作台与 Blender 渲染；到期 / 撤回自动失效。", size=9.5, color=GREY)

    # ---------------- 3 H2 ----------------
    heading(doc, "三、H2 品牌地板 PBR 样本")
    heading(doc, "3.1 每款地板交付清单", level=2)
    code_block(
        doc,
        [
            "incoming/H2/<floor_id>/",
            "├── <floor_id>_albedo.jpg     # 必填：颜色 / 漫反射，sRGB",
            "├── <floor_id>_normal.jpg     # 必填：法线（OpenGL 约定，+Y 向上）",
            "├── <floor_id>_roughness.jpg  # 必填：粗糙度（线性灰度）",
            "├── <floor_id>_ao.jpg / _height.jpg / _specular.jpg   # 可选",
            "└── info.json                 # 或统一填 flooring_pbr_intake_template.csv",
        ],
    )
    heading(doc, "3.2 贴图规格", level=2)
    add_table(
        doc,
        ["项目", "要求"],
        [
            ["分辨率", "1K（1024）或 2K（2048）正方形；同一款三张图分辨率一致"],
            ["无缝平铺", "必须四方连续（可平铺），不能有可见接缝、水印、透视变形"],
            ["样本信息", "品牌、系列、型号、品名、规格（如 1900×190×15 mm）、表面工艺（亮光 / 柔光 / 手抓纹 / 拉丝）、铺装方式（直铺 / 人字拼 / 鱼骨拼）、颜色 / 色号、来源"],
            ["颜色空间", "albedo = sRGB；normal / roughness / AO / height = 线性（Non-Color）"],
            ["文件大小", "建议每张 ≤8 MB（JPEG 质量 90+ 或 PNG）"],
            ["授权", "每款注明授权范围（商用 / 衍生 / 再分发）、地域、到期日、授权人 / 证据；仅“参考规格”不能用于贴图"],
        ],
        widths=[2.8, 14.2],
        size=9.5,
        first_col_bold=True,
    )
    heading(doc, "3.3 现状与验收", level=2)
    bullet(doc, "现状：地板库为 6 套 Poly Haven CC0 1k 占位贴图（24 张 JPEG）；另有 7 条品牌公开规格仅作文字参考（圣象、大自然、德尔），**没有**使用任何品牌实物贴图。")
    bullet(doc, "验收：收到后替换对应地板 id 的 albedo / normal / roughness，WebGL 工作台与 Blender 原生渲染同步生效，并出同一机位对比图；授权到期的地板自动回退 CC0 占位并标注。")

    # ---------------- 4 H3 ----------------
    heading(doc, "四、H3 3DGS / 摄影测量能力（三选一）")
    add_table(
        doc,
        ["方案", "交付物", "说明"],
        [
            ["A（推荐）重建好的 mesh glTF", "与 H1 相同的 glTF + meta.json（conversion_method 填 photogrammetry 或 3d_scan）+ 授权", "最稳定：可直接入库、过渲染门禁、进 Blender；重建精度由贵部门把控"],
            ["B 公网重建 provider", "一个 HTTPS 接口地址 + Bearer Token（加密渠道），并说明计费与数据保留", "我方插件 capture-to-asset 会把 3–8 张环绕照片（data URL）、名称、宽 / 深 / 高 mm POST 过去。响应 JSON 必须包含：glb_url（公网 https）、point_count、license、attribution（可选 confidence）；localhost / 内网地址会被拒绝；单次超时 120 s。配置项：DESIGN_GAUSSIAN_PROVIDER_URL、DESIGN_GAUSSIAN_PROVIDER_TOKEN"],
            ["C splat 文件", ".ply / .spz / .splat 原始文件 + 元数据 + 至少 2 张参考渲染图", "说明：本机 Blender 5.2.0 LTS 已实测没有原生 Gaussian Splat 导入 / 渲染（import_scene 仅支持 glTF；wm.ply_import 只读 mesh PLY）。splat 目前只能作为参考或经外部工具转 mesh，不能直接进 Blender 成图"],
        ],
        widths=[3.4, 5.2, 8.4],
        size=9,
        first_col_bold=True,
    )
    bullet(doc, "若选 B：请附接口的请求 / 响应示例、鉴权方式、并发 / 频率限制、失败重试策略、数据是否留存及保留期限。")
    bullet(doc, "若无法提供以上任一项：请在回传时注明“暂无”，我方保持“照片 → 占位几何并明确标注”的现状，不伪造高斯模型。")

    # ---------------- 5 H4 / H5 ----------------
    heading(doc, "五、H4 外部搜索 API 与 H5 视觉模型端点")
    heading(doc, "5.1 H4 外部搜索（三选一）", level=2)
    add_table(
        doc,
        ["选项", "需要提供", "配置项（写入 .env，不进文档）"],
        [
            ["Serper", "https://google.serper.dev/search 的 API Key", "DESIGN_SOURCING_PROVIDER=http；DESIGN_SOURCING_SEARCH_URL=…；DESIGN_SOURCING_SEARCH_ADAPTER=serper；DESIGN_SOURCING_API_KEY=<key>"],
            ["Tavily", "https://api.tavily.com/search 的 API Key", "同上，ADAPTER=tavily"],
            ["SearXNG（自建）", "实例的 JSON 搜索地址（公网 https，不含内嵌账号密码）", "同上，ADAPTER=searxng；如需鉴权另给 DESIGN_SOURCING_API_KEY"],
        ],
        widths=[2.6, 5.4, 9.0],
        size=9,
        first_col_bold=True,
    )
    bullet(doc, "验收：查询“源氏木语 H314R01”返回 ≥1 条带来源 URL 的候选；查询“顾家 沙发”返回多条；结果标记为“外部搜索未核验”，需人工复核尺寸 / 价格；系统不抓取淘宝 / 京东受限页面、不绕过登录或验证码。")
    bullet(doc, "合规：请确认所选服务条款允许本用途、允许的请求频率、数据保留政策；**API Key 请通过密码管理器或加密渠道交付，不要写进本对接单或聊天记录**。")
    bullet(doc, "当前状态：DESIGN_SOURCING_PROVIDER=disabled，仅本地 21 条公开快照（家具 13 / 地板 8），外部适配器未用真实 Key 实测。")

    heading(doc, "5.2 H5 视觉理解模型（可选）", level=2)
    bullet(doc, "需要：OpenAI 兼容 base_url、model、api_key（可选 app_id、label）；模型需支持图像输入。")
    bullet(doc, "配置项：DESIGN_VISION_AGENT_MODE=openai_compatible、DESIGN_VISION_AGENT_BASE_URL、DESIGN_VISION_AGENT_API_KEY、DESIGN_VISION_AGENT_MODEL、DESIGN_VISION_AGENT_APP_ID。")
    bullet(doc, "验收：GET /v1/vision/status 返回启用；对一张户型图 / 商品图的探针返回结构化结果且不泄露密钥。")
    bullet(doc, "当前状态：disabled（外部模型服务当前无可用视觉模型），图片识别走规则 / 占位并明确标注。")

    # ---------------- 6 reject reasons ----------------
    heading(doc, "六、退回常见原因（自查清单）")
    add_table(
        doc,
        ["现象", "原因", "修正方式"],
        [
            ["入库被拒：authorization_evidence 不能为空 / 缺 license_scope 字段", "授权材料不全", "补授权证据文件与许可范围（见 2.3）"],
            ["入库被拒：product_url 必须为淘宝 / 天猫链接", "链接是占位、官网或第三方", "填真实商品链接，或把 source_type 改为实际来源"],
            ["入库被拒：尺寸过小 / 过大不合理", "按毫米建模未换算成米，或未归一", "模型按 glTF 米制导出；dimensions_mm 填毫米"],
            ["入库被拒：落地 / 居中容差超限", "原点不在底部中心、模型悬空", "在建模软件里把底部中心设为原点后重导出"],
            ["入库被拒：三角面数超过预算", "模型未减面", "减面到 ≤150,000 并附 LOD；上限 500,000"],
            ["入库被拒：贴图丢失 / 超过 24 MB", "外部贴图未随包、贴图过大", "贴图放同目录并压到 24 MB 以内（建议 ≤8 MB）"],
            ["入库成功但不渲染", "仅 auto_validated 未人工批准；或授权过期 / 已撤回", "等审核通过 --approve；或续期后重新批准"],
            ["选品搜不到结果", "外部搜索未配置或 Key 无效", "配置 H4；本地快照仅 21 条"],
            ["3DGS 生成不了真实模型", "未配置 provider", "按 H3 提供 provider 或 mesh glTF"],
            ["地板贴图有接缝 / 发灰", "非无缝、颜色空间错误", "albedo 用 sRGB，normal / roughness 用线性，重新做无缝处理"],
        ],
        widths=[5.4, 4.4, 7.2],
        size=8.8,
    )

    # ---------------- 7 process ----------------
    heading(doc, "七、交付方式、验收流程与时限")
    numbered(doc, "**交付**：按 incoming/H1|H2|H3/<id>/ 目录放置；每批附 delivery_manifest.csv（文件名、SHA-256、授权到期日）。大文件可用加密压缩包 + 校验值。")
    numbered(doc, "**自动校验**（我方，收到后 1 个工作日内）：格式、尺寸、原点、面数、贴图、授权字段完整性；不合格项逐条列出退回原因。")
    numbered(doc, "**人工审核**：核对授权证据与许可范围是否覆盖使用方式；必要时请贵部门补充说明。")
    numbered(doc, "**批准与生效**：--approve 后进入渲染门禁，工作台与 Blender 自动替换对应资产，并出对比图。")
    numbered(doc, "**反馈**：书面回执（通过清单 / 退回清单 / 待补项）；授权到期前 30 天提醒续期，到期或撤回自动停用并回退。")
    note_box(doc, "批次建议：", "第一批先交 1–2 件最有代表性的真实商品（如三人位沙发或茶几）+ 1–2 款品牌地板贴图，跑通全链路后再批量交付。")

    # ---------------- 8 sign-off ----------------
    heading(doc, "八、双方确认")
    add_table(
        doc,
        ["角色", "单位 / 部门", "姓名", "签字", "日期"],
        [
            ["发起方（Residential Design项目负责人）", "", "", "", ""],
            ["接收部门负责人", "", "", "", ""],
            ["对接执行人", "", "", "", ""],
        ],
        widths=[4.2, 3.4, 2.6, 3.2, 3.0],
        size=10,
        first_col_bold=True,
    )
    body(doc, "备注：______________________________________________________________________________________", size=10, color=GREY)

    heading(doc, "附件与相关文件")
    for line in (
        "元数据模板：docs/handoff/templates/real_product_meta.template.json",
        "地板样本登记表：docs/handoff/templates/flooring_pbr_intake_template.csv",
        "交付清单模板：docs/handoff/templates/delivery_manifest_template.csv",
        "入库规范：docs/assets/real-product-asset-spec.md（§10 渲染门禁与绑定）、docs/assets/README.md",
        "地板库：docs/assets/flooring-library.md；品牌选品：docs/sourcing/brand-sourcing.md",
        "视觉智能体环境变量说明：.env.example",
        "验收报告：docs/qa/acceptance-report-v0.4.0.md",
    ):
        bullet(doc, line, size=9.5)

    doc.save(str(OUT))
    return OUT


if __name__ == "__main__":
    path = build()
    print(f"saved {path} ({path.stat().st_size:,} bytes)")
