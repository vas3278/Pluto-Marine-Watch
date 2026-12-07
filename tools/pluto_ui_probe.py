"""Read-only HTTP load probe. Run on a PC or on Pluto with Python 3.10+."""
import argparse
import concurrent.futures
import json
import statistics
import time
from urllib.request import urlopen

def probe(base,seconds,clients):
    deadline=time.monotonic()+seconds
    paths=("health","activity","events","auto/boundary")
    def worker():
        timings=[];errors=[];count=0;resources=None
        while time.monotonic()<deadline:
            path=paths[count%len(paths)];count+=1
            start=time.monotonic()
            try:
                with urlopen(base.rstrip("/")+"/api/v1/desktop/"+path,timeout=5) as r:
                    data=json.load(r)
                timings.append((time.monotonic()-start)*1000)
                if path=="health":resources=data.get("resources")
            except Exception as exc:
                if len(errors)<10:errors.append(str(exc))
            time.sleep(.2)
        return timings,count,errors,resources
    with concurrent.futures.ThreadPoolExecutor(max_workers=clients) as pool:
        results=list(pool.map(lambda _:worker(),range(clients)))
    times=sorted(t for row in results for t in row[0])
    count=sum(row[1] for row in results)
    return dict(scope="HTTP read-only probe; not RF/DMA or acoustic validation",
                clients=clients,duration_seconds=seconds,requests=count,
                successful=len(times),failed=count-len(times),
                median_ms=round(statistics.median(times),2) if times else None,
                p95_ms=round(times[min(len(times)-1,int(.95*len(times)))],2) if times else None,
                errors=[e for row in results for e in row[2]],last_resources=next((row[3] for row in results if row[3]),None))
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url",default="http://127.0.0.1:8090")
    p.add_argument("--seconds",type=int,default=30)
    p.add_argument("--clients",type=int,default=2)
    a=p.parse_args()
    if not 1<=a.seconds<=300 or not 1<=a.clients<=4:p.error("seconds 1..300; clients 1..4")
    report=probe(a.url,a.seconds,a.clients)
    print(json.dumps(report,indent=2))
    return int(report["failed"]>0)
if __name__=="__main__":raise SystemExit(main())
