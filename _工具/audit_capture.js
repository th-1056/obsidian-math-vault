// Read-only capture of Obsidian's live file/link/Dataview indexes.
// Loaded by `obsidian vault="MathDatabase" eval`; never writes to the vault.
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const yaml = require(path.join(__dirname, '..', '.tools', 'node_modules', 'js-yaml'));

function parseSource(text) {
  const match = /^(?:\uFEFF)?---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/.exec(text);
  if (!match) return {sourceFm:{}, yamlError:/^(?:\uFEFF)?---\r?\n/.test(text) ? 'Unterminated frontmatter' : null};
  try {
    const sourceFm = yaml.load(match[1], {schema:yaml.JSON_SCHEMA}) || {};
    if (typeof sourceFm !== 'object' || Array.isArray(sourceFm)) throw new Error('Frontmatter must be a mapping');
    return {sourceFm, yamlError:null};
  } catch (error) { return {sourceFm:null, yamlError:String(error.message).slice(0, 1200)}; }
}

function inScope(p) {
  const parts = p.split('/');
  if (!p.endsWith('.md') || parts.some(x => x.startsWith('.'))) return false;
  if (['CLAUDE.md', 'AGENTS.md', 'GEMINI.md', 'README.md'].includes(p)) return false;
  if (p.startsWith('_记录/索引审查/')) return false;
  return parts.length === 1 || /^\d{2} /.test(parts[0]) || ['_记录', '_问题本'].includes(parts[0]);
}

function anchorStatus(anchor, file, cache) {
  if (!anchor) return 'none';
  if (file.extension !== 'md') return 'attachment-not-checked';
  if (!cache) return 'cache-missing';
  let text = anchor.slice(1);
  try { text = decodeURIComponent(text); } catch (_) { /* retain literal */ }
  if (text.startsWith('^')) return cache.blocks?.[text.slice(1)] ? 'exact-match' : 'needs-review';
  // Exact metadata heading match is sufficient. Unmatched headings stay candidates:
  // Obsidian can normalize Markdown formatting and hierarchical subpaths differently.
  const key = s => s.trim().toLocaleLowerCase();
  return (cache.headings || []).some(h => key(h.heading) === key(text)) ? 'exact-match' : 'needs-review';
}

function capture(app) {
  const root = app.vault.adapter.basePath;
  if (!root) throw new Error('Local filesystem vault required');
  const started = new Date().toISOString();
  const notes = [];
  for (const f of app.vault.getMarkdownFiles().filter(f => inScope(f.path)).sort((a,b) => a.path.localeCompare(b.path))) {
    const bytes = fs.readFileSync(path.join(root, ...f.path.split('/')));
    const text = bytes.toString('utf8');
    const cache = app.metadataCache.getFileCache(f);
    const links = [];
    const cacheMismatches = [];
    const add = (link, kind) => {
      const raw = link.link || '';
      const i = raw.indexOf('#');
      const linkpath = i < 0 ? raw : raw.slice(0, i);
      const anchor = i < 0 ? '' : raw.slice(i);
      const external = /^[a-z][a-z0-9+.-]*:/i.test(linkpath);
      const target = external ? null : (linkpath ? app.metadataCache.getFirstLinkpathDest(linkpath, f.path) : f);
      if (link.position && link.original && text.slice(link.position.start.offset, link.position.end.offset) !== link.original) {
        cacheMismatches.push({link:raw, line:link.position.start.line + 1});
      }
      links.push({link:raw, kind, key:link.key || null, line:link.position ? link.position.start.line + 1 : null,
        original:link.original || raw, target:target?.path || null, external, anchor,
        anchorStatus:target ? anchorStatus(anchor, target, app.metadataCache.getFileCache(target)) : 'unresolved'});
    };
    for (const l of cache?.links || []) add(l, 'body');
    for (const l of cache?.embeds || []) add(l, 'embed');
    for (const l of cache?.frontmatterLinks || []) add(l, /^depends_on(?:\.|$)/.test(l.key || '') ? 'dependency' : 'property');
    notes.push({path:f.path, sha256:crypto.createHash('sha256').update(bytes).digest('hex'), ...parseSource(text),
      fm:cache?.frontmatter || {}, cachePresent:!!cache, cacheMismatches, links});
  }
  const dv = app.plugins.plugins.dataview?.api;
  const dataview = dv ? dv.pages().array().filter(p => inScope(p.file.path)).map(p => ({path:p.file.path, type:p.type || null})) : null;
  return {schema:1, started, finished:new Date().toISOString(), vault:app.vault.getName(), root,
    files:app.vault.getFiles().map(f => f.path).filter(p => !p.split('/').some(x=>x.startsWith('.'))), notes, dataview};
}

module.exports = capture;
module.exports.inScope = inScope;
module.exports.anchorStatus = anchorStatus;
module.exports.parseSource = parseSource;
