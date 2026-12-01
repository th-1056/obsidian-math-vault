## 10. 同步

- 同步是可选的。需要时从 Obsidian 社区插件市场安装 Remotely Save，登录自己的云盘（OneDrive、Dropbox、WebDAV 等）。
- 建议的同步范围：笔记、`_` 开头的系统文件夹、`.obsidian` 配置；不同步 `.obsidian/workspace*`（各设备界面布局）、`_工具/索引.json`（可重新生成），以及所有点开头的文件夹（`.claude` 的 skill、`.git`、`.tools`、`.import`、`.claudian`）。
- 所以 skill 和 git 历史只在电脑上。换电脑时把 `.claude/` 和 `.tools/` 手动复制过去（`.tools` 也可以在新电脑上运行 `cd .tools && npm i` 重新安装）。
- 知识库用 git 记录版本；批量修改前先 `git add -A && git commit` 留存当前状态。
- 删除内容时移到 `.trash/`（Obsidian 回收站），不要永久删除。
- 平板、手机上的 Obsidian 用同一套同步设置，可以阅读、看目录页和学习看板、记掌握度、标已审、改作业状态；AI 动作、导出讲义、刷新索引和 `_工具/` 下的脚本只能在电脑上用（mk-tools 在移动端把这些按钮变灰并提示）。移动端 AI 改过的条目同样标 `待审`，回电脑后运行 `index.py`、`lint.py`、`check_math.js` 验收。
