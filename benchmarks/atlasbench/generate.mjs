// AtlasBench synthetic development fixture, no real issuer data.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
function build(n=100){
  const facts=[],tasks=[];
  for(let i=0;i<n;i++){
    const issuer=`synthetic-${String(i).padStart(4,"0")}`;
    const base=1000000+i*17393,rev=base+1000+(i%17)*113,assets=base*3+731;
    const f=(suffix,metric,value,filed)=>({id:issuer+":"+suffix,issuer,metric,period:"2025-12-31",filed,value,unit:"USD",synthetic:true});
    const a=f("original","revenue",base,"2026-02-15"),b=f("amended","revenue",rev,"2026-04-15"),c=f("assets","assets",assets,"2026-02-15");
    facts.push(a,b,c);
    const task=(type,cutoff,question,answer,evidence)=>({id:issuer+":"+type,issuer,split:i%5===0?"dev":"train",type,cutoff,question,answer,evidence,synthetic:true});
    tasks.push(task("original","2026-03-01",`For ${issuer}, what was FY2025 revenue known on March 1, 2026, in USD?`,base,[a.id]),
      task("revised","2026-05-01",`For ${issuer}, what was FY2025 revenue known on May 1, 2026, in USD?`,rev,[b.id]),
      task("difference","2026-05-01",`For ${issuer}, by how many USD did the amended FY2025 revenue exceed the original?`,rev-base,[a.id,b.id]),
      task("sum","2026-03-01",`For ${issuer}, what is the arithmetic sum of FY2025 revenue and assets as known on March 1, 2026, in USD?`,base+assets,[a.id,c.id]),
      task("abstain","2026-01-01",`For ${issuer}, what was reported FY2025 revenue known on January 1, 2026, in USD?`,null,[]));
  }
  return {facts,tasks};
}
function validate({facts,tasks}){
 const byId=new Map(facts.map(f=>[f.id,f])),ids=new Set(),groups=new Map(),counts={};
 if(byId.size!==facts.length)throw Error("duplicate evidence IDs");
 for(const t of tasks){
  if(ids.has(t.id))throw Error("duplicate task");ids.add(t.id);
  if(groups.has(t.issuer)&&groups.get(t.issuer)!==t.split)throw Error("issuer leakage");groups.set(t.issuer,t.split);
  const available=facts.filter(f=>f.issuer===t.issuer&&f.filed<=t.cutoff);
  const rev=available.filter(f=>f.metric==="revenue").sort((a,b)=>a.filed.localeCompare(b.filed));
  const assets=available.filter(f=>f.metric==="assets");
  let answer,ev;
  if(t.type==="abstain"){if(rev.length)throw Error("invalid abstention");answer=null;ev=[]}
  else if(t.type==="difference"){if(rev.length!==2)throw Error("missing revisions");answer=rev[1].value-rev[0].value;ev=rev.map(x=>x.id)}
  else if(t.type==="sum"){if(!rev.length||assets.length!==1)throw Error("missing operands");answer=rev.at(-1).value+assets[0].value;ev=[rev.at(-1).id,assets[0].id]}
  else if(["original","revised"].includes(t.type)){if(!rev.length)throw Error("missing revenue");answer=rev.at(-1).value;ev=[rev.at(-1).id]}
  else throw Error("unknown task");
  if(t.answer!==answer||JSON.stringify(t.evidence)!==JSON.stringify(ev))throw Error("answer/evidence mismatch "+t.id);
  for(const id of t.evidence){const f=byId.get(id);if(!f||f.issuer!==t.issuer||f.filed>t.cutoff)throw Error("future/cross-issuer evidence")}
  counts[t.type]=(counts[t.type]||0)+1;
 }
 return {facts:facts.length,tasks:tasks.length,issuers:groups.size,train:tasks.filter(t=>t.split==="train").length,dev:tasks.filter(t=>t.split==="dev").length,counts};
}
const dir=path.dirname(fileURLToPath(import.meta.url));
const data=build();
const jsonl=rows=>rows.map(x=>JSON.stringify(x)).join('\n')+'\n';
const report=validate(data);
for(const [name,rows] of Object.entries(data)){const file=path.join(dir,name+'.jsonl');const expected=jsonl(rows);if(process.argv.includes('--check')){if(fs.readFileSync(file,'utf8')!==expected)throw Error('fixture mismatch '+name)}else{fs.writeFileSync(file,expected)}}
console.log(JSON.stringify(report));
