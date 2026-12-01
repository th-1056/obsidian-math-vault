// 学习看板：由“学习看板.md”通过 dv.view("_模板/脚本/看板") 调用。
// 规则与 _工具/study.py 一致：mastery 0–3；复习间隔 看过 2 天、理解 7 天、掌握 21 天；
// mastery 为空或 0 的条目不进入复习。
const TYPES = ["定义", "定理", "命题", "引理", "推论", "例题", "作业"];
const INTERVAL = { 1: 2, 2: 7, 3: 21 };
const LEVEL = ["未学", "看过", "理解", "掌握"];
const DAY = 86400000;
const today = new Date(); today.setHours(0, 0, 0, 0);
const natural = (a, b) => String(a).localeCompare(String(b), "zh", { numeric: true });
const PART_SEG = /^\d+\s+第\S*部分(\s|$)/;   // 课程和章节之间可选的“部分”层，如“01 第一部分 极限理论”

const pages = dv.pages().where((p) => TYPES.includes(p.type) && !p.file.path.startsWith("_")).array();
const pending = pages.filter((p) => p.status === "待审");
const learn = pages.filter((p) => p.type !== "作业");
const hw = pages.filter((p) => p.type === "作业");

const mastery = (p) => { const m = Number(p.mastery); return p.mastery === null || p.mastery === undefined || p.mastery === "" || isNaN(m) ? null : Math.max(0, Math.min(3, m)); };
const toDate = (v) => {
  if (!v) return null;
  const d = v.ts ? new Date(v.ts) : new Date(String(v).slice(0, 10));
  if (isNaN(d)) return null;
  d.setHours(0, 0, 0, 0);
  return d;
};
function due(p) {
  const m = mastery(p);
  if (!m) return null;
  const last = toDate(p.last_review);
  if (!last) return { overdue: 0, last: null };
  const next = new Date(last.getTime() + INTERVAL[m] * DAY);
  return next <= today ? { overdue: Math.round((today - next) / DAY), last } : null;
}

const root = dv.el("div", "", { cls: "mk-dir mk-board" });
function link(parent, p, text) {
  const a = parent.createEl("a", { text: text ?? (p.name || p.file.name.replace(/^\S+\s/, "")), cls: "internal-link" });
  a.setAttr("data-href", p.file.path); a.setAttr("href", p.file.path);
  return a;
}
function dots(parent, m) {
  const s = parent.createSpan({ cls: "mk-dots" });
  s.createSpan({ text: "●".repeat(m ?? 0) }); s.createSpan({ text: "○".repeat(3 - (m ?? 0)), cls: "off" });
}
function title(text, count) {
  const t = root.createDiv({ cls: "mk-section-title", text });
  if (count !== undefined) t.createSpan({ cls: "mk-count", text: String(count) });
}

// ---------- 指标卡片 ----------
const filled = learn.filter((p) => mastery(p) !== null);
const masteredN = learn.filter((p) => mastery(p) === 3).length;
const avg = learn.length ? learn.reduce((s, p) => s + (mastery(p) ?? 0), 0) / (3 * learn.length) : 0;
const dueList = pages.map((p) => [due(p), p]).filter(([d]) => d).sort((a, b) => b[0].overdue - a[0].overdue);
const hwDone = hw.filter((p) => p.hw_status === "完成").length;
const hwWrong = hw.filter((p) => p.hw_status === "做错");

const tiles = root.createDiv({ cls: "mk-tiles" });
function tile(label, value, sub, accent) {
  const t = tiles.createDiv({ cls: "mk-tile" + (accent ? " is-accent" : "") });
  t.createDiv({ cls: "mk-tile-value", text: value });
  t.createDiv({ cls: "mk-tile-label", text: label });
  if (sub) t.createDiv({ cls: "mk-tile-sub", text: sub });
}
tile("平均掌握度", `${Math.round(avg * 100)}%`, `已填 ${filled.length}/${learn.length}`);
tile("已掌握", String(masteredN), learn.length ? `占 ${Math.round((masteredN / learn.length) * 100)}%` : "");
tile("今日待复习", String(dueList.length), dueList.length ? `最久超期 ${dueList[0][0].overdue} 天` : "没有到期", dueList.length > 0);
tile("作业完成", `${hwDone}/${hw.length}`, hwWrong.length ? `做错 ${hwWrong.length} 道` : "");
tile("待审条目", String(pending.length), pending.length ? "AI 生成，待核对" : "都核对过了");

