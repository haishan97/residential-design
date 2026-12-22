# Residential Design｜零基础 Git 上手指南

> **写给谁**：项目的非技术负责人，以及第一次接触 Git 的同事。不需要编程基础，照着复制命令即可。
> **适用环境**：Windows + PowerShell，仓库 `E:\residential-design`，主分支 `main`，远程 `origin` = `https://github.com/haishan97/residential-design.git`。
> **核对时间**：2026-12-22 11:32（当时本指南两个文件尚未写入，团队其他成员仍在写文件，所以数字会小幅变动；命令输出以你运行时为准）。
> **安全标签**：`【只读】` 不改任何东西；`【联网只读】` 只下载远程更新到本机 `.git`，不改工作台文件；`【写入本地】` 只改本机仓库，别人看不到；`【上传云端】` 会发到 GitHub，别人能看到；`【危险】` 可能丢改动或破坏共享历史，先问 AI。

## 目录

- [一、先讲清楚：Git 是什么](#s1)
- [二、我们项目现在到底是什么状况](#s2)
- [三、用 VS Code 看改动和提交（推荐非技术用户）](#s3)
- [四、用命令行看：先学这 6 条只读命令](#s4)
- [五、怎么提交（commit）与推送（push）](#s5)
- [六、别人改了同一处怎么办（冲突）](#s6)
- [七、做错了怎么退回（安全网）](#s7)
- [八、分支与 Pull Request（给未来贡献者）](#s8)
- [九、项目红线与每日 5 分钟流程](#s9)
- [十、常见问题 FAQ](#s10)
- [十一、随时可以问 AI：提问模板](#s11)
- [附：关键命令速查表](#s12)

<a id="s1"></a>
## 一、先讲清楚：Git 是什么

把 Git 想成给项目做"带时间机器的存档柜"。你每天在设计工作台上改东西，Git 负责在你想存档的时刻拍一张快照，并记住谁、什么时候、为什么改。它分四层：

| 层 | 比喻 | Git 里叫什么 | 在哪里 | 你做什么 |
|---|---|---|---|---|
| 1 | **工作台**：摊开正在改的图纸和文件 | 工作区（working tree） | `E:\residential-design` 里除了 `.git` 之外你看到的文件 | 写文档、改代码、加图片 |
| 2 | **打包盒**：挑出这次想存档的改动，贴好清单 | 暂存区（staging area / index） | `.git\index` | `git add` 把改动放进来；还没真正存档 |
| 3 | **家里的存档柜**：一盒一盒永久收好 | 本地仓库（local repository） | `.git` 文件夹 | `git commit` 生成一个存档点；断网也在，但别人看不到 |
| 4 | **公司共享存档柜**：大家都能取阅 | 远程仓库（remote repository） | GitHub 上的 `origin/main` | `git push` 上传本地存档；`git fetch` / `git pull` 获取别人的存档 |

```text
工作台(工作区) --git add--> 打包盒(暂存区) --git commit--> 本地存档柜 --git push--> GitHub(远程)
     ^                                                        |
     +---------------- 别人 push 的更新 <-- git fetch/pull ----+
```

- **commit（提交）= 一个存档点**。它有一个短编号（如 `5f2b9c8`）、作者、时间和一句说明。以后随时能翻到它、对比它、甚至退回它。
- **push（推送）= 上传存档点**。只把已经 commit 的内容传上去；工作台上没打包、没存档的东西不会被上传。
- **fetch（获取）= 只看云端有没有新存档**，把"最新目录"抄回本地，不动你的工作台；**pull（拉取）= fetch + 把别人的存档合并进你的分支**，会改你的工作台文件。
- **main（主分支）**是项目的主存档线；**HEAD** 表示"你现在站在哪个存档点"；**origin/main** 是 Git 在你电脑上记的"上次联系的云端 main 长什么样"，不联网它不会自己变新。

一句话记住：**add 是装盒，commit 是存档，push 是寄给云端。**

<a id="s2"></a>
## 二、我们项目现在到底是什么状况

以下全部来自 2026-12-22 11:32 前后的只读命令核对，不是猜测。

| 核对项 | 实际结果 | 怎么理解 |
|---|---|---|
| Git 版本 / 分支 | Git `2.46.0.windows.1`；当前分支 `main`，跟踪 `origin/main` | `git branch -vv` 里带 `*` 的是当前分支 |
| 远程地址 | `origin` 的 fetch 和 push 都是 `https://github.com/haishan97/residential-design.git` | `git remote -v` |
| 本地最后存档 | `5f2b9c8`，2026-09-30 11:08:32 +0800，`dev <dev@local>`，`feat(design): lifestyle layout engine, aesthetic scoring, refine loop, style variants, PBR materials` | `git log -1`；main 一共 18 个提交，没有标签（tag） |
| 云端 main（本机缓存） | 也是 `5f2b9c8`；`origin/main` 记录最后一次更新是 2026-09-30 11:08:44，由 push 更新 | 本次没有运行 fetch；若之后有人推送，需 fetch 后才知道 |
| 本地领先/落后 | `git rev-list --left-right --count origin/main...HEAD` 输出 `0  0`；`git status -sb` 第一行 `## main...origin/main` | 左边=云端有而你没有的提交数，右边=你有而云端没有的提交数。**目前已提交部分完全同步，还没有"待推送的提交"** |
| 暂存区 | 空（`git diff --cached` 无输出） | 还没有任何东西被装进打包盒 |
| 工作区改动 | `git status --short` 默认 **111 项**：`M` 修改 30 项、`D` 删除 2 项、`??` 未跟踪 79 项 | `M`=已跟踪文件被改；`D`=已跟踪文件被删（当前是 `src/residential_design/providers.py` 和 `tests/test_providers.py`，请负责人确认是有意重构）；`??`=Git 从没管过的新文件/新目录 |
| 展开后的真实文件量 | `git status --short --untracked-files=all` 共 **433 项** = 32 个已跟踪改动 + 401 个未跟踪文件 | 默认视图把整个未跟踪目录折叠成一项（如 `?? docs/`），不是文件少 |
| 已跟踪改动的规模 | `git diff --shortstat`：`32 files changed, 10525 insertions(+), 4691 deletions(-)` | 只统计已跟踪的 30 个修改 + 2 个删除；**401 个新文件的行数还没算进去** |
| 版本号对比 | 当前 `pyproject.toml`：`version = "0.4.0"`；HEAD 里同文件是 `version = "0.1.0"`；当前 `README.md` 写有 `v0.4.0 专业增强（2026-12-22，Release Candidate）` 与 `v0.3.0 专业产品化升级（2026-12-21）` | 版本升级只存在于工作台，尚未进入任何存档点 |
| 账号与身份 | `gh auth status`：已登录 `github.com`，账号 `haishan97`，Git 协议 https；但仓库本地 `.git/config` 里 `user.name=dev`、`user.email=dev@local` | 推送账号没问题；提交作者身份是占位值，公开前建议改成真实身份（见 FAQ 第 2 条） |
| 工具 | `D:\Microsoft VS Code\bin\code.cmd` 存在；`git-gui`、`gitk` 可用；系统级 `core.autocrlf=true` | VS Code 可直接打开；行尾自动转换的提示属正常（见 FAQ 第 7 条） |

**用大白话概括现在的状况：**

1. **GitHub 上（按本机最后记录）还停在 9 月 30 日的旧存档 `5f2b9c8`。** 此后 v0.3.0、v0.4.0 的所有工作——包括 `src/residential_design/plugins/`、`src/residential_design/web/assets/`、`docs/`、`tests/`、`platforms/`、`scripts/` 等新增内容——全都只在你这台电脑的工作台上，**既没装盒也没存档**。此刻就算把仓库设为公开，别人看到的仍是旧版本；电脑出故障，这些改动也没有存档可恢复。`git status` 的 `D`、`M`、`??` 三行加起来 111 项，就是这个意思。
2. **本地 main 没有"领先云端"的提交。** `0 0` 说明已提交的历史与云端缓存一模一样；不是"我有 100 个提交没推"，而是"有约 400 个新文件 + 32 个文件改动没提交"。
3. **首次公开所需的开源文件也还没提交。** `LICENSE`（Apache License 2.0 全文）、`NOTICE`、`CITATION.cff`、`CONTRIBUTING.md`、`CODE_OF_CONDUCT.md`、`SECURITY.md`、`Dockerfile`、`docker-compose.yml` 等目前都是未跟踪的新文件。正确顺序是：**核对红线 → 提交 → 推送 → 再公开仓库**。
4. **`.gitignore` 本身也被修改了，且尚未提交。** 它现在就在本机生效，所以下面这些目录不会出现在 `git status` 里（`git check-ignore -v` 实测）：`.env`、`.env.*`、`.venv/`、`__pycache__/`、`tmp/`、`output/`、`dist/`、`out/`、`data/runtime/`、`backups/`、`incoming/`、`测试/`、`ops/`、`*.db`、`*.log`、`*.keystore`、`platforms/android/build/`、`platforms/android/debug.keystore` 等。`git ls-files` 确认：红线目录里**当前没有任何已跟踪文件**；真实 `.env` 存在但被忽略；`git stash` 为空。
5. **三个容易踩的细节。** ① `.env.example` 是早已被跟踪的模板文件（本次只读抽查显示其密钥类字段为占位符样式），虽然匹配 `.env.*`，`.gitignore` 对已跟踪文件无效，所以它仍显示 `M`，提交前要看它的 diff，确保没有真实 Key。② 忽略规则里的 `ops/` 同时匹配到了 `docs/ops/`，该子目录当前也被忽略。③ 根目录的 `prototypes/` 没被忽略，里面有两个未跟踪 HTML（`Residential Design-住宅设计工作台.html`、`远程家具素材-流式加载.html`），要不要公开提交需负责人拍板，不能闭眼 `git add -A`。
6. **另有两条"别的存档线"，不要误操作。** `git worktree list` 显示：除了 `E:/residential-design`（main），本机还有本地分支 `feat/desktop-object-tour`，最新提交 `4fb450e`（2026-12-09 20:51:58 +0800，`feat(desktop): product-image object studio and indoor walkthrough`），检出在 `C:/Users/<用户名>/.zcode/worktrees/6e8d/residential-design`；它比 main 多 1 个提交（相对分叉点 57 个文件 +8437/-65），**没有合并进 main，也没有对应的远程分支**。另有一个分离 HEAD 的 worktree `C:/Users/<用户名>/.zcode/worktrees/cec1/residential-design` 停在 `5f2b9c8`。它们是其他工具/会话建的工作台，不在当前目录的 `git status` 里；不要删除 worktree，也不要擅自合并或推送那个分支，先让维护者确认它是否还要保留。远程跟踪引用里还留着早期 PR 的 `origin/suggest-improvements-44991`（已并入 main）和 `origin/revert-1-suggest-improvements-44991`，属于历史书签，同样以最后一次联网记录为准。

<a id="s3"></a>
## 三、用 VS Code 看改动和提交（推荐非技术用户）

VS Code 把 Git 变成了鼠标点点点的界面，适合先建立感觉。以下按钮同时给中文 / 英文名（看你的界面语言）。

1. **打开仓库**：在 PowerShell 运行 `code E:\residential-design`。它只打开窗口，不改文件。若问"是否信任此文件夹作者"，选信任（这是你自己的项目）。
2. **点左侧活动栏的"源代码管理 / Source Control"图标**（像树杈分叉的图标；快捷键 `Ctrl+Shift+G`）。图标上的数字徽标就是改动数量，目前会很多。也可以按 `Ctrl+Shift+P` 输入 `View: Show Source Control`。
3. **看"更改 / Changes"列表**：每个文件左边有字母——`M` 已修改、`D` 已删除、`U` 未跟踪的新文件。这里只列 Git 管理的改动；被 `.gitignore` 忽略的 `.env`、`tmp/`、`output/` 等不会出现。列表很长时用上方筛选框输入文件名，例如 `README` 或 `api.py`。
4. **点一个文件看左右对比**：左边是旧版本（红色高亮 = 被删掉的旧行），右边是新版本（绿色高亮 = 新加的行）。未跟踪的新文件点开通常整篇显示为新增。图片、模型等二进制文件不能逐行比，但同样可以暂存。
5. **暂存（装盒）**：鼠标移到某个文件上，点右边的 `+`（暂存更改 / Stage Changes），它移到"暂存的更改 / Staged Changes"。想**全部暂存**：把鼠标移到"更改 / Changes"标题行，点右侧 `+`。想撤回暂存：点 `-`（取消暂存 / Unstage Changes）。**本仓库在第一次大提交前，请逐个确认，不要直接全部暂存。**
6. **写提交说明并提交**：在列表上方"消息 / Message"输入框写一句说明，例如 `docs(onboarding): 添加零基础 Git 上手指南和速查卡`，然后点蓝色"提交 / Commit"（或输入框里按 `Ctrl+Enter`）。只有**暂存的更改**会进入这次存档，没暂存的仍留在"更改"里。若什么都没暂存，VS Code 可能问"是否暂存所有更改并直接提交"——本仓库不要随手点同意，先取消再挑选。
7. **推送**：提交后改动从列表消失，状态栏同步图标出现"传出"数字。点"同步更改 / Sync Changes"（拉取后再推送）或点 `...` 菜单选"推送 / Push"。只想上传、不想合并别人东西时用 Push。新分支第一次推送会显示"发布分支 / Publish Branch"。当前 main 已关联 `origin/main`，正常点同步即可。
8. **看提交历史（时间线）**：打开左侧"文件资源管理器 / Explorer"，展开侧栏底部的"时间线 / Timeline"，能看到当前文件的提交记录；点某条记录可看那次改了什么。想看整个仓库的历史，可用终端 `git log --oneline -10`，或运行 `gitk --all` 打开图形历史窗口（只读，关掉窗口即退出）。每次 commit 后"时间线"会多一条记录；未提交的改动不会出现在历史里。
9. **看"传入 / 传出"（别人推了什么）**：先让 VS Code 获取远程更新：点源代码管理面板 `...` 菜单里的"获取 / Fetch"（不同版本位置略有差异），或直接在终端运行 `git fetch origin`。之后在分支名附近通常会显示"传入 / Incoming"和"传出 / Outgoing"分组（若没有，可看状态栏同步图标旁的数字，或用第四节的命令）。**传入**=云端有、你本地还没有的提交，通常就是别人推的；点开某条能看到它改了哪些文件，红色旧、绿色新。**传出**=你已 commit 但还没 push 的提交。只查看时请用 Fetch/获取，不要点同步。

> 小贴士：`git gui` 也能用鼠标暂存和提交；`gitk --all` 能看所有分支的历史图。两者都是 Git for Windows 自带，不需要安装。

<a id="s4"></a>
## 四、用命令行看：先学这 6 条只读命令

先进入仓库，之后的命令都在这个目录运行：

```powershell
cd E:\residential-design
```

**① `git status` —— 看"现在手里有什么"【只读】**

```powershell
git status
git status --short
git -c core.quotepath=false status --short   # 中文文件名正常显示，只对本次命令生效
```

- 长格式会说 `On branch main`、`Your branch is up to date with 'origin/main'.`，再分"Changes to be committed（已暂存）""Changes not staged for commit（改了没暂存）""Untracked files（未跟踪）"。
- 短格式两列字母：第一列=暂存区状态，第二列=工作区状态。` M` 表示工作区改了还没暂存；`M ` 表示已暂存；`D` 表示删除；`??` 表示新文件尚未被 Git 跟踪。
- 短格式默认把未跟踪目录折叠成一行；加 `--untracked-files=all` 才逐个文件列出（这就是 111 项和 433 项的区别）。**提交前、推送前都先看它。**

**② `git diff` —— 看"到底改了哪几行"【只读】**

```powershell
git diff
git diff -- src/residential_design/api.py   # 只看一个已跟踪文件
```

- 它比较的是**工作区 vs 暂存区**，只显示已跟踪文件的未暂存改动，不显示 `??` 新文件。
- 读法：`diff --git a/文件名 b/文件名` 是文件头；`@@ -旧行号,+新行号 @@` 是改动位置；行首 `-`（通常红色）是被删掉的旧行，`+`（通常绿色）是新加的行。
- 输出很长时会进入分页器，按 `q` 退出，方向键或空格翻页。行尾出现 `warning: ... LF will be replaced by CRLF` 是正常提醒，不是报错。
- 暂存之后想看"打包盒里装了什么"，用 `git diff --cached`（只读）。

**③ `git diff --stat` —— 看"改了哪些文件、各改多少行"【只读】**

```powershell
git diff --stat
```

每个文件一行，后面用 `+` / `-` 画改动量，最后一行汇总。当前实测汇总为 `32 files changed, 10525 insertions(+), 4691 deletions(-)`。它只统计已跟踪的 32 个文件；401 个未跟踪新文件不在内，要用 `git status` 看。

**④ `git log --oneline -10` —— 看"最近的存档记录"【只读】**

```powershell
git log --oneline -10
```

每行=`短提交号 + 提交说明`，最新的在最上面。当前前五行应是：

```text
5f2b9c8 feat(design): lifestyle layout engine, aesthetic scoring, refine loop, style variants, PBR materials
ee66b3c fix(store): Python 3.11 compat for merged retry policy
eb477f3 feat(mep): fixture plumbing, system focus mode, top-view ceiling fix
61b82c9 Merge pull request #1 from haishan97/suggest-improvements-44991
0b0aa64 Add .gitignore rules for Python artifacts and temporary files - ...
```

它只显示**已经 commit** 的历史，所以最上面仍是 9 月 30 日的旧存档；你工作台上的改动一条都不会出现，直到你 commit。

**⑤ `git fetch origin` + `git log HEAD..origin/main --oneline` —— 看"别人改了什么"【联网只读 + 只读】**

```powershell
git fetch origin
git log HEAD..origin/main --oneline
```

- `git fetch origin` 只联网下载 GitHub 上的新提交，更新本机的 `origin/main` 书签；**不改你的工作台文件，不合并，不改 main**，安全。没有新内容时通常安静无输出或只提示已是最新。
- `HEAD..origin/main` 意思是"在 origin/main 里、但不在你当前 HEAD 里的提交"。有输出：每一行就是别人新推的提交，从新到旧；没有输出：截至刚才 fetch，云端没有你缺少的提交。当前缓存两者同为 `5f2b9c8`，所以现在是空的。
- 反向 `git log origin/main..HEAD --oneline` 看的是"你已提交但还没推送的"；目前也是空的。当前没跑过 fetch，是为了遵守只读核对约定，你日后可以放心运行。

**⑥ `git diff HEAD origin/main --stat` —— 看"云端和你上次存档的整体差别"【只读】**

```powershell
git diff HEAD origin/main --stat
git rev-list --left-right --count origin/main...HEAD
```

- 比较的是"你最后一次 commit 的存档（HEAD）"和"本机记录的云端 main（origin/main）"，只列差异文件与行数，不改任何东西。当前两者同一提交，所以没有输出；别人推送、你 fetch 之后，这里会列出他们改动的文件。
- 它**不包含你未提交的工作台改动**。第二行数字 `左 右`：左=云端独有提交数，右=本地独有提交数；当前实测 `0  0`。若显示 `2  1`，就是云端多 2 个别人的提交、你本地多 1 个没推的提交，需要先拉取合并再推送。

<a id="s5"></a>
## 五、怎么提交（commit）与推送（push）

提交前记住三句话：**`git add` 只装盒（本地）；`git commit` 只存档到本机（别人仍看不到）；`git push` 才上传到 GitHub。** 下面以"只提交本指南两个新文件"为例，命令都可直接复制：

```powershell
cd E:\residential-design
git status --short
git add docs/onboarding/git-beginner-guide.zh-CN.md docs/onboarding/git-cheatsheet.zh-CN.md
git status --short
git diff --cached --stat
git commit -m "docs(onboarding): 添加零基础 Git 上手指南和速查卡"
git log --oneline -3
git push
git status -sb
```

逐条说明：`status --short`【只读】确认只改/只加了这两个文件；`git add 文件1 文件2`【写入本地·暂存】把它们放进打包盒，再 `status` 会看到绿色的 `A  docs/onboarding/...`；`git diff --cached --stat`【只读】核对打包盒内容；`git commit -m "说明"`【写入本地·存档】生成新存档点并清空暂存区；`git log --oneline -3`【只读】看到最上面多了你的新提交；`git push`【上传云端】把本地新提交传到 GitHub；最后 `status -sb`【只读】应显示 `## main...origin/main` 且不再有 `ahead`，表示已同步。

- **逐个暂存 vs 全部暂存**：`git add README.md docs/onboarding/git-cheatsheet.zh-CN.md` 只装指定文件；`git add -A`【写入本地】会把整个仓库所有修改、删除和未忽略的新文件全部装盒。**本仓库第一次大提交可以一次性提交基线，但前提是已逐项看完 `git status` 和红线清单；不确定时永远优先逐个 `git add`。** 不要用 `git add -f` 强行添加被忽略的文件。`git restore --staged 文件路径` 只把文件移出暂存区、文件内容不动（撤销暂存，保留改动）。
- **提交说明怎么写**：推荐 `类型(可选范围): 一句话说清做了什么`。类型用 `feat`（新功能）、`fix`（修问题）、`docs`（文档）、`test`（测试）、`chore`（杂务/发布/配置）、`refactor`（重构）。一句话用动词开头、说结果，不写"update""改了一下"这类空话。现有历史就是这种风格：`fix(store): Python 3.11 compat for merged retry policy`。
- **当前这次"大提交"的说明示例**（先把身份问题处理好再执行，见 FAQ 第 2 条）：

```powershell
git add -A
git status --short
git commit -m "feat(release): v0.4.0 专业增强与开源发布准备（含 v0.3.0）" -m "工作区包含 v0.3.0 产品化升级、v0.4.0 专业增强，以及 Apache-2.0 开源发布文档；首次公开前的基线提交。"
git log --oneline -3
git push
```

  说明：第一个 `-m` 是标题，第二个 `-m` 是正文；大提交在首次公开前可以接受，因为 v0.3/v0.4 改动已交织在一起，不必强行拆。之后的日常改动请"一件事一个提交"，方便回看和回退。`git add -A` 前务必确认 `prototypes/`、`docs/` 内全部内容、`.env.example` 都符合公开范围。

<a id="s6"></a>
## 六、别人改了同一处怎么办（冲突）

**为什么会有冲突**：你改了 A 文件第 10 行，同事也改了同一段并先推送了。Git 合并时发现两套改法无法同时成立，就停下来让你选。不同文件、或同一文件相隔很远的行，Git 通常会自动合并，不用你管。冲突不是仓库坏了，只是"这里需要人拍板"。

冲突文件里会出现这样的标记：

```text
<<<<<<< HEAD
这里是你当前分支（你）写的内容
=======
这里是传入（别人推送进来）的内容
>>>>>>> origin/main
```

**在 VS Code 里解决（推荐）**：先点"同步更改 / Sync Changes"或 `git pull --no-edit origin main`，冲突文件会出现在"更改"里并以冲突状态标出。点开它，在冲突块上方有四个可点选项：**采用当前更改 / Accept Current Change**（只留你的）、**采用传入更改 / Accept Incoming Change**（只留别人的）、**采用两者更改 / Accept Both Changes**（两段都留，顺序为当前在上、传入在下）、比较更改。也可以直接在编辑器里手动改成想要的样子并保存。每个冲突块处理完、文件里不再有 `<<<<<<<` 等标记后：在 VS Code 点该文件右侧 `+` 暂存，再点"提交 / Commit"（VS Code 可能已填好合并说明），最后同步/推送。对应命令行是：

```powershell
git add 已解决的文件路径
git commit -m "merge: 合并 origin/main 的更新并解决冲突"
git push
```

**命令行拉取**：日常用 `git pull --no-edit origin main`【联网写入·会合并进工作台】。若冲突，改完文件后 `git add` → `git commit -m "..."` → `git push`。若拉取后想反悔、还没提交合并，可 `git merge --abort` 回到拉取前。**`git pull --rebase origin main` 是可选的进阶做法**（历史更直，但会重放你的本地提交，且冲突时"当前/传入"的含义会反过来），新手先不用；真要学，先在练习仓库或让 AI 陪着做。

<a id="s7"></a>
## 七、做错了怎么退回（安全网）

先判断三件事：**改动 commit 了吗？commit 推送到云端了吗？别人可能已经拉取了吗？** 越早越容易退。

| 情况 | 命令 | 效果与安全级别 |
|---|---|---|
| 还没 commit，只想丢弃**某一个文件**的改动 | `git restore 文件路径` | 【危险·不可恢复】把该文件恢复成上次暂存/存档的样子，你未提交的修改直接消失。先 `git diff -- 文件路径` 确认；VS Code 里是右键 Discard Changes。**未跟踪的新文件不归它管**，删新文件请手动移走或问 AI。 |
| 只是暂存错了，想拿回工作区 | `git restore --staged 文件路径` | 【安全·不动文件内容】只把文件移出打包盒，改动还在。 |
| 刚 commit，**还没 push**，想撤销这次存档 | `git reset --soft HEAD~1` | 【写入本地·保留改动】把 main 退回上一个存档点，这次提交的内容原样留在暂存区，可改完重新 commit。先 `git log --oneline -3` 确认退的是哪一个。**当前仓库的 `5f2b9c8` 已经推送，不属于这种情况，不要对它执行。** |
| 已经 push，想撤销某次提交 | `git revert --no-edit 提交号` 然后 `git push` | 【写入本地 + 上传】不删除历史，而是新建一个"抵消那次改动"的提交再推上去。把 `提交号` 换成 `git log --oneline -5` 里看到的短编号。若撤销时冲突，按第六节解决后 `git add`、`git revert --continue`；拿不准就问 AI。 |

**三条保命规矩：**

1. **不要用 `git reset --hard`**，除非你明确知道它会永久丢掉哪些未提交改动，并已备份。`git reset --hard` 会把工作台和暂存区一起抹回某个存档点；同理 `git clean -fd` 会删除未跟踪的新文件，也不要随手运行。
2. **不要强推 main**：不要 `git push --force`（也不要 `--force-with-lease`）到共享的 main，它会改写云端历史、覆盖别人已推的提交。已经推上去的错误用 `git revert` 正面抵消。
3. **提交过的密钥不会因为删文件而消失**。一旦真实 Key/Token 被 push，立刻去平台作废并换新 Key，同时通知维护者处理历史；不要只补一个"删除密钥"的提交就当没事。

<a id="s8"></a>
## 八、分支与 Pull Request（给未来贡献者）

**为什么不在 main 上直接改**：main 是大家共同的主存档线，直接往上提交，半成品会立刻影响所有人，也无法在合并前评审。分支就像从主存档线复制出一条私人工作台：你随便试、随便存档，不影响 main；做完后通过 **Pull Request（PR，合并请求）** 请维护者看"改了哪些文件、每行怎么改"，评审通过再合进 main。首次公开的基线大提交可由负责人在 main 完成；之后有同事/贡献者参与，功能与修复都建议走分支 + PR。

```powershell
cd E:\residential-design
git switch main
git pull --ff-only origin main          # 先把 main 快进到最新
git switch -c feature/plugin-export     # 新建并切到分支；名字按需求取
# ……在这里改文件、保存、运行测试……
git status
git diff --stat
git add 改动的文件路径
git commit -m "feat(plugins): 支持导出插件配置"
git push -u origin feature/plugin-export
```

- `git switch -c feature/plugin-export`【写入本地】新建分支并切过去；`git switch main` 切回主线。`git branch -vv`【只读】看当前有哪些分支、各自在哪。注意本机已有一个 `feat/desktop-object-tour` 分支在别的 worktree 里，取新名字时避开它，例如用 `feature/xxx` 或 `docs/xxx`。
- `git push -u origin feature/plugin-export`【上传云端】首次推送新分支并建立跟踪关系，终端会给出创建 PR 的 GitHub 链接。也可以在 GitHub 仓库页点出现的 "Compare & pull request"，确认 base 是 `main`、compare 是你的分支，写清标题与"改了什么、为什么、怎么验证"，点 **Create pull request**。
- **维护者怎么评审别人的 PR**：打开仓库的 **Pull requests** 标签 → 点进某个 PR → **Conversation** 看说明和讨论；**Commits** 看每条提交；**Checks** 看自动检查是否通过；**Files changed** 看完整左右对比（红=删除/旧，绿=新增/新），可在具体行上点 `+` 写评论。看完点 **Review changes**，选 Approve（同意）/ Comment（提意见）/ Request changes（要求修改），最后 **Merge pull request**。建议让作者先回应所有评论再合并；合并方式按团队约定，Squash and merge（压成一条干净提交）适合小改动，Create a merge commit 保留完整历史。
- 合并后自己的收尾【联网写入 + 写入本地】：

```powershell
git switch main
git pull --ff-only origin main
git branch -d feature/plugin-export
```

- 小提示：如果 pull 时提示分支已分叉无法快进，说明本地 main 有不该有的提交或没同步，先问 AI，不要强推。外部没有写权限的贡献者会先 Fork 再提 PR，流程同理。

<a id="s9"></a>
## 九、项目红线与每日 5 分钟流程

**绝对不要提交进 Git 的东西**（本项目红线，也是公开仓库的底线）：`.env` 及任何真实 API Key / Token / 密码 / 私钥 / keystore；`data/runtime/`、`tmp/`、`output/`、`out/`、`dist/`、`backups/`、`incoming/`、`测试/`（本地第三方参考资料）、`ops/`、`.venv/`、`__pycache__/`、`*.db`、`*.log`、`*.tmp`、`*.rar`、`*.7z`、`*.pptx` 等。这些目前已被 `.gitignore` 排除（实测无已跟踪文件），但请记住：**`.gitignore` 只对未跟踪文件有效**，已被跟踪的文件（如 `.env.example`）仍会被提交；`git add -f` 能强行绕过忽略；GitHub 一旦公开，历史里的东西很难真正抹掉。真实 `.env` 只留在本机，给别人看的只是 `.env.example` 这类不含真实密钥的模板。

**每日 5 分钟流程**（团队协作后，开始工作前先 `git fetch origin` 看有没有别人的更新；若 `git status -sb` 显示落后，先 `git pull --no-edit origin main` 再开工，有冲突按第六节处理）：

```powershell
cd E:\residential-design
git status --short                  # ① 只读：现在改了啥、有没有不该出现的文件
git diff --stat                     # ② 只读：改了哪些文件、多少行
git diff                            # ③ 只读：逐行检查自己的改动
git fetch origin                    # ④ 联网只读：看云端有没有新提交
git status -sb                      # ⑤ 只读：看 ahead/behind
git add 本次要提交的文件路径          # ⑥ 写入本地：逐个装盒
git diff --cached --stat            # ⑦ 只读：核对打包盒
git commit -m "类型: 一句话说明"     # ⑧ 写入本地：存档
git push                            # ⑨ 上传云端
git status -sb                      # ⑩ 只读：确认已同步
```

**提交前自查清单**（逐条打勾再 commit）：

- [ ] 看过 `git status`，能说出每个文件为什么出现；`D` 删除的两个文件确实是有意删除。
- [ ] 没有 `.env`、真实 Key/Token、密码、私钥；`.env.example` 的 diff 里密钥类字段仍是占位符。
- [ ] 没有 `data/runtime/`、`tmp/`、`output/`、`out/`、`dist/`、`backups/`、`incoming/`、`测试/` 等红线内容；没有用 `git add -f`。
- [ ] `prototypes/` 两个 HTML、`docs/` 里的全部文档与截图、`platforms/`、`scripts/` 等新内容都已确认适合公开。
- [ ] 没有超大文件或无关的个人文件（本次核对未跟踪文件合计约 81 MB，最大单个约 3.1 MB，没有超过 10 MB 的，但提交前仍值得再看一眼）。
- [ ] 已按 `docs/testing.md` 跑过相关测试且通过；没有把临时调试改动带进去。
- [ ] 提交说明能让别人看懂做了什么；大提交前已确认作者身份（`git config user.name` / `user.email`）。
- [ ] 推送后用 `git status -sb` 或 GitHub 页面确认成功；第一次公开前确认仓库可见性设置由负责人亲自操作。

<a id="s10"></a>
## 十、常见问题 FAQ

**1. 中文文件名显示成 `"\344\270\200\351\224\256..."` 或中文乱码怎么办？**
那是 Git 默认把非 ASCII 文件名转成八进制转义，不是文件坏了。临时查看：`git -c core.quotepath=false status --short`（只影响这一次）。想一劳永逸，可由你自行运行一次 `git config --global core.quotepath false`（写入你的全局 Git 配置，本指南没有替你改）。如果连正文中文也乱码，用 Windows Terminal 或 PowerShell 7，并运行 `[Console]::OutputEncoding = [System.Text.Encoding]::UTF8`；Git 内部按 UTF-8 保存中文提交说明，可放心写中文。

**2. 提示要设置 `user.name` / `user.email` 怎么办？**
这是 Git 记录"谁是作者"的身份。本仓库目前不会弹提示，因为 `.git/config` 里已有占位值 `dev` / `dev@local`——能提交，但公开后这些提交可能无法关联到你的 GitHub 账号。建议负责人在首次大提交前决定是否改成真实身份，例如用 GitHub 提供的隐私邮箱（该地址来自本仓库已有提交记录）：

```powershell
git config --local user.name "haishan97"
git config --local user.email "162318756+haishan97@users.noreply.github.com"
git config --local --get user.name
git config --local --get user.email
```

前两条【写入本地配置】，只影响本仓库今后的提交，不改历史；已有的 18 个提交作者不会变。若你想用自己验证过的邮箱也可以，但别用别人的身份。其他电脑首次安装 Git 若被要求设置，同样用这两条（去掉 `--local` 加 `--global` 可对所有仓库生效）。

**3. push 被拒绝，提示 `rejected ... non-fast-forward` 怎么办？**
意思是"云端有你本地没有的新提交，Git 拒绝覆盖"。**绝对不要加 `--force`。** 先看别人改了什么，再合并：

```powershell
git fetch origin
git log HEAD..origin/main --oneline        # 只读：看云端多了哪些提交
git pull --no-edit origin main             # 联网写入：把云端提交合并进来
git push                                   # 若刚才出现冲突，先按第六节解决并提交再 push
```

如果 `git pull` 提示无法快进/分叉，先别继续点，把完整报错贴给 AI。

**4. commit 后发现忘记加了某个文件怎么办？**
还没推送：`git add 忘记的文件路径`，然后 `git commit --amend --no-edit`【写入本地】把漏掉的文件补进上一个提交，提交说明不变；`git log --oneline -2` 确认。注意 amend 会生成新的提交号，所以**只在还没 push 时用**。已经推送了：不要再 amend/强推，直接 `git add 忘记的文件路径` → `git commit -m "chore: 补交遗漏的 xxx"` → `git push`，用一个新提交补上即可。

**5. 怎么知道某一行是谁改的？**
用 `git blame`【只读】：`git blame README.md` 每行前面会显示最后改它的提交号、作者、日期；只看第 10–20 行用 `git blame -L 10,20 -- README.md`。它显示的是"这一行最后一次被谁改"，不是整个文件作者；还没 commit 的新文件暂时没有 blame。

**6. 怎么只看某个文件的修改历史？**
`git log --oneline -- README.md`【只读】列出改过该文件的提交；`git log -p -- README.md` 连每次改了什么一起看；文件改过名可加 `--follow`。VS Code 里打开该文件，展开资源管理器底部的"时间线 / Timeline"点选即可。未跟踪的新文件在首次提交前没有任何历史。

**7. 每次运行都出现 `warning: in the working copy of '...', LF will be replaced by CRLF` 要紧吗？**
不要紧，不是错误。你的 Git for Windows 系统配置 `core.autocrlf=true`：仓库里按 LF 保存，检出到 Windows 时转成 CRLF，所以 Git 提前提醒你行尾会转换。可以继续正常 add/commit/push，不要为此去改行尾设置或删除文件。

<a id="s11"></a>
## 十一、随时可以问 AI：提问模板

卡住时不用硬扛，把**只读命令的输出原文**或**报错全文**贴给 AI，并说清你想做什么。先复制下面模板，把尖括号内容换成你的情况：

```text
我是非技术项目负责人，正在用 Git 管理 E:\residential-design（Windows PowerShell，当前分支 main，远程 origin 指向 GitHub haishan97/residential-design）。
我想做：<例如：看懂现在改了什么 / 把这次 v0.4.0 的改动提交并推送 / 解决这个报错 / 撤销刚才的提交>
我刚运行的命令是：<例如 git status --short>
完整输出如下：
<粘贴原文，不要删改关键行；太长可只贴报错和前后文>
我之前已经试过：<没有就写"无">
请用零基础能懂的话告诉我：1) 现在是什么状态；2) 下一步具体做什么、每条命令是只读还是会改文件/联网；3) 有没有会丢改动或影响别人的风险，若有请先提醒我。
请不要建议我使用 git reset --hard、git clean -fd 或 git push --force；涉及这些先解释后果并给替代方案。
```

注意：只贴 Git 的输出，不要把 `.env` 内容、真实 Key/Token、密码或带密钥的截图发给 AI；如果输出里意外包含，先打码。也可以直接贴 VS Code 的报错截图或冲突文件截图，并说明你希望保留哪一版。让 AI 解释完再动手，尤其是任何带 `reset`、`restore`、`revert`、`clean`、`--force` 的命令。

<a id="s12"></a>
## 附：关键命令速查表

| 想做什么 | 命令（PowerShell，先 `cd E:\residential-design`） | 安全性 |
|---|---|---|
| 看当前状态 | `git status --short` | 只读 |
| 看改了哪些文件多少行 | `git diff --stat` | 只读 |
| 看未暂存的逐行改动 | `git diff` | 只读 |
| 看已暂存的内容 | `git diff --cached --stat` | 只读 |
| 看最近 10 个存档 | `git log --oneline -10` | 只读 |
| 获取云端最新记录 | `git fetch origin` | 联网只读 |
| 看别人新推了什么 | `git log HEAD..origin/main --oneline` | 只读 |
| 看云端与本地存档差异 | `git diff HEAD origin/main --stat` | 只读 |
| 看领先/落后几个提交 | `git rev-list --left-right --count origin/main...HEAD` | 只读 |
| 暂存指定文件 / 全部 | `git add 文件路径` / `git add -A`（慎用） | 写入本地 |
| 提交存档 | `git commit -m "类型: 说明"` | 写入本地 |
| 上传到 GitHub | `git push` | 上传云端 |
| 拉取并合并云端 | `git pull --no-edit origin main` | 联网写入 |
| 丢弃单个文件的未提交改动 | `git restore 文件路径` | 危险·不可恢复 |
| 撤销最近一次未推送的 commit | `git reset --soft HEAD~1` | 写入本地·保留改动 |
| 抵消已推送的某次提交 | `git revert --no-edit 提交号` 然后 `git push` | 写入本地 + 上传 |
| 看某文件历史 / 某行作者 | `git log --oneline -- 文件路径` / `git blame 文件路径` | 只读 |
| 新建分支并推送 | `git switch -c feature/xxx` → commit → `git push -u origin feature/xxx` | 写入本地 + 上传 |

> 打印版见同目录 [`git-cheatsheet.zh-CN.md`](./git-cheatsheet.zh-CN.md)。记住：**拿不准时，先只读、先备份、先问 AI；永远先看 `git status`。**
