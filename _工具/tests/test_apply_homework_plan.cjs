const test = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const path = require('node:path');
const yaml = require(path.join(__dirname, '..', '..', '.tools', 'node_modules', 'js-yaml'));
const {parseSource} = require('../audit_capture.js');
const {apply, preflight} = require('../apply_homework_plan.cjs');

const root = path.resolve('D:/homework-fixture');
const canonical = '01 分析/作业/作业 A.md';
const old = '01 分析/作业/作业 重复.md';
const other = '01 分析/笔记 B.md';
const hash = s => crypto.createHash('sha256').update(s).digest('hex');
const clone = x => JSON.parse(JSON.stringify(x));
const note = (fm, body = '题目\n') => '---\n' + yaml.dump(fm, {schema:yaml.JSON_SCHEMA}) + '---\n' + body;
const body = s => s.replace(/^(?:\uFEFF)?---\r?\n[\s\S]*?\r?\n---(?:\r?\n|$)/, '');
const change = (p, before, after, extra = {}) => ({path:p, before_sha256:hash(before), after_sha256:hash(after), after, ...extra});
const planFor = (changes, trash = []) => ({root, changes, trash, redirects:Object.fromEntries(trash.map(r => [r.path, r.canonical]))});

// All file operations below are in memory, including the simulated local trash.
function fixture(initial, hooks = {}) {
  const texts = new Map(Object.entries(initial));
  const files = new Map([...texts.keys()].map(p => [p, {path:p, extension:'md'}]));
  const events = [];
  const trashBytes = new Map();
  const app = {
    vault:{adapter:{basePath:root},
      getConfig:() => 'local',
      getAbstractFileByPath:p => files.get(p) || null,
      read:async f => { events.push(['read', f.path]); await hooks.read?.(f, state); return texts.get(f.path); },
      process:async (f, fn) => {
        events.push(['process', f.path]);
        await hooks.beforeProcess?.(f, state);
        texts.set(f.path, fn(texts.get(f.path)));
        await hooks.afterProcess?.(f, state);
      }},
    metadataCache:{resolvedLinks:{}, isCacheClean:() => true},
    fileManager:{
      processFrontMatter:async (f, fn) => {
        events.push(['fm', f.path]);
        await hooks.beforeFm?.(f, state);
        const current = texts.get(f.path);
        const fm = parseSource(current).sourceFm;
        fn(fm);
        texts.set(f.path, note(fm, body(current)));
        await hooks.afterFm?.(f, state);
      },
      trashFile:async f => {
        events.push(['trash', f.path]);
        trashBytes.set(f.path, texts.get(f.path));
        texts.delete(f.path); files.delete(f.path);
        await hooks.afterTrash?.(f, state);
      }}
  };
  const state = {app, texts, files, events, trashBytes};
  return state;
}

function mergePlan(before = '原文', after = '合并后的正文') {
  return planFor([change(canonical, before, after)], [{path:old, sha256:hash('重复'), canonical}]);
}

async function fails(state, plan, pattern) {
  let caught;
  await assert.rejects(apply(state.app, plan), error => {
    caught = error;
    assert.match(error.message, pattern);
    assert.ok(error.report);
    assert.ok(Array.isArray(error.report.log));
    assert.ok(Array.isArray(error.report.applied));
    assert.ok(Array.isArray(error.report.trash));
    return true;
  });
  return caught.report;
}
const mutations = s => s.events.filter(([kind]) => ['process', 'fm', 'trash'].includes(kind));

test('content update uses process, verifies exact output, and leaves plan unchanged', async () => {
  const s = fixture({[canonical]:'原文'});
  const plan = planFor([change(canonical, '原文', '新文')]);
  const saved = clone(plan);
  const result = await apply(s.app, plan);
  assert.equal(s.texts.get(canonical), '新文');
  assert.deepEqual(mutations(s), [['process', canonical]]);
  assert.equal(result.phase, 'complete');
  assert.equal(result.applied[0].verified, true);
  assert.deepEqual(plan, saved);
});

