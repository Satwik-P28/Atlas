#!/usr/bin/env python3
"""Experimental authenticated snapshots. Not a production security library.

RFC 9162-style unbalanced Merkle topology and domain separation, using SHA-384
and our own length-framed evidence encoding (not CT wire compatibility).
Trusted public key, exact dataset/epoch/count and algorithm must be supplied
by the verifier. Inclusion is not completeness, freshness without trusted
epoch, non-equivocation, truth, or proof of retrieval ranking.
"""
from dataclasses import dataclass, replace
import argparse
import hashlib
import hmac
import json
import platform
import random
import struct
import time
from cryptography import __version__ as crypto_version
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey, MLDSA65PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

H=lambda b: hashlib.sha384(b).digest()
SUITES={"Ed25519":(Ed25519PrivateKey,Ed25519PublicKey,64),
        "ML-DSA-65":(MLDSA65PrivateKey,MLDSA65PublicKey,3309)}
MAX=1<<20

def u64(n):
    if type(n) is not int or not 0<=n<2**64: raise ValueError("invalid integer")
    return struct.pack(">Q",n)

def frame(b):
    if not isinstance(b,bytes) or len(b)>MAX: raise ValueError("invalid framed bytes")
    return u64(len(b))+b

def leaf(index, payload):
    return H(b"\x00"+u64(index)+frame(payload))

def node(a,b):
    return H(b"\x01"+a+b)

def split(n):
    return 1<<((n-1).bit_length()-1)

class Tree:
    def __init__(self,records):
        self.records=list(records)
        self.n=len(self.records)
        if not 1<=self.n<=MAX: raise ValueError("invalid tree size")
        self.nodes={}
        self.build(0,self.n)
    def build(self,i,n):
        if n==1: v=leaf(i,self.records[i])
        else:
            k=split(n)
            v=node(self.build(i,k),self.build(i+k,n-k))
        self.nodes[i,n]=v
        return v
    @property
    def root(self): return self.nodes[0,self.n]
    def proof(self,j):
        if type(j) is not int or not 0<=j<self.n: raise ValueError("invalid index")
        def rec(i,n):
            if n==1: return []
            k=split(n)
            if j<i+k: return rec(i,k)+[self.nodes[i+k,n-k]]
            return rec(i+k,n-k)+[self.nodes[i,k]]
        return tuple(rec(0,self.n))
    def update(self,j,payload):
        if type(j) is not int or not 0<=j<self.n: raise ValueError("invalid index")
        leaf(j,payload)  # validate before mutation
        self.records[j]=payload
        def rec(i,n):
            if n==1: v=leaf(i,payload)
            else:
                k=split(n)
                if j<i+k: v=node(rec(i,k),self.nodes[i+k,n-k])
                else: v=node(self.nodes[i,k],rec(i+k,n-k))
            self.nodes[i,n]=v
            return v
        return rec(0,self.n)

def ref_root(records):
    # Independent iterative stack construction: merge equal-size subtrees,
    # fold residual right-to-left. Different topology construction from Tree.
    stack=[]
    for i,p in enumerate(records):
        v=hashlib.sha384(b"\x00"+i.to_bytes(8,"big")+len(p).to_bytes(8,"big")+p).digest()
        width=1
        while stack and stack[-1][0]==width:
            _,a=stack.pop()
            v=hashlib.sha384(b"\x01"+a+v).digest()
            width*=2
        stack.append((width,v))
    if not stack: raise ValueError("empty")
    _,v=stack.pop()
    while stack:
        _,a=stack.pop()
        v=hashlib.sha384(b"\x01"+a+v).digest()
    return v

def verify_path(root, count, index, payload, proof):
    if not isinstance(root,bytes) or len(root)!=48 or type(count) is not int or not 1<=count<=MAX:
        return False
    if type(index) is not int or not 0<=index<count or not isinstance(proof,(tuple,list)):
        return False
    if len(proof)>20 or any(not isinstance(x,bytes) or len(x)!=48 for x in proof): return False
    try:
        current=leaf(index,payload)
        pos=0
        # Determine path orientation from index and count, not untrusted flags.
        directions=[]
        n,j=count,index
        while n>1:
            k=split(n)
            if j<k: directions.append(True); n=k
            else: directions.append(False); j-=k; n-=k
        if len(directions)!=len(proof): return False
        for left, sibling in zip(reversed(directions),proof,strict=True):
            current=node(current,sibling) if left else node(sibling,current)
        return hmac.compare_digest(current,root)
    except (ValueError,TypeError):
        return False

