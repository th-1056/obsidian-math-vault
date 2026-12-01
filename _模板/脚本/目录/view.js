// 目录视图：被各级文件夹首页（以及主页）通过 dv.view("_模板/脚本/目录") 调用。
// 有子文件夹时显示卡片（条目数、掌握进度）；本文件夹下的知识条目按讲义先后顺序（order）列出，作业单独分组在下方。
const TYPES = ["定义", "定理", "命题", "引理", "推论", "例题", "作业", "笔记"];
const cur = dv.current();
const curPath = cur?.file?.path ?? dv.currentFilePath ?? "";
const folder = cur?.file?.folder ?? (curPath.includes("/") ? curPath.slice(0, curPath.lastIndexOf("/")) : ""); // 主页在根目录时为 ""
const hidden = (name) => name.startsWith("_") || name.startsWith(".");
const natural = (a, b) => String(a).localeCompare(String(b), "zh", { numeric: true });

const folderObj = folder ? app.vault.getAbstractFileByPath(folder) : app.vault.getRoot();
if (!folderObj) { dv.paragraph("找不到所在文件夹"); return; }
// 小节下的“作业”子文件夹不显示成卡片，里面的作业直接列在本页的“作业”分组
const HW_DIR = "作业";
const subs = folderObj.children
  .filter((c) => c.children && !hidden(c.name) && c.name !== HW_DIR)
  .sort((a, b) => natural(a.name, b.name));

const all = dv.pages().where((p) => TYPES.includes(p.type) && !hidden(p.file.path));
const within = (f) => all.where((p) => f === "" || p.file.folder === f || p.file.folder.startsWith(f + "/"));

const root = dv.el("div", "", { cls: "mk-dir" });

// 内部链接：带 internal-link 类和 data-href，Obsidian 会接管点击与悬停预览
function link(parent, path, text, cls) {
  const a = parent.createEl("a", { text, cls: "internal-link" + (cls ? " " + cls : "") });
  a.setAttr("data-href", path);
  a.setAttr("href", path);
  return a;
}
function dots(parent, m) {
  const span = parent.createSpan({ cls: "mk-dots" });
  const n = typeof m === "number" ? Math.max(0, Math.min(3, m)) : 0;
  span.createSpan({ text: "●".repeat(n) });
  span.createSpan({ text: "○".repeat(3 - n), cls: "off" });
  span.setAttr("title", typeof m === "number" ? `掌握度 ${m}/3` : "掌握度未填");
}

// ---------- 子文件夹卡片 ----------
if (subs.length) {
  const t = root.createDiv({ cls: "mk-section-title", text: "目录" });
  t.createSpan({ cls: "mk-count", text: `${subs.length} 项` });
  const grid = root.createDiv({ cls: "mk-cards" });
  for (const s of subs) {
    const notePath = `${s.path}/${s.name}.md`;
    const target = app.vault.getAbstractFileByPath(notePath) ? notePath : s.path;
    const card = link(grid, target, "", "mk-card");
    card.createDiv({ cls: "mk-card-name", text: s.name });
    const pages = within(s.path);
    const meta = card.createDiv({ cls: "mk-card-meta" });
    const counts = TYPES.map((ty) => [ty, pages.where((p) => p.type === ty).length]).filter(([, n]) => n);
    if (counts.length) counts.forEach(([ty, n]) => meta.createSpan({ text: `${ty} ${n}` }));
    else meta.createSpan({ text: "暂无条目" });
    const scored = pages.where((p) => p.type !== "笔记");
    const pct = scored.length ? scored.array().reduce((acc, p) => acc + (Number(p.mastery) || 0), 0) / (3 * scored.length) : 0;
    const bar = card.createDiv({ cls: "mk-bar" });
    bar.createSpan().style.width = `${Math.round(pct * 100)}%`;
    bar.setAttr("title", `平均掌握 ${Math.round(pct * 100)}%`);
  }
}

// ---------- 本文件夹的条目 ----------
const here = all.where((p) => (p.file.folder === folder || p.file.folder === (folder ? folder + "/" : "") + HW_DIR) && p.file.path !== curPath);
const ord = (p) => (typeof p.order === "number" ? p.order : 1e9);
const byOrder = (a, b) => ord(a) - ord(b) || natural(a.id ?? a.file.name, b.id ?? b.file.name);
const GROUPS = [
  ["条目", here.where((p) => p.type !== "作业").array().sort(byOrder)],
  ["作业", here.where((p) => p.type === "作业").array().sort(byOrder)],
];
for (const [title, group] of GROUPS) {
  if (!group.length) continue;
  const t = root.createDiv({ cls: "mk-section-title", text: title });
  t.createSpan({ cls: "mk-count", text: `${group.length}` });
  const list = root.createDiv({ cls: "mk-list" });
  for (const p of group) {
    const ty = p.type;
    const row = list.createDiv({ cls: "mk-row" });
    const chipText = ty === "作业"
      ? (p.id ? String(p.id).replace(/^[^-]*-\D*/, "") : ty)
      : (p.id ? String(p.id).replace(/^[^-]*-/, "").replace(/^([^\dA-Za-z]+)(?=[0-9A-Za-z])/, "$1 ") : ty);
    const chip = row.createSpan({ cls: "mk-chip", text: chipText });
    chip.setAttr("data-t", ty);
    const cell = row.createDiv();
    link(cell, p.file.path, p.name || p.file.name.replace(/^\S+\s/, ""));
    if (p.status === "待审") cell.createSpan({ cls: "mk-flag", text: "待审" });
    // 简述按 Markdown 渲染，可以含行内公式 $...$
    const sum = row.createDiv({ cls: "mk-sum" });
    if (p.summary) dv.el("span", String(p.summary), { container: sum });
    if (ty === "作业") row.createSpan({ cls: "mk-sum", text: p.hw_status ?? "未做" });
    else dots(row, p.mastery);
  }
}
if (!subs.length && !here.length) root.createDiv({ cls: "mk-empty", text: "这里还是空的。右键文件夹 → 新建笔记，即可添加定理、例题等条目。" });
