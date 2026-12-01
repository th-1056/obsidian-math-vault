# 数学知识库（Codex 说明）

本库的完整规范写在根目录的 `CLAUDE.md`：目录结构、条目类型与命名、属性、正文格式、LaTeX、插图、链接、工具。**开始任何任务前先完整读一遍 `CLAUDE.md`，并按它执行**；它对 Claude 和 Codex 同样适用。本文件只补充 Codex 特有的注意事项。

## Codex 环境注意

- Skill 放在 `.agents/skills/`（Codex 用）；`.claude/skills/` 是 Claude Code 的版本，两边规则一致，工具写法不同。`CLAUDE.md` 里提到的 skill 中，`import-pdf`、`import-homework`、`ask` 和 `tutor` 有 Codex 版，在 Codex 里用 `$import-pdf`、`$import-homework`、`$ask`、`$tutor` 调用；其他 skill 只有 Claude 版。
- 看页面图片、插图用 `view_image` 工具（`CLAUDE.md` 和 Claude 版 skill 里说的“用 Read 工具看图”在这里对应 `view_image`）。
- Shell 是 Windows PowerShell。运行 Python 前设置 `$env:PYTHONUTF8 = "1"`，否则中文输出可能乱码。多条命令用 `;` 分隔，或分成几次运行。
- 写笔记用 `apply_patch` 或 Python（`write_text(..., encoding="utf-8", newline="\n")`）。不要用 PowerShell 的 `Set-Content`、`Out-File` 或 `>` 重定向写 Markdown：它们可能写成 UTF-16 或带 BOM，换行变成 CRLF。
- 用户自己维护的属性 `mastery`、`last_review`、`hw_status`、`star` 不要改。
- 删除文件时移到 `.trash/`，不要永久删除。
- `CLAUDE.md` 第 11 节（Claudian 里的数学提问自动记入问题本）对 Codex 同样适用，按 `$ask` 的规则处理。

## 与已有条目保持同一风格

库里大部分条目由 Claude 导入。新写的条目要和它们看起来一致，动手前先打开同一课程里两三个已有条目对照格式（例如 `01 分析/01 数学分析1/01 实数与数列的极限/1.5 单调数列/`）。具体要求：

- **不要在正文末尾加“出处：[[…pdf#page=…]]”行**。出处只写在属性 `source` 里（书名、节号、书上编号、页码）。合并进备注的原书“注”来自别的页时，可以在该备注里注明页码。
- **提示框标题按书上的写法**：`类型 编号（书上的名称）`。书上写“定理 1.8.4 (Stolz)”就写 `定理 1.8.4（Stolz）`，不要把文件名里为区分而加的后缀放进标题，避免出现 `（Stolz定理（无穷型））` 这样的嵌套括号。
- **作业的 `aliases`**：没有有意义的别称时写 `aliases: []`。不要写“数列及其敛散性作业6”这类只重复小节名和题号的别名，题号已经在 `id` 里。
- **`intuition`**：给核心的定义和定理写一句直观理解（大约每节一两条），例如确界原理写“有上界的一堆数总有一块紧贴着它们的最低天花板”。写不出有意义的就留空。
- **勘误要核对原图**：写进 `errata` 之前，放大原书页面确认原文确实有错，并在勘误里写明原文的写法。不要把整理表述时的改写记成原书错误，也不要往定理表述里添加原书没有的句子；补充说明放进备注。