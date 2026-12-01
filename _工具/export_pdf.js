// 导出 PDF 讲义：把一个小节、章节、课程（或单篇笔记）排成讲义，用 Edge 无头模式打印成 PDF。
//
// 用法：node _工具/export_pdf.js <路径> [选项]
//   <路径>         知识库内的文件夹或笔记，例如 "01 分析学/01 数学分析/01 实数与数列的极限/1.5 单调数列"
//   --no-proof     不含证明和解答（复习提纲）
//   --no-hw        不含作业
//   --solutions    作业附上“我的解答”和“参考解答与批改”
//   --mastery      在条目标题旁标出掌握度（●●○）
//   --title 标题    自定义封面标题
//   --keep-html    同时保留中间生成的 HTML（在 .import/export/）
// 输出：_导出/<标题>.pdf
//
// 依赖：.tools/node_modules 里的 markdown-it、js-yaml、mathjax-full（cd .tools && npm i）；Microsoft Edge。
const fs = require("fs");
const path = require("path");
const { execFileSync } = require("child_process");

const ROOT = path.resolve(__dirname, "..");
const req = (m) => require(path.join(ROOT, ".tools", "node_modules", m));
const MarkdownIt = req("markdown-it");
const yaml = req("js-yaml");
const mj = (p) => req(path.join("mathjax-full", "js", p));
const { mathjax } = mj("mathjax.js");
const { TeX } = mj("input/tex.js");
const { SVG } = mj("output/svg.js");
const { liteAdaptor } = mj("adaptors/liteAdaptor.js");
const { RegisterHTMLHandler } = mj("handlers/html.js");
const { AllPackages } = mj("input/tex/AllPackages.js");

// ---------- 参数 ----------
const argv = process.argv.slice(2);
const flag = (f) => argv.includes(f);
const opt = (f) => (argv.includes(f) ? argv[argv.indexOf(f) + 1] : null);
const target = argv.find((a, i) => !a.startsWith("--") && argv[i - 1] !== "--title");
if (!target) { console.log(fs.readFileSync(__filename, "utf8").split("\n").slice(0, 16).join("\n")); process.exit(1); }
const OPT = { proof: !flag("--no-proof"), hw: !flag("--no-hw"), solutions: flag("--solutions"),
              mastery: flag("--mastery"), title: opt("--title"), keepHtml: flag("--keep-html") };

const abs = path.resolve(ROOT, target);
if (!fs.existsSync(abs)) { console.error(`找不到：${target}`); process.exit(1); }
const relTarget = path.relative(ROOT, abs).split(path.sep).join("/");

// ---------- 收集笔记 ----------
const TYPES = ["定义", "定理", "命题", "引理", "推论", "例题", "笔记", "作业"];
const THM = ["定理", "命题", "引理", "推论"];
function readNote(file) {
  const text = fs.readFileSync(file, "utf8");
  const m = text.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n?/);
  let fm = {};
  if (m) { try { fm = yaml.load(m[1]) || {}; } catch { fm = {}; } }
  return { file, rel: path.relative(ROOT, file).split(path.sep).join("/"), name: path.basename(file, ".md"),
           fm, body: m ? text.slice(m[0].length) : text };
}
function walk(dir, out) {
  for (const f of fs.readdirSync(dir).sort((a, b) => a.localeCompare(b, "zh", { numeric: true }))) {
    if (f.startsWith(".") || f.startsWith("_")) continue;
    const p = path.join(dir, f);
    if (fs.statSync(p).isDirectory()) walk(p, out);
    else if (f.endsWith(".md")) out.push(readNote(p));
  }
  return out;
}
const all = fs.statSync(abs).isDirectory() ? walk(abs, []) : [readNote(abs)];
const entries = all.filter((n) => TYPES.includes(n.fm.type) && (OPT.hw || n.fm.type !== "作业"));
const folderNotes = new Map(all.filter((n) => n.fm.type === "目录").map((n) => [path.dirname(n.rel), n]));
if (!entries.length) { console.error("这个范围里没有可导出的条目。"); process.exit(1); }

// 链接目标：导出范围内的条目用锚点，其余显示为普通文字
const anchor = new Map(entries.map((n, i) => [n.name, `e${i}`]));

// ---------- 公式 ----------
RegisterHTMLHandler(liteAdaptor());
const adaptor = liteAdaptor();
const mjDoc = mathjax.document("", { InputJax: new TeX({ packages: AllPackages }), OutputJax: new SVG({ fontCache: "local" }) });
let mathErrors = 0;
function tex2svg(tex, display) {
  try {
    const node = mjDoc.convert(tex, { display });
    return adaptor.outerHTML(node);
  } catch (e) {
    mathErrors++;
    return `<code class="math-error">${escapeHtml(tex)}</code>`;
  }
}
const escapeHtml = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

