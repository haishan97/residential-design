"""Build the publicity brief (.docx) for Residential Design v0.4.0.

Run with a Python that has python-docx, e.g.:
    E:\\anaconda3\\python.exe docs\\publicity\\build_publicity_docx.py
"""
from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

OUT = Path(__file__).resolve().parent / "宣传部演示视频与宣传物料对接清单.docx"
FONT = "Microsoft YaHei"
INK = RGBColor(0x1D, 0x1C, 0x19)
BROWN = RGBColor(0x6B, 0x4A, 0x2F)
GREY = RGBColor(0x6E, 0x68, 0x5E)
RED = RGBColor(0x9B, 0x2C, 0x2C)
HEADER_FILL = "EFE7DA"
NOTE_FILL = "FBF3E6"
WARN_FILL = "FBEAEA"


def font(run, size=10.5, bold=None, color=None):
    run.font.name = FONT
    run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color is not None:
        run.font.color.rgb = color
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), FONT)
    rfonts.set(qn("w:ascii"), FONT)
    rfonts.set(qn("w:hAnsi"), FONT)


def shade(pr, fill):
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    pr.append(shd)


def cell_text(cell, text, size=9, bold=False, color=INK):
    cell.text = ""
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(1)
    p.paragraph_format.space_before = Pt(1)
    p.paragraph_format.line_spacing = 1.12
    for i, line in enumerate(str(text).replace("`", "").split("\n")):
        if i:
            p.add_run().add_break()
        font(p.add_run(line), size=size, bold=bold, color=color)


def table(doc, headers, rows, widths, size=9, header_size=9, first_col_bold=False):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    t._tbl.tblPr.append(layout)
    for i, h in enumerate(headers):
        c = t.rows[0].cells[i]
        cell_text(c, h, size=header_size, bold=True, color=BROWN)
        shade(c._tc.get_or_add_tcPr(), HEADER_FILL)
    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cell_text(cells[i], v, size=size, bold=(first_col_bold and i == 0))
    for r in t.rows:
        for i, w in enumerate(widths):
            r.cells[i].width = Cm(w)
    for idx, r in enumerate(t.rows):
        tr_pr = r._tr.get_or_add_trPr()
        tr_pr.append(OxmlElement("w:cantSplit"))
        if idx == 0:
            tr_pr.append(OxmlElement("w:tblHeader"))
    gap = doc.add_paragraph()
    gap.paragraph_format.space_after = Pt(2)
    return t


