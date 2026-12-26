"""Reproducible old/new candidate measurement on identical 16 MB quota."""
import importlib.util,sys,time,tempfile
from pathlib import Path
from contextlib import closing
from pmw.local_archive import LocalArchive
from test_archive_candidate_cache import CacheTest

baseline=Path(sys.argv[1])
spec=importlib.util.spec_from_file_location("pmw._baseline_local_archive",baseline)
old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
case=CacheTest();case.setUp()
try:
    for n in range(310):
        for e in range(24):case.row(e,n)
    case.writer.flush()
    print("bounds",case.log.bounds())
    count=[0];name="connect_read" if hasattr(case.log,"connect_read") else "connect";connect=getattr(case.log,name)
    def instrumented():
        db=connect()
        def step():count[0]+=100;return 0
        db.set_progress_handler(step,100)
        return db
    setattr(case.log,name,instrumented)
    views=(old.LocalArchive(case.log,"p",[]),LocalArchive(case.log,"p",[]))
    assert views[0].list()==views[1].list()
    for mode in ("unchanged","append"):
        times=[0.,0.];instructions=[0,0]
        for i in range(30):
            if mode=="append":
                for e in range(24):case.row(e,310+i)
                case.writer.flush()
            results=[]
            for j in (i%2,1-i%2):
                count[0]=0;t=time.process_time()
                r=views[j].list();times[j]+=time.process_time()-t;instructions[j]+=count[0]
                results.append(r)
            assert results[0]==results[1]
        print(mode,"30 polls old/new CPU milliseconds",[round(t*1000,2) for t in times],"SQLite VM approx",instructions)
finally:case.doCleanups()
