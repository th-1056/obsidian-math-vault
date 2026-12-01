// 公式校验：提取笔记里所有 $...$ / $$...$$，用 MathJax（与 Obsidian 同为 v3）逐个编译，报告语法错误。
// 用法：node _工具/check_math.js [--strict] [文件夹或文件 ...]      默认检查整个知识库
// 依赖装在 .tools/node_modules（点开头，Obsidian 不会索引）：cd .tools && npm i
const fs = require("fs");
const path = require("path");
const ROOT = path.resolve(__dirname, "..");
const mj = (p) => require(path.join(ROOT, ".tools", "node_modules", "mathjax-full", "js", p));
const { mathjax } = mj("mathjax.js");
const { TeX } = mj("input/tex.js");
const { SVG } = mj("output/svg.js");
const { liteAdaptor } = mj("adaptors/liteAdaptor.js");
const { RegisterHTMLHandler } = mj("handlers/html.js");
const { AllPackages } = mj("input/tex/AllPackages.js");

RegisterHTMLHandler(liteAdaptor());
const strict = process.argv.includes("--strict");
const doc = mathjax.document("", {
  // 严格模式禁用未知宏和语法错误的容错显示，避免红色字面量被当作检查通过。
  InputJax: new TeX({ packages: strict ? AllPackages.filter((p) => !["noundefined", "noerrors"].includes(p)) : AllPackages, formatError: (_, e) => { throw e; } }),
  OutputJax: new SVG(),
});

const SKIP = new Set([".obsidian", ".git", ".claude", ".tools", ".import", ".trash", "_模板", "node_modules"]);
let total = 0, bad = 0;

function walk(p) {
  const st = fs.statSync(p);
  if (st.isDirectory()) {
    for (const f of fs.readdirSync(p)) if (!SKIP.has(f) && !f.startsWith(".")) walk(path.join(p, f));
  } else if (p.endsWith(".md")) check(p);
}

function check(file) {
  let t = fs.readFileSync(file, "utf8").replace(/^---[\s\S]*?\n---/, (fm) => fm.replace(/^(?!summary|intuition).*$/gm, ""));
  t = t.replace(/```[\s\S]*?```/g, "").replace(/`[^`\n]*`/g, "");
  t = t.split("\n").map((l) => l.replace(/^(\s*>\s?)+/, "")).join("\n");
  const re = /\$\$([\s\S]*?)\$\$|\$([^$\n]+?)\$/g;
  let m;
  while ((m = re.exec(t))) {
    total++;
    const tex = m[1] ?? m[2];
    try { doc.convert(tex, { display: m[1] !== undefined }); }
    catch (e) {
      bad++;
      console.log(`[公式错误] ${path.relative(ROOT, file)}: ${tex.trim().slice(0, 80)}  =>  ${e.message}`);
    }
  }
}

const targets = process.argv.slice(2).filter((arg) => arg !== "--strict");
(targets.length ? targets : [ROOT]).forEach((t) => walk(path.resolve(t)));
console.log(`公式 ${total} 个，错误 ${bad} 个${strict ? "（严格模式）" : ""}`);
process.exit(bad ? 1 : 0);
