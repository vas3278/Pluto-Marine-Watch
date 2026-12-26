"""Bounded ingest-owner timing. All clocks sampled by the ingest thread."""
from collections import deque
from time import monotonic_ns, process_time_ns, thread_time_ns

SAMPLE_NS=200_000_000
HISTORY=50
STAGE_STRIDE=15
HISTORY_COLUMNS=("wall_ms","read_delta","delivered_delta","processed_delta","queued",
                 "high_water","max_sampled_stage","max_sampled_stage_us","thread_cpu_ms","process_cpu_ms","max_page_wall_us")

class IngestTiming:
    def __init__(self):
        self.start=monotonic_ns()
        self.process_start=process_time_ns()
        self.thread_start=thread_time_ns()
        self.pages=0
        self.stages={}
        self.fault=None
        self.archive_written=0
        self.archive_evicted=0
        self.archive_floor=0
        self.archive_used=0
        self.history=deque(maxlen=HISTORY)
        self.interval_max=("",0)
        self.last_sample=None
        self.last_reader={}
        self.page_wall_start=None
        self.last_page_end=None
        self.sample_page=True
        self.interval_page_max=0
        self.page_wall_total=0
        self.page_wall_max=0

    def add(self,name,ns,cpu_ns=0):
        count,total,maximum,cpu=self.stages.get(name,(0,0,0,0))
        self.stages[name]=(count+1,total+ns,max(maximum,ns),cpu+cpu_ns)
        if ns>self.interval_max[1]:self.interval_max=(name,ns)

    def start_stage(self,force=False):
        if not force and not self.sample_page:return None
        sqlite=self.stages.get("sqlite_batch",(0,0,0,0))
        return monotonic_ns(),thread_time_ns(),sqlite[1],sqlite[3]

    def finish_stage(self,name,started,exclude_sqlite=True):
        if started is None:return
        wall,cpu,sql_wall,sql_cpu=started
        elapsed=monotonic_ns()-wall
        used=thread_time_ns()-cpu
        if exclude_sqlite:
            sqlite=self.stages.get("sqlite_batch",(0,0,0,0))
            elapsed-=sqlite[1]-sql_wall
            used-=sqlite[3]-sql_cpu
        self.add(name,max(0,elapsed),max(0,used))

    def begin_page(self):
        self.sample_page=self.pages%STAGE_STRIDE==0
        self.page_wall_start=monotonic_ns() if self.last_page_end is None else self.last_page_end

    def finish_page(self):
        if self.page_wall_start is None:return
        self.last_page_end=monotonic_ns()
        elapsed=self.last_page_end-self.page_wall_start
        self.page_wall_start=None
        self.page_wall_total+=elapsed
        self.page_wall_max=max(self.page_wall_max,elapsed)
        self.interval_page_max=max(self.interval_page_max,elapsed)

    def sqlite(self,elapsed,n,evicted,floor,used,cpu_ns=0):
        self.add("sqlite_batch",elapsed,cpu_ns)
        self.archive_written+=n
        self.archive_evicted+=evicted
        if n:
            self.archive_floor=floor
            self.archive_used=used

    def reader_update(self,reader,force=False):
        self.last_reader=dict(reader)
        if self.fault is not None:return False
        now=monotonic_ns()
        r=reader.get("dma_reader_pages_read",0)
        d=reader.get("dma_reader_pages_delivered",0)
        if self.last_sample is None:
            self.last_sample=(now,r,d,self.pages,thread_time_ns(),process_time_ns())
            if not force:return False
        previous,pr,pd,pp,pt,pc=self.last_sample
        if not force and now-previous<SAMPLE_NS:return False
        t,c=thread_time_ns(),process_time_ns()
        name,maximum=self.interval_max
        elapsed_ms=(now-self.start)//1_000_000
        while self.history and elapsed_ms-self.history[0][0]>10_000:self.history.popleft()
        self.history.append((elapsed_ms,r-pr,d-pd,self.pages-pp,
            reader.get("dma_reader_queued",0),reader.get("dma_reader_high_water",0),
            name,maximum//1000,(t-pt)//1_000_000,(c-pc)//1_000_000,self.interval_page_max//1000))
        self.last_sample=(now,r,d,self.pages,t,c)
        self.interval_max=("",0)
        self.interval_page_max=0
        return True

    def freeze_fault(self,reason,reader=None):
        if self.fault is not None:return
        reader=self.last_reader if reader is None else reader
        self.reader_update(reader,force=True)
        self.fault=dict(reason=str(reason)[:240],wall_ms=(monotonic_ns()-self.start)//1_000_000,
            processed_pages=self.pages,reader_pages=reader.get("dma_reader_pages_read"),
            queued_pages=reader.get("dma_reader_queued"),errno=reader.get("dma_reader_sticky_errno"),
            stages=self.stage_snapshot(),page_wall_total_us=self.page_wall_total//1000,
            page_wall_max_us=self.page_wall_max//1000,
            page_in_progress_wall_us=None if self.page_wall_start is None else (monotonic_ns()-self.page_wall_start)//1000)

    def native_fault(self,reader):
        if reader.get("dma_reader_sticky_errno",0):
            self.freeze_fault("native_reader",reader)

    def stage_snapshot(self):
        return {k:dict(count=n,total_us=total//1000,max_us=mx//1000,thread_cpu_us=cpu//1000)
                for k,(n,total,mx,cpu) in self.stages.items()}

    def snapshot(self):
        return dict(pages_processed=self.pages,wall_ms=(monotonic_ns()-self.start)//1_000_000,
                    thread_cpu_ms=(thread_time_ns()-self.thread_start)//1_000_000,
                    process_cpu_ms=(process_time_ns()-self.process_start)//1_000_000,
                    stages=self.stage_snapshot(),stage_sample_stride=STAGE_STRIDE,
                    page_wall_total_us=self.page_wall_total//1000,page_wall_max_us=self.page_wall_max//1000,
                    archive_records_written=self.archive_written,archive_records_evicted=self.archive_evicted,
                    archive_floor=self.archive_floor,archive_used_bytes=self.archive_used,
                    first_fault=self.fault,
                    first_reader_fault=self.fault if self.fault and self.fault["reason"]=="native_reader" else None,
                    queue_history_columns=HISTORY_COLUMNS,queue_history=list(self.history),
                    timing_note="stage totals/max are measured samples except sqlite_batch and finalization; page_wall includes wait and processing",
                    capture_note="native capture copies/writes inside native_feed_audio_capture; capture_tick is metadata/finalize only")