test('callback hash guard retains a concurrent user edit with no blind rollback', async () => {
  const s = fixture({[canonical]:'原文'}, {beforeProcess(f, s) { s.texts.set(f.path, '用户新写的内容'); }});
  const report = await fails(s, planFor([change(canonical, '原文', '新文')]), /Concurrent/);
  assert.equal(s.texts.get(canonical), '用户新写的内容');
  assert.equal(report.applied.length, 0);
  assert.equal(report.attempted[0].path, canonical);
});

for (const bad of ['../escape.md', '/abs.md', 'D:/escape.md', 'a\\b.md', 'a/../b.md', 'a//b.md',
  './a.md', '.trash/a.md', 'a/.obsidian/a.md', 'a.md:stream', 'NUL.md', 'a /b.md', 'a\u0000.md', 'x.txt']) {
  test('all paths preflight before any mutations: ' + JSON.stringify(bad), async () => {
    const s = fixture({[canonical]:'原文', [bad]:'原文'});
    await fails(s, planFor([change(canonical, '原文', '新文'), change(bad, '原文', '新文')]), /path|note/i);
    assert.deepEqual(mutations(s), []);
  });
}

test('wrong or relative root fails before any mutation', async () => {
  for (const badRoot of [path.resolve(root, '..', 'another'), '.', '', null]) {
    const s = fixture({[canonical]:'原文'});
    const plan = planFor([change(canonical, '原文', '新文')]); plan.root = badRoot;
    await fails(s, plan, /root|vault/i);
    assert.deepEqual(mutations(s), []);
  }
});

test('missing files, folders, duplicate paths and bad SHA are preflight failures', async () => {
  for (const mode of ['missing', 'folder', 'duplicate', 'case-alias', 'before-sha', 'after-sha', 'bad-sha', 'bad-yaml']) {
    const s = fixture({[canonical]:'原文', [other]:'原文'});
    const second = change(other, '原文', '新文');
    const plan = planFor([change(canonical, '原文', '新文'), second]);
    if (mode === 'missing') s.files.delete(other);
    if (mode === 'folder') s.files.get(other).children = [];
    if (mode === 'duplicate') second.path = canonical;
    if (mode === 'case-alias') second.path = canonical.replace('A.md', 'a.md');
    if (mode === 'before-sha') second.before_sha256 = hash('变更');
    if (mode === 'after-sha') second.after_sha256 = hash('变更');
    if (mode === 'bad-sha') second.before_sha256 = '123';
    if (mode === 'bad-yaml') { second.after = '---\na: [\n---\n正文'; second.after_sha256 = hash(second.after); }
    await fails(s, plan, /existing|note|duplicate|SHA|output|YAML/i);
    assert.deepEqual(mutations(s), [], mode);
  }
});

test('trash, canonical and redirects are all checked before any writes', async () => {
  for (const mode of ['trash-sha', 'trash-missing', 'trash-path', 'canonical-missing', 'canonical-unchanged',
    'redirect-path', 'redirect-mismatch', 'extra-redirect', 'overlap', 'duplicate-trash']) {
    const s = fixture({[canonical]:'原文', [old]:'重复', [other]:'旁文'});
    const plan = mergePlan();
    if (mode === 'trash-sha') plan.trash[0].sha256 = hash('变更');
    if (mode === 'trash-missing') s.files.delete(old);
    if (mode === 'trash-path') plan.trash[0].path = '../a.md';
    if (mode === 'canonical-missing') { plan.trash[0].canonical = 'missing.md'; plan.redirects[old] = 'missing.md'; }
    if (mode === 'canonical-unchanged') { plan.trash[0].canonical = other; plan.redirects[old] = other; }
    if (mode === 'redirect-path') plan.redirects['../a.md'] = canonical;
    if (mode === 'redirect-mismatch') plan.redirects[old] = other;
    if (mode === 'extra-redirect') plan.redirects[other] = canonical;
    if (mode === 'overlap') plan.changes.push(change(old, '重复', '新文'));
    if (mode === 'duplicate-trash') plan.trash.push({...plan.trash[0]});
    await fails(s, plan, /SHA|existing|path|canonical|redirect|overlap|duplicate/i);
    assert.deepEqual(mutations(s), [], mode);
  }
});

