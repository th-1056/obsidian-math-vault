# 数学知识库（Antigravity CLI 说明）

本库的完整规范写在根目录的 `CLAUDE.md`：目录结构、条目类型与命名、属性、正文格式、LaTeX、插图、链接、工具。**开始任何任务前先完整读一遍 `CLAUDE.md`，并按它执行**；它对 Antigravity CLI（agy）同样适用，第 11 节（Claudian 里的数学提问自动记入问题本）也适用。本文件只补充 agy 特有的环境差异。

`AGENTS.md` 里“Codex 环境注意”一节是写给 Codex 的（PowerShell、`view_image`、`apply_patch`、`.agents/skills/`），在 agy 里不适用；其中“与已有条目保持同一风格”一节以及不改 `mastery` 等属性、删除移到 `.trash/` 的要求仍然遵守。

## 运行环境

- agy 跑在 Windows 原生环境里，知识库路径就是当前工作目录，Shell 是 PowerShell。
- 运行 `_工具/` 下的脚本时：
  - Python：`python -X utf8 _工具/index.py`（加 `-X utf8` 防止 PowerShell 中文输出乱码）；
  - Node：`node _工具/check_math.js --strict`、`node _工具/export_pdf.js …`。
- `CLAUDE.md` 和 skill 里说的“用 Read 工具看图片”，在这里用你自己的读文件或查看图片工具。
- 写笔记用 UTF-8（无 BOM）、LF 换行，不要用 PowerShell 的 `Set-Content`、`Out-File` 或 `>` 重定向写 Markdown（容易变成 UTF-16/带 BOM 或 CRLF）。

## Skill

- agy 用的 skill 在 `.agent/skills/`，由 `python -X utf8 _工具/sync_agy_skills.py` 从 Claude 版 `.claude/skills/` 生成，用 `/名称` 调用（如 `/ask`、`/exam`、`/import-pdf`）。不要直接改 `.agent/skills/`；要改 skill 时改 `.claude/skills/` 里的源文件，再运行同步脚本。
- `.agents/skills/` 是 Codex 版，agy 里同名 skill 以 `.agent/skills/` 为准。
- 数学提问提醒由 `.agent/hooks.json` 的 PreInvocation hook 注入，只在 Claudian（`agy acp`）里生效。
