/* 数学知识库助手（本地插件，无需编译）
 *
 * 提供三种入口，背后是同一组“动作”（ACTIONS）：
 *   1. 左侧栏图标：弹出动作菜单；
 *   2. 笔记标题栏右侧的小图标：按条目类型显示（定理类、作业、小节首页各不相同）；
 *   3. 笔记里的按钮代码块：
 *        ```mk-buttons
 *        exam
 *        review-plan
 *        考这一节 | exam-section
 *        ```
 *      每行一个动作 id，可以用“显示文字 | 动作 id”自定义按钮文字。
 * 以上动作也都注册成了命令，可以在“设置 → 快捷键”里搜“数学知识库助手”绑定快捷键。
 *
 * AI 动作通过 Claudian 发送：新开一个对话（关联当前笔记），填入提示词并发送。
 * 这里用到了 Claudian 的内部接口；如果 Claudian 升级后接口变了，会退而把提示词复制到剪贴板并提示手动粘贴。
 */
const { Plugin, Notice, Menu, MarkdownView, SuggestModal, TFile, TFolder, Platform } = require("obsidian");

const THEOREM_TYPES = ["定义", "定理", "命题", "引理", "推论"];
const ENTRY_TYPES = [...THEOREM_TYPES, "例题", "作业", "笔记"];

// 课程和章节之间可选的“部分”层：文件夹名形如“01 第一部分 极限理论”（课程文件夹的直接子文件夹）
const PART_SEG = /^\d+\s+第\S*部分(\s|$)/;
const PART_NAME = /^(\d+\s+)(第\S*部分)\s*(.*)$/;
const hasPart = (segs) => segs.length >= 3 && PART_SEG.test(segs[2]);
function folderLevel(path) {
  const segs = path.split("/").filter(Boolean);
  let i = segs.length - 1;
  if (i <= 0) return "领域";
  if (i === 1) return "课程";
  if (hasPart(segs)) { if (i === 2) return "部分"; i -= 1; }
  return i === 2 ? "章节" : i === 3 ? "小节" : "更深";
}
const today = () => window.moment().format("YYYY-MM-DD");

// iPad、手机上没有 Claudian、Python 和 Node，AI 动作、导出讲义、刷新索引只能在电脑上用。
// 移动端：这些动作不注册命令、不进左侧栏菜单和标题栏；笔记里的按钮变灰，点击时提示去电脑上操作。
const DESKTOP_LOCAL = ["export-pdf", "refresh-index"];
const isDesktopAction = (id) => ACTIONS[id].kind !== "local" || DESKTOP_LOCAL.includes(id);
const unavailable = (id) => !Platform.isDesktopApp && isDesktopAction(id);