test('frontmatter replacement follows content and keeps protected presence and strict values', async () => {
  const fmBefore = {type:'作业', aliases:['旧'], obsolete:'删除', mastery:0, last_review:null, hw_status:'未做'};
  const fmAfter = {type:'作业', aliases:['新'], added:{nested:[1, false]}, mastery:0, last_review:null, hw_status:'未做'};
  const before = note(fmBefore, '旧正文\n'); const after = note(fmBefore, '新正文\n');
  const s = fixture({[canonical]:before});
  const plan = planFor([change(canonical, before, after, {fm_before:fmBefore, fm_after:fmAfter})]);
  const result = await apply(s.app, plan);
  const current = s.texts.get(canonical);
  assert.deepEqual(parseSource(current).sourceFm, fmAfter);
  assert.equal(Object.hasOwn(parseSource(current).sourceFm, 'star'), false);
  assert.equal(body(current), body(after));
  assert.deepEqual(mutations(s), [['process', canonical], ['fm', canonical]]);
  assert.equal(result.applied.length, 2);
  assert.ok(result.applied.every(r => r.verified));
});

test('semantic FM guards ignore mapping order but keep value types and missing keys', async () => {
  const before = note({type:'作业', mastery:1, aliases:['A']});
  const s = fixture({[canonical]:before});
  await apply(s.app, planFor([change(canonical, before, before, {
    fm_before:{aliases:['A'], mastery:1, type:'作业'}, fm_after:{aliases:['B'], mastery:1, type:'作业'}
  })]));
  assert.deepEqual(parseSource(s.texts.get(canonical)).sourceFm.aliases, ['B']);
});

for (const key of ['mastery', 'last_review', 'hw_status', 'star']) {
  test('protected ' + key + ' cannot be changed, added, removed, or smuggled through content', async () => {
    for (const mode of ['type', 'add', 'remove', 'content']) {
      const fmBefore = mode === 'add' ? {type:'作业'} : {type:'作业', [key]:0};
      const fmAfter = {...fmBefore, [key]:'0'};
      if (mode === 'remove') delete fmAfter[key];
      const before = note(fmBefore);
      const s = fixture({[canonical]:before});
      const after = mode === 'content' ? note(fmAfter) : before;
      const extra = mode === 'content' ? {} : {fm_before:fmBefore, fm_after:fmAfter};
      await fails(s, planFor([change(canonical, before, after, extra)]), /protected|frontmatter/i);
      assert.deepEqual(mutations(s), [], mode);
    }
  });
}

test('FM plans must be paired and match all original FM before any mutation', async () => {
  for (const extra of [{fm_before:{}}, {fm_after:{}}, {fm_before:{}, fm_after:{}}]) {
    const before = note({type:'作业'}); const s = fixture({[canonical]:'原文', [other]:before});
    await fails(s, planFor([change(canonical, '原文', '新文'), change(other, before, before, extra)]), /frontmatter/i);
    assert.deepEqual(mutations(s), []);
  }
});

test('concurrent FM mutation is retained and reported after completed content', async () => {
  const fmBefore = {type:'作业', mastery:null}; const before = note(fmBefore);
  const after = note(fmBefore, '新正文\n');
  const s = fixture({[canonical]:before}, {beforeFm(f, s) { s.texts.set(f.path, note({...fmBefore, mastery:2}, body(s.texts.get(f.path)))); }});
  const report = await fails(s, planFor([change(canonical, before, after, {fm_before:fmBefore, fm_after:{...fmBefore, status:'待审'}})]), /Concurrent/);
  assert.equal(parseSource(s.texts.get(canonical)).sourceFm.mastery, 2);
  assert.equal(body(s.texts.get(canonical)), '新正文\n');
  assert.equal(report.applied.length, 1);
  assert.deepEqual(report.trash, []);
});

test('exact output verification fails closed and records an already completed write', async () => {
  const s = fixture({[canonical]:'原文', [old]:'重复'}, {afterProcess(f, s) { s.texts.set(f.path, '意外修改'); }});
  const report = await fails(s, mergePlan(), /verification/i);
  assert.equal(s.texts.get(canonical), '意外修改');
  assert.equal(report.applied.length, 1);
  assert.equal(report.applied[0].verified, false);
  assert.deepEqual(report.trash, []);
  assert.ok(s.files.has(old));
});

