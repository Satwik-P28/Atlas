"""Research-only exact wire capture from a disposable Atlas demo database."""
import argparse, base64, hashlib, json, os, queue, subprocess, tempfile, threading, time
from pathlib import Path

def run(atlas, output):
    with tempfile.TemporaryDirectory(prefix="atlas-mcp-folding-") as tmp:
        db=Path(tmp)/"demo.db"
        env={k:v for k,v in os.environ.items() if k not in {"ATLAS_DB","PYTHONPATH","PYTHONHOME"}}
        fixtures=Path(__file__).resolve().parents[2]/"fixtures"
        demo=subprocess.run([atlas,"demo","--db-path",str(db),"--fixtures",str(fixtures)],env=env,timeout=180,capture_output=True)
        if demo.returncode:
            raise RuntimeError(f"offline demo failed ({demo.returncode}): {demo.stderr.decode(errors='replace')[-4000:]}\n{demo.stdout.decode(errors='replace')[-2000:]}")
        if not db.is_file():raise RuntimeError("demo database missing")
        with tempfile.TemporaryFile() as err:
            p=subprocess.Popen([atlas,"mcp","--db-path",str(db)],env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=err)
            q=queue.Queue(maxsize=16); records=[]
            def read():
                try:
                    while True:
                        b=p.stdout.readline(8*1024*1024+1)
                        if not b:q.put(None);return
                        if len(b)>8*1024*1024 or not b.endswith(b"\n"):raise ValueError("invalid frame length")
                        q.put(b)
                except Exception as e:q.put(e)
            threading.Thread(target=read,daemon=True).start()
            def send(obj):
                b=json.dumps(obj,separators=(",",":")).encode()+b"\n"
                p.stdin.write(b);p.stdin.flush()
            def request(method,params):
                i=len(records)+1;send(dict(jsonrpc="2.0",id=i,method=method,params=params))
                deadline=time.monotonic()+30
                while True:
                    b=q.get(timeout=max(0,deadline-time.monotonic()))
                    if b is None:raise RuntimeError("server closed")
                    if isinstance(b,Exception):raise b
                    r=json.loads(b)
                    if "id" not in r and "method" in r:continue
                    if r.get("id")!=i or r.get("jsonrpc")!="2.0" or ("error" in r)==("result" in r):raise RuntimeError("invalid response")
                    records.append(dict(method=method,tool=params.get("name"),response_b64=base64.b64encode(b).decode(),response_sha256=hashlib.sha256(b).hexdigest(),is_error=r.get("result",{}).get("isError")))
                    return r
            try:
                init=request("initialize",{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"atlas-folding-research","version":"1"}})
                assert init["result"]["serverInfo"]["name"]=="atlas"
                send(dict(jsonrpc="2.0",method="notifications/initialized"))
                tools={t["name"] for t in request("tools/list",{})["result"]["tools"]}
                plan=[("inspect_data_health",{})]
                for company in ("Apple","Microsoft","Atlas","NOSUCHTICKER"):
                    for limit in (1,5,20):
                        plan.append(("search_companies",{"q":company,"limit":limit}))
                for company in ("AAPL","MSFT","NOSUCHTICKER"):
                    for statement in ("income","balance","cashflow"):
                        for period in ("FY","Q"):
                            for cutoff in ("2022-12-31","2023-12-31","2025-12-31"):
                                plan.append(("get_company_financials",{"identifier":company,"statement":statement,"period":period,"as_of":cutoff,"limit":6}))
                for query in ("revenue","cash","profit","assets","debt"):
                    plan.append(("search_filings",{"query":query,"limit":10}))
                plan.append(("inspect_model",{}))
                for name,args in plan:
                    assert name in tools
                    r=request("tools/call",{"name":name,"arguments":args})
                    if "error" in r:raise RuntimeError("unexpected protocol error")
                    assert isinstance(r["result"].get("isError"),bool)
                assert any(r["is_error"] is False for r in records)
                assert any(r["is_error"] is True for r in records)
                report=dict(fixture=False,server=init["result"]["serverInfo"],protocol=init["result"]["protocolVersion"],records=records)
                fd=os.open(output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                with os.fdopen(fd,"w") as f:json.dump(report,f)
                print("captured",len(records),"responses")
            finally:
                if p.poll() is None:p.kill()
                p.wait(timeout=10);p.stdin.close();p.stdout.close()

if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--atlas",default="atlas");a.add_argument("--output",required=True);args=a.parse_args();run(args.atlas,args.output)
