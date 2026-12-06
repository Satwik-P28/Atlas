#!/usr/bin/env node
// Research only: reversible MCP text folding. No change to the MCP server.
import fs from "node:fs";
import { pathToFileURL } from "node:url";
import zlib from "node:zlib";
import crypto from "node:crypto";
import assert from "node:assert/strict";
import { performance } from "node:perf_hooks";
const enc=x=>Buffer.from(JSON.stringify(x));
const hash=x=>crypto.createHash("sha256").update(x).digest();
const render=(x,m)=>m%2===1?JSON.stringify(x,null,2):JSON.stringify(x);
const quote=(s,m)=>m>2?JSON.stringify(s).replace(/[\u0080-\uffff]/g,c=>"\\u"+c.charCodeAt(0).toString(16).padStart(4,"0")):JSON.stringify(s);
function restore(f){
  if(f[0]===0)return f.subarray(1);
  const m=f[0];if(m<1||m>4||f.length<7)throw Error("invalid frame");
  const p=f.readUInt32BE(1), b=f.subarray(5);
  if(p+2>b.length||b[p]!==34||b[p+1]!==34)throw Error("invalid offset");
  const r=JSON.parse(b.toString("utf8")).result;
  if(!r||!Object.hasOwn(r,"structuredContent")||r.content?.length!==1||r.content[0].type!=="text"||r.content[0].text!=="")throw Error("invalid folded object");
  return Buffer.concat([b.subarray(0,p),Buffer.from(quote(render(r.structuredContent,m),m)),b.subarray(p+2)]);
}
function fold(raw){
  try{
    const r=JSON.parse(raw.toString("utf8")).result;
    if(!r||!Object.hasOwn(r,"structuredContent")||r.content?.length!==1||r.content[0].type!=="text"||typeof r.content[0].text!=="string"||!r.content[0].text)return null;
    for(let m=1;m<=4;m++){
      const t=r.content[0].text;if(render(r.structuredContent,m)!==t)continue;
      const literal=Buffer.from(quote(t,m)),p=raw.indexOf(literal);
      if(p<0||p>0xffffffff||raw.indexOf(literal,p+1)>=0)continue;
      const h=Buffer.alloc(5);h[0]=m;h.writeUInt32BE(p,1);
      const f=Buffer.concat([h,raw.subarray(0,p),Buffer.from('""'),raw.subarray(p+literal.length)]);
      if(restore(f).equals(raw))return f;
    }
  }catch{}
  return null;
}
const rawFrame=b=>Buffer.concat([Buffer.from([0]),b]);
const codecs={
  gzip6:[b=>zlib.gzipSync(b,{level:6}),zlib.gunzipSync],
  gzip9:[b=>zlib.gzipSync(b,{level:9}),zlib.gunzipSync],
  brotli4:[b=>zlib.brotliCompressSync(b,{params:{[zlib.constants.BROTLI_PARAM_QUALITY]:4}}),zlib.brotliDecompressSync],
  brotli9:[b=>zlib.brotliCompressSync(b,{params:{[zlib.constants.BROTLI_PARAM_QUALITY]:9}}),zlib.brotliDecompressSync],
  zstd3:[b=>zlib.zstdCompressSync(b,{params:{[zlib.constants.ZSTD_c_compressionLevel]:3}}),zlib.zstdDecompressSync],
  zstd9:[b=>zlib.zstdCompressSync(b,{params:{[zlib.constants.ZSTD_c_compressionLevel]:9}}),zlib.zstdDecompressSync],
};
function pack(frame,raw){
  const h=Buffer.alloc(36);h.writeUInt32BE(frame.length);hash(raw).copy(h,4);return Buffer.concat([h,frame]);
}
function restoreGroup(buf,raws){
  let p=0;
  for(const raw of raws){
    if(p+36>buf.length)throw Error("truncated header");
    const n=buf.readUInt32BE(p),end=p+36+n;if(end>buf.length)throw Error("truncated payload");
    const b=restore(buf.subarray(p+36,end));assert(hash(b).equals(buf.subarray(p+4,p+36)));assert(b.equals(raw));p=end;
  }
  assert.equal(p,buf.length);
}
function chooseGroup(raws,compress,strategy){
  // 0: conventional, 1: exhaustive, 2: fold-only, 3: threshold fold-only.
  const base=()=>Buffer.concat(raws.map(b=>pack(rawFrame(b),b)));
  const folded=()=>Buffer.concat(raws.map(b=>pack((strategy!==3||b.length>=2048?fold(b):null)||rawFrame(b),b)));
  const variants=strategy===1?[base(),folded()]:[strategy===0?base():folded()];
  let mode=0,data=variants[0];
  for(const variant of variants){
    if(variant.length<data.length){mode=0;data=variant}
    const compressed=compress(variant);
    if(compressed.length<data.length){mode=1;data=compressed}
  }
  const h=Buffer.alloc(5);h[0]=mode;h.writeUInt32BE(data.length,1);return Buffer.concat([h,data]);
}
function readGroup(b,decompress,raws){
  if(b.length<5||b.readUInt32BE(1)!==b.length-5||b[0]>1)throw Error("bad group");
  restoreGroup(b[0]?decompress(b.subarray(5)):b.subarray(5),raws);
}
function benchmark(raws){
  const out={records:raws.length,raw_bytes:raws.reduce((s,b)=>s+b.length,0),eligible:raws.filter(b=>fold(b)).length,codecs:{}};
  for(const [name,[compress,decompress]] of Object.entries(codecs)){
    const arms={};
    for(const n of [...new Set([1,Math.min(16,raws.length),raws.length])]){
      const groups=[];for(let i=0;i<raws.length;i+=n)groups.push(raws.slice(i,i+n));
      let sizes=[0,0,0,0],checks=0;
      const timings=[[],[],[],[]],decodeTimings=[[],[],[],[]];
      for(let rep=-1;rep<5;rep++){
        for(const a of Array.from({length:4},(_,i)=>(i+rep+4)%4)){
          let t=performance.now(),frames=groups.map(g=>chooseGroup(g,compress,a)),elapsed=performance.now()-t;
          if(rep>=0)timings[a].push(elapsed);
          const dt=performance.now();for(let j=0;j<frames.length;j++)readGroup(frames[j],decompress,groups[j]);if(rep>=0)decodeTimings[a].push(performance.now()-dt);if(rep===0){sizes[a]=frames.reduce((s,b)=>s+b.length,0);checks+=raws.length;}
        }
      }
      assert(sizes[1]<=sizes[0]);
      arms[n]={baseline_bytes:sizes[0],adaptive_bytes:sizes[1],fold_only_bytes:sizes[2],threshold_2048_bytes:sizes[3],exact_reconstruction_checks:checks,arm_order:["baseline","exhaustive","fold_only","threshold_2048"],encode_ms:timings,decode_and_verify_ms:decodeTimings};
    }
    out.codecs[name]=arms;
  }
  return out;
}
function selfTest(){
 const s={a:"emoji 🧪",x:[1,2,3],n:1.25};
 const r=enc({jsonrpc:"2.0",id:1,result:{structuredContent:s,content:[{type:"text",text:JSON.stringify(s,null,2)}]}});
 for(const b of [r,Buffer.concat([r,Buffer.from("\r\n")]),Buffer.from(" "+r.toString())])assert(restore(fold(b)).equals(b));
 for(const b of [Buffer.from("not json"),Buffer.from([255,0]),enc({result:{structuredContent:s,content:[{type:"text",text:"unrelated"}]}})])assert.equal(fold(b),null);
 const bad=Buffer.from(pack(rawFrame(r),r));bad[4]^=1;assert.throws(()=>restoreGroup(bad,[r]));
}
export {fold,restore,rawFrame,codecs};
if(process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href){
selfTest();
const [input,output]=process.argv.slice(2);if(!input||!output)throw Error("usage: node benchmark.mjs input.json output.json");
const original=fs.readFileSync(input),doc=JSON.parse(original.toString("utf8"));
let raws,kind;
if(Array.isArray(doc.records)){
  kind=doc.fixture?"fixture wire":"live wire";
  raws=doc.records.map(r=>{const b=Buffer.from(r.response_b64,"base64");assert.equal(hash(b).toString("hex"),r.response_sha256);return b;});
}else{
  kind="archived objects reserialized, not original wire bytes";
  raws=doc.transcript.filter(r=>r.response).map(r=>enc(r.response));
}
assert(raws.length>0);
const strata={};
for(let i=0;i<raws.length;i++){
  const raw=raws[i];let label="archived";
  if(Array.isArray(doc.records)){
    const r=doc.records[i];label=(r.tool||r.method)+":"+(r.is_error===true?"error":r.is_error===false?"success":"protocol");
  }
  const s=strata[label]??={records:0,bytes:0,eligible:0,min_bytes:raw.length,max_bytes:0};
  s.records++;s.bytes+=raw.length;s.eligible+=fold(raw)?1:0;s.min_bytes=Math.min(s.min_bytes,raw.length);s.max_bytes=Math.max(s.max_bytes,raw.length);
}
const report={strata,nonempty_financials:doc.nonempty_financials??null,evidence_cells:doc.evidence_cells??null,database_identity_verified:doc.database_identity_verified??null,discovered_issuers:doc.discovered_issuers??null,schema:"atlas.mcp.folding.benchmark.v1",node:process.version,versions:process.versions,source_sha256:hash(original).toString("hex"),kind,...benchmark(raws)};
fs.writeFileSync(output,JSON.stringify(report,null,2)+"\n");console.log(JSON.stringify(report));

}
