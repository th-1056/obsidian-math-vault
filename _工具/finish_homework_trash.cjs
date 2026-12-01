// Resume a reviewed, already-written merge. Deletions introduce no new links;
// monitor all visible note edits instead of flushing the index after each file.
const path=require('node:path');
const crypto=require('node:crypto');
const hash=s=>crypto.createHash('sha256').update(s,'utf8').digest('hex');
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function cleanCache(app){
  const until=Date.now()+60000;
  while(!app.metadataCache.isCacheClean()){
    if(Date.now()>until)throw Error('Cache timeout');
    await sleep(100);
  }
}
function safe(root,p){
  if(typeof p!=='string'||p.includes('\\')||p.split('/').some(x=>!x||x.startsWith('.'))||!p.endsWith('.md'))throw Error('Unsafe path');
  const rel=path.relative(root,path.resolve(root,p));
  if(rel.startsWith('..')||path.isAbsolute(rel))throw Error('Outside vault');
}
function noIncoming(app,removed){
  for(const [from,targets] of Object.entries(app.metadataCache.resolvedLinks)){
    if(removed.has(from)||!app.vault.getAbstractFileByPath(from))continue;
    for(const [to,n] of Object.entries(targets))if(n>0&&removed.has(to))throw Error('Incoming link: '+from+' -> '+to);
  }
}
async function finishTrash(app,plan){
  const report={phase:'preflight',trashed:[]},refs=[];
  let external=null;
  try{
    if(path.resolve(plan.root).toLowerCase()!==path.resolve(app.vault.adapter.basePath).toLowerCase())throw Error('Wrong vault');
    if(app.vault.getConfig('trashOption')!=='local')throw Error('Local trash required');
    if(typeof app.vault.on!=='function'||typeof app.vault.offref!=='function')throw Error('Event monitoring unavailable');
    const removed=new Set(plan.trash.map(r=>r.path));
    if(removed.size!==plan.trash.length)throw Error('Duplicate deletion path');
    for(const [p,h] of Object.entries(plan.canonicalHashes)){
      safe(plan.root,p);const f=app.vault.getAbstractFileByPath(p);
      if(!f||hash(await app.vault.read(f))!==h)throw Error('Canonical changed: '+p);
    }
    for(const r of plan.trash){
      safe(plan.root,r.path);safe(plan.root,r.canonical);
      if(removed.has(r.canonical)||!plan.canonicalHashes[r.canonical])throw Error('Invalid canonical');
      const f=app.vault.getAbstractFileByPath(r.path);
      if(!f||hash(await app.vault.read(f))!==r.sha256)throw Error('Original changed: '+r.path);
    }
    const visible=f=>f?.path?.endsWith('.md')&&!f.path.split('/').some(p=>p.startsWith('.'));
    for(const event of ['create','modify','rename'])refs.push(app.vault.on(event,f=>{if(visible(f))external=event+': '+f.path;}));
    refs.push(app.vault.on('delete',f=>{if(visible(f)&&!removed.has(f.path))external='delete: '+f.path;}));
    const unchanged=()=>{if(external)throw Error('External edit detected; stopped: '+external);};
    await cleanCache(app);unchanged();noIncoming(app,removed);
    report.phase='trash';
    for(const r of plan.trash){
      unchanged();
      const c=app.vault.getAbstractFileByPath(r.canonical),f=app.vault.getAbstractFileByPath(r.path);
      if(!c||!f)throw Error('Missing original or canonical: '+r.path);
      if(hash(await app.vault.read(c))!==plan.canonicalHashes[r.canonical])throw Error('Canonical changed: '+r.canonical);
      if(hash(await app.vault.read(f))!==r.sha256)throw Error('Original changed: '+r.path);
      unchanged();
      if(app.vault.getConfig('trashOption')!=='local')throw Error('Trash setting changed');
      await app.fileManager.trashFile(f);
      if(app.vault.getAbstractFileByPath(r.path))throw Error('Trash did not remove original');
      report.trashed.push(r.path);
    }
    report.phase='verify';await cleanCache(app);unchanged();noIncoming(app,removed);
    report.phase='complete';return report;
  }catch(error){error.report=report;throw error;}
  finally{for(const ref of refs)app.vault.offref(ref);}
}
module.exports={finishTrash};