// ---------- 今日复习 ----------
title("今日复习", dueList.length);
if (!dueList.length) {
  root.createDiv({ cls: "mk-empty", text: filled.length ? "今天没有到期的复习。" : "还没有填写掌握度。在条目属性里填 mastery（0–3），这里会按遗忘间隔提醒复习。" });
} else {
  const list = root.createDiv({ cls: "mk-list" });
  for (const [d, p] of dueList.slice(0, 12)) {
    const row = list.createDiv({ cls: "mk-row" });
    row.createSpan({ cls: "mk-chip", text: p.type === "例题" ? "例" : p.type }).setAttr("data-t", p.type);
    link(row.createDiv(), p);
    row.createDiv({ cls: "mk-sum", text: d.last ? `上次 ${d.last.toISOString().slice(0, 10)}，超期 ${d.overdue} 天` : "从未记录复习日期" });
    dots(row, mastery(p));
  }
}

// ---------- 各章节进度 ----------
title("学习进度");
const legend = root.createDiv({ cls: "mk-legend" });
["未填/未学", "看过", "理解", "掌握"].forEach((t, i) => { const s = legend.createSpan(); s.createSpan({ cls: `mk-swatch l${i}` }); s.appendText(t); });

const groups = {};
for (const p of learn.concat(hw)) {
  const parts = p.file.folder.replace(/\/作业$/, "").split("/");   // 作业子文件夹计入所在小节
  const k = PART_SEG.test(parts[2] ?? "") ? 1 : 0;                  // 课程下有“部分”层时，章节深一层
  const chapter = parts.slice(0, 3 + k).join("/"), section = parts.slice(3 + k).join("/") || "（章节首页）";
  ((groups[chapter] ??= {})[section] ??= []).push(p);
}
for (const chapter of Object.keys(groups).sort(natural)) {
  const segs = chapter.split("/");
  const [domain, course] = segs, part = segs.length > 3 ? segs[2] : null, chap = segs[segs.length - 1];
  const box = root.createDiv({ cls: "mk-progress" });
  const head = box.createDiv({ cls: "mk-progress-head" });
  head.createSpan({ cls: "mk-progress-course", text: `${course?.replace(/^\d+\s/, "") ?? domain} · ` });
  if (part) head.createSpan({ cls: "mk-progress-course", text: `${part.replace(/^\d+\s/, "").split(/\s/)[0]} · ` });
  head.createSpan({ cls: "mk-progress-chapter", text: segs.length >= 3 ? chap.replace(/^\d+\s/, "") : "" });
  for (const section of Object.keys(groups[chapter]).sort(natural)) {
    const es = groups[chapter][section];
    const ls = es.filter((p) => p.type !== "作业"), hs = es.filter((p) => p.type === "作业");
    const row = box.createDiv({ cls: "mk-progress-row" });
    const folderNote = `${chapter}/${section}/${section.split("/").pop()}.md`;
    const a = row.createEl("a", { text: section, cls: "internal-link mk-progress-name" });
    a.setAttr("data-href", folderNote); a.setAttr("href", folderNote);
    const bar = row.createDiv({ cls: "mk-stack" });
    const counts = [0, 0, 0, 0];
    ls.forEach((p) => counts[mastery(p) ?? 0]++);
    counts.forEach((n, i) => { if (n) { const seg = bar.createSpan({ cls: `l${i}` }); seg.style.flexGrow = n; seg.setAttr("title", `${["未填/未学", "看过", "理解", "掌握"][i]} ${n}`); } });
    row.createSpan({ cls: "mk-sum", text: `掌握 ${counts[3]}/${ls.length}` + (hs.length ? ` · 作业 ${hs.filter((p) => p.hw_status === "完成").length}/${hs.length}` : "") });
  }
}

// ---------- 作业 ----------
const todo = hw.filter((p) => p.hw_status !== "完成").sort((a, b) => (a.hw_status === "做错" ? -1 : 0) - (b.hw_status === "做错" ? -1 : 0) || natural(a.id ?? "", b.id ?? ""));
title("待完成作业", todo.length);
if (todo.length) {
  const list = root.createDiv({ cls: "mk-list" });
  for (const p of todo.slice(0, 10)) {
    const row = list.createDiv({ cls: "mk-row" });
    row.createSpan({ cls: "mk-chip", text: p.id ? String(p.id).replace(/^[^-]*-\D*/, "") : "作业" }).setAttr("data-t", "作业");
    link(row.createDiv(), p);
    const sum = row.createDiv({ cls: "mk-sum" });
    if (p.summary) dv.el("span", String(p.summary), { container: sum });
    row.createSpan({ cls: "mk-hw" + (p.hw_status === "做错" ? " is-wrong" : ""), text: p.hw_status || "未做" });
  }
  if (todo.length > 10) root.createDiv({ cls: "mk-empty", text: `另有 ${todo.length - 10} 道，问 /study homework 查看全部。` });
}