// ---------- 插图文件索引（按文件名查找 _附件 下的图片） ----------
const IMAGES = new Map();
(function scanImages(dir) {
  if (!fs.existsSync(dir)) return;
  for (const f of fs.readdirSync(dir)) {
    const p = path.join(dir, f);
    if (fs.statSync(p).isDirectory()) scanImages(p);
    else if (/\.(png|jpe?g|gif|svg|webp)$/i.test(f)) IMAGES.set(f, p);
  }
})(path.join(ROOT, "_附件"));

// ---------- Markdown → HTML ----------
const md = new MarkdownIt({ html: true, breaks: false, linkify: false });
function renderMd(src) {
  const math = [];
  // 1. 先把公式换成占位符，避免被 Markdown 解析
  src = src.replace(/\$\$([\s\S]+?)\$\$/g, (_, t) => { math.push(tex2svg(t, true)); return `\n\nMKMATHD${math.length - 1}X\n\n`; });
  src = src.replace(/\$([^$\n]+?)\$/g, (_, t) => { math.push(tex2svg(t, false)); return `MKMATHI${math.length - 1}X`; });
  // 2. 插图：![[图片名.png|宽度]]，下一行若是 *斜体* 则作为图注
  src = src.replace(/!\[\[([^\]|#]+?\.(?:png|jpe?g|gif|svg|webp))(?:\|(\d+))?\]\](?:[ \t]*\n[ \t]*\*([^\n]+)\*)?/gi, (_, f, w, cap) => {
    const file = IMAGES.get(path.basename(f.trim()));
    if (!file) return `<span class="xref-out">（缺图：${f}）</span>`;
    const style = w ? ` style="width:${Math.min(+w, 520)}px"` : "";
    return `\n\n<figure><img src="file:///${file.split(path.sep).join("/")}"${style}>${cap ? `<figcaption>${cap}</figcaption>` : ""}</figure>\n\n`;
  });
  // 3. 内部链接
  src = src.replace(/\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]/g, (_, t, label) => {
    const name = t.trim().replace(/^\?/, "");
    const text = label || name.replace(/^(定义|定理|命题|引理|推论|例子|例|作业|笔记)\s+/, "");
    const a = anchor.get(name);
    return a ? `<a class="xref" href="#${a}">${text}</a>` : `<span class="xref-out">${text}</span>`;
  });
  let html = md.render(src);
  // 4. 换回公式
  html = html.replace(/<p>\s*MKMATHD(\d+)X\s*<\/p>/g, (_, i) => `<div class="math-display">${math[i]}</div>`)
             .replace(/MKMATHD(\d+)X/g, (_, i) => `<div class="math-display">${math[i]}</div>`)
             .replace(/MKMATHI(\d+)X/g, (_, i) => math[i]);
  return html;
}

// 把正文拆成：提示框 {kind, fold, title, text} 和普通段落 {kind:"md", text}
function parseBody(body) {
  const blocks = [];
  let cur = null, plain = [];
  const flush = () => { if (plain.join("").trim()) blocks.push({ kind: "md", text: plain.join("\n") }); plain = []; };
  for (const line of body.replace(/```[\s\S]*?```/g, "").split(/\r?\n/)) {
    const m = line.match(/^>\s*\[!(\w+)\]([+-]?)\s*(.*)$/);
    if (m) { flush(); cur = { kind: m[1], fold: m[2], title: m[3], lines: [] }; blocks.push(cur); continue; }
    if (cur && line.startsWith(">")) { cur.lines.push(line.replace(/^>\s?/, "")); continue; }
    cur = null;
    plain.push(line);
  }
  flush();
  return blocks.map((b) => (b.lines ? { ...b, text: b.lines.join("\n") } : b));
}

// ---------- 条目 ----------
const TYPE_CLASS = { 定义: "definition", 定理: "theorem", 命题: "proposition", 引理: "lemma", 推论: "corollary", 例题: "example", 作业: "exercise", 笔记: "note" };
const dots = (m) => (m === null || m === undefined || m === "" ? "" : `<span class="dots">${"●".repeat(+m)}${"○".repeat(3 - +m)}</span>`);

function renderEntry(n) {
  const fm = n.fm, type = fm.type;
  const blocks = parseBody(n.body);
  let out = "";
  const mainKind = TYPE_CLASS[type];
  for (const b of blocks) {
    if (b.kind === "md") {
      if (type === "笔记") out += renderMd(b.text);
      else if (type === "作业" && OPT.solutions && /##\s*我的解答/.test(b.text)) {
        const t = b.text.replace(/##\s*我的解答/, "").trim();
        if (t) out += `<div class="mine"><span class="tag">我的解答.</span>${renderMd(t)}</div>`;
      }
      continue;
    }
    if (b.kind === mainKind) {
      const title = b.title || type;
      out += `<div class="box ${mainKind}" id="${anchor.get(n.name)}"><div class="box-title">${renderMdInline(title)}${OPT.mastery && type !== "作业" ? dots(fm.mastery) : ""}</div><div class="box-body">${renderMd(b.text)}</div></div>`;
    } else if ((b.kind === "proof" || b.kind === "solution") && type !== "作业" && OPT.proof) {
      const label = (b.title || (b.kind === "proof" ? "证明" : "解")).trim();
      out += `<div class="proof"><span class="tag">${renderMdInline(label)}.</span>${renderMd(b.text)}<div class="qed">∎</div></div>`;
    } else if (b.kind === "solution" && type === "作业" && OPT.solutions && b.text.trim()) {
      out += `<div class="proof"><span class="tag">参考解答与批改.</span>${renderMd(b.text)}</div>`;
    } else if (b.kind === "remark" && b.text.trim() && OPT.proof) {
      out += `<div class="remark"><span class="tag">注.</span>${renderMd(b.text)}</div>`;
    }
  }
  return `<section class="entry">${out}</section>`;
}
const renderMdInline = (s) => renderMd(s).replace(/^<p>|<\/p>\s*$/g, "");

// ---------- 排序与分组 ----------
const nat = (a, b) => String(a ?? "").localeCompare(String(b ?? ""), "zh", { numeric: true });
const idNum = (n) => String(n.fm.id || "").replace(/^[^-]*-\D*/, "") || "~" + n.name;
const order = (n) => (n.fm.type === "定义" ? 0 : THM.includes(n.fm.type) ? 1 : n.fm.type === "例题" ? 2 : n.fm.type === "笔记" ? 3 : 4);
const groups = new Map();
for (const n of entries) {
  const dir = path.dirname(n.rel).replace(/\/作业$/, "");   // 作业子文件夹并入所在小节
  if (!groups.has(dir)) groups.set(dir, []);
  groups.get(dir).push(n);
}
const stripNo = (s) => s.replace(/^\d+\s+/, "");
// 课程和章节之间可选的“部分”层（如“01 第一部分 极限理论”）：有时章节、小节各深一层
const PART_SEG = /^\d+\s+第\S*部分(\s|$)/;
const parts = (dir) => {
  const s = dir.split("/");
  const part = PART_SEG.test(s[2] ?? "") ? s[2] : null;
  const [domain, course, chapter, ...rest] = part ? [s[0], s[1], ...s.slice(3)] : s;
  return { domain, course, part, chapter, rest };
};

let body = "", toc = "", lastChapter = null, lastPart = null;
for (const dir of [...groups.keys()].sort(nat)) {
  const { part, chapter, rest } = parts(dir);
  const section = rest.join(" / ");
  if (part && part !== lastPart) {
    body += `<h1 class="part" id="p-${encodeURIComponent(part)}">${escapeHtml(stripNo(part))}</h1>`;
    toc += `<li class="toc-part"><a href="#p-${encodeURIComponent(part)}">${escapeHtml(stripNo(part))}</a></li>`;
    lastPart = part;
  }
  if (chapter && chapter !== lastChapter) {
    body += `<h1 class="chapter" id="c-${encodeURIComponent(chapter)}">${escapeHtml(stripNo(chapter))}</h1>`;
    toc += `<li class="toc-chapter"><a href="#c-${encodeURIComponent(chapter)}">${escapeHtml(stripNo(chapter))}</a></li>`;
    lastChapter = chapter;
  }
  if (section) {
    const sid = `s-${encodeURIComponent(dir)}`;
    body += `<h2 class="section" id="${sid}">${escapeHtml(section)}</h2>`;
    toc += `<li class="toc-section"><a href="#${sid}">${escapeHtml(section)}</a></li>`;
  }
  const intro = folderNotes.get(dir);
  if (intro) {
    const t = intro.body.replace(/```[\s\S]*?```/g, "").trim();
    if (t) body += `<div class="intro">${renderMd(t)}</div>`;
  }
  // 按 order（书上的先后顺序）排列；没有 order 的退回按类型和编号
  const ord = (n) => (Number.isInteger(n.fm.order) ? n.fm.order : 1e9);
  const hasId = (n) => (n.fm.id ? 0 : 1);
  const list = groups.get(dir).sort((a, b) => ord(a) - ord(b) || order(a) - order(b) || hasId(a) - hasId(b) || nat(idNum(a), idNum(b)));
  const main = list.filter((n) => n.fm.type !== "作业"), hw = list.filter((n) => n.fm.type === "作业");
  body += main.map(renderEntry).join("");
  if (hw.length) body += `<h3 class="hw-title">作业</h3>` + hw.map(renderEntry).join("");
}

// ---------- 标题与页面 ----------
const { domain: d0, course: c0, part: p0, chapter: ch0, rest: s0 } = parts(relTarget);
const courseName = stripNo(c0 || d0 || "数学知识库");
const scope = [p0 && stripNo(p0), ch0 && stripNo(ch0), s0.join(" / ")].filter(Boolean).join(" · ");
const title = OPT.title || [courseName, scope].filter(Boolean).join(" · ");
const date = new Date().toISOString().slice(0, 10);
const svgCss = adaptor.textContent(mjDoc.outputJax.styleSheet(mjDoc));
const mode = [OPT.proof ? "" : "提纲（不含证明）", OPT.hw ? "" : "不含作业", OPT.solutions ? "含解答" : ""].filter(Boolean).join("，");

const html = `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>${escapeHtml(title)}</title>
<style>
${svgCss}
@page { size: A4; margin: 22mm 20mm 20mm; @bottom-center { content: counter(page); font: 9pt "Noto Sans SC", sans-serif; color: #9a978e; } }
@page :first { @bottom-center { content: none; } }
:root { --accent: #C96442; --ink: #1F1E1D; --muted: #6B6A63; --faint: #A3A199; --line: #E3E0D4; --tint: #FAF6F1; }
html { font-family: "Noto Serif SC", "Source Han Serif SC", "SimSun", serif; color: var(--ink); font-size: 10.5pt; line-height: 1.75; }
body { margin: 0; }
a { color: inherit; text-decoration: none; }
.cover { height: 240mm; display: flex; flex-direction: column; justify-content: center; page-break-after: always; }
.cover .course { font-size: 13pt; color: var(--accent); letter-spacing: .2em; margin-bottom: 6mm; font-family: "Noto Sans SC", sans-serif; }
.cover h1 { font-size: 26pt; line-height: 1.3; margin: 0 0 8mm; font-weight: 700; }
.cover .rule { width: 40mm; height: 2px; background: var(--accent); margin-bottom: 8mm; }
.cover .meta { color: var(--muted); font-size: 10pt; font-family: "Noto Sans SC", sans-serif; }
.toc { page-break-after: always; }
.toc h2 { font-size: 16pt; margin: 0 0 6mm; }
.toc ul { list-style: none; padding: 0; margin: 0; }
.toc-chapter { font-weight: 700; margin-top: 4mm; font-size: 11.5pt; }
.toc-section { margin-left: 8mm; color: var(--muted); }
h1.chapter { font-size: 20pt; margin: 0 0 8mm; padding-bottom: 3mm; border-bottom: 2px solid var(--accent); page-break-before: always; font-weight: 700; }
.toc + h1.chapter, .cover + h1.chapter { page-break-before: auto; }
.toc-part { margin-top: 6mm; font-size: 9.5pt; font-weight: 700; letter-spacing: 0.12em; color: var(--accent); }
h1.part { font-size: 13pt; letter-spacing: 0.15em; color: var(--accent); font-weight: 700; margin: 0 0 4mm; page-break-before: always; }
h1.part + h1.chapter, .toc + h1.part, .cover + h1.part { page-break-before: auto; }
h2.section { font-size: 14pt; margin: 9mm 0 4mm; font-weight: 700; color: var(--ink); page-break-after: avoid; }
h2.section::before { content: ""; display: inline-block; width: 3px; height: 1em; background: var(--accent); margin-right: 3mm; vertical-align: -0.12em; }
h3.hw-title { font-size: 12pt; margin: 8mm 0 3mm; color: var(--muted); font-family: "Noto Sans SC", sans-serif; letter-spacing: .1em; }
.intro { color: var(--muted); font-size: 10pt; margin-bottom: 4mm; }
.entry { margin: 0 0 4mm; }
.box { border-left: 3px solid var(--c); background: var(--bg); padding: 3mm 4.5mm 2mm; margin: 4mm 0 2mm; border-radius: 0 2mm 2mm 0; break-inside: avoid; }
.box-title { font-weight: 700; margin-bottom: 1mm; color: var(--c); }
.box-title p { display: inline; }
.box-body > :first-child { margin-top: 0; } .box-body > :last-child { margin-bottom: 0; }
.definition { --c: #5E7A8A; --bg: #F3F5F6; } .theorem { --c: #C96442; --bg: #FAF1EC; } .proposition { --c: #A9792F; --bg: #FAF5EC; }
.lemma { --c: #6E7F52; --bg: #F3F5EF; } .corollary { --c: #A0715A; --bg: #F8F2EF; } .example { --c: #5F8466; --bg: #F1F6F2; }
.exercise { --c: #7D6491; --bg: #F5F2F8; } .note { --c: #96928A; --bg: #F6F5F2; }
.exercise { padding-top: 2mm; } .exercise .box-title { font-size: 10pt; }
.proof, .remark, .mine { margin: 1mm 0 3mm; padding: 0 1mm; }
.proof .tag { font-style: italic; font-weight: 700; margin-right: 1.5mm; }
.remark { font-size: 9.5pt; color: #4a4843; }
.remark .tag, .mine .tag { font-weight: 700; margin-right: 1.5mm; }
.proof > p:first-of-type, .remark > p:first-of-type, .mine > p:first-of-type { display: inline; }
.qed { text-align: right; color: var(--muted); margin-top: -1.2em; }
figure { margin: 3mm 0; text-align: center; break-inside: avoid; }
figure img { max-width: 100%; max-height: 85mm; }
figcaption { font-size: 8.5pt; color: var(--muted); margin-top: 1mm; }
.math-display { margin: 2mm 0; text-align: center; overflow-x: auto; break-inside: avoid; }
p { margin: 1.5mm 0; text-align: justify; }
ul, ol { margin: 1mm 0; padding-left: 6mm; }
.xref { color: var(--accent); }
.xref-out { border-bottom: 1px dotted var(--faint); }
.dots { margin-left: 3mm; font-size: 8pt; color: var(--accent); letter-spacing: 1px; font-weight: 400; }
.math-error { color: #b00; }
mjx-container[display="true"] { margin: 0 !important; }
</style></head><body>
<div class="cover">
  <div class="course">${escapeHtml(courseName)}</div>
  <h1>${escapeHtml(scope || title)}</h1>
  <div class="rule"></div>
  <div class="meta">讲义 · ${date} 由数学知识库导出${mode ? " · " + mode : ""}<br>共 ${entries.length} 个条目</div>
</div>
${groups.size > 1 ? `<nav class="toc"><h2>目录</h2><ul>${toc}</ul></nav>` : ""}
${body}
</body></html>`;

// ---------- 打印 ----------
const buildDir = path.join(ROOT, ".import", "export");
fs.mkdirSync(buildDir, { recursive: true });
const safe = title.replace(/[\\/:*?"<>|]/g, "_").slice(0, 80);
const htmlFile = path.join(buildDir, `${safe}.html`);
fs.writeFileSync(htmlFile, html, "utf8");
const outDir = path.join(ROOT, "_导出");
fs.mkdirSync(outDir, { recursive: true });
const pdfFile = path.join(outDir, `${safe}.pdf`);

const edge = ["C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", "C:/Program Files/Microsoft/Edge/Application/msedge.exe",
              "C:/Program Files/Google/Chrome/Application/chrome.exe"].find((p) => fs.existsSync(p));
if (!edge) { console.error("找不到 Edge 或 Chrome，无法打印 PDF。HTML 已生成：" + htmlFile); process.exit(1); }
const profile = path.join(buildDir, "browser-profile");
execFileSync(edge, ["--headless=new", "--disable-gpu", "--no-first-run", "--no-pdf-header-footer", `--user-data-dir=${profile}`,
  "--virtual-time-budget=5000", `--print-to-pdf=${pdfFile}`, "file:///" + htmlFile.split(path.sep).join("/")], { stdio: "ignore", timeout: 120000 });
if (!OPT.keepHtml) fs.unlinkSync(htmlFile);

const counts = TYPES.map((t) => [t, entries.filter((n) => n.fm.type === t).length]).filter(([, c]) => c).map(([t, c]) => `${t} ${c}`).join("，");
console.log(`已导出：${path.relative(ROOT, pdfFile).split(path.sep).join("/")}`);
console.log(`范围：${relTarget}；条目 ${entries.length} 个（${counts}）${mode ? "；" + mode : ""}`);
if (mathErrors) console.log(`注意：有 ${mathErrors} 个公式无法排版，已按原文显示（红色）。`);