def h1(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    font(p.add_run(text), size=14, bold=True, color=BROWN)


def h2(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    font(p.add_run(text), size=11.5, bold=True, color=INK)


def para(doc, text, size=10.5, color=INK, space_after=4, bold=False):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = 1.28
    for i, part in enumerate(str(text).split("**")):
        if part:
            font(p.add_run(part), size=size, color=color, bold=(bold or i % 2 == 1))


def bullet(doc, text, size=10.5, color=INK):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.line_spacing = 1.25
    for i, part in enumerate(str(text).replace("`", "").split("**")):
        if part:
            font(p.add_run(part), size=size, color=color, bold=(i % 2 == 1))


def numbered(doc, text, size=10.5):
    p = doc.add_paragraph(style="List Number")
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.line_spacing = 1.25
    for i, part in enumerate(str(text).replace("`", "").split("**")):
        if part:
            font(p.add_run(part), size=size, bold=(i % 2 == 1))


def box(doc, title, text, fill=NOTE_FILL, title_color=BROWN, size=10):
    t = doc.add_table(rows=1, cols=1)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = t.rows[0].cells[0]
    shade(cell._tc.get_or_add_tcPr(), fill)
    cell.text = ""
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.line_spacing = 1.28
    font(p.add_run(title + "  "), size=size, bold=True, color=title_color)
    for i, part in enumerate(str(text).split("**")):
        if part:
            font(p.add_run(part), size=size, bold=(i % 2 == 1))
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for edge in ("top", "left", "bottom", "right"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), "8")
        e.set(qn("w:color"), "D8C7A8" if fill == NOTE_FILL else "D9A0A0")
        borders.append(e)
    tc_pr.append(borders)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def footer(section):
    p = section.footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    font(p.add_run("Residential Design · ZX-PR-001 v1.1 · 宣传部演示视频与宣传物料对接清单 · 第 "), size=8, color=GREY)
    for instr in ("PAGE", "NUMPAGES"):
        if instr == "NUMPAGES":
            font(p.add_run(" 页 / 共 "), size=8, color=GREY)
        fld = OxmlElement("w:fldSimple")
        fld.set(qn("w:instr"), instr)
        r = OxmlElement("w:r")
        t = OxmlElement("w:t")
        t.text = "1"
        r.append(t)
        fld.append(r)
        p._p.append(fld)
    font(p.add_run(" 页"), size=8, color=GREY)


def build():
    doc = Document()
    s = doc.sections[0]
    s.page_width, s.page_height = Cm(21.0), Cm(29.7)
    s.left_margin = s.right_margin = Cm(1.9)
    s.top_margin, s.bottom_margin = Cm(1.8), Cm(1.7)
    footer(s)
    normal = doc.styles["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(10.5)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)

    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(0)
    font(p.add_run("Residential Design · v0.4.0"), size=11, bold=True, color=GREY)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(2)
    font(p.add_run("宣传部 · 演示视频与宣传物料 素材对接清单"), size=21, bold=True, color=BROWN)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(10)
    font(p.add_run("Publicity Brief · ZX-PR-001 v1.1 · 请先读第 4.2 节禁用清单"), size=10, color=GREY)

    table(doc, ["项目", "内容"], [
        ["文档编号 / 版本", "ZX-PR-001 / v1.1（2026-12-22）"],
        ["发起方", "Residential Design 项目组"],
        ["接收部门 / 对接人", "宣传部 ______________________ / ______________________"],
        ["会签", "项目负责人（事实与素材核对）；法务部（建议审核：品牌 / 版权 / 宣传用语）"],
        ["项目仓库", "https://github.com/haishan97/residential-design （Apache-2.0）"],
        ["配套素材包", "docs/publicity/assets/ —— 8 个已确认可公开的文件，约 8.8 MB"],
        ["相关文件", "docs/showcase/key-code.md · docs/legal/public-release-compliance.md · THIRD_PARTY_NOTICES.md"],
    ], [3.4, 13.8], size=9.5, first_col_bold=True)

    box(doc, "红线：",
        "资产部制作或入库的真实商品资产中，有一部分属于**其他品牌**。此类资产一律不得出现在宣传视频、海报、截图或任何宣传物料中。禁用清单见第 4.2 节；可用素材见第 4.1 节。",
        fill=WARN_FILL, title_color=RED, size=10)

    h1(doc, "一、一句话与受众")
    bullet(doc, "**一句话**：Residential Design 把一句话需求变成**可审查的住宅平面、可交互的三维住宅与路径追踪渲染图**。AI 只做语义理解；几何、规则、版本与渲染由确定性引擎产出。")
    bullet(doc, "**受众**：住宅业主与设计爱好者；行业评审、教师与设计机构；开源社区与潜在合作方。")
    bullet(doc, "**基调**：暖纸色、铜棕（#6B4A2F）与墨黑（#2A211A）；克制、专业。节奏：问题 → 融合 → 写实 → 可信 → 开源。")

    h1(doc, "二、核心信息")
    table(doc, ["序", "信息", "证据"], [
        ["1", "融合工作台", "同一份 Scene IR 驱动 CAD 平面、WebGL 三维与 Blender 原生渲染；三种输入：文字需求、户型图、商品型号或品类"],
        ["2", "上手成本低", "Windows 双击 start.bat，离线演示模式无需 API Key；六个插件；桌面与移动自适应；可安装 PWA"],
        ["3", "写实成图", "7 个 Poly Haven CC0 扫描家具与 6 套 CC0 PBR 地板，WebGL 与 Blender 双端生效；EEVEE Next 约 16 秒出 4 视图，Cycles GPU 成图约 160 秒（1600×1024）"],
        ["4", "可信、可审计", "语义智能体只输出 Schema 约束的意图 JSON；规则引擎与穿模审计（三户型 0 违规）；真实商品入库门禁：授权证据、许可范围、到期与撤回；无模型时标注待建模"],
        ["5", "开放、可复现", "Apache-2.0；551 条 pytest；62 项在线 smoke；docs/showcase/key-code.md 公开关键代码与行号"],
    ], [0.9, 3.1, 13.2], size=9, first_col_bold=True)

    h1(doc, "三、演示视频脚本（建议 2 分 10 秒，16:9）")
    para(doc, "画面全部取自 docs/publicity/assets/。不要直接录屏当前工作台，原因见第 4.2 节。静态图使用缓慢推拉、平移与柔和转场。", size=9.5, color=GREY)
    table(doc, ["镜号 / 时间", "画面（素材）", "字幕", "旁白（参考）"], [
        ["01\n0:00–0:10", "黑场 → 标题卡：Residential Design｜一句话，造一个家", "Residential Design · v0.4.0", "如果一句话，就能变成一套能看、能改、能落地的家，会怎样？"],
        ["02\n0:10–0:26", "08_architecture.png 缓慢放大到中部 Scene IR", "一份 Scene IR，驱动三套工具", "很多 AI 设计只给你一张图。Residential Design 把语义、规则、几何、渲染和资产，融进一条确定性流水线。"],
        ["03\n0:26–0:50", "01_cad_workspace.png：需求对话、规则审查、平面图；局部推近规则卡片", "一句话 → 平面 + 规则审查", "说一句三室两厅、封闭厨房、放冰箱。语义智能体只负责听懂；坐标、门窗、净空和版本由确定性引擎生成，每条规则审查都能追溯到出处。"],
        ["04\n0:50–1:08", "02_plugins.png：六个插件列表与输入面板", "六个插件 · 一套工作台", "语音或文字生成平面、户型图识别、商品建模、照片重建、授权家具库、品牌选品与建模请求，都在同一个工作台。（不念任何品牌名与价格）"],
        ["05\n1:08–1:38", "03_cycles_final_living.png → 04_cycles_final_dining.png → 05_cycles_final_bedroom.png → 06_cycles_final_overview.png，每张约 7 秒", "真实扫描家具 · PBR 地板 · 路径追踪", "写实不靠滤镜：Poly Haven 的 CC0 扫描家具、PBR 地板贴图，WebGL 和 Blender 共用同一批模型；Cycles 把光线真正算出来。"],
        ["06\n1:38–1:50", "07_eevee_vs_cycles.png 左右分屏，左下角标注规格", "左 EEVEE Next ≈16 s｜右 Cycles GPU ≈50 s（成图 ≈160 s）", "同一场景、同一机位，实时预览与路径追踪的差别，一眼就能看到。"],
        ["07\n1:50–2:02", "数字卡：74 条路由 · 6 个插件 · 7 个 CC0 模型 · 6 套 PBR 地板 · 0 穿模违规 · 551 条测试 · Apache-2.0；底部致谢滚动", "开源 · 本地优先 · 可复现", "它开源、本地优先、可以自己跑起来；关键代码、验收证据与第三方致谢全部公开。"],
        ["08\n2:02–2:10", "片尾：仓库地址 + 二维码（可选）+ 致谢名单", "github.com/haishan97/residential-design｜Apache-2.0｜AI 辅助设计，结果需专业人员复核", "Residential Design。让每个人，都能把想法变成一个家。"],
    ], [1.9, 4.6, 4.4, 6.3], size=8.3)

    box(doc, "口播与字幕要求：",
        "渲染图必须标注“**计算机渲染示意图，非实景照片**”，不要称其为 3DGS、实拍或真实客户案例；AI 输出必须标注“**AI 辅助设计，结果需具备资质的专业人员复核**”；全程不出现任何真实品牌名称、型号、价格、Logo、商品图或品牌资产画面。",
        fill=NOTE_FILL, title_color=BROWN, size=9.5)

    h1(doc, "四、素材使用规则")
    h2(doc, "4.1 可以使用（只从 docs/publicity/assets/ 取）")
    table(doc, ["文件", "内容", "建议用途"], [
        ["01_cad_workspace.png", "CAD 工作台：需求对话、规则审查、平面图（1440×900）", "镜 03 / 海报"],
        ["02_plugins.png", "插件工作台：6 个插件列表（1440×900）", "镜 04"],
        ["03_cycles_final_living.png", "Cycles 客厅成图（1600×1024）", "镜 05 / 主视觉"],
        ["04_cycles_final_dining.png", "Cycles 餐区成图（玻璃球吊灯）", "镜 05"],
        ["05_cycles_final_bedroom.png", "Cycles 卧室成图", "镜 05"],
        ["06_cycles_final_overview.png", "Cycles 鸟瞰成图", "镜 05 / 结尾"],
        ["07_eevee_vs_cycles.png", "EEVEE Next 与 Cycles GPU 对比", "镜 06"],
        ["08_architecture.png", "融合架构图（1280×860）", "镜 02 / 海报信息图"],
    ], [5.2, 8.2, 3.8], size=8.8, first_col_bold=True)
    para(doc, "8 个文件合计约 8.8 MB，均为项目自有截图、成图或 CC0 素材渲染结果，可公开传播。需要新截图或更高分辨率：向项目组申请，由项目组在隔离的 CC0 演示环境重新采集；宣传部不要自行录屏。", size=9, color=GREY)

    h2(doc, "4.2 禁用清单（任何宣传物料都不得出现）")
    table(doc, ["禁用内容", "位置 / 例子", "原因"], [
        ["资产部制作或入库的其他品牌真实资产", "src/residential_design/web/assets/real_products/ 下的模型、贴图、商品图；首个入库的 Wayfair 沙发等", "属于其他品牌商品，负责人明确要求不展示；CC BY 允许再分发，宣传使用仍需单独确认"],
        ["真实资产验证截图", "docs/qa/real-assets-alignment/ 下的任何截图", "画面主体为其他品牌真实商品"],
        ["当前工作台的实时录屏", "直接打开 http://127.0.0.1:8000/ 或 :8001/ 录屏", "旗舰项目已绑定真实商品沙发，实时画面会显示该品牌资产；如需动态演示，由项目组先撤回真实资产或启用隔离 CC0 环境"],
        ["品牌选品结果界面与品牌信息", "任何品牌名称、型号、价格、Logo、官网或商品页截图", "涉及第三方商标与商品信息；宣传中不作指名展示"],
        ["品牌地板实物贴图（未来到位后）", "任何品牌授权贴图或样本", "待授权与法务确认；当前仓库内不存在"],
        ["本地 测试/ 目录任何内容", "第三方付费样板间资料（设计公司或开发商名称、PPT、效果图、施工图、官方摄影、RAR）", "来源不合规、版权不明；严禁用于物料、截图背景或录屏"],
        ["未审素材与内部文件", "incoming/、真实授权书或合同、对接单整页、内部聊天记录、.env、API Key 或 Token", "隐私与安全"],
        ["虚假或误导表述", "“3DGS 实拍级”“完全替代设计师”“与某品牌官方合作、授权或代言”“100% 真实商品模型”", "与事实不符或误导；3DGS 未接入真实渲染"],
    ], [3.4, 6.8, 7.0], size=8.5, first_col_bold=True)

    h2(doc, "4.3 文案口径")
    bullet(doc, "推荐：AI 只做语义理解，几何与规则由确定性引擎生成；一份 Scene IR，三端同步；真实扫描家具、PBR 地板与路径追踪；授权证据、人工审核与到期撤回；开源（Apache-2.0）、本地优先、可复现。", size=9.5)
    bullet(doc, "必须标注：渲染图为“计算机渲染示意图，非实景照片”；AI 输出“需专业人员复核”。", size=9.5)
    bullet(doc, "避免绝对化用语（最先进、第一、唯一、100%、零误差、完全自动）；避免承诺施工图、结构、消防或燃气安全结论；避免暗示与任何品牌、平台或学校的合作与背书。", size=9.5)
    bullet(doc, "可引用数字（截至 2026-12-22）：API 路由 74；内置插件 6；CC0 家具模型 7 个（38 个文件，61,831 三角面）；CC0 PBR 地板 6 套（24 张贴图）；穿模审计三户型 0 违规；pytest 551 条通过；在线 smoke 62 项；EEVEE ≈16 秒、Cycles 标准 ≈50 秒、Cycles 成图 ≈160 秒（旗舰 4 视图，GTX 1070）。", size=9.5)

    h1(doc, "五、片尾致谢与引用（必须出现）")
    box(doc, "建议片尾字幕（约 8–10 秒滚动，或分两屏）：",
        "Residential Design 站在许多优秀开源工作的肩膀上，特别致谢：Poly Haven 与作者 Dimitrios Savva、Jenelle van Heerden、Sergej Majboroda、Rob Tuytel、Amal Kumar、Vibrant Nordic、Kuutti Siitonen、Amin、Patrik Pangerl、James Ray Cock（CC0 家具模型与 PBR 贴图）；three.js 社区、Lucide 图标、Khronos Group（glTF 规范与示例资产）；Blender Foundation（EEVEE Next 与 Cycles）；FastAPI、Pydantic、Shapely、Pillow、ezdxf、ReportLab 等开源依赖的维护者。代码以 Apache-2.0 开源；第三方素材许可与署名详见 THIRD_PARTY_NOTICES.md。",
        fill=NOTE_FILL, size=9.5)
    bullet(doc, "画面中若出现具体素材，建议在片尾列出该素材名与作者；CC0 不强制署名，我们主动致谢。", size=9.5)
    bullet(doc, "不得删改 THIRD_PARTY_NOTICES.md 中的版权与许可文本后再分发。", size=9.5)

    h1(doc, "六、物料规格与交付")
    table(doc, ["项目", "要求"], [
        ["主视频", "16:9，1920×1080 或 3840×2160，MP4 / H.264，≥25 fps，建议 2–3 分钟"],
        ["竖版短视频（可选）", "9:16，1080×1920，60–90 秒，取镜 01、03、05、06、07 重剪"],
        ["海报 / 长图", "≥300 dpi；暖纸底 #FBF8F2、铜棕 #6B4A2F、墨黑 #2A211A；架构图可用 08_architecture.png，SVG 原版向项目组索取"],
        ["图片处理", "保持原始比例，不拉伸，不裁掉界面关键信息；Cycles 成图为 1600×1024，适合加暖纸留白排版"],
        ["字体", "中文思源黑体或微软雅黑；数字与英文用 Times New Roman 或 Inter；避免未授权商用字体"],
        ["字幕", "简体中文为主，英文可选；关键句与第 2 节一致"],
        ["音乐 / 音效", "仅用自制或明确免版税素材，保留授权记录；不使用影视或游戏原声"],
        ["二维码", "仅链接到 GitHub 仓库主页；发布前实际扫码验证"],
        ["交付物", "成片 MP4、竖版（可选）、海报源文件与导出图、字幕文本、使用素材清单（逐条标注来自 docs/publicity/assets/）"],
    ], [3.2, 14.0], size=9, first_col_bold=True)

    h1(doc, "七、审批流程")
    numbered(doc, "**宣传部**：按本清单完成初稿（视频、海报、文案），附使用素材清单与 BGM 授权记录。", size=9.5)
    numbered(doc, "**项目负责人**：核对事实数字、素材是否全部来自 docs/publicity/assets/、是否误入禁用清单（1 个工作日）。", size=9.5)
    numbered(doc, "**法务部**：审核品牌与商标、版权、宣传用语与隐私（建议 2 个工作日，见第 8 节）。", size=9.5)
    numbered(doc, "**发布**：通过后由宣传部发布；新增素材或改文案需重新走第 2–3 步。", size=9.5)

    h1(doc, "八、要不要法务部审核？——需要")
    para(doc, "开源不等于免审。Apache-2.0 只解决代码的版权与专利授权；宣传物料还会触及商标、第三方素材、广告法与隐私。建议法务部重点审核：", size=10)
    for line in (
        "品牌名称、型号与价格是否可在宣传中出现（当前口径：不出现）；“品牌选品”功能的介绍是否需加“非官方、不构成授权或合作”的免责声明；",
        "CC BY 4.0 资产虽已入库且可再分发，宣传中是否完全不展示；THIRD_PARTY_NOTICES.md 的署名是否满足 CC BY 要求；",
        "宣传用语是否违反广告法（绝对化用语、效果承诺、误导性对比）；“计算机渲染示意图”“AI 辅助设计需专业人员复核”等标注是否到位；",
        "截图中的演示项目名“澄园 128 平方米新房”是否可用（如为真实楼盘名需脱敏替换）；是否含真实客户信息；",
        "致谢名单、第三方许可文本与字体、BGM 授权是否齐全；",
        "未来品牌资产到位后，授权范围是否覆盖“对外宣传展示”（仅内部使用或效果图授权不等于可公开宣传）。",
    ):
        bullet(doc, line, size=9.5)
    para(doc, "更完整的合规评估见 docs/legal/public-release-compliance.md。", size=9, color=GREY)

    h1(doc, "九、双方确认")
    table(doc, ["角色", "姓名", "签字", "日期"], [
        ["项目负责人（发起方）", "", "", ""],
        ["宣传部对接人", "", "", ""],
        ["法务部审核（建议）", "", "", ""],
    ], [5.2, 3.8, 4.4, 3.8], size=10, first_col_bold=True)
    para(doc, "备注：______________________________________________________________________________________", size=10, color=GREY)
    para(doc, "附件：docs/publicity/assets/（8 个可公开素材文件）；docs/publicity/assets/README.txt；docs/showcase/key-code.md；docs/showcase/architecture.svg。", size=9, color=GREY)

    doc.save(str(OUT))
    return OUT


if __name__ == "__main__":
    path = build()
    print(f"saved {path.name} ({path.stat().st_size:,} bytes)")