@dataclass(frozen=True)
class Header:
    dataset: bytes
    epoch: int
    count: int
    root: bytes
    suite: str
    key_id: bytes
    def encode(self):
        if self.suite not in SUITES or not 1<=self.count<=MAX or len(self.root)!=48 or len(self.key_id)!=48:
            raise ValueError("invalid header")
        return (b"EVIDENCE-SNAPSHOT-v1\x00SHA-384\x00"+frame(self.dataset)+u64(self.epoch)
                +u64(self.count)+self.root+frame(self.suite.encode("ascii"))+self.key_id)

def public_bytes(pk):
    return pk.public_bytes(Encoding.Raw,PublicFormat.Raw)

def sign_header(tree,dataset,epoch,suite,sk):
    private,_,_=SUITES[suite]
    if not isinstance(sk,private): raise ValueError("wrong signing key type")
    header=Header(dataset,epoch,tree.n,tree.root,suite,H(public_bytes(sk.public_key())))
    return header,sk.sign(header.encode())

def verify_record(header,signature,index,payload,proof,*,trusted_key,expected_dataset,expected_epoch,expected_count,expected_suite):
    try:
        if (header.dataset,header.epoch,header.count,header.suite)!=(expected_dataset,expected_epoch,expected_count,expected_suite):
            return False
        _,public,length=SUITES[expected_suite]
        if not isinstance(trusted_key,public) or len(signature)!=length: return False
        if not hmac.compare_digest(header.key_id,H(public_bytes(trusted_key))): return False
        trusted_key.verify(signature,header.encode())
        return verify_path(header.root,header.count,index,payload,proof)
    except (InvalidSignature,KeyError,ValueError,TypeError,AttributeError):
        return False

def flip(b):
    return bytes([b[0]^1])+b[1:]

def controls():
    rng=random.Random(18361)
    paths=roots=negative=0
    for size in (1,2,3,5,7,8,9,31,32,33,65):
        records=[rng.randbytes(35) for _ in range(size)]
        t=Tree(records)
        assert t.root==ref_root(records); roots+=1
        for j,p in enumerate(records):
            proof=t.proof(j); assert verify_path(t.root,size,j,p,proof);paths+=1
            assert not verify_path(t.root,size,j,p+b"!",proof);negative+=1
            assert not verify_path(t.root,size,j,p,proof+(b"x"*48,));negative+=1
            if proof:
                assert not verify_path(t.root,size,j,p,(flip(proof[0]),)+proof[1:]);negative+=1
                assert not verify_path(t.root,size,j,p,proof[:-1]);negative+=1
        idx=size//2
        records[idx]=b"updated";t.update(idx,records[idx])
        assert t.root==ref_root(records);roots+=1
    sig_tests=0
    for suite,(sk_type,_,sig_len) in SUITES.items():
        sk=sk_type.generate(); other=sk_type.generate()
        t=Tree([b"a",b"b",b"c"])
        h,s=sign_header(t,b"synthetic",7,suite,sk)
        assert len(s)==sig_len
        args=dict(trusted_key=sk.public_key(),expected_dataset=b"synthetic",expected_epoch=7,expected_count=3,expected_suite=suite)
        p=t.proof(1)
        assert verify_record(h,s,1,b"b",p,**args);sig_tests+=1
        variants=[(replace(h,root=flip(h.root)),s,1,b"b",p,args),
                  (h,flip(s),1,b"b",p,args),
                  (h,s,0,b"b",p,args),
                  (h,s,1,b"B",p,args),
                  (h,s,1,b"b",p,{**args,"trusted_key":other.public_key()}),
                  (h,s,1,b"b",p,{**args,"expected_epoch":8}),
                  (h,s,1,b"b",p,{**args,"expected_dataset":b"other"}),
                  (h,s,1,b"b",p,{**args,"expected_count":4}),
                  (replace(h,suite="unknown"),s,1,b"b",p,args),
                  (h,s,1,b"b",p,{**args,"expected_suite":"unknown"})]
        for hh,ss,i,b,pp,aa in variants:
            assert not verify_record(hh,ss,i,b,pp,**aa);negative+=1
        # Old authenticated root cannot authenticate updated payload.
        t.update(1,b"new")
        assert not verify_record(h,s,1,b"new",t.proof(1),**args);negative+=1
    return dict(root_comparisons=roots,positive_paths=paths,signature_positive=sig_tests,rejected_mutations=negative)

