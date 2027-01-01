#!/usr/bin/env node
// External corpus: exact reconstruction of reserialized trace step objects,
// NOT original MCP wire bytes. Never synthesize structuredContent or content.
import fs from "node:fs";
import readline from "node:readline";
import crypto from "node:crypto";
import assert from "node:assert/strict";
import {fold,rawFrame,codecs} from "./benchmark.mjs";
import {foldExtended,restoreExtended,selfTestExtended} from "./formats.mjs";
const testedStyles=selfTestExtended();
const sha=b=>crypto.createHash("sha256").update(b).digest();
const EXPECTED="fe3a75eb061a77ddcf6da92d334fbb4262e698a14a49ba7084cc6343fb18b081";
const [input,output]=process.argv.slice(2);assert(input&&output);
const hash=crypto.createHash("sha256");
for await(const chunk of fs.createReadStream(input))hash.update(chunk);
assert.equal(hash.digest("hex"),EXPECTED,"external source hash mismatch");
const totals={traces:0,tool_steps:0,missing_result:0,truncated:0,oversized:0,admitted:0,structured:0,both:0,eligible:0,extended:0,null_eligible:0,bytes:0};
const servers=new Map(),selected=[],ids=new Set();
const cap=256,limit=2*1024*1024;
for await(const line of readline.createInterface({input:fs.createReadStream(input),crlfDelay:Infinity})){
 if(!line.trim())continue;
 const t=JSON.parse(line);
 assert(typeof t.trace_id==="string"&&Array.isArray(t.steps),"unexpected trace schema");
 assert(!ids.has(t.trace_id),"duplicate trace id");ids.add(t.trace_id);totals.traces++;
 const records=[];
 for(const step of t.steps){
  if(!["call_tool_agent","call_tool_server_internal"].includes(step.kind))continue;
  totals.tool_steps++;
  if(step.result_truncated){totals.truncated++;continue}
  if(!step.result||typeof step.result!=="object"||Array.isArray(step.result)){totals.missing_result++;continue}
  const raw=Buffer.from(JSON.stringify(step));
  if(raw.length>limit){totals.oversized++;continue}
  const r=step.result,f=fold(raw),ext=foldExtended(raw,f);
  const structured=Object.hasOwn(r,"structuredContent")&&r.structuredContent!==null;
  const both=structured&&Array.isArray(r.content)&&r.content.some(x=>x?.type==="text");
  if(f)assert(restoreExtended(f).equals(raw));
  if(ext)assert(restoreExtended(ext).equals(raw));
  totals.admitted++;totals.structured+=Number(structured);totals.both+=Number(both);totals.eligible+=Number(!!f);totals.extended+=Number(!!ext);totals.null_eligible+=Number(!!f&&r.structuredContent===null);totals.bytes+=raw.length;
  const server=String(step.server_id??"unknown"),stats=servers.get(server)??{records:0,bytes:0,structured:0,eligible:0,extended:0};
  stats.records++;stats.bytes+=raw.length;stats.structured+=Number(structured);stats.eligible+=Number(!!f);stats.extended+=Number(!!ext);servers.set(server,stats);
  records.push({raw,frame:f||rawFrame(raw),extended:ext||rawFrame(raw)});
 }
 // Select whole trace clusters by hash of trace ID, independent of eligibility.
 // Report empty clusters; no substitution based on compression outcomes.
 const rank=sha(Buffer.from(t.trace_id)).toString("hex");
 selected.push({id:t.trace_id,rank,records});
 selected.sort((a,b)=>a.rank.localeCompare(b.rank));if(selected.length>cap)selected.pop();
}
assert(totals.admitted>0&&selected.length>0);
function archive(records,compress,mode){
 const buf=Buffer.concat(records.map(({raw,frame,extended})=>{
  const f=mode===2?extended:mode===1?frame:rawFrame(raw),h=Buffer.alloc(36);
  h.writeUInt32BE(f.length);sha(raw).copy(h,4);return Buffer.concat([h,f]);
 }));
 const c=compress(buf),body=c.length<buf.length?c:buf;
 const h=Buffer.alloc(5);h[0]=Number(body===c);h.writeUInt32BE(body.length,1);return Buffer.concat([h,body]);
}
function verify(blob,records,decompress){
 assert.equal(blob.readUInt32BE(1),blob.length-5);
 const b=blob[0]?decompress(blob.subarray(5)):blob.subarray(5);let p=0;
 for(const {raw} of records){
  assert(p+36<=b.length);const end=p+36+b.readUInt32BE(p);assert(end<=b.length);
  const x=restoreExtended(b.subarray(p+36,end));assert(x.equals(raw));assert(sha(x).equals(b.subarray(p+4,p+36)));p=end;
 }
 assert.equal(p,b.length);
}
function bootstrap(rows){
 let seed=0x16facade;const rnd=()=>{seed^=seed<<13;seed^=seed>>>17;seed^=seed<<5;return seed>>>0};
 const stat=x=>{let b=0,a=0;for(const r of x){b+=r.baseline;a+=r.folded}return b?1-a/b:0};
 const vals=[];for(let j=0;j<2000;j++){let sample=[];for(let k=0;k<rows.length;k++)sample.push(rows[rnd()%rows.length]);vals.push(stat(sample))}
 vals.sort((a,b)=>a-b);return {point:stat(rows),percentile_interval:[vals[49],vals[1949]],unit:"trace cluster; descriptive, not population inference"};
}
const report={schema:"atlas.mcp.external.formats.v1",testedStyles,source:"anonsubmitter/DynamicMCPBench@482924e808cc122a42fcadad54c0d963cbb55fdd/traces.jsonl",source_sha256:EXPECTED,kind:"reserialized trace steps, not wire capture",totals,servers:Object.fromEntries([...servers].sort()),sample:{traces:selected.length,nonempty_traces:selected.filter(t=>t.records.length).length,records:selected.reduce((s,t)=>s+t.records.length,0),trace_ids:selected.map(t=>t.id)},results:[]};
for(const name of ["zstd9","gzip9"]){
 const [compress,decompress]=codecs[name];
 for(const grouping of ["independent","within_trace_16"]){
  let checks=0;const rows=[];
  for(const t of selected){
   let baseline=0,folded=0,extended=0,exhaustive=0;const n=grouping==="independent"?1:16;
   for(let i=0;i<t.records.length;i+=n){
    const rec=t.records.slice(i,i+n),b=archive(rec,compress,0),a=archive(rec,compress,1),e=archive(rec,compress,2);
    verify(b,rec,decompress);verify(a,rec,decompress);verify(e,rec,decompress);checks+=3*rec.length;
    baseline+=b.length;folded+=a.length;extended+=e.length;exhaustive+=Math.min(b.length,a.length,e.length);
   }
   rows.push({trace_id:t.id,baseline,folded,extended,exhaustive});
  }
  report.results.push({codec:name,grouping,baseline_bytes:rows.reduce((s,r)=>s+r.baseline,0),folded_bytes:rows.reduce((s,r)=>s+r.folded,0),extended_bytes:rows.reduce((s,r)=>s+r.extended,0),extended_cluster_bootstrap:bootstrap(rows.map(r=>({...r,folded:r.extended}))),exhaustive_bytes:rows.reduce((s,r)=>s+r.exhaustive,0),checks,cluster_bootstrap:bootstrap(rows),trace_rows:rows});
 }
}
fs.writeFileSync(output,JSON.stringify(report,null,2)+"\n");
// Aggregate only in CI logs; no response bodies or trace IDs.
console.log(JSON.stringify({...report,sample:{...report.sample,trace_ids:undefined},results:report.results.map(({trace_rows,...r})=>r)}));
