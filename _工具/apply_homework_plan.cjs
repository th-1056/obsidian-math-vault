// Explicitly invoked by the orchestrator; importing this module never applies a plan.
const path = require('node:path');
const crypto = require('node:crypto');
const {isDeepStrictEqual:equal} = require('node:util');
const {parseSource} = require('./audit_capture.js');

const protectedKeys = new Set(['mastery', 'last_review', 'hw_status', 'star']);
const hash = text => crypto.createHash('sha256').update(text, 'utf8').digest('hex');
const own = (object, key) => Object.prototype.hasOwnProperty.call(object, key);
const record = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const key = p => p.toLowerCase(); // The target vault runs on Windows.
const copy = value => JSON.parse(JSON.stringify(value));
const fmPattern = /^(?:\uFEFF)?---\r?\n[\s\S]*?\r?\n---(?:\r?\n|$)/;
const CACHE_WAIT_MS = 15000;

function safePath(root, p) {
  const parts = typeof p === 'string' ? p.split('/') : [];
  if (!parts.length || !p.endsWith('.md') || parts.some(part =>
    !part || part.startsWith('.') || /[. ]$/.test(part) ||
    /[\x00-\x1f<>:"\\|?*#^\[\]]/.test(part) ||
    /^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/i.test(part))) {
    throw new Error('Unsafe note path: ' + String(p));
  }
  const relative = path.relative(root, path.resolve(root, ...parts));
  if (!relative || relative.startsWith('..' + path.sep) || path.isAbsolute(relative)) {
    throw new Error('Outside vault path: ' + p);
  }
}

function sha(value, label) {
  if (typeof value !== 'string' || !/^[a-f0-9]{64}$/i.test(value)) throw new Error('Invalid SHA256: ' + label);
  return value.toLowerCase();
}

function source(text, p) {
  if (typeof text !== 'string') throw new Error('Expected note text: ' + p);
  const parsed = parseSource(text);
  if (parsed.yamlError) throw new Error('Invalid YAML: ' + p + ': ' + parsed.yamlError);
  const prefix = fmPattern.exec(text)?.[0] || '';
  return {fm:parsed.sourceFm, prefix, body:text.slice(prefix.length)};
}

function preserveProtected(before, after, p) {
  for (const field of protectedKeys) {
    if (own(before, field) !== own(after, field) || (own(before, field) && !equal(before[field], after[field]))) {
      throw new Error('Changed protected frontmatter field ' + field + ': ' + p);
    }
  }
}

function existing(app, p, expected) {
  const file = app.vault.getAbstractFileByPath(p);
  if (!file || 'children' in file || file.path !== p || (expected && file !== expected)) {
    throw new Error('Expected same existing note: ' + p);
  }
  return file;
}

function checkRoot(app, root) {
  const current = app?.vault?.adapter?.basePath;
  if (typeof current !== 'string' || !path.isAbsolute(current) ||
    key(path.resolve(current)) !== key(root)) throw new Error('Wrong vault root');
}

function localTrash(app) {
  if (typeof app.vault.getConfig !== 'function' || app.vault.getConfig('trashOption') !== 'local') {
    throw new Error('Obsidian local trash configuration required');
  }
}

function linksObject(app) {
  const links = app.metadataCache?.resolvedLinks;
  if (!record(links)) throw new Error('metadataCache.resolvedLinks object unavailable');
  for (const targets of Object.values(links)) {
    if (!record(targets) || Object.values(targets).some(n => !Number.isFinite(n) || n < 0)) {
      throw new Error('Invalid metadataCache.resolvedLinks object');
    }
  }
  return links;
}

function noIncoming(app, deleted) {
  for (const [from, targets] of Object.entries(linksObject(app))) {
    // Planned deletions and already missing sources cannot leave a surviving link.
    if (deleted.has(key(from)) || !app.vault.getAbstractFileByPath(from)) continue;
    for (const [target, count] of Object.entries(targets)) {
      if (count > 0 && deleted.has(key(target))) throw new Error('Surviving incoming link: ' + from + ' -> ' + target);
    }
  }
}

async function waitForCache(app) {
  // Every wait gets its own budget, independent of batch size and prior I/O.
  const deadline = Date.now() + CACHE_WAIT_MS;
  while (app.metadataCache.isCacheClean() !== true) {
    const remaining = deadline - Date.now();
    if (remaining <= 0) throw new Error('Metadata cache wait timed out after 15 seconds');
    await new Promise(resolve => setTimeout(resolve, Math.min(100, remaining)));
  }
}

/**
 * after/after_sha256 describe the exact content-phase text, with the original
 * frontmatter bytes intact. Optional fm_before/fm_after are FULL semantic maps.
 * fm_after authorizes changes to non-protected keys, including key removal.
 * Redirects are validated only; the caller supplies all rewritten link text.
 * Returns {phase, log, applied, trash, attempted}; failures expose error.report.
 * attempted includes calls whose rejection leaves their actual effects uncertain.
 * No rollback or direct filesystem writes; .trash byte verification is external.
 */
async function execute(app, inputPlan, preflightOnly) {
  const report = {phase:'preflight', log:[], applied:[], trash:[], attempted:[]};
  const phase = name => { report.phase = name; report.log.push({phase:name, event:'start'}); };
  try {
    phase('preflight');
    if (!record(inputPlan) || typeof inputPlan.root !== 'string' || !path.isAbsolute(inputPlan.root)) {
      throw new Error('Absolute plan root required');
    }
    // Isolate the preflighted plan from caller edits while the app awaits I/O.
    const plan = copy(inputPlan);
    const root = path.resolve(plan.root);
    checkRoot(app, root);
    if (!Array.isArray(plan.changes) || !Array.isArray(plan.trash) || !record(plan.redirects)) {
      throw new Error('Invalid plan changes/trash/redirects');
    }
    for (const name of ['read', 'process', 'getAbstractFileByPath']) {
      if (typeof app.vault[name] !== 'function') throw new Error('Vault API unavailable: ' + name);
    }
    const needsFm = plan.changes.some(r => record(r) && (own(r, 'fm_before') || own(r, 'fm_after')));
    if (needsFm && typeof app.fileManager?.processFrontMatter !== 'function') throw new Error('Frontmatter API unavailable');
    if (plan.trash.length) {
      if (typeof app.fileManager?.trashFile !== 'function' || typeof app.metadataCache?.isCacheClean !== 'function') {
        throw new Error('Trash/cache API unavailable');
      }
      localTrash(app);
      linksObject(app);
    }

    const changed = new Map();
    const deleted = new Map();
    for (const row of plan.changes) {
      if (!record(row)) throw new Error('Invalid change row');
      safePath(root, row.path);
      if (changed.has(key(row.path))) throw new Error('Duplicate change path: ' + row.path);
      row.before_sha256 = sha(row.before_sha256, row.path);
      row.after_sha256 = sha(row.after_sha256, row.path);
      if (typeof row.after !== 'string' || hash(row.after) !== row.after_sha256) throw new Error('Invalid planned output SHA: ' + row.path);
      const parsed = source(row.after, row.path);
      if (own(row, 'fm_before') !== own(row, 'fm_after') ||
        (own(row, 'fm_before') && (!record(row.fm_before) || !record(row.fm_after)))) {
        throw new Error('Paired full frontmatter maps required: ' + row.path);
      }
      if (own(row, 'fm_before')) {
        preserveProtected(row.fm_before, row.fm_after, row.path);
        if (!equal(parsed.fm, row.fm_before)) throw new Error('Content-phase frontmatter must match fm_before: ' + row.path);
      }
      changed.set(key(row.path), {row, parsed, file:existing(app, row.path)});
    }
    for (const row of plan.trash) {
      if (!record(row)) throw new Error('Invalid trash row');
      safePath(root, row.path);
      safePath(root, row.canonical);
      row.sha256 = sha(row.sha256, row.path);
      if (deleted.has(key(row.path))) throw new Error('Duplicate trash path: ' + row.path);
      if (changed.has(key(row.path))) throw new Error('Change/trash overlap: ' + row.path);
      const target = changed.get(key(row.canonical));
      if (!target || target.row.path !== row.canonical) throw new Error('Canonical target must be included in changes: ' + row.canonical);
      existing(app, row.canonical, target.file);
      if (!own(plan.redirects, row.path) || plan.redirects[row.path] !== row.canonical) throw new Error('Missing/mismatched redirect: ' + row.path);
      deleted.set(key(row.path), {row, file:existing(app, row.path)});
    }
    for (const [from, to] of Object.entries(plan.redirects)) {
      safePath(root, from); safePath(root, to);
      const entry = deleted.get(key(from));
      if (!entry || entry.row.path !== from || entry.row.canonical !== to) throw new Error('Unexpected redirect: ' + from);
    }
    // Finish ALL source/hash/FM checks (including deletion candidates) before writes.
    for (const {row, parsed, file} of changed.values()) {
      const current = await app.vault.read(file);
      if (typeof current !== 'string' || hash(current) !== row.before_sha256) throw new Error('Preflight SHA mismatch: ' + row.path);
      const before = source(current, row.path);
      if (before.prefix !== parsed.prefix || !equal(before.fm, parsed.fm)) {
        throw new Error('Content changes must preserve frontmatter; use fm_after: ' + row.path);
      }
    }
    for (const {row, file} of deleted.values()) {
      const current = await app.vault.read(file);
      if (typeof current !== 'string' || hash(current) !== row.sha256) throw new Error('Preflight trash SHA mismatch: ' + row.path);
    }
    checkRoot(app, root);
    report.log.push({phase:'preflight', event:'verified'});
    if (preflightOnly) {
      report.counts = {changes:changed.size, frontmatter:[...changed.values()].filter(({row}) => own(row, 'fm_after')).length, trash:deleted.size};
      return report;
    }

    const finalHashes = new Map();
    const verify = async entry => {
      const {row, file} = entry;
      checkRoot(app, root);
      existing(app, row.path, file);
      const text = await app.vault.read(file);
      if (typeof text !== 'string' || hash(text) !== finalHashes.get(row.path)) throw new Error('Final verification failed: ' + row.path);
    };
    phase('content');
    for (const {row, file} of changed.values()) {
      checkRoot(app, root); existing(app, row.path, file);
      report.attempted.push({phase:'content', path:row.path});
      await app.vault.process(file, current => {
        checkRoot(app, root); existing(app, row.path, file);
        if (typeof current !== 'string' || hash(current) !== row.before_sha256) throw new Error('Concurrent content change: ' + row.path);
        return row.after;
      });
      const entry = {phase:'content', path:row.path, before_sha256:row.before_sha256, after_sha256:row.after_sha256, verified:false};
      report.applied.push(entry);
      const actual = await app.vault.read(file);
      if (actual !== row.after || hash(actual) !== row.after_sha256) throw new Error('Exact output verification failed: ' + row.path);
      entry.verified = true;
      finalHashes.set(row.path, row.after_sha256);
      report.log.push({phase:'content', event:'verified', path:row.path});
    }

    phase('frontmatter');
    for (const entry of changed.values()) {
      const {row, file, parsed} = entry;
      if (!own(row, 'fm_after')) continue;
      await verify(entry);
      report.attempted.push({phase:'frontmatter', path:row.path});
      await app.fileManager.processFrontMatter(file, fm => {
        checkRoot(app, root); existing(app, row.path, file);
        if (!equal(fm, row.fm_before)) throw new Error('Concurrent frontmatter change: ' + row.path);
        preserveProtected(fm, row.fm_after, row.path);
        for (const field of Object.keys(fm)) {
          if (!protectedKeys.has(field) && !own(row.fm_after, field)) delete fm[field];
        }
        for (const [field, value] of Object.entries(row.fm_after)) {
          if (!protectedKeys.has(field)) {
            // Own data properties also handle YAML keys such as __proto__ safely.
            Object.defineProperty(fm, field, {value:copy(value), enumerable:true, configurable:true, writable:true});
          }
        }
      });
      const applied = {phase:'frontmatter', path:row.path, before_sha256:row.after_sha256, verified:false};
      report.applied.push(applied);
      const actual = await app.vault.read(file);
      const result = source(actual, row.path);
      if (result.body !== parsed.body) throw new Error('Body changed during frontmatter verification: ' + row.path);
      if (!equal(result.fm, row.fm_after)) throw new Error('Full frontmatter verification failed: ' + row.path);
      preserveProtected(row.fm_before, result.fm, row.path);
      applied.after_sha256 = hash(actual); applied.verified = true;
      finalHashes.set(row.path, applied.after_sha256);
      report.log.push({phase:'frontmatter', event:'verified', path:row.path});
    }

    phase('verify');
    for (const entry of changed.values()) await verify(entry);
    if (deleted.size) {
      phase('cache');
      await waitForCache(app);
      // Recheck all writes after waiting, including the canonical merge targets.
      for (const entry of changed.values()) await verify(entry);
      await waitForCache(app);
      noIncoming(app, deleted);
      phase('trash');
      for (const {row, file} of deleted.values()) {
        await waitForCache(app);
        await verify(changed.get(key(row.canonical)));
        existing(app, row.path, file);
        const current = await app.vault.read(file);
        // No asynchronous gap between this last SHA check and the trash call.
        if (typeof current !== 'string' || hash(current) !== row.sha256) throw new Error('Concurrent trash SHA change: ' + row.path);
        checkRoot(app, root); localTrash(app); existing(app, row.path, file);
        if (app.metadataCache.isCacheClean() !== true) throw new Error('Metadata cache became dirty before trash');
        noIncoming(app, deleted);
        report.attempted.push({phase:'trash', path:row.path});
        await app.fileManager.trashFile(file);
        const trashed = {path:row.path, sha256:row.sha256, canonical:row.canonical, verified:false};
        report.trash.push(trashed);
        if (app.vault.getAbstractFileByPath(row.path)) throw new Error('Trash verification failed: ' + row.path);
        trashed.verified = true;
        report.log.push({phase:'trash', event:'verified', path:row.path});
      }
    }
    phase('complete');
    return report;
  } catch (cause) {
    const message = cause instanceof Error ? cause.message : String(cause);
    report.log.push({phase:report.phase, event:'failed', error:message});
    const error = new Error('Homework plan failed during ' + report.phase + ': ' + message +
      ' (applied=' + report.applied.length + ', trash=' + report.trash.length + '; inspect report.attempted before recovery)', {cause});
    error.report = report;
    throw error;
  }
}

async function apply(app, plan) {
  return execute(app, plan, false);
}

// Read-only validation of all paths, source hashes, FM maps and API/config
// prerequisites. Incoming links/cache readiness are checked only after writes,
// since the plan can redirect existing incoming links. apply always revalidates.
async function preflight(app, plan) {
  return execute(app, plan, true);
}

module.exports = {apply, preflight};