test('FM verification checks full semantics and byte-exact body without rolling back', async () => {
  for (const mode of ['body', 'extra-field', 'protected']) {
    const fmBefore = {type:'作业', star:false}; const before = note(fmBefore);
    const s = fixture({[canonical]:before, [old]:'重复'}, {afterFm(f, s) {
      const text = s.texts.get(f.path); const fm = parseSource(text).sourceFm;
      s.texts.set(f.path, mode === 'body' ? text + '\n' : note({...fm, ...(mode === 'protected' ? {star:true} : {unexpected:1})}, body(text)));
    }});
    const plan = mergePlan(before, before);
    Object.assign(plan.changes[0], {fm_before:fmBefore, fm_after:{...fmBefore, status:'待审'}});
    const report = await fails(s, plan, /verification|body|frontmatter/i);
    assert.equal(report.applied.length, 2);
    assert.equal(report.applied[1].verified, false);
    assert.deepEqual(report.trash, []);
  }
});

test('final trash waits for cache; incoming from deleted sources is omitted', async () => {
  const s = fixture({[canonical]:'原文', [old]:'重复'});
  let polls = 0;
  s.app.metadataCache.isCacheClean = () => ++polls > 2;
  s.app.metadataCache.resolvedLinks = {[old]:{[old]:1}, 'already-deleted.md':{[old]:1}};
  const result = await apply(s.app, mergePlan());
  assert.equal(s.texts.get(canonical), '合并后的正文');
  assert.equal(s.files.has(old), false);
  assert.equal(s.trashBytes.get(old), '重复');
  assert.deepEqual(result.trash.map(r => r.path), [old]);
  assert.deepEqual(mutations(s), [['process', canonical], ['trash', old]]);
  assert.ok(polls > 2);
});

test('surviving incoming links block trash even when source itself was changed', async () => {
  for (const source of [canonical, other]) {
    const s = fixture({[canonical]:'原文', [old]:'重复', [other]:'旁文'});
    s.app.metadataCache.resolvedLinks = {[source]:{[old]:1}};
    const report = await fails(s, mergePlan(), /incoming/i);
    assert.equal(report.applied.length, 1);
    assert.deepEqual(report.trash, []);
    assert.ok(s.files.has(old));
  }
});

test('obsolete incoming link may disappear when the cache catches up', async () => {
  const s = fixture({[canonical]:'原文', [old]:'重复'});
  s.app.metadataCache.resolvedLinks = {[canonical]:{[old]:1}};
  let polls = 0;
  s.app.metadataCache.isCacheClean = () => {
    if (++polls === 1) return false;
    s.app.metadataCache.resolvedLinks = {[canonical]:{}}; return true;
  };
  await apply(s.app, mergePlan());
  assert.equal(s.files.has(old), false);
});

test('nonlocal or unknown trash configuration fails preflight', async () => {
  for (const option of ['system', 'none', undefined]) {
    const s = fixture({[canonical]:'原文', [old]:'重复'});
    s.app.vault.getConfig = () => option;
    await fails(s, mergePlan(), /local trash/i);
    assert.deepEqual(mutations(s), []);
  }
});

test('trash hash is rechecked immediately before trash and preserves concurrent old-file edits', async () => {
  const s = fixture({[canonical]:'原文', [old]:'重复'}, {read(f, s) {
    if (f.path === old && s.events.some(([kind]) => kind === 'process')) s.texts.set(old, '用户补充');
  }});
  await fails(s, mergePlan(), /Concurrent|SHA/i);
  assert.equal(s.texts.get(old), '用户补充');
  assert.equal(s.trashBytes.size, 0);
});

test('canonical edits during cache wait block trash', async () => {
  const s = fixture({[canonical]:'原文', [old]:'重复'});
  s.app.metadataCache.isCacheClean = () => { s.texts.set(canonical, '用户编辑合并目标'); return true; };
  await fails(s, mergePlan(), /verification|Concurrent/i);
  assert.equal(s.trashBytes.size, 0);
  assert.equal(s.texts.get(canonical), '用户编辑合并目标');
});

