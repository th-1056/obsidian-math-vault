const test = require('node:test');
const assert = require('node:assert/strict');
const capture = require('../audit_capture.js');

test('scope excludes its own reports and hidden caches', () => {
  assert.equal(capture.inScope('_记录/索引审查/a.md'), false);
  assert.equal(capture.inScope('01 分析/.cache/a.md'), false);
  assert.equal(capture.inScope('_问题本/a.md'), true);
});
test('anchors distinguish confirmed matches and review candidates', () => {
  const cache = {headings:[{heading:'概念 A'}], blocks:{id:{}}};
  assert.equal(capture.anchorStatus('#概念%20A', {extension:'md'}, cache), 'exact-match');
  assert.equal(capture.anchorStatus('#^id', {extension:'md'}, cache), 'exact-match');
  assert.equal(capture.anchorStatus('#缺失', {extension:'md'}, cache), 'needs-review');
  assert.equal(capture.anchorStatus('#^missing', {extension:'md'}, cache), 'needs-review');
  assert.equal(capture.anchorStatus('#page=999', {extension:'pdf'}, cache), 'attachment-not-checked');
  assert.equal(capture.anchorStatus('', {extension:'md'}, null), 'none');
  assert.equal(capture.anchorStatus('#%xx', {extension:'md'}, null), 'cache-missing');
  assert.equal(capture.anchorStatus('#%xx', {extension:'md'}, cache), 'needs-review');
});
test('real YAML parser decodes apostrophes and rejects unquoted flow punctuation', () => {
  assert.deepEqual(capture.parseSource("---\ntype: 定理\naliases: ['Abel''s theorem']\n---\n正文").sourceFm.aliases, ["Abel's theorem"]);
  assert.ok(capture.parseSource('---\ntype: 定理\naliases: [|x|的Fourier展开]\n---\n正文').yamlError);
  assert.ok(capture.parseSource('---\ntype: 定理\naliases: [区间[a,b]上的Fourier级数]\n---\n正文').yamlError);
  assert.ok(capture.parseSource('---\ntype: 定理').yamlError);
  assert.deepEqual(capture.parseSource('没有属性的笔记').sourceFm, {});
  assert.ok(capture.parseSource('---\n- a\n- b\n---\n正文').yamlError);
});

test('capture uses resolved destinations and writes nothing', t => {
  const fs = require('fs');
  const path = require('path');
  const root = 'D:/audit-fixture';
  const pa = '01 分析/01 数学分析1/定理 A.md';
  const pb = '04 拓扑/01 拓扑学/定义 B.md';
  const a = {path:pa, extension:'md'};
  const b = {path:pb, extension:'md'};
  const pdf = {path:'_附件/test.pdf', extension:'pdf'};
  const bytes = Buffer.from('---\ntype: 定理\n---\n[[定义 B]]');
  t.mock.method(fs, 'readFileSync', p => {
    assert.ok([path.join(root,pa), path.join(root,pb)].includes(p));
    return bytes;
  });
  const failWrite = () => { throw new Error('capture must never write'); };
  t.mock.method(fs, 'writeFileSync', failWrite);
  const cache = {
    frontmatter:{type:'定理'},
    links:[{link:'定义 B', original:'wrong', position:{start:{offset:0,line:3},end:{offset:1}}},
           {link:'#local'}, {link:'https://example.org'}],
    embeds:[{link:'test.pdf#page=1'}],
    frontmatterLinks:[{link:'定义 B',key:'depends_on.0'}, {link:'定义 B',key:'concepts.0'}]
  };
  const app = {
    vault:{adapter:{basePath:root},getName:()=> 'Fixture',getMarkdownFiles:()=>[a,b],getFiles:()=>[a,b,pdf,{path:'.hidden/a'}]},
    metadataCache:{getFileCache:f=> f===a ? cache : null,
      getFirstLinkpathDest: link=>link==='定义 B' ? b : link==='test.pdf' ? pdf : null},
    plugins:{plugins:{dataview:{api:{pages:()=>({array:()=>[{file:{path:pa},type:'定理'},{file:{path:pb}}]})}}}}
  };
  const got = capture(app);
  assert.equal(got.notes.length,2);
  const an = got.notes.find(n=>n.path===pa);
  assert.equal(an.sha256.length,64);
  assert.equal(an.links.filter(l=>l.kind==='dependency').length,1);
  assert.equal(an.links.find(l=>l.kind==='embed').anchorStatus,'attachment-not-checked');
  assert.equal(an.links.find(l=>l.link==='定义 B').target,pb);
  assert.equal(an.cacheMismatches.length,1);
  assert.equal(got.files.length,3);
  app.plugins.plugins = {};
  assert.equal(capture(app).dataview,null);
  app.vault.adapter.basePath = null;
  assert.throws(()=>capture(app),/Local filesystem/);
});
