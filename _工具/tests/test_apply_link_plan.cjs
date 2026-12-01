const test = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('crypto');
const apply = require('../apply_link_plan.cjs');
const hash=s=>crypto.createHash('sha256').update(s).digest('hex');
const row={path:'01 分析/01 数学分析1/定理 A.md',before_sha256:hash('原文'),after:'新链接',after_sha256:hash('新链接'),actions:[]};
test('conditional update rejects a change after initial preflight',()=>{
  assert.throws(()=>apply.conditionalUpdate('用户新写的内容',row),/Concurrent/);
  assert.equal(apply.conditionalUpdate('原文',row),'新链接');
});
test('application uses vault.process and retains concurrent user edit',async()=>{
  let text='原文';let processCalls=0;
  const f={path:row.path,extension:'md'};
  const app={vault:{adapter:{basePath:'D:/vault'},getAbstractFileByPath:()=>f,read:async()=>text,
    process:async(file,fn)=>{processCalls++;text='用户修改';text=fn(text);}},metadataCache:{getFirstLinkpathDest:()=>null}};
  await assert.rejects(()=>apply.applyRows(app,[row],'D:/vault'),/Concurrent/);
  assert.equal(text,'用户修改');assert.equal(processCalls,1);
});
test('all preflight paths validated before any writes',async()=>{
  let writes=0;
  const app={vault:{adapter:{basePath:'D:/vault'},getAbstractFileByPath:p=>({path:p}),read:async()=> '原文',process:async()=>{writes++;}},metadataCache:{}};
  await assert.rejects(()=>apply.applyRows(app,[row,{...row,path:'../escape.md'}],'D:/vault'),/Outside/);
  assert.equal(writes,0);
});
test('successful app write verifies output hash',async()=>{
  let text='原文';const f={path:row.path};
  const app={vault:{adapter:{basePath:'D:/vault'},getAbstractFileByPath:()=>f,read:async()=>text,process:async(file,fn)=>{text=fn(text);}},metadataCache:{}};
  const result=await apply.applyRows(app,[row],'D:/vault');
  assert.equal(result.length,1);assert.equal(text,'新链接');
});
