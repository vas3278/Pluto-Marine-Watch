"""Low-overhead process and Linux host diagnostics; unknown values remain null."""
import os
import time
from pathlib import Path
from threading import Lock

class ResourceMonitor:
    def __init__(self,log,interval=2):
        self.log=log
        self.interval=interval
        self.lock=Lock()
        self.previous=None
        self.cached=None

    def snapshot(self):
        with self.lock:
            now=time.monotonic()
            if self.cached is not None and now-self.previous[0]<self.interval:
                return dict(self.cached)
            cpu=time.process_time()
            bounds=self.log.bounds()
            storage=self.log.storage()
            result=dict(process_cpu_percent=None,process_rss_bytes=None,
                        ram_total_bytes=None,ram_available_bytes=None,
                        archive_records_per_second=None,archive_net_growth_bytes_per_second=None,
                        storage=storage,archive=bounds)
            if self.previous is not None:
                t,old_cpu,old_cursor,old_used=self.previous
                dt=now-t
                if dt>0:
                    result.update(process_cpu_percent=round(100*(cpu-old_cpu)/dt,1),
                        archive_records_per_second=round(max(0,bounds["latest"]-old_cursor)/dt,1),
                        archive_net_growth_bytes_per_second=round((bounds["used_bytes"]-old_used)/dt,1))
            try:
                for line in Path("/proc/self/status").read_text().splitlines():
                    if line.startswith("VmRSS:"):
                        result["process_rss_bytes"]=int(line.split()[1])*1024
            except (OSError,ValueError,IndexError):pass
            try:
                for line in Path("/proc/meminfo").read_text().splitlines():
                    if line.startswith("MemTotal:"):result["ram_total_bytes"]=int(line.split()[1])*1024
                    if line.startswith("MemAvailable:"):result["ram_available_bytes"]=int(line.split()[1])*1024
            except (OSError,ValueError,IndexError):pass
            self.previous=(now,cpu,bounds["latest"],bounds["used_bytes"])
            self.cached=result
            return dict(result)