test('cache wait has a 15-second bound, with no trash on timeout', async t => {
  t.mock.timers.enable({apis:['setTimeout', 'Date']});
  const s = fixture({[canonical]:'原文', [old]:'重复'});
  s.app.metadataCache.isCacheClean = () => false;
  const outcome = fails(s, mergePlan(), /cache.*timed out/i);
  // Advance the fake clock while allowing preflight and each timer continuation.
  for (let i = 0; i < 50; i++) { await new Promise(resolve => setImmediate(resolve)); t.mock.timers.tick(1000); }
  const report = await outcome;
  assert.deepEqual(report.trash, []);
  assert.ok(s.files.has(old));
});

test('cache and mutation APIs must be available before any writes', async () => {
  for (const remove of [s => delete s.app.vault.process, s => delete s.app.fileManager.trashFile,
    s => delete s.app.metadataCache.isCacheClean, s => { s.app.metadataCache.resolvedLinks = null; }]) {
    const s = fixture({[canonical]:'原文', [old]:'重复'}); remove(s);
    await fails(s, mergePlan(), /unavailable|resolvedLinks/i);
    assert.deepEqual(mutations(s), []);
  }
});

test('failure after partial trash reports completed trash and attempted deletion', async () => {
  const old2 = '01 分析/作业/作业 重复2.md';
  const s = fixture({[canonical]:'原文', [old]:'重复', [old2]:'重复'}, {afterTrash(f) { if (f.path === old2) throw new Error('trash rejected after removal'); }});
  const plan = mergePlan(); plan.trash.push({path:old2, sha256:hash('重复'), canonical}); plan.redirects[old2] = canonical;
  const report = await fails(s, plan, /trash rejected/);
  assert.deepEqual(report.trash.map(r => r.path), [old]);
  assert.equal(report.attempted.at(-1).path, old2);
  assert.equal(s.trashBytes.size, 2);
});

test('root or file identity changing inside process is rejected and user bytes survive', async () => {
  for (const mode of ['root', 'identity']) {
    const s = fixture({[canonical]:'原文'}, {beforeProcess(f, s) {
      s.texts.set(canonical, '用户编辑');
      if (mode === 'root') s.app.vault.adapter.basePath = path.resolve(root, '..', 'another');
      else s.files.set(canonical, {...f});
    }});
    const report = await fails(s, planFor([change(canonical, '原文', '新文')]), /root|same existing/i);
    assert.equal(s.texts.get(canonical), '用户编辑');
    assert.deepEqual(report.applied, []);
  }
});

test('caller plan edits during await cannot change preflighted output or FM', async () => {
  const fmBefore = {type:'作业', star:true}; const before = note(fmBefore);
  const fmAfter = {...fmBefore, status:'待审'};
  const plan = planFor([change(canonical, before, before, {fm_before:fmBefore, fm_after:fmAfter})]);
  const s = fixture({[canonical]:before}, {beforeProcess() {
    plan.changes[0].after = '被外部替换的计划';
    plan.changes[0].fm_after.star = false;
  }});
  await apply(s.app, plan);
  assert.deepEqual(parseSource(s.texts.get(canonical)).sourceFm, {...fmBefore, status:'待审'});
});

test('frontmatter serializer cannot normalize CRLF body bytes unnoticed', async () => {
  const fmBefore = {type:'作业'};
  const before = '\uFEFF---\r\ntype: 作业\r\n---\r\n题目\r\n\r\n我的解答\r\n';
  const s = fixture({[canonical]:before}, {afterFm(f, s) {
    s.texts.set(f.path, s.texts.get(f.path).replace(/\r\n/g, '\n'));
  }});
  const report = await fails(s, planFor([change(canonical, before, before, {
    fm_before:fmBefore, fm_after:{...fmBefore, status:'待审'}
  })]), /Body changed/);
  assert.equal(report.applied.at(-1).verified, false);
});

