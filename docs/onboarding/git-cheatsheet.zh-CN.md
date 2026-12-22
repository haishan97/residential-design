# Residential Design｜Git 速查卡（打印版）

> 仓库：`E:\residential-design`　环境：Windows PowerShell　远程：`origin` = GitHub `haishan97/residential-design`，主分支 `main`
> 先运行 `cd E:\residential-design` 进入仓库。记法：**add 装盒 → commit 存档（只在本机）→ push 上传（别人才看见）**。

## 一、最常用 15 条命令

| # | 想做什么 | 命令 | 安全性 |
|---|---|---|---|
| 1 | 进入仓库 | `cd E:\residential-design` | 只切目录 |
| 2 | 看当前状态（每次动手前先看） | `git status --short` | 只读 |
| 3 | 看改了哪些文件、多少行（逐行用 `git diff`） | `git diff --stat` | 只读 |
| 4 | 提交前核对"打包盒"里装了什么 | `git diff --cached --stat` | 只读 |
| 5 | 看最近 10 个存档点 | `git log --oneline -10` | 只读 |
| 6 | 获取云端最新记录（不合并、不改文件） | `git fetch origin` | 联网只读 |
| 7 | 看别人新推了什么 | `git log HEAD..origin/main --oneline` | 只读 |
| 8 | 看云端与本地存档的差异 | `git diff HEAD origin/main --stat` | 只读 |
| 9 | 把指定改动装进打包盒 | `git add 文件路径` | 写入本地 |
| 10 | 存档到本地（只有已暂存的会进去） | `git commit -m "类型: 说明"` | 写入本地 |
| 11 | 上传存档到 GitHub | `git push` | 上传云端 |
| 12 | 拉取并合并别人的更新（冲突见主指南第六节） | `git pull --no-edit origin main` | 联网写入 |
| 13 | 丢弃单个文件**未提交**的改动 | `git restore 文件路径` | 危险·不可恢复 |
| 14 | 撤销最近一次**未推送**的提交，改动保留 | `git reset --soft HEAD~1` | 写入本地 |
| 15 | 抵消**已推送**的某次提交（之后还要 `git push`） | `git revert --no-edit 提交号` | 写入本地+上传 |

说明：`文件路径`、`提交号` 换成真实值；`提交号` 从 `git log --oneline -5` 看。类型用 `feat` 新功能 / `fix` 修问题 / `docs` 文档 / `test` 测试 / `chore` 杂务。全量暂存 `git add -A` 仅在对所有改动胸有成竹时用。

## 二、VS Code 三步走（推荐非技术用户）

1. **看**：左侧"源代码管理 / Source Control"（`Ctrl+Shift+G`）→"更改 / Changes"→ 点文件看左右对比：**红=删除的旧内容，绿=新增的新内容**；`M` 修改、`D` 删除、`U` 新文件。
2. **存**：鼠标移到要提交的文件上点 `+` 暂存（逐个最稳；整组 `+` 是全部暂存）→ 在上方"消息 / Message"写一句说明 → 点"提交 / Commit"。没暂存的改动不会进入这次提交。
3. **传**：点"同步更改 / Sync Changes"或 `...` 菜单里的"推送 / Push"。只想看别人改了什么，用 `...` 菜单的"获取 / Fetch"或终端 `git fetch origin`，看"传入 / Incoming"（别人的）与"传出 / Outgoing"（自己没推的）；看历史点资源管理器底部"时间线 / Timeline"。

## 三、三条安全规则（红线）

1. **先看后提交，红线不碰**：commit 前先看 `git status` 和 `git diff`。绝不提交 `.env`、真实 API Key/Token、密码、`data/runtime/`、`tmp/`、`output/`、`out/`、`dist/`、`backups/`、`incoming/`、`测试/` 等；不要用 `git add -f`。`.env.example` 只允许占位符。一旦推送，删文件也抹不掉历史里的密钥——只能立刻作废换新。
2. **不丢改动，不改共享历史**：不要用 `git reset --hard`、`git clean -fd`；不要 `git push --force` 强推 `main`。`git reset --soft HEAD~1` 只用于"刚提交、还没推送"；已经推送的错误用 `git revert` 正面抵消。当前已推送的 `5f2b9c8` 不要 reset。
3. **不确定就停手问 AI**：只读命令随便用；写入、撤销、冲突拿不准时，先贴报错原文再动手，**不要贴 `.env` 或密钥**。每次只做一步，做完用 `git status -sb` 确认；已同步应显示 `## main...origin/main` 且无 `ahead`/`behind`。

> 完整解释、每条命令的输出读法、冲突处理、FAQ 见同目录《git-beginner-guide.zh-CN.md》。**永远先看 `git status`；拿不准就先只读、先备份、先问 AI。**
