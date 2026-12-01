// Apply planned body-only changes through Obsidian's conditional file processing.
const fs=require('fs');
const path=require('path');
const crypto=require('crypto');
const zlib=require('zlib');
const parseSource=require('./audit_capture.js').parseSource;
const hash=s=>crypto.createHash('sha256').update(s).digest('hex');
const stable=x=>JSON.stringify(x&&typeof x==='object'&&!Array.isArray(x)?Object.fromEntries(Object.keys(x).sort().map(k=>[k,JSON.parse(stable(x[k]))])):Array.isArray(x)?x.map(v=>JSON.parse(stable(v))):x);
const body=s=>s.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/,'').replace(/\r\n/g,'\n');

function conditionalUpdate(current,row){
  if(hash(current)!==row.before_sha256)throw new Error('Concurrent change: '+row.path);
  if(hash(row.after)!==row.after_sha256)throw new Error('Invalid planned output: '+row.path);
  return row.after;
}

async function applyRows(app,rows,root){
  if(path.resolve(app.vault.adapter.basePath)!==path.resolve(root))throw new Error('Wrong vault');
  if(typeof app.vault.process!=='function')throw new Error('Conditional app update unavailable');
  const prepared=[];
  for(const row of rows){
    const absolute=path.resolve(root,row.path);
    if(!absolute.startsWith(path.resolve(root)+path.sep)||!row.path.endsWith('.md'))throw new Error('Outside vault: '+row.path);
    const file=app.vault.getAbstractFileByPath(row.path);
    if(!file||file.children)throw new Error('Expected existing note: '+row.path);
    conditionalUpdate(await app.vault.read(file),row);
    for(const action of row.actions||[]){
      const target=action.target;
      const basename=path.posix.basename(target,'.md');
      const resolved=app.metadataCache.getFirstLinkpathDest(basename,row.path);
      if(resolved?.path!==target)throw new Error('Wrong dependency target: '+target);
    }
    prepared.push({row,file});
  }
  const changed=[];
  for(const {row,file} of prepared){
    await app.vault.process(file,current=>conditionalUpdate(current,row));
    const after=await app.vault.read(file);
    if(hash(after)!==row.after_sha256)throw new Error('Postwrite verification failed: '+row.path);
    changed.push({path:row.path,before:row.before_sha256,after:row.after_sha256,actions:row.actions});
  }
  return changed;
}

async function run(app,planFile){
  const root=path.resolve(__dirname,'..');
  const allowed=path.join(root,'_记录','索引审查')+path.sep;
  const input=path.resolve(planFile);
  if(!input.startsWith(allowed)||!input.endsWith('.json.gz'))throw new Error('Expected archived task plan');
  const plan=JSON.parse(zlib.gunzipSync(fs.readFileSync(input)).toString('utf8'));
  const changed=await applyRows(app,plan.changes,root);
  for(const row of plan.changes.filter(r=>r.new_depends)){
    const file=app.vault.getAbstractFileByPath(row.path);
    const allowed=new Set([...(row.fm_before.depends_on||[]),...row.actions.map(a=>'[['+path.posix.basename(a.target,'.md')+']]')]);
    if(row.new_depends.some(d=>!allowed.has(d))||(row.fm_before.depends_on||[]).some(d=>!row.new_depends.includes(d)))throw new Error('Unexpected dependency rewrite');
    await app.fileManager.processFrontMatter(file,fm=>{
      if(stable(fm)!==stable(row.fm_before))throw new Error('Concurrent property change: '+row.path);
      fm.depends_on=row.new_depends;
      fm.status='待审';
    });
    const current=await app.vault.read(file),parsed=parseSource(current);
    if(parsed.yamlError||body(current)!==body(row.after))throw new Error('Body changed during property update: '+row.path);
    const expected={...row.fm_before,depends_on:row.new_depends,status:'待审'};
    if(stable(parsed.sourceFm)!==stable(expected))throw new Error('Unexpected property mutation: '+row.path);
    changed.find(x=>x.path===row.path).final_after=hash(current);
  }
  return {changed,skipped:plan.skipped||[]};
}
module.exports={run,applyRows,conditionalUpdate};