test('content phase cannot reserialize FM or update unprotected properties directly', async () => {
  const before = '---\ntype: 作业\nstatus: 待审\n---\n正文\n';
  for (const after of ['---\nstatus: 待审\ntype: 作业\n---\n新正文\n', note({type:'作业', status:'已审'})]) {
    const s = fixture({[canonical]:before});
    await fails(s, planFor([change(canonical, before, after)]), /preserve frontmatter/i);
    assert.deepEqual(mutations(s), []);
  }
});

test('missing FM API is a preflight failure even with an earlier valid change', async () => {
  const before = note({type:'作业'});
  const s = fixture({[canonical]:'原文', [other]:before});
  delete s.app.fileManager.processFrontMatter;
  await fails(s, planFor([change(canonical, '原文', '新文'), change(other, before, before, {
    fm_before:{type:'作业'}, fm_after:{type:'作业', status:'待审'}
  })]), /Frontmatter API unavailable/);
  assert.deepEqual(mutations(s), []);
});

test('trash configuration switching after writes stops before deletion', async () => {
  const s = fixture({[canonical]:'原文', [old]:'重复'}, {afterProcess(f, s) { s.app.vault.getConfig = () => 'system'; }});
  const report = await fails(s, mergePlan(), /local trash/i);
  assert.equal(report.applied.length, 1);
  assert.equal(s.trashBytes.size, 0);
});

test('incoming links appearing during the final old-file read block all trash', async () => {
  const s = fixture({[canonical]:'原文', [old]:'重复', [other]:'旁文'}, {read(f, s) {
    if (f.path === old && s.events.some(([kind]) => kind === 'process')) {
      s.app.metadataCache.resolvedLinks = {[other]:{[old]:1}};
    }
  }});
  await fails(s, mergePlan(), /incoming/);
  assert.equal(s.trashBytes.size, 0);
});

test('cache becoming dirty during the last read blocks deletion', async () => {
  const s = fixture({[canonical]:'原文', [old]:'重复'}, {read(f, s) {
    if (f.path === old && s.events.some(([kind]) => kind === 'process')) s.app.metadataCache.isCacheClean = () => false;
  }});
  await fails(s, mergePlan(), /cache became dirty/i);
  assert.equal(s.trashBytes.size, 0);
});

test('all content writes finish before FM updates and all updates finish before trash', async () => {
  const fm = {type:'作业'}; const before = note(fm); const after = note(fm, '合并\n');
  const s = fixture({[canonical]:before, [other]:'旧链接', [old]:'重复'});
  const plan = mergePlan(before, after);
  Object.assign(plan.changes[0], {fm_before:fm, fm_after:{...fm, status:'待审'}});
  plan.changes.push(change(other, '旧链接', '新链接'));
  await apply(s.app, plan);
  assert.deepEqual(mutations(s), [['process', canonical], ['process', other], ['fm', canonical], ['trash', old]]);
});

test('a second write failure reports first completed write without rolling it back', async () => {
  const s = fixture({[canonical]:'原文', [other]:'原文', [old]:'重复'}, {beforeProcess(f, s) {
    if (f.path === other) s.texts.set(other, '用户补充');
  }});
  const plan = mergePlan(); plan.changes.push(change(other, '原文', '新文'));
  const report = await fails(s, plan, /Concurrent/);
  assert.equal(s.texts.get(canonical), '合并后的正文');
  assert.equal(s.texts.get(other), '用户补充');
  assert.deepEqual(report.applied.map(r => r.path), [canonical]);
  assert.equal(s.trashBytes.size, 0);
});

test('a trash call returning without removal is reported as unverified', async () => {
  const s = fixture({[canonical]:'原文', [old]:'重复'});
  s.app.fileManager.trashFile = async () => {};
  const report = await fails(s, mergePlan(), /Trash verification/);
  assert.equal(report.trash.length, 1);
  assert.equal(report.trash[0].verified, false);
  assert.ok(s.files.has(old));
});