// ---------- 动作定义 ----------
// kind: "ai"（发给 Claudian）、"prefill"（填入 Claudian 输入框，等用户补完再发）、"local"（不用 AI）
// need: "entry"（需要当前是条目）、"homework"（需要当前是作业）、"folder"（需要能确定所在小节）
const ACTIONS = {
  "exam": { label: "考考我", icon: "graduation-cap", kind: "ai", prompt: () => "/exam 考考我，5 道题" },
  "exam-weak": { label: "考薄弱的", icon: "target", kind: "ai", prompt: () => "/exam 考掌握得不好的定理，5 道题" },
  "exam-note": { label: "考这一条", icon: "graduation-cap", kind: "ai", need: "entry",
    prompt: (c) => `/exam 只考这一条：[[${c.file.basename}]]。出 2 道题：一道表述或理解，一道证明思路（定义只出表述和理解）。` },
  "exam-section": { label: "考这一节", icon: "graduation-cap", kind: "ai", need: "folder",
    prompt: (c) => `/exam 考「${c.folder.name}」这一节，5 道题（范围：${c.folder.path}）` },
  "review-plan": { label: "今日复习计划", icon: "calendar-check", kind: "ai", prompt: () => "/study 今天复习什么？给我排个计划" },
  "study-overview": { label: "学习情况", icon: "bar-chart-2", kind: "ai", prompt: () => "/study 我学得怎么样" },
  "prereq": { label: "前置知识", icon: "git-fork", kind: "ai", need: "entry",
    prompt: (c) => `/study 学 [[${c.file.basename}]] 之前要先会什么？哪些我还没掌握？` },
  "find": { label: "模糊查找", icon: "search", kind: "prefill", prompt: () => "/find " },
  "write": { label: "写作助手", icon: "pen-line", kind: "prefill",
    prompt: (c) => (c.folder ? `/write 在「${c.folder.name}」这一节新建：` : "/write ") },
  "grade-hw": { label: "批改作业", icon: "check-check", kind: "ai", need: "homework",
    prompt: (c) => `/write 批改这道作业：[[${c.file.basename}]]。只指出问题和方向，不要直接给完整答案。` },
  "complete-note": { label: "补全这一条", icon: "wand-2", kind: "ai", need: "entry",
    prompt: (c) => `/write 给 [[${c.file.basename}]] 补全 summary、aliases、depends_on 和正文里的链接，只改这一条。` },
  "lint": { label: "全库体检", icon: "stethoscope", kind: "ai", prompt: () => "/lint" },
  "approve": { label: "标为已审", icon: "badge-check", kind: "local", need: "entry", run: (p, c) => p.approve(c) },

  "mastery": { label: "记录掌握度", icon: "gauge", kind: "local", need: "entry", run: (p, c) => p.pickMastery(c) },
  "reviewed": { label: "今天复习过", icon: "calendar-plus", kind: "local", need: "entry", run: (p, c) => p.markReviewed(c) },
  "hw-status": { label: "作业状态", icon: "list-checks", kind: "local", need: "homework", run: (p, c) => p.pickHwStatus(c) },
  "new-entry": { label: "新建条目", icon: "file-plus", kind: "local",
    run: (p) => p.app.commands.executeCommandById("templater-obsidian:create-_模板/新建条目.md") },
  "export-pdf": { label: "导出讲义", icon: "file-down", kind: "local", run: (p, c) => p.pickExport(c) },
  "refresh-index": { label: "刷新索引", icon: "refresh-cw", kind: "local", run: (p) => p.refreshIndex() },
  "open-board": { label: "学习看板", icon: "layout-dashboard", kind: "local", run: (p) => p.app.workspace.openLinkText("学习看板", "", false) },
  "open-home": { label: "主页", icon: "home", kind: "local", run: (p) => p.app.workspace.openLinkText("主页", "", false) },
};

// 标题栏小图标：按条目类型
const HEADER = {
  theorem: ["exam-note", "complete-note"],
  example: ["complete-note"],
  homework: ["grade-hw"],
  folder: ["exam-section", "new-entry", "export-pdf"],
};
// 左侧栏菜单
const MENU = [
  ["exam", "exam-weak", "review-plan", "study-overview"],
  ["find", "write"],
  ["export-pdf", "lint", "refresh-index"],
  ["open-board", "open-home"],
];

class ChoiceModal extends SuggestModal {
  constructor(app, title, items, onChoose) {
    super(app);
    this.items = items;
    this.onChoose = onChoose;
    this.setPlaceholder(title);
  }
  getSuggestions(q) { return this.items.filter((i) => i.label.includes(q)); }
  renderSuggestion(i, el) { el.setText(i.label); }
  onChooseSuggestion(i) { this.onChoose(i.value); }
}

