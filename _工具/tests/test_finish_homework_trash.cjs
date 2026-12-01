const {test}=require('node:test');const assert=require('node:assert/strict');const crypto=require('node:crypto');
const {finishTrash}=require('../finish_homework_trash.cjs');
const hash=s=>crypto.createHash('sha256').update(s).digest('hex');
function fixture(){
 const data=new Map([['a.md','merged'],['b.md','old'],['c.md','old2']]);const files=Object.fromEntries([...data.keys()].map(path=>[path,{path}]));const handlers=new Map();
 const app={vault:{adapter:{basePath:process.cwd()},getConfig:()=> 'local',getAbstractFileByPath:p=>data.has(p)?files[p]:null,read:async f=>data.get(f.path),on:(ev,cb)=>{handlers.set(ev,cb);return ev;},offref:ev=>handlers.delete(ev)},metadataCache:{isCacheClean:()=>true,resolvedLinks:{}},fileManager:{trashFile:async f=>{data.delete(f.path);handlers.get('delete')?.(f);}}};
 const plan={root:process.cwd(),canonicalHashes:{'a.md':hash('merged')},trash:[{path:'b.md',sha256:hash('old'),canonical:'a.md'},{path:'c.md',sha256:hash('old2'),canonical:'a.md'}]};return {app,plan,data,handlers};
}
test('safe resume deletes only planned originals, leaves canonical and removes listeners',async()=>{const x=fixture();const r=await finishTrash(x.app,x.plan);assert.equal(r.phase,'complete');assert.deepEqual([...x.data.keys()],['a.md']);assert.equal(x.handlers.size,0);});
test('external edit stops remaining deletions without reverting user data',async()=>{const x=fixture(),del=x.app.fileManager.trashFile;x.app.fileManager.trashFile=async f=>{await del(f);x.data.set('a.md','user');x.handlers.get('modify')?.({path:'a.md'});};await assert.rejects(finishTrash(x.app,x.plan),/External edit/);assert.equal(x.data.get('a.md'),'user');assert.ok(x.data.has('c.md'));assert.equal(x.handlers.size,0);});
test('existing incoming links refuse all deletions',async()=>{const x=fixture();x.app.metadataCache.resolvedLinks={'a.md':{'b.md':1}};await assert.rejects(finishTrash(x.app,x.plan),/Incoming link/);assert.ok(x.data.has('b.md'));});
test('changed original refuses during preflight',async()=>{const x=fixture();x.data.set('c.md','new');await assert.rejects(finishTrash(x.app,x.plan),/Original changed/);assert.ok(x.data.has('b.md'));});
test('wrong root and nonlocal trash fail closed',async()=>{const x=fixture();x.app.vault.getConfig=()=> 'none';await assert.rejects(finishTrash(x.app,x.plan),/Local trash/);assert.ok(x.data.has('b.md'));});
