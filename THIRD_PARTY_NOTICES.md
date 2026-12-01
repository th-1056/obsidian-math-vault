# 第三方插件声明

`.obsidian/plugins/` 里附带了下列 Obsidian 社区插件的发行文件（`main.js`、`manifest.json`、`styles.css`）；`data.json` 是本模板的插件设置。每个插件文件夹里的 `LICENSE` 是原作者的许可证全文，源代码在对应的仓库里。

除下面“本地修改”一节列出的两处外，`main.js` 与各插件 GitHub 发行版的同版本文件一致（Obsidian 安装插件时会在文件末尾加一行 `/* nosourcemap */`，不算修改）。

## 本地修改

- **Dataview**（`dataview/main.js`）：渲染行内内容时，原版只把段落的最后一个子节点移进容器，改为把所有子节点依次移入，避免多段内容丢失。
- **Custom File Explorer sorting**（`custom-sort/main.js`）：启动时原版按固定延时应用排序；改为等 `_模板/sortspec.md` 的属性被 Obsidian 读取后再应用，并在元数据解析完成时补一次排序，避免启动时文件浏览器顺序错乱。

| 插件文件夹 | 插件 | 版本 | 作者 | 许可证 | 源代码 |
|---|---|---|---|---|---|
| `dataview` | Dataview | 0.5.68 | Michael Brenan | MIT | https://github.com/blacksmithgu/obsidian-dataview |
| `templater-obsidian` | Templater | 2.26.0 | SilentVoid | AGPL-3.0 | https://github.com/SilentVoid13/Templater |
| `quickadd` | QuickAdd | 2.32.1 | Christian B. B. Houmann | MIT | https://github.com/chhoumann/quickadd |
| `omnisearch` | Omnisearch | 1.31.0 | Simon Cambier | GPL-3.0 | https://github.com/scambier/obsidian-omnisearch |
| `cm-chs-patch` | Simplified Chinese Word Splitting | 1.14.0 | AidenLx | MIT | https://github.com/aidenlx/cm-chs-patch |
| `obsidian-latex-suite` | Latex Suite | 1.14.0 | artisticat | MIT | https://github.com/artisticat1/obsidian-latex-suite |
| `folder-notes` | Folder notes | 1.8.26 | Lost Paul | AGPL-3.0 | https://github.com/LostPaul/obsidian-folder-notes |
| `custom-sort` | Custom File Explorer sorting | 3.2.0 | SebastianMC | 0BSD | https://github.com/SebastianMC/obsidian-custom-sort |
| `realclaudian` | Claudian | 2.3.45 | Yishen Tu | MIT | https://github.com/YishenTu/claudian |

`mk-tools` 是本模板自己的插件，随本仓库按 MIT 许可证发布。

## 没有附带的插件

**Remotely Save**（https://github.com/remotely-save/remotely-save）：它的发行文件里含有按 PolyForm Strict License 1.0.0 发布的代码，这个许可证不允许再分发，所以没有放进本仓库。需要同步时从 Obsidian 社区插件市场安装。