test('malformed resolvedLinks fails closed before writes', async () => {
  for (const links of [[], {[other]:null}, {[other]:{[old]:'1'}}, {[other]:{[old]:-1}}]) {
    const s = fixture({[canonical]:'原文', [old]:'重复', [other]:'旁文'});
    s.app.metadataCache.resolvedLinks = links;
    await fails(s, mergePlan(), /resolvedLinks/);
    assert.deepEqual(mutations(s), []);
  }
});

test('no-op plan completes without requiring mutation or trash execution', async () => {
  const s = fixture({});
  const result = await apply(s.app, planFor([]));
  assert.equal(result.phase, 'complete');
  assert.deepEqual(mutations(s), []);
});

test('independent preflight validates the whole plan with no writes, trash, or cache wait', async () => {
  const fmBefore = {type:'作业', mastery:0, star:false}; const before = note(fmBefore);
  const s = fixture({[canonical]:before, [old]:'重复'});
  const plan = mergePlan(before, note(fmBefore, '新正文\n'));
  Object.assign(plan.changes[0], {fm_before:fmBefore, fm_after:{...fmBefore, status:'待审'}});
  const initial = [...s.texts]; const initialPlan = clone(plan);
  const forbidden = async () => { assert.fail('preflight called a mutation API'); };
  s.app.vault.process = forbidden; s.app.fileManager.processFrontMatter = forbidden; s.app.fileManager.trashFile = forbidden;
  s.app.metadataCache.isCacheClean = () => { assert.fail('preflight waited for postwrite cache'); };
  // These incoming links are intended to be rewritten by the supplied content.
  s.app.metadataCache.resolvedLinks = {[canonical]:{[old]:1}};
  const result = await preflight(s.app, plan);
  assert.equal(result.phase, 'preflight');
  assert.deepEqual(result.counts, {changes:1, frontmatter:1, trash:1});
  assert.equal(result.log.at(-1).event, 'verified');
  assert.deepEqual(result.applied, []); assert.deepEqual(result.trash, []); assert.deepEqual(result.attempted, []);
  assert.deepEqual([...s.texts], initial);
  assert.deepEqual(plan, initialPlan);
  assert.deepEqual(mutations(s), []);
});

test('independent preflight failures expose a zero-mutation recovery report', async () => {
  const s = fixture({[canonical]:'原文', [old]:'用户新增'});
  await assert.rejects(preflight(s.app, mergePlan()), error => {
    assert.match(error.message, /Preflight trash SHA/);
    assert.equal(error.report.phase, 'preflight');
    assert.deepEqual(error.report.applied, []); assert.deepEqual(error.report.trash, []);
    assert.deepEqual(error.report.attempted, []);
    return true;
  });
  assert.deepEqual(mutations(s), []);
});

test('apply reruns source preflight after a successful independent preflight', async () => {
  const s = fixture({[canonical]:'原文', [old]:'重复'});
  const plan = mergePlan(); await preflight(s.app, plan);
  s.texts.set(canonical, '预检后的用户编辑');
  await fails(s, plan, /Preflight SHA/);
  assert.deepEqual(mutations(s), []);
});

test('753 deletions each receive a fresh bounded cache wait despite long batch duration', async t => {
  t.mock.timers.enable({apis:['setTimeout', 'Date']});
  const trash = Array.from({length:753}, (_, i) => ({path:'01 分析/作业/重复 ' + i + '.md', canonical, sha256:hash('重复')}));
  const initial = Object.fromEntries([[canonical, '原文'], ...trash.map(r => [r.path, '重复'])]);
  let dirty = false;
  const s = fixture(initial, {afterTrash() { t.mock.timers.tick(16000); dirty = true; }});
  s.app.metadataCache.isCacheClean = () => {
    if (dirty) { dirty = false; return false; }
    return true;
  };
  const started = Date.now();
  const outcome = apply(s.app, planFor([change(canonical, '原文', '新文')], trash)).then(report => ({report}), error => ({error}));
  for (let i = 0; i < 800; i++) { await new Promise(resolve => setImmediate(resolve)); t.mock.timers.tick(100); }
  const result = await outcome;
  assert.ifError(result.error);
  assert.equal(result.report.trash.length, 753);
  assert.equal(s.trashBytes.size, 753);
  assert.ok(Date.now() - started > 753 * 15000);
});
