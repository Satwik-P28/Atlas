// Research-only extension: preserve v1 frames, try a bounded family of serializers.
// This is not a general Python JSON implementation. Unsupported numeric spellings,
// key ordering and escaping fall back unless byte-for-byte equality is established.
import assert from "node:assert/strict";
import {fold,restore} from "./benchmark.mjs";
const styles=[];
for(const indent of [0,2,4])for(const spaced of [false,true])for(const ascii of [false,true])for(const outerAscii of [false,true]){
 if(indent&&spaced)continue;
 styles.push({indent,spaced,ascii,outerAscii});
}
const asciiEscape=s=>s.replace(/[\u0080-\uffff]/g,c=>"\\u"+c.charCodeAt(0).toString(16).padStart(4,"0"));
function spaceSeparators(s){
 let inString=false,escaped=false,out="";
 for(const c of s){
  out+=c;
  if(inString){if(escaped)escaped=false;else if(c==="\\")escaped=true;else if(c==='"')inString=false;}
  else if(c==='"')inString=true;
  else if(c===","||c===":")out+=" ";
 }
 return out;
}
function render(x,s){
 let t=JSON.stringify(x,null,s.indent);
 if(s.spaced)t=spaceSeparators(t);
 return s.ascii?asciiEscape(t):t;
}
function literal(t,s){const v=JSON.stringify(t);return Buffer.from(s.outerAscii?asciiEscape(v):v);}
export function restoreExtended(f){
 if(f[0]<5)return restore(f);
 const s=styles[f[0]-5];if(!s||f.length<7)throw Error("invalid extended frame");
 const p=f.readUInt32BE(1),b=f.subarray(5);
 if(p+2>b.length||b[p]!==34||b[p+1]!==34)throw Error("invalid placeholder");
 const r=JSON.parse(b.toString("utf8")).result;
 if(!r||!Object.hasOwn(r,"structuredContent")||r.content?.length!==1||r.content[0].type!=="text"||r.content[0].text!=="")throw Error("invalid result");
 return Buffer.concat([b.subarray(0,p),literal(render(r.structuredContent,s),s),b.subarray(p+2)]);
}
export function foldExtended(raw,prior){
 const old=prior===undefined?fold(raw):prior;if(old)return old;
 try{
  const r=JSON.parse(raw.toString("utf8")).result;
  if(!r||r.structuredContent===null||typeof r.structuredContent!=="object"||r.content?.length!==1||r.content[0].type!=="text")return null;
  const t=r.content[0].text;if(typeof t!=="string"||!t.length)return null;
  // Cheap semantic rejection before enumerating formats. Equality here is only
  // a filter, never sufficient to authorize lossless folding.
  if(JSON.stringify(JSON.parse(t))!==JSON.stringify(r.structuredContent))return null;
  for(let i=0;i<styles.length;i++){
   const s=styles[i];if(render(r.structuredContent,s)!==t)continue;
   const l=literal(t,s),p=raw.indexOf(l);
   if(p<0||p>0xffffffff||raw.indexOf(l,p+1)>=0)continue;
   const h=Buffer.alloc(5);h[0]=i+5;h.writeUInt32BE(p,1);
   const f=Buffer.concat([h,raw.subarray(0,p),Buffer.from('""'),raw.subarray(p+l.length)]);
   if(restoreExtended(f).equals(raw))return f;
  }
 }catch{}
 return null;
}
export function selfTestExtended(){
 const x={a:"emoji 🧪, : \"",nested:{b:[null,1,true,"é"]}};
 for(const s of styles){
  const r={result:{structuredContent:x,content:[{type:"text",text:render(x,s)}]}};
  let t=JSON.stringify(r);if(s.outerAscii)t=asciiEscape(t);
  const b=Buffer.from(t+"\r\n"),f=foldExtended(b);assert(f&&restoreExtended(f).equals(b));
 }
 const bad=Buffer.from(JSON.stringify({result:{structuredContent:x,content:[{type:"text",text:"unrelated"}]}}));
 assert.equal(foldExtended(bad),null);
 return styles.length;
}
