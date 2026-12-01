# obsidian-math-vault

一个用 Obsidian 管理数学课程的知识库模板：把定义、定理、例题、作业拆成一条条笔记，按“领域 → 课程 → 章节 → 小节”组织，配合 AI 编程助手导入讲义、整理作业、考查和辅导。Claude Code、Codex、Antigravity CLI 都能用，三者共用同一套规范。

仓库本身就是一个 Obsidian 库，克隆下来直接打开就能用。里面只带了一个示例小节（`01 分析/01 数学分析1/…/1.5 单调数列`），看懂格式后删掉，换成自己的课程。

## 有什么

- **目录页**：每个文件夹的首页自动列出下一级内容和掌握度进度条，`主页.md` 是入口。
- **条目格式**：定义、定理、命题、引理、推论、例题、作业、笔记八种类型，各有彩色提示框、属性（编号、依赖、简述、掌握度）和统一的 LaTeX 写法。完整规范见 [CLAUDE.md](CLAUDE.md)，Codex 和 Antigravity CLI 分别通过 [AGENTS.md](AGENTS.md)、[GEMINI.md](GEMINI.md) 读取同一份规范。
- **学习看板**：`学习看板.md` 按掌握度和上次复习时间给出复习提醒、作业进度。
- **按钮**：本地插件 `mk-tools` 在条目标题栏、主页和侧边栏放按钮：考这一条、记录掌握度、导出讲义、刷新索引等。
- **AI skill**：`import-pdf` 导入教材和讲义 PDF，`import-homework` 整理作业，`write` 写作助手，`find` 模糊查找，`exam` 考试，`tutor` 分层提示辅导，`ask` 问答并记入问题本，`study` 学习统计，`lint` 全库体检，`export-pdf` 导出 PDF 讲义。三种 AI 各有一份：

  | AI | skill 位置 | 调用方式 | 可用的 skill |
  |---|---|---|---|
  | Claude Code | `.claude/skills/` | `/import-pdf` | 全部 10 个 |
  | Antigravity CLI | `.agent/skills/`（由 Claude 版生成） | `/import-pdf` | 全部 10 个 |
  | Codex | `.agents/skills/` | `$import-pdf` | `import-pdf`、`import-homework`、`ask`、`tutor` |

  Codex 没有的几个 skill，直接用自然语言说明要做什么也可以，规范文件里写了对应的脚本和做法。
- **脚本**（`_工具/`）：生成索引、检查公式、导出讲义、裁插图、推算顺序等，说明见 CLAUDE.md 第 9 节。

## 安装

1. **Obsidian**：安装 [Obsidian](https://obsidian.md)，克隆本仓库（或下载 zip 解压），在 Obsidian 里“打开文件夹作为库”，提示时选择信任作者并启用插件。插件已经随仓库带好，不用另外安装。
2. **Python 3**：
   ```
   pip install -r requirements.txt
   ```
3. **Node.js**：公式检查和 PDF 导出要用。
   ```
   cd .tools
   npm i
   ```
4. **PDF 导出**用 Microsoft Edge（或 Chrome）的无头模式打印，Windows 自带 Edge。
5. **AI 功能**：装好并登录下面任意一种（装几种都行）：
   - [Claude Code](https://claude.com/claude-code)，命令 `claude`
   - [Codex CLI](https://github.com/openai/codex)，命令 `codex`
   - Antigravity CLI，命令 `agy`

   两种用法：在 Obsidian 里打开右上角的 Claudian 面板，在它的设置里选择要用的 AI，找不到命令时填上它的安装路径，库里的按钮也走这条路；或者不开 Obsidian，直接在库目录里打开终端运行上面的命令。
6. **同步（可选）**：从社区插件市场安装 Remotely Save，登录自己的云盘。这个插件没有随仓库附带，原因见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

装好后运行一次，确认环境没问题：

```
python -X utf8 _工具/index.py
node _工具/check_math.js --strict
```

## 开始用

- 新建条目：打开某个小节里的笔记，按 `Alt+E`，选类型、填名称。
- 新建文件夹：右键 → 新建文件夹，再右键它 → Create folder note，生成首页。
- 导入讲义：把 PDF 放进 `_附件/原始资料/`，对 AI 说“用 /import-pdf 导入这个 PDF 的第 1 章”（Codex 里写 `$import-pdf`）。
- AI 生成的条目标着 `待审`，核对后点条目顶部的“标为已审”。
- `mastery`（掌握度 0–3）、`last_review`、`hw_status` 这些属性由你自己填，AI 不会改。

Obsidian 里的“新建文件时自动套模板”（Templater 设置）保持关闭，否则 AI 或同步新建文件时会接连弹窗。

## 目录

```
01 分析/…            知识条目（领域/课程/章节/小节/条目.md）
主页.md  学习看板.md  入口页
_模板/               条目模板、目录页和看板的脚本
_工具/               Python 和 Node 脚本
_问题本/             /ask 和 /tutor 的问答记录
_记录/               考试记录、导入记录
_附件/               图片和原始 PDF
.claude/  .agents/  .agent/   三种 AI 的 skill
.obsidian/           Obsidian 配置和插件
```

## 许可

本仓库自己的内容（规范、脚本、skill、模板、mk-tools 插件、示例条目）按 [MIT 许可证](LICENSE) 发布。`.obsidian/plugins/` 里的第三方插件各自遵循原作者的许可证，每个插件文件夹里附有 `LICENSE`，来源和版本见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