module.exports = class MkTools extends Plugin {
  async onload() {
    this.headerEls = new WeakMap();
    this.collapsedFor = new WeakMap();   // 每个视图上次自动收起属性时对应的文件

    for (const [id, a] of Object.entries(ACTIONS)) {
      if (unavailable(id)) continue;
      this.addCommand({ id, name: a.label, icon: a.icon, callback: () => this.run(id) });
    }

    this.addRibbonIcon("sparkles", "数学知识库助手", (evt) => {
      const menu = new Menu();
      MENU.map((group) => group.filter((id) => !unavailable(id))).filter((g) => g.length).forEach((group, gi) => {
        if (gi) menu.addSeparator();
        group.forEach((id) => menu.addItem((it) => it.setTitle(ACTIONS[id].label).setIcon(ACTIONS[id].icon).onClick(() => this.run(id))));
      });
      menu.showAtMouseEvent(evt);
    });

    this.registerMarkdownCodeBlockProcessor("mk-buttons", (src, el, ctx) => {
      const row = el.createDiv({ cls: "mk-btn-row" });
      for (const line of src.split("\n").map((l) => l.trim()).filter(Boolean)) {
        const [a, b] = line.split("|").map((s) => s.trim());
        const id = b ?? a, label = b ? a : ACTIONS[id]?.label;
        if (!ACTIONS[id]) { row.createSpan({ cls: "mk-btn-error", text: `未知动作：${id}` }); continue; }
        this.button(row, id, label, ctx.sourcePath);
      }
    });

    this.registerEvent(this.app.workspace.on("active-leaf-change", () => this.refreshHeader()));
    this.registerEvent(this.app.workspace.on("file-open", () => this.refreshHeader()));
    this.registerEvent(this.app.metadataCache.on("changed", (f) => {
      if (f === this.app.workspace.getActiveFile()) this.refreshHeader();
      (this.explorerScans || []).forEach((scan) => requestAnimationFrame(scan));   // 星标变化时刷新浏览器加粗
    }));
    this.app.workspace.onLayoutReady(() => { this.refreshHeader(); this.setupExplorerPrefix(); if (Platform.isDesktopApp) this.fixClaudianCli(); });
  }

  // ---------- Claudian 的 Claude Code 路径 ----------
  // Claudian 用的是 Claude 桌面应用自带的 claude.exe，路径里带版本号（…\claude-code\2.1.309\<哈希>\claude.exe）。
  // 桌面应用每次更新都会删掉旧版本目录，Claudian 就报“Claude Code CLI not found”。
  // 这里在启动时检查：配置的路径不存在，就换成本机最新版本的 claude.exe，并弹出提示。没配置路径（走 PATH）时不动。
  async fixClaudianCli() {
    try {
      if (process.platform !== "win32") return;
      const cl = this.app.plugins.plugins["realclaudian"];
      const conf = cl?.settings?.providerConfigs?.claude;
      if (!conf || typeof cl.applyProviderRuntimeSettings !== "function") return;
      const fs = require("fs"), path = require("path");
      const configured = [conf.cliPath, ...Object.values(conf.cliPathsByHost || {})].filter(Boolean);
      if (!configured.length || configured.every((p) => fs.existsSync(p))) return;

      const latest = this.findLatestClaudeExe(fs, path);
      if (!latest) {
        new Notice("Claudian 的 Claude Code 路径已失效，本机也没找到桌面应用自带的 claude.exe，请在 Claudian 设置里手动填写。", 12000);
        return;
      }
      await cl.applyProviderRuntimeSettings(["claude"], (v) => {
        const c = v.providerConfigs.claude;
        c.cliPath = latest.file;
        const byHost = { ...(c.cliPathsByHost || {}) };
        for (const k of Object.keys(byHost)) if (!fs.existsSync(byHost[k])) byHost[k] = latest.file;
        c.cliPathsByHost = byHost;
      });
      new Notice(`Claude 桌面应用已更新，Claudian 的 Claude Code 路径已自动改为 ${latest.version}（新开对话生效）。`, 10000);
    } catch (e) {
      console.error("[mk-tools] 修正 Claudian CLI 路径失败", e);
    }
  }

  // 在 %LOCALAPPDATA%\Claude-Data\anthropicpbc.claude_*\claude-code\<版本>\<哈希>\claude.exe 里找版本号最大的一个
  findLatestClaudeExe(fs, path) {
    const base = path.join(process.env.LOCALAPPDATA || "", "Claude-Data");
    const ls = (d) => { try { return fs.readdirSync(d); } catch { return []; } };
    const cmp = (a, b) => {
      const x = a.split(".").map(Number), y = b.split(".").map(Number);
      for (let i = 0; i < Math.max(x.length, y.length); i++) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) - (y[i] || 0);
      return 0;
    };
    let best = null;
    for (const app of ls(base).filter((n) => n.startsWith("anthropicpbc.claude"))) {
      const root = path.join(base, app, "claude-code");
      for (const ver of ls(root).filter((n) => /^\d+(\.\d+)*$/.test(n))) {
        for (const hash of ls(path.join(root, ver))) {
          const file = path.join(root, ver, hash, "claude.exe");
          if (fs.existsSync(file) && (!best || cmp(ver, best.version) > 0)) best = { version: ver, file };
        }
      }
    }
    return best;
  }

  // ---------- 文件浏览器：类型字加粗 ----------
  // 把“定义 / 定理 / 命题 / 引理 / 推论 / 例子 / 笔记 / 作业”开头的文件名的类型字包进 .mk-type-prefix（样式在 claude-theme.css）。
  // 文件浏览器会在新建、重命名、展开文件夹时重绘条目，所以用 MutationObserver 持续补上。
  setupExplorerPrefix() {
    const PREFIX = /^(定义|定理|命题|引理|推论|例子|笔记|作业)(?= )/;
    this.explorerObservers = this.explorerObservers || new Map();
    const decorate = (el) => {
      if (el.isContentEditable) return;
      // 重点标注（属性 star: true）的条目整行加粗
      const titleEl = el.parentElement, path = titleEl?.getAttribute("data-path");
      const file = path ? this.app.vault.getAbstractFileByPath(path) : null;
      titleEl?.toggleClass("mk-starred", !!file && this.app.metadataCache.getFileCache(file)?.frontmatter?.star === true);
      const done = el.querySelector(":scope > .mk-type-prefix");
      if (done) {   // 已包裹过（可能来自插件重载前），确保带上类型标记以便着色
        if (!done.getAttribute("data-t")) done.setAttribute("data-t", done.textContent);
        return;
      }
      const text = el.textContent, m = text.match(PREFIX);
      if (!m) return;
      el.empty();
      el.createSpan({ cls: "mk-type-prefix", text: m[1], attr: { "data-t": m[1] } });
      el.appendText(text.slice(m[1].length));
    };
    // 文件夹层级：领域 / 课程 / [部分] / 章节 / 小节 / 更深。“部分”可有可无，所以按名称判断，写进 data-mk-level，
    // 样式表按它设字号粗细（不再按嵌套深度）。“部分”文件夹的编号“01 ”包进 .mk-part-num 隐藏，“第一部分”包进 .mk-part-label。
    const tagFolder = (titleEl) => {
      const path = titleEl.getAttribute("data-path");
      if (!path || path.startsWith("_") || /(^|\/)作业$/.test(path)) return;
      const level = folderLevel(path);
      if (titleEl.getAttribute("data-mk-level") !== level) titleEl.setAttribute("data-mk-level", level);
      const el = titleEl.querySelector(".nav-folder-title-content");
      if (level !== "部分" || !el || el.isContentEditable || el.querySelector(".mk-part-label")) return;
      const m = el.textContent.match(PART_NAME);
      if (!m) return;
      el.empty();
      el.createSpan({ cls: "mk-part-num", text: m[1] });
      el.createSpan({ cls: "mk-part-label", text: m[2] });
      if (m[3]) { el.appendText(" "); el.createSpan({ cls: "mk-part-name", text: m[3] }); }
    };
    const attach = () => {
      for (const leaf of this.app.workspace.getLeavesOfType("file-explorer")) {
        const root = leaf.view.containerEl;
        if (this.explorerObservers.has(root)) continue;
        let queued = false;
        const scan = () => {
          queued = false;
          root.querySelectorAll(".nav-file-title-content").forEach(decorate);
          root.querySelectorAll(".nav-folder-title[data-path]").forEach(tagFolder);
        };
        this.explorerScans = this.explorerScans || [];
        this.explorerScans.push(scan);
        scan();
        const obs = new MutationObserver(() => { if (!queued) { queued = true; requestAnimationFrame(scan); } });
        obs.observe(root, { childList: true, subtree: true, characterData: true });
        this.explorerObservers.set(root, obs);
      }
    };
    attach();
    this.registerEvent(this.app.workspace.on("layout-change", attach));
  }

  // 供 dataviewjs 视图调用：app.plugins.plugins["mk-tools"].button(el, "exam-section", null, 路径)
  button(parent, id, label, sourcePath) {
    const a = ACTIONS[id];
    const btn = parent.createEl("button", { cls: "mk-btn" + (a.kind === "local" ? "" : " is-ai") + (unavailable(id) ? " is-unavailable" : "") });
    const icon = btn.createSpan({ cls: "mk-btn-icon" });
    require("obsidian").setIcon(icon, a.icon);
    btn.createSpan({ text: label || a.label });
    btn.addEventListener("click", (e) => { e.preventDefault(); this.run(id, sourcePath); });
    return btn;
  }

  // ---------- 上下文 ----------
  context(sourcePath) {
    const file = sourcePath ? this.app.vault.getAbstractFileByPath(sourcePath) : this.app.workspace.getActiveFile();
    const fm = file instanceof TFile ? this.app.metadataCache.getFileCache(file)?.frontmatter ?? {} : {};
    const type = fm.type;
    let folder = file?.parent ?? null;
    if (folder && folder.name === "作业" && folder.parent) folder = folder.parent;   // 作业子文件夹 → 所在小节
    if (folder && folder.isRoot && folder.isRoot()) folder = null;
    return { file: file instanceof TFile ? file : null, fm, type, folder,
             isEntry: ENTRY_TYPES.includes(type), isHomework: type === "作业" };
  }

  check(a, c) {
    if (a.need === "entry" && !c.isEntry) return "请先打开一个定理、定义或例题等条目";
    if (a.need === "homework" && !c.isHomework) return "请先打开一道作业";
    if (a.need === "folder" && !c.folder) return "请先打开某个小节里的笔记或小节首页";
    return null;
  }

  async run(id, sourcePath) {
    const a = ACTIONS[id];
    const c = this.context(sourcePath);
    if (unavailable(id)) return new Notice(`「${a.label}」需要 Claudian 或电脑上的脚本，请在电脑上操作。`);
    const err = this.check(a, c);
    if (err) return new Notice(err);
    try {
      if (a.kind === "local") return await a.run(this, c);
      await this.askClaude(a.prompt(c), { send: a.kind === "ai", file: c.file });
    } catch (e) {
      console.error("[mk-tools]", e);
      new Notice(`操作失败：${e.message}`);
    }
  }

  // ---------- Claudian 桥接 ----------
  async claudianView() {
    const find = () => {
      let v = null;
      this.app.workspace.iterateAllLeaves((l) => { if (l.view?.getViewType?.() === "claudian-view") v = l.view; });
      return v;
    };
    let v = find();
    if (!v) {
      await this.app.commands.executeCommandById("realclaudian:open-view");
      for (let i = 0; i < 30 && !(v = find()); i++) await sleep(100);
    }
    if (v) this.app.workspace.revealLeaf(v.leaf);
    return v;
  }

  async askClaude(prompt, { send, file }) {
    // 让新对话关联到发起操作的笔记
    if (file && this.app.workspace.getActiveFile() !== file) await this.app.workspace.getLeaf(false).openFile(file);
    try {
      const v = await this.claudianView();
      if (!v) throw new Error("找不到 Claudian 面板");
      let tab = v.getActiveTab();
      const used = (tab?.state?.messages?.length ?? 0) > 0 || tab?.linkedContent?.getSnapshot?.().mode === "locked";
      if (tab?.state?.isStreaming) { await v.createNewTab(); }
      else if (used) { await v.tabManager.createNewConversation(); }
      for (let i = 0; i < 20; i++) { tab = v.getActiveTab(); if (tab?.controllers?.inputController) break; await sleep(100); }
      const nav = tab.controllers.promptHistoryNavigation;
      if (nav?.replaceInput) nav.replaceInput(prompt); else tab.composer.appendText(prompt);
      if (send) await tab.controllers.inputController.sendMessage();
      else tab.composer.focus();
    } catch (e) {
      console.warn("[mk-tools] Claudian 接口不可用，改为复制到剪贴板", e);
      await navigator.clipboard.writeText(prompt);
      new Notice("没能直接发送到 Claudian，提示词已复制到剪贴板，请在 Claudian 输入框粘贴。", 8000);
    }
  }

  // ---------- 本地动作 ----------
  pickMastery(c) {
    const items = [0, 1, 2, 3].map((m) => ({ value: m, label: `${m}  ${["未学", "看过", "理解", "掌握"][m]}` }));
    new ChoiceModal(this.app, `「${c.fm.name || c.file.basename}」的掌握度（当前：${c.fm.mastery ?? "未填"}）`, items, async (m) => {
      await this.app.fileManager.processFrontMatter(c.file, (fm) => { fm.mastery = m; fm.last_review = today(); });
      new Notice(`已记录：掌握度 ${m}，复习日期 ${today()}`);
    }).open();
  }

  async approve(c) {
    await this.app.fileManager.processFrontMatter(c.file, (fm) => { fm.status = "已审"; });
    new Notice("已标为“已审”");
  }

  async markReviewed(c) {
    await this.app.fileManager.processFrontMatter(c.file, (fm) => { fm.last_review = today(); });
    new Notice(`已记录复习日期 ${today()}`);
  }

  pickHwStatus(c) {
    const items = ["未做", "做错", "完成"].map((s) => ({ value: s, label: s }));
    new ChoiceModal(this.app, `作业状态（当前：${c.fm.hw_status ?? "未做"}）`, items, async (s) => {
      await this.app.fileManager.processFrontMatter(c.file, (fm) => { fm.hw_status = s; });
      new Notice(`作业状态：${s}`);
    }).open();
  }

  // ---------- 导出 PDF 讲义 ----------
  pickExport(c) {
    // 根据当前笔记所在位置，给出“本节 / 本章 / 本部分 / 整门课”几种范围（课程下有“部分”层时章节、小节各深一层）
    const folder = c.folder?.path || "";
    const parts = folder.split("/").filter(Boolean);
    const k = hasPart(parts) ? 1 : 0;
    const scopes = [];
    if (parts.length >= 4 + k) scopes.push(["本节", parts.slice(0, 4 + k).join("/")]);
    if (parts.length >= 3 + k) scopes.push(["本章", parts.slice(0, 3 + k).join("/")]);
    if (k) scopes.push(["本部分", parts.slice(0, 3).join("/")]);
    if (parts.length >= 2) scopes.push(["整门课", parts.slice(0, 2).join("/")]);
    if (!scopes.length) return new Notice("请先打开某门课程里的笔记，再导出讲义");
    const modes = [["完整讲义", []], ["复习提纲（不含证明）", ["--no-proof"]], ["含作业解答", ["--solutions"]]];
    const items = [];
    for (const [sl, sp] of scopes) for (const [ml, mf] of modes)
      items.push({ value: { path: sp, flags: mf }, label: `${sl}：${sp.split("/").pop().replace(/^\d+\s/, "")} · ${ml}` });
    new ChoiceModal(this.app, "导出哪部分？", items, (v) => this.exportPdf(v.path, v.flags)).open();
  }

  exportPdf(scopePath, flags) {
    const { execFile } = require("child_process");
    const cwd = this.app.vault.adapter.getBasePath();
    const notice = new Notice("正在排版导出，请稍候……", 0);
    execFile("node", ["_工具/export_pdf.js", scopePath, ...flags], { cwd, timeout: 180000 }, (err, out, errOut) => {
      notice.hide();
      const m = String(out || "").match(/已导出：(.+\.pdf)/);
      if (err || !m) return new Notice(`导出失败：${(errOut || err?.message || "未知错误").slice(0, 200)}`, 10000);
      new Notice(String(out).trim(), 8000);
      require("electron").shell.openPath(require("path").join(cwd, m[1]));
    });
  }

  refreshIndex() {
    const { exec } = require("child_process");
    const cwd = this.app.vault.adapter.getBasePath();
    new Notice("正在刷新索引……");
    exec("python _工具/index.py", { cwd, env: { ...process.env, PYTHONIOENCODING: "utf-8" } }, (err, out) => {
      const lines = String(out || "").trim().split("\n");
      new Notice(lines.slice(0, 3).join("\n") + (lines.length > 3 ? `\n……共 ${lines.length - 3} 行问题，详见 /lint` : ""), 8000);
      if (err && !out) new Notice(`刷新失败：${err.message}`);
    });
  }

  // ---------- 标题栏图标 ----------
  refreshHeader() {
    this.app.workspace.iterateAllLeaves((leaf) => {
      const view = leaf.view;
      if (!(view instanceof MarkdownView)) return;
      (this.headerEls.get(view) || []).forEach((el) => el.remove());
      const c = this.context(view.file?.path);
      const key = c.isHomework ? "homework" : THEOREM_TYPES.includes(c.type) ? "theorem"
        : c.type === "例题" ? "example" : c.type === "目录" && view.file?.parent && !view.file.parent.isRoot() ? "folder" : null;
      const els = [];
      // addAction 会把图标插到最左边，所以倒序添加以保持顺序
      for (const id of [...(HEADER[key] || [])].filter((id) => !unavailable(id)).reverse()) {
        const a = ACTIONS[id];
        const el = view.addAction(a.icon, a.label, () => this.run(id, view.file?.path));
        el.addClass("mk-header-action");
        els.push(el);
      }
      this.headerEls.set(view, els);
      this.renderNoteBar(view, c);
      this.collapseProperties(view);
    });
  }

  // ---------- 属性区默认收起 ----------
  // 每次打开一篇笔记时收起一次（点 Obsidian 原生的折叠标题）；之后用户手动展开不会被再次收起。
  collapseProperties(view) {
    const path = view.file?.path;
    if (!path || this.collapsedFor.get(view) === path) return;
    this.collapsedFor.set(view, path);
    const tryCollapse = (n) => {
      const mc = view.containerEl.querySelector(view.getMode() === "preview"
        ? ".markdown-reading-view .metadata-container" : ".markdown-source-view .metadata-container");
      if (!mc) { if (n > 0) setTimeout(() => tryCollapse(n - 1), 150); return; }
      if (!mc.hasClass("is-collapsed")) mc.querySelector(".metadata-properties-heading")?.click();
    };
    setTimeout(() => tryCollapse(6), 120);
  }

  // ---------- 条目顶部状态栏：掌握度 / 作业状态 ----------
  renderNoteBar(view, c) {
    view.contentEl.querySelectorAll(":scope > .mk-note-bar").forEach((el) => el.remove());
    if (!c.file || !(THEOREM_TYPES.includes(c.type) || c.type === "例题" || c.isHomework)) return;
    const bar = createDiv({ cls: "mk-note-bar" });
    view.contentEl.prepend(bar);
    if (c.isHomework) {
      bar.createSpan({ cls: "mk-bar-label", text: "作业状态" });
      const seg = bar.createDiv({ cls: "mk-seg" });
      const cur = c.fm.hw_status || "未做";
      for (const s of ["未做", "做错", "完成"]) {
        const b = seg.createEl("button", { text: s, cls: "mk-seg-btn" + (s === cur ? " is-on" : "") + (s === "做错" ? " is-wrong" : "") });
        b.addEventListener("click", async () => {
          await this.app.fileManager.processFrontMatter(c.file, (fm) => { fm.hw_status = s; });
        });
      }
      this.renderReviewFlag(bar, c);
      return;
    }
    bar.createSpan({ cls: "mk-bar-label", text: "掌握度" });
    const seg = bar.createDiv({ cls: "mk-seg" });
    const m = c.fm.mastery === undefined || c.fm.mastery === null || c.fm.mastery === "" ? null : Number(c.fm.mastery);
    ["未学", "看过", "理解", "掌握"].forEach((t, i) => {
      const b = seg.createEl("button", { text: t, cls: "mk-seg-btn" + (m === i ? " is-on" : "") });
      b.setAttr("aria-label", `设为 ${i}（${t}），并记录今天复习过`);
      b.addEventListener("click", async () => {
        await this.app.fileManager.processFrontMatter(c.file, (fm) => { fm.mastery = i; fm.last_review = today(); });
      });
    });
    const last = c.fm.last_review ? String(c.fm.last_review).slice(0, 10) : null;
    bar.createSpan({ cls: "mk-bar-meta", text: last ? `上次复习 ${last}` : "还没有复习记录" });
    const rb = bar.createEl("button", { cls: "mk-bar-link", text: "今天复习过" });
    rb.addEventListener("click", () => this.markReviewed(c));
    this.renderReviewFlag(bar, c);
  }

  // 状态栏右侧：重点标注星标（属性 star）；AI 生成或修改的条目再显示“待审 · 标为已审”
  renderReviewFlag(bar, c) {
    const box = bar.createSpan({ cls: "mk-bar-review" });
    const starred = c.fm.star === true;
    const st = box.createEl("button", { cls: "mk-star" + (starred ? " is-on" : ""), text: starred ? "★" : "☆" });
    st.setAttr("aria-label", starred ? "取消重点标注" : "标为重点（文件浏览器中加粗）");
    st.addEventListener("click", async () => {
      await this.app.fileManager.processFrontMatter(c.file, (fm) => { if (starred) delete fm.star; else fm.star = true; });
    });
    if (c.fm.status !== "待审") return;
    box.createSpan({ cls: "mk-flag", text: "待审" });
    const b = box.createEl("button", { cls: "mk-bar-link", text: "标为已审" });
    b.setAttr("aria-label", "这一条由 AI 生成或修改，核对无误后点这里");
    b.addEventListener("click", () => this.approve(c));
  }

  onunload() {
    for (const [root, obs] of this.explorerObservers || []) {
      obs.disconnect();
      root.querySelectorAll(".mk-type-prefix, .mk-part-label").forEach((sp) => { const el = sp.parentElement; el.textContent = el.textContent; });
      root.querySelectorAll("[data-mk-level]").forEach((el) => el.removeAttribute("data-mk-level"));
    }
    this.app.workspace.iterateAllLeaves((leaf) => {
      (this.headerEls.get(leaf.view) || []).forEach((el) => el.remove());
      leaf.view?.contentEl?.querySelectorAll(":scope > .mk-note-bar").forEach((el) => el.remove());
    });
  }
};

function sleep(ms) { return new Promise((r) => setTimeout(r, ms)); }
