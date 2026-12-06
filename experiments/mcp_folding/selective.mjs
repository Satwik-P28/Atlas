#!/usr/bin/env node
// Isolated research benchmark. Stored-frame integrity is not server authenticity.
import fs from "node:fs";
import crypto from "node:crypto";
import assert from "node:assert/strict";
import {performance} from "node:perf_hooks";
import {fold,restore,rawFrame,codecs} from "./benchmark.mjs";
const sha=b=>crypto.createHash("sha256").update(b).digest();
const serialize=x=>Buffer.from(JSON.stringify(x));
function readInput(path){
 const b=fs.readFileSync(path),d=JSON.parse(b);
 assert(d.records?.length && d.database_identity_verified===true && d.evidence_cells>0,"requires validated live capture");
 const raws=d.records.map(r=>{let b=Buffer.from(r.response_b64,"base64");assert.equal(sha(b).toString("hex"),r.response_sha256);return b});
 return {raws,d,source_sha256:sha(b).toString("hex")};
}
// Archive has a fixed-size directory (offset,length), followed by independently
// compressed groups. Each record has a length, frame digest and original-wire digest.
// Every byte of this binary representation is charged to both arms.
function pack(raws,n,compress,folded){
 const chunks=[],directory=Buffer.alloc(Math.ceil(raws.length/n)*8);let offset=directory.length,groups=0;
 for(let i=0;i<raws.length;i+=n){
  const group=Buffer.concat(raws.slice(i,i+n).map(raw=>{
   const frame=(folded?fold(raw):null)||rawFrame(raw),h=Buffer.alloc(68);
   h.writeUInt32BE(frame.length);sha(frame).copy(h,4);sha(raw).copy(h,36);
   return Buffer.concat([h,frame]);
  }));
  const c=compress(group),stored=c.length<group.length?Buffer.concat([Buffer.from([1]),c]):Buffer.concat([Buffer.from([0]),group]);
  directory.writeUInt32BE(offset,groups*8);directory.writeUInt32BE(stored.length,groups*8+4);
  offset+=stored.length;groups++;chunks.push(stored);
 }
 return Buffer.concat([directory,...chunks]);
}
function getFrame(archive,n,i,decompress){
 const g=Math.floor(i/n),offset=archive.readUInt32BE(g*8),length=archive.readUInt32BE(g*8+4);
 const stored=archive.subarray(offset,offset+length);
 if(stored.length!==length||stored[0]>1)throw Error("invalid group");
 const buf=stored[0]?decompress(stored.subarray(1)):stored.subarray(1);
 let p=0;
 for(let j=0;j<=i%n;j++){
  if(p+68>buf.length)throw Error("truncated header");
  const end=p+68+buf.readUInt32BE(p);
  if(end>buf.length)throw Error("truncated frame");
  if(j===i%n){
   const f=buf.subarray(p+68,end);assert(sha(f).equals(buf.subarray(p+4,p+36)),"stored frame digest mismatch");
   return {f,wireHash:buf.subarray(p+36,p+68),decodedGroupBytes:buf.length};
  }
  p=end;
 }
 throw Error("unreachable");
}
function project(b){
 const result=JSON.parse(b.toString("utf8")).result;
 return serialize(result&&Object.hasOwn(result,"structuredContent")?{present:true,value:result.structuredContent}:{present:false});
}
function retrieve(archive,n,i,decompress,mode){
 const {f,wireHash,decodedGroupBytes}=getFrame(archive,n,i,decompress);
 if(mode==="direct"){
  if(f[0]>4||!f.length)throw Error("unknown frame");
  // Only the committed stored frame is verified here. Do not claim wire verification.
  return {out:project(f.subarray(f[0]===0?1:5)),decodedGroupBytes};
 }
 const wire=restore(f);assert(sha(wire).equals(wireHash),"wire digest mismatch");
 return {out:mode==="wire"?wire:project(wire),decodedGroupBytes};
}
function rng(seed){return ()=>{seed^=seed<<13;seed^=seed>>>17;seed^=seed<<5;return seed>>>0}}
function median(a){return [...a].sort((a,b)=>a-b)[Math.floor(a.length/2)]}
function quantile(a,q){return [...a].sort((a,b)=>a-b)[Math.min(a.length-1,Math.ceil(a.length*q)-1)]}
const [input,output]=process.argv.slice(2);assert(input&&output);
const {raws,d,source_sha256}=readInput(input),oracle=raws.map(project),all=raws.map((_,i)=>i);
const finance=all.filter(i=>d.records[i].tool==="get_company_financials"&&d.records[i].is_error===false&&JSON.parse(raws[i]).result.structuredContent.statement.rows.some(r=>r.cells.some(c=>c&&!c.missing&&c.value!=null&&c.evidence_id)));
assert(finance.length===d.nonempty_financials);
const workloads={uniform:all,financial_evidence:finance},report={schema:"atlas.mcp.selective.v1",source_sha256,node:process.version,records:raws.length,financial_records:finance.length,results:[]};
for(const name of ["zstd3","zstd9","gzip9"]){
 const [compress,decompress]=codecs[name];
 for(const n of [1,16]){
  const archives=[pack(raws,n,compress,false),pack(raws,n,compress,true)];
  const specs=[["raw_direct",0,"direct"],["fold_direct",1,"direct"],["fold_restore_project",1,"restore"],["raw_wire",0,"wire"],["fold_wire",1,"wire"]];
  let checks=0;
  for(const [label,a,mode] of specs)for(let i=0;i<raws.length;i++){
   const got=retrieve(archives[a],n,i,decompress,mode).out;assert(got.equals(mode==="wire"?raws[i]:oracle[i]),label);checks++;
  }
  // Tamper with a decoded record, recompress as an uncompressed single group
  // and keep the committed frame digest unchanged. Both retrieval paths must reject.
  const i=0,offset=archives[1].readUInt32BE(0),length=archives[1].readUInt32BE(4);
  const group=archives[1].subarray(offset,offset+length);
  const decoded=Buffer.from(group[0]?decompress(group.subarray(1)):group.subarray(1));
  decoded[68]^=1;
  const bad=Buffer.concat([Buffer.alloc(8),Buffer.from([0]),decoded]);bad.writeUInt32BE(8,0);bad.writeUInt32BE(decoded.length+1,4);
  for(const mode of ["direct","wire"])assert.throws(()=>retrieve(bad,n,i,decompress,mode),/digest mismatch/);
  const result={codec:name,group:n,archive_bytes:archives.map(a=>a.length),exhaustive_checks:checks,corruption_rejections:2,workloads:{}};
  for(const [w,pool] of Object.entries(workloads)){
   const rows=Object.fromEntries(specs.map(([label])=>[label,{batch_ms:[],query_us:[],decoded_group_bytes:0,checks:0}]));
   for(let rep=-1;rep<8;rep++){
    const random=rng(0x7531af+rep+1),ids=Array.from({length:128},()=>pool[random()%pool.length]);
    for(let j=0;j<specs.length;j++){
     const [label,a,mode]=specs[(j+rep+1)%specs.length],row=rows[label],outs=[],times=[];
     const start=performance.now();
     for(const i of ids){const t=performance.now(),v=retrieve(archives[a],n,i,decompress,mode);times.push((performance.now()-t)*1000);outs.push(v);}
     const elapsed=performance.now()-start;
     for(let k=0;k<ids.length;k++)assert(outs[k].out.equals(mode==="wire"?raws[ids[k]]:oracle[ids[k]]),label);
     if(rep>=0){row.batch_ms.push(elapsed);row.query_us.push(...times);row.decoded_group_bytes+=outs.reduce((s,v)=>s+v.decodedGroupBytes,0);row.checks+=ids.length;}
    }
   }
   result.workloads[w]=Object.fromEntries(Object.entries(rows).map(([label,r])=>[label,{batch_ms:r.batch_ms,median_batch_ms:median(r.batch_ms),p50_us:median(r.query_us),p95_us:quantile(r.query_us,.95),decoded_group_bytes:r.decoded_group_bytes,checks:r.checks}]));
  }
  report.results.push(result);
 }
}
fs.writeFileSync(output,JSON.stringify(report,null,2)+"\n");console.log(JSON.stringify(report));
