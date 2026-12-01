# obsidian-math-vault 维护状态

这个仓库是一个完整数学知识库的公开骨架：工具、模板、skill、插件和规范从源知识库同步过来，内容只有一个示例小节。

## 怎么更新

在仓库根目录运行：

```
python -X utf8 .build/sync.py [源知识库路径]
```

默认源路径是同级目录 `../MathDatabase`。脚本按白名单复制骨架文件，替换掉规范里的个人信息，再扫描整个仓库，发现密钥、本机路径或个人标识时退出码为 1。扫描通过后检查 `git diff`，确认改动都在预期之内再提交。只想扫描不复制时加 `--check`。

## 哪些文件归谁管

- 同步脚本管理的（会被覆盖，不要在这里手改）：`CLAUDE.md`、`AGENTS.md`、`GEMINI.md`、`主页.md`、`学习看板.md`、`_模板/`、`_工具/`、`_问题本/_问题本.md`、`_记录/考试记录.md`、`.claude/`（除 `settings.local.json`）、`.agents/`、`.agent/`、`.tools/package*.json`、`.obsidian/` 下的配置和插件。
- 本仓库自己维护的：`README.md`、`LICENSE`、`THIRD_PARTY_NOTICES.md`、`requirements.txt`、`.gitignore`、本文件、示例小节 `01 分析/`、`.build/`（脚本、替换文本、插件许可证）。

## 下一步

- 已公开发布到 https://github.com/th-1056/obsidian-math-vault（2026-12-02）。之后每次同步后检查 `git diff`，提交并推送前仍要用户确认。

## 约束与坑

- 在 Obsidian 里打开本库会去掉插件 `data.json` 末尾的换行，这类改动用 `git restore` 丢弃即可。

- 源库规范改动后，`.build/sync.py` 里的某条替换规则可能匹配不上，脚本会报错并指出是哪一条，按新文本更新规则。
- 新增 Obsidian 插件时，要在 `.build/licenses/` 放它的许可证，并更新 `THIRD_PARTY_NOTICES.md`，否则同步脚本报错。
- Remotely Save 的发行文件含 PolyForm Strict 许可的代码，不能再分发，同步脚本固定排除它。
- Dataview 和 Custom File Explorer sorting 的 `main.js` 有本地修改，在 `THIRD_PARTY_NOTICES.md` 里说明；插件升级后要重新核对。
- `.agent/hooks.json` 里 agy 的 hook 改成了相对路径 `.agent/hooks/claudian_math.py`，尚未在 agy 里实测。

## 最近修改

| 日期 | agent | 做了什么 |
|---|---|---|
| 2026-12-02 | claude | 创建项目；写同步脚本、示例小节、README、许可证和第三方声明 |
| 2026-12-02 | claude | 用户在 Obsidian 里验收通过；建公开仓库并推送；LICENSE 改回标准 MIT 文本以便 GitHub 识别 |