def measure(fn):
    a=time.perf_counter_ns();v=fn();return v,time.perf_counter_ns()-a

def bench():
    # Fresh synthetic data only; ephemeral private keys never persisted.
    # Count payload bytes separately; compare authenticator storage only.
    rows=[]
    for suite,(sk_type,_,sig_len) in SUITES.items():
        sk=sk_type.generate(); pk=sk.public_key()
        for count in (32,256,1024):
            records=[H(u64(i))*4 for i in range(count)]
            indices=tuple(range(0,count,max(1,count//16)))
            for rep in range(3):
                # Per-record baseline signs the exact snapshot context and record.
                # This intentionally binds each record to an epoch; alternate
                # manifest/index schemes are future comparators.
                epoch=rep+1; dataset=b"benchmark"
                messages=[b"EVIDENCE-RECORD-v1\x00"+frame(dataset)+u64(epoch)+u64(count)+u64(i)+frame(p) for i,p in enumerate(records)]
                arms=["batch","individual"];random.Random(2900+count+rep).shuffle(arms)
                results={}
                for arm in arms:
                    if arm=="batch":
                        (t,header,signature),build_ns=measure(lambda:(lambda tree:(tree,*sign_header(tree,dataset,epoch,suite,sk)))(Tree(records)))
                        assert t.root==ref_root(records)
                        def batch_verify():
                            for i in indices:
                                assert verify_record(header,signature,i,records[i],t.proof(i),trusted_key=pk,
                                    expected_dataset=dataset,expected_epoch=epoch,expected_count=count,expected_suite=suite)
                        _,verify_ns=measure(batch_verify)
                        results[arm]={"build_sign_ns":build_ns,"selected_verify_ns":verify_ns,
                          "digest_storage_bytes":sum(len(v) for v in t.nodes.values()),
                          "header_signature_bytes":len(header.encode())+len(signature),
                          "public_key_bytes":len(public_bytes(pk)),
                          "proof_hash_bytes_sum":sum(sum(map(len,t.proof(i))) for i in indices)}
                        changed=b"changed"
                        _,update_ns=measure(lambda:t.update(count//2,changed))
                        (_,new_sig),resign_ns=measure(lambda:sign_header(t,dataset,epoch+1,suite,sk))
                        new=list(records);new[count//2]=changed
                        assert t.root==ref_root(new) and len(new_sig)==sig_len
                        results[arm].update(update_hash_ns=update_ns,resign_ns=resign_ns)
                    else:
                        signatures,sign_ns=measure(lambda:[sk.sign(m) for m in messages])
                        assert all(len(s)==sig_len for s in signatures)
                        def individual_verify():
                            for i in indices: pk.verify(signatures[i],messages[i])
                        _,verify_ns=measure(individual_verify)
                        results[arm]={"sign_ns_preframed":sign_ns,"selected_verify_ns":verify_ns,
                            "signature_bytes":sum(map(len,signatures)),"public_key_bytes":len(public_bytes(pk))}
                rows.append(dict(suite=suite,count=count,rep=rep,order=arms,queries=len(indices),
                                 payload_bytes=sum(map(len,records)),results=results))
    return rows

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--out",required=True);a=ap.parse_args()
    result={"scope":"experimental synthetic authentication; no production key, cryptographic audit or speed claim",
            "python":platform.python_version(),"cryptography":crypto_version,"controls":controls(),"samples":bench(),
            "storage_limits":"digest and signature bytes only; excludes Python object overhead, serialized node locators and transport framing",
            "timing_limits":"individual messages preframed; batch includes tree construction and header framing; not matched full-system latency"}
    with open(a.out,"w") as f:json.dump(result,f,indent=2,sort_keys=True)
    print(json.dumps({"controls":result["controls"],"blocks":len(result["samples"])},sort_keys=True))
