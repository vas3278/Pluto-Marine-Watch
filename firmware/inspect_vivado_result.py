"""Inspect external Vivado RESULT ZIP against the original INPUT ZIP without extracting."""
import argparse
import hashlib
import json
from pathlib import PurePosixPath
import re
import zipfile

def members(z):
    names=z.namelist()
    if len(names)!=len(set(names)):raise ValueError("duplicate archive member")
    for n in names:
        p=PurePosixPath(n)
        if p.is_absolute() or ".." in p.parts or "\\" in n or ":" in n:
            raise ValueError("unsafe archive member")
    return set(names)

def read_small(z,name,limit=8*1024*1024):
    if z.getinfo(name).file_size>limit:raise ValueError("oversized metadata/report: "+name)
    return z.read(name)

def inspect(input_zip,result_zip):
    with zipfile.ZipFile(input_zip) as src,zipfile.ZipFile(result_zip) as result:
        members(src);names=members(result)
        original=read_small(src,"INPUT_MANIFEST.json")
        if read_small(result,"INPUT_MANIFEST.json")!=original:
            raise ValueError("result does not match input manifest")
        m=json.loads(original)
        if m["scope"]!="standalone_receiver_not_board":raise ValueError("unsupported scope")
        status=json.loads(read_small(result,"status.json").decode("utf-8-sig"))
        if status["scope"]!=m["scope"] or type(status["exit_code"]) is not int:
            raise ValueError("invalid result status")
        for key in ("revision","profile_id"):
            if key in status and status[key]!=m[key]:raise ValueError("status mismatch: "+key)
        reports=("utilization_synth.rpt","timing_synth.rpt","utilization_routed.rpt","timing_routed.rpt","drc_routed.rpt")
        missing=[n for n in reports if n not in names]
        version=read_small(result,"version.txt").decode("utf-8",errors="replace") if "version.txt" in names else ""
        version=version.replace("\x00","")
        version_ok=bool(re.search(r"Vivado v2022\.2\b",version))
        def report(name):
            if name not in names:return ""
            return read_small(result,name).decode("utf-8",errors="replace")
        resources={}
        for line in report("utilization_routed.rpt").splitlines():
            cols=[v.strip() for v in line.strip().strip("|").split("|")]
            if len(cols)>=4 and cols[0].rstrip("* ") in ("Slice LUTs","Slice Registers","DSPs","Block RAM Tile"):
                try:resources[cols[0].rstrip("* ")]=float(cols[1].replace(",",""))
                except ValueError:pass
        timing={}
        lines=report("timing_routed.rpt").splitlines()
        for i,line in enumerate(lines):
            if all(x in line for x in ("WNS(ns)","TNS(ns)","WHS(ns)","THS(ns)")):
                for row in lines[i+1:i+6]:
                    values=row.split()
                    if len(values)>=8:
                        try:
                            timing=dict(wns_ns=float(values[0]),tns_ns=float(values[1]),whs_ns=float(values[4]),ths_ns=float(values[5]))
                            break
                        except ValueError:pass
                if timing:break
        return dict(revision=m["revision"],profile=m["profile"],profile_id=m["profile_id"],
                    result_zip_sha256=hashlib.sha256(open(result_zip,"rb").read()).hexdigest(),
                    exit_code=status["exit_code"],version_ok=version_ok,missing_reports=missing,
                    resources=resources,timing=timing,
                    reports_complete=status["exit_code"]==0 and version_ok and not missing,
                    hardware_signoff=False,manual_review_required=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("input_zip");p.add_argument("result_zip")
    a=p.parse_args()
    print(json.dumps(inspect(a.input_zip,a.result_zip),indent=2))
