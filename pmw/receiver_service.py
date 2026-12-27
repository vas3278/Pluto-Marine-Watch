"""Base receiver process: one ingest owner, shared archive and independent HTTP listeners.

Input is a portable PMW1 adapter stream, not yet a physical Pluto DMA driver.
PCM blocks must have aligned per-channel sample indexes and squelch state.
"""
import argparse
import json
import os
import errno
import stat
import sqlite3
import threading
import signal
import uuid
from pathlib import Path
from .http_admission import BoundedHTTPServer
from protocol.framing import read_frame
from time import monotonic_ns
from .ingest_timing import IngestTiming
from .audio_events import AudioEvents
from .live_audio import LiveAudio
from .receiver_log import ReceiverLog, IngestWriter
from .receiver_http import handler
from .plan_builder import STANDARD_CAPACITIES, STANDARD_CHANNELS, build, factory_request
from .rx_only import verify_rx_only
from .route_control import stage, verify_device_capacity
from .dma_adapter import DMAAdapter, records
from .dma_batch import BatchedDMAAdapter, compact_blocks, compact_page_blocks
from .dma_pages import DMAPageReader
from .dma_page_reader_native import NativeDMAReadError, NATIVE_READER_PATH, NativePageStream, open_reader_library

NATIVE_DMA_PATH=Path(__file__).with_name("libpmw_dma_ingest.so")

class ReceiverService:
    def __init__(self,log,plan,device_id="pluto",profile="standard",allow_extended_tuning=True,
                 *,standard_capacity=STANDARD_CHANNELS,native_dma_path=NATIVE_DMA_PATH,
                 native_reader_path=NATIVE_READER_PATH, bench_calibration=None, bench_sql_settings=None, ais_decode=False, fm_squelch=False, fm_sql_library=None):
        self.log=log
        self.capture=None
        self.recovery_ready=False
        self._recovery_candidate=None
        self.native_dma_path=native_dma_path
        self.native_reader_path=native_reader_path
        self._prepared_dma_reader=None
        self._reader_health={"dma_reader_backend":"sync"}
        self._reader_health_ns=None
        self._ingest_timing=None
        self._ingest_timing_enabled=os.environ.get("PMW_INGEST_TIMING","auto")
        self._ingest_timing_health={}
        self.dma_backend=None
        self._archive_writer=None
        self._prepared_writer=None
        self._archive_final={}
        self._prepared_native=None
        self.device_id=device_id
        self.boot_id=uuid.uuid4().hex
        self.config=build(plan,profile,allow_extended_tuning=allow_extended_tuning,standard_capacity=standard_capacity)
        from .bench_squelch import BenchSquelch,ram_settings_path
        if fm_squelch:
            if bench_calibration is not None:raise ValueError("FM SQL does not use a calibration")
            from .fm_squelch import FMSquelch, LIBRARY
            self.bench_gate=FMSquelch(self.config,None,fm_sql_library or LIBRARY)
        else:
            self.bench_gate=BenchSquelch(self.config,bench_calibration,ram_settings_path(bench_sql_settings)) if bench_calibration is not None else None
        self.routes=self.config["routes"]
        from .ais_targets import AISTargetStore
        self.ais_store=AISTargetStore(enabled=False)
        self.ais_decode=bool(ais_decode)
        self.ais=None
        if self.ais_decode and (profile!="standard" or not any(r["kind"]=="digital" and r["frequency_hz"] in (161975000,162025000) for r in self.routes)):
            raise ValueError("AIS requires Standard with at least one configured AIS digital frequency")
        self.live=LiveAudio(capacity=1024)
        self.audio=AudioEvents(log,device_id,self.boot_id,
            {i:c["frequency_hz"] for i,c in enumerate(self.routes) if c["kind"]=="voice"},live=self.live,
            channel_labels={i:c["channel"] for i,c in enumerate(self.routes) if c["kind"]=="voice"},
            plan_id=self.config["plan_id"])
        self.lock=threading.Lock()
        self.blocks=0
        self.iq_samples=0
        self.metrics={}
        self.state="waiting_adapter"
        self.last_error=None
        self.stop_requested=threading.Event()
        self._clear_request=None
        self._clear_authorized=False
        self._route_mask=frozenset()
        self._route_request=None
        self._route_skip=set()
        self._route_revision=0
        self._frequency_ids={r["frequency_hz"]:i for i,r in enumerate(self.routes)}

    def snapshot(self):
        with self.lock:
            writer=self._archive_writer or self._prepared_writer
            # Never acquire the C reader or lifetime lock from HTTP.
            reader_status=self._reader_health
            age=(max(0,(monotonic_ns()-self._reader_health_ns)//1_000_000)
                 if self._reader_health_ns is not None else None)
            return dict(radio=self.state,boot_id=self.boot_id,profile=self.config["profile"],plan_id=self.config["plan_id"],
                        hardware_channels=self.config.get("hardware_channels"),ingest_blocks=self.blocks,last_error=self.last_error,
                        digital_iq_samples=self.iq_samples, digital_decoder="not_connected",dma_backend=self.dma_backend,
                        **(self._archive_status(writer) if writer is not None else self._archive_final),
                        **reader_status,dma_reader_stats_age_ms=age,ingest_timing=self._ingest_timing_health,
                        **self.ais_store.health(),ais_error=self.ais.error if self.ais is not None else None,
                        ais_requested=self.ais_decode,recovery_ready=self.recovery_ready,
                        recovery_reason="native_enobufs" if self.recovery_ready else None,
                        startup_voice=self.audio.startup_status(),processing=self._processing_snapshot(),
                        archive_clear_capable=self._clear_authorized and isinstance(self._archive_writer,IngestWriter) and self.state=="adapter_connected" and self.dma_backend=="native" and reader_status.get("dma_reader_backend")=="native")

    def pressure_snapshot(self):
        """Cheap, bounded web admission view. No AIS/archive or JSON work."""
        with self.lock:
            state=self.state
            reader=self._reader_health
            stamp=self._reader_health_ns
        age=max(0,(monotonic_ns()-stamp)//1_000_000) if stamp is not None else None
        return dict(radio=state,dma_reader_backend=reader.get("dma_reader_backend"),
                    dma_reader_queued=reader.get("dma_reader_queued",0),
                    dma_reader_stats_age_ms=age)

    @staticmethod
    def _archive_status(writer):
        if hasattr(writer,"snapshot"):
            return writer.snapshot()
        return dict(archive_backend="sync",archive_pending_records=len(getattr(writer,"rows",())),
                    archive_pending_bytes=getattr(writer,"pending_bytes",0))

    def squelch_settings(self, change=None):
        if self.bench_gate is None:
            if change is not None:
                raise ValueError("adjustable squelch not enabled")
            return {"enabled":False,"global":3,"voice":{}}
        return self.bench_gate.settings(change)

    def ingest_pcm(self,ch,index,pcm,active):
        if self.bench_gate is None:
            self.audio.ingest(ch,index,pcm,active)
        else:
            self.bench_gate.pcm(ch,index,pcm,active,self.audio.ingest)
        if self._archive_writer is not None:
            self._archive_writer.flush_if_due()
        with self.lock:
            self.blocks+=1

    def ingest_iq(self,ch,frame,i,q):
        # Count only until local digital decoder is connected.
        with self.lock:
            self.iq_samples+=1

    def ingest_iq_count(self,count):
        if self._archive_writer is not None:
            self._archive_writer.flush_if_due()
        with self.lock:
            self.iq_samples+=count

    def ingest_metric(self,ch,frame,power,noise,flags):
        effective=self.bench_gate.metric(ch,frame,power,flags) if self.bench_gate else None
        with self.lock:
            self.metrics[self.routes[ch]["frequency_hz"]]=dict(frame=frame,power_sum=power,noise_sum=noise,rx_active=bool(flags&1),**({"effective_rx_active":effective} if self.bench_gate else {}))

    def metric_snapshot(self):
        # Enrich only on the HTTP read path; no work added to DMA ingest.
        with self.lock:
            metrics={f:dict(m) for f,m in self.metrics.items()}
            connected=self.state=="adapter_connected"
        for m in metrics.values():
            if not connected:m["stale"]=True
        if self.bench_gate is not None:
            from .bench_squelch import OPEN2
            gate=self.bench_gate
            level,overrides=getattr(gate,"_settings",(None,{}))
            for f,ch in gate.voice.items():
                m=metrics.get(f)
                if m is None:continue
                if hasattr(gate,"enrich_metric"):
                    m.update(gate.enrich_metric(ch));continue
                st=gate.states.get(ch)
                m["bench_sql_level"]=overrides.get(ch,level)
                m["calibration_floor_power_sum"]=st[0] if st is not None else None
                if st is None:
                    m["effective_rx_active"]=True
                    m["bench_sql_state"]="uncalibrated_fail_open"
                else:
                    n=m["bench_sql_level"]
                    m["bench_sql_state"]=("manual_open" if n==0 else
                        "threshold_fail_open" if OPEN2[n]*st[0]>=2**59 else "calibrated")
        # Raw FPGA state remains diagnostic truth; the published effective SQL
        # is deliberately closed during the first two seconds of voice PCM.
        for ch,f in self.audio.frequencies.items():
            if f in metrics and self.audio.startup_closed(ch):
                metrics[f]["effective_rx_active"]=False
                metrics[f]["bench_sql_state"]="startup_closed"
        return metrics

    def prepare_ingest(self,input_format,*,archive_command=None,archive_backend="sync",
                       dma_reader="auto", is_dma_device=False):
        """Preload before opening DMA. Sync is the measured faster Pluto path."""
        if archive_backend not in ("sync","process"):
            raise ValueError("unsupported archive backend")
        if dma_reader not in ("auto","native","sync") or (dma_reader=="native" and input_format!="dma_pages"):
            raise ValueError("native reader requires PMD1 DMA pages")
        self.audio.recording_clock_enabled=bool(is_dma_device and input_format=="dma_pages")
        self.audio.startup_mute_samples=2*self.audio.RATE if self.audio.recording_clock_enabled else 0
        # The 24-open-channel load saturates the single core in real hardware.
        # Double *archive* packet length (PCM unchanged); direct live still uses
        # original 10-ms PCM callback and replay keeps the reference packetization.
        self.audio.chunk_samples=3200 if self.audio.recording_clock_enabled else 1600
        if getattr(self.bench_gate,"mode",None)=="fm_auto_v2":
            self.audio.preroll_samples=1600
            self.audio.playback_trim_max_samples=7680
        # Only real bench input suppresses retention while no live stream is connected.
        self.live.set_idle_retention(not (is_dma_device and input_format=="dma_pages"))
        if input_format=="dma_pages" and self._prepared_writer is None:
            self._prepared_native=self._open_native()
            self._prepare_ais(input_format,self._prepared_native)
            if dma_reader=="native" or (dma_reader=="auto" and is_dma_device):
                path=Path(self.native_reader_path) if self.native_reader_path is not None else None
                present=False
                if path is not None:
                    try:
                        path.lstat()
                        present=True
                    except FileNotFoundError:
                        pass
                if not present and dma_reader=="native":
                    raise ValueError("native DMA reader library is missing")
                if present:
                    self._prepared_dma_reader=open_reader_library(path)
            if archive_backend=="process" and os.name=="posix":
                from .archive_process import ArchiveProcess
                self._prepared_writer=ArchiveProcess(self.log,archive_command)
            else:
                self._prepared_writer=self.log.ingest_writer()
                # 24 voice chunks × 6,400 bytes fit in one bounded batch.
                if self.audio.recording_clock_enabled:self._prepared_writer.MAX_BYTES=256*1024

    def _prepare_ais(self,input_format,library):
        if not self.ais_decode:return
        if input_format!="dma_pages" or library is None:
            raise ValueError("experimental AIS requires native validated PMD1 ingest")
        if self.ais is None:
            from .ais_rx_native import NativeAIS
            self.ais=NativeAIS(self.config,self.ais_store)

    def _open_native(self):
        if self.native_dma_path is not None:
            native_path=Path(self.native_dma_path)
            try:
                native_path.lstat()
            except FileNotFoundError:
                return None
            # A present but invalid library is never a fallback.
            from .dma_ingest_native import open_library
            return open_library(native_path)
        return None

    def close_prepared_ingest(self):
        if self.ais is not None:self.ais.close()
        if self._prepared_writer is not None:
            writer,self._prepared_writer=self._prepared_writer,None
            writer.close()

    def _processing_snapshot(self):
        return dict(available=self.state=="adapter_connected" and self.dma_backend=="native"
                    and (self.bench_gate is None or hasattr(self.bench_gate,"reset_route")),
                    disabled_hz=sorted(self.routes[i]["frequency_hz"] for i in self._route_mask),
                    revision=self._route_revision,plan_id=self.config["plan_id"],boot_id=self.boot_id)

    def processing(self,change=None):
        """One bounded page-boundary command; no hardware or disk settings."""
        with self.lock:
            if change is None:return self._processing_snapshot()
            if (not isinstance(change,dict) or set(change)!={"frequency_hz","enabled","plan_id","boot_id"}
                    or type(change["frequency_hz"]) is not int or type(change["enabled"]) is not bool
                    or change["frequency_hz"] not in self._frequency_ids
                    or change["plan_id"]!=self.config["plan_id"] or change["boot_id"]!=self.boot_id):
                raise ValueError("invalid or stale processing request")
            ch=self._frequency_ids[change["frequency_hz"]];enabled=change["enabled"]
            if not self._processing_snapshot()["available"] or self.stop_requested.is_set():
                raise ValueError("route mask requires running native receiver")
            if self._route_request is not None:raise ValueError("route mask command pending")
            if self.ais is not None and not self.ais.can_switch(ch):
                raise ValueError("AIS companion does not support route mask")
            if enabled==(ch not in self._route_mask):return self._processing_snapshot()
            ticket=dict(ch=ch,enabled=enabled,done=threading.Event(),running=False,result=None)
            self._route_request=ticket
        if not ticket["done"].wait(1.5):
            with self.lock:
                if not ticket["running"] and self._route_request is ticket:self._route_request=None
                if isinstance(ticket["result"],Exception):raise ValueError(str(ticket["result"]))
                if ticket["result"] is not None:return ticket["result"]
            raise ValueError("route mask not confirmed; refresh state")
        if isinstance(ticket["result"],Exception):raise ValueError(str(ticket["result"]))
        return ticket["result"]

    def _service_route_mask(self):
        if self._route_request is None:return
        with self.lock:
            t=self._route_request
            if t is None:return
            t["running"]=True
        ch=t["ch"];enabled=t["enabled"];f=self.routes[ch]["frequency_hz"]
        try:
            if self.stop_requested.is_set():raise ValueError("receiver stopping")
            if self.ais is not None:self.ais.set_enabled(ch,enabled)
            if ch in self.audio.states:
                self.audio.reset_route(ch)
                if self.bench_gate is not None:self.bench_gate.reset_route(ch)
                # The C parser can retain <640 PCM samples, some acquired
                # while disabled. Drop the first callback after re-enable.
                if enabled:self._route_skip.add(ch)
                else:self._route_skip.discard(ch)
                self.live.discard_selected(f)
            elif not enabled and self.capture is not None:
                self.capture.stop_route(ch)
            with self.lock:
                self._route_mask=(self._route_mask-{ch}) if enabled else (self._route_mask|{ch})
                self.metrics.pop(f,None);self._route_revision+=1
                t["result"]=self._processing_snapshot()
        except BaseException as exc:
            with self.lock:t["result"]=exc
            # A partial control action is not silently continued.
            raise
        finally:
            with self.lock:self._route_request=None;t["done"].set()

    def request_archive_clear(self):
        """HTTP worker queues exactly one request; ingest owns the DB/PCM cut."""
        ticket={"state":"pending","done":threading.Event(),"result":None}
        with self.lock:
            if (not self._clear_authorized or self.state!="adapter_connected" or
                not isinstance(self._archive_writer,IngestWriter) or self.dma_backend!="native"):
                return dict(state="refused",reason="live archive clear requires native sync receiver")
            if self._clear_request is not None:
                return dict(state="refused",reason="archive clear already pending")
            self._clear_request=ticket
        if not ticket["done"].wait(1.5):
            with self.lock:
                if ticket["state"]=="pending":
                    self._clear_request=None
                    return dict(state="refused",reason="ingest did not reach a safe page boundary")
                if ticket["result"] is not None:return ticket["result"]
            return dict(state="unknown",reason="archive clear already started; check archive identity")
        return ticket["result"]

    def _service_archive_clear(self,writer):
        # Called at a complete native page boundary. Unlocked hint avoids a
        # lock on normal pages. Refuse rather than clear under queue pressure.
        if self._clear_request is None:return
        with self.lock:
            ticket=self._clear_request
            if ticket is None:return
            ticket["state"]="running"
            age=(monotonic_ns()-self._reader_health_ns)//1_000_000 if self._reader_health_ns is not None else None
            safe=(isinstance(writer,IngestWriter) and age is not None and age<250
                  and self._reader_health.get("dma_reader_queued",512)<=32 and not self.stop_requested.is_set())
        try:
            if not safe:
                result=dict(state="refused",reason="DMA pressure or stale status; retry when queue is low")
            else:
                result=writer.clear_live()
                # No old pending PCM or event ID can cross the generation boundary.
                self.audio.clear_archive_state()
        except (sqlite3.Error,OSError,TimeoutError,ValueError) as exc:
            result=dict(state="refused",reason=str(exc))
        with self.lock:
            ticket["result"]=result;ticket["done"].set();self._clear_request=None

    def _consume_native_pages(self, consume_native, library, stream, writer):
        live=[]
        metrics={}
        pcm_count=iq_count=0
        frequencies=tuple(c["frequency_hz"] for c in self.routes)
        timings=self._ingest_timing
        # Only the native reader has a bounded poll hook. Preserve the old
        # flush-before-blocking behavior for synchronous/other inputs and
        # keep pumping an experimental ArchiveProcess once per page.
        batched=isinstance(stream,NativePageStream) and isinstance(writer,IngestWriter)
        if batched:
            stream.before_wait=writer.wait_timeout_ms
        commit=writer.flush_if_due if batched else writer.flush

        def timed_pages():
            pages=iter(DMAPageReader(stream).payloads())
            while True:
                timings.begin_page()
                started=timings.start_stage()
                try:
                    page=next(pages)
                except StopIteration:
                    return
                finally:
                    timings.finish_stage("wait_and_validate",started)
                yield page

        def publish(freq,pcm,active):
            live.append((freq,pcm,active))

        # Bind the PCM callback once per epoch, not once per voice block.
        def emit_audio(ch,index,payload,active,*,archive_active=None,playback_trim_tail_samples=0):
            self.audio.ingest(ch,index,payload,active,publish_live=publish,archive_active=archive_active,playback_trim_tail_samples=playback_trim_tail_samples)

        gate=self.bench_gate
        # Callback transport only: FM classifier still evaluates every 160
        # samples. Reduces Python/C transitions 4x on stable RF, while
        # preserving validity across each 10-ms metric and gate edges.
        pcm_batch_samples=640 if getattr(gate,"mode",None)=="fm_auto_v2" and gate.archive_policy is None else 160
        if getattr(gate,"mode",None)=="fm_auto_v2":gate.native_batch_samples=pcm_batch_samples
        def pcm(ch,index,payload,active):
            nonlocal pcm_count
            if ch in self._route_mask:return
            if ch in self._route_skip:
                self._route_skip.discard(ch);return
            if gate is None:
                emit_audio(ch,index,payload,active)
            else:
                gate.pcm(ch,index,payload,active,emit_audio)
            pcm_count+=1

        def iq(count):
            nonlocal iq_count
            iq_count+=count

        def metric(ch,frame,power,noise,flags):
            if ch in self._route_mask:return
            effective=self.bench_gate.metric(ch,frame,power,flags) if self.bench_gate else None
            metrics[frequencies[ch]]=dict(frame=frame,power_sum=power,noise_sum=noise,rx_active=bool(flags&1),
                                        **({"effective_rx_active":effective} if self.bench_gate else {}))

        def publish_page():
            nonlocal pcm_count,iq_count
            if live:
                self.live.publish_many(live)
                live.clear()
            if pcm_count or iq_count or metrics:
                with self.lock:
                    self.blocks+=pcm_count
                    self.iq_samples+=iq_count
                    self.metrics.update(metrics)
                pcm_count=iq_count=0
                metrics.clear()

        def page_done():
            started=timings.start_stage()
            try:
                publish_page()
            finally:
                timings.finish_stage("live_and_metric_publish",started)
            started=timings.start_stage()
            try:
                commit()
            finally:
                timings.finish_stage("archive_flush_overhead",started)
            timings.pages+=1
            self._service_archive_clear(writer)
            self._service_route_mask()

        def page_done_fast():
            publish_page()
            commit()
            self._service_archive_clear(writer)
            self._service_route_mask()

        pages=timed_pages() if timings is not None else DMAPageReader(stream).payloads()
        callback=page_done if timings is not None else page_done_fast
        try:
            return consume_native(library,pages,self.config,pcm,iq,metric,
                                  chunk_samples=pcm_batch_samples,stop_requested=self.stop_requested.is_set,on_page_end=callback,capture=self.capture,ais=self.ais,timing=timings)
        finally:
            # Close/error may still expose the valid prefix of the last page.
            if batched:stream.before_wait=None
            publish_page()

    def _publish_dma_reader(self, status):
        timing=self._ingest_timing
        if timing is not None:
            timing.native_fault(status)
            sampled=timing.reader_update(status)
        with self.lock:
            self._reader_health=status
            self._reader_health_ns=monotonic_ns()
            if timing is not None and (sampled or timing.fault is not None):
                self._ingest_timing_health=timing.snapshot()

    def consume(self,stream,input_format="pmw1"):
        if self.ais_decode and input_format!="dma_pages":
            raise ValueError("experimental AIS requires validated PMD1 pages")
        with self.lock:
            self.state="adapter_connected"
        failed=False
        native_overflow=None
        writer=None
        if input_format=="dma_pages":
            writer,self._prepared_writer=self._prepared_writer,None
            if writer is None:
                writer=self.log.ingest_writer()
        self._archive_writer=writer
        if writer is not None:
            self.audio.log=writer
        reader,reader_lib=None,self._prepared_dma_reader
        self._prepared_dma_reader=None
        try:
            if input_format=="dma_pages":
                native_library,self._prepared_native=self._prepared_native,None
                if native_library is None and not hasattr(writer,"snapshot"):
                    native_library=self._open_native()
                self._prepare_ais(input_format,native_library)
                if native_library is not None:
                    self._ingest_timing=IngestTiming() if (self._ingest_timing_enabled=="1" or (self._ingest_timing_enabled=="auto" and reader_lib is not None)) else None
                    if hasattr(writer,"telemetry"):
                        writer.telemetry=self._ingest_timing.sqlite if self._ingest_timing is not None else None
                    with self.lock:
                        self.dma_backend="native"
                        self._ingest_timing_health={}
                if reader_lib is not None:
                    reader=NativePageStream(reader_lib,stream,self.stop_requested.is_set,self._publish_dma_reader)
                if self.capture is not None and native_library is None:
                    self.capture.abort("native capture library unavailable")
                    self.capture=None
                if native_library is not None:
                    from .dma_ingest_native import consume_native
                    failed=not self._consume_native_pages(consume_native,native_library,reader if reader is not None else stream,writer)
                    return
            if input_format in ("dma_compact","dma_pages"):
                with self.lock:
                    self.dma_backend="python"
                adapter=BatchedDMAAdapter(self.config,self.ingest_pcm,self.ingest_iq_count,self.ingest_metric)
                source=(compact_page_blocks(DMAPageReader(reader if reader is not None else stream).payloads(), writer.flush)
                        if input_format=="dma_pages" else compact_blocks(stream))
                try:
                    for record in source:
                        if self.stop_requested.is_set():
                            failed=True
                            return
                        adapter.accept_block(record)
                        if adapter.iq_count>=1024:
                            adapter.flush_iq()
                    if self.stop_requested.is_set():
                        failed=True
                        return
                    adapter.finish()
                finally:
                    adapter.flush_iq()
                return
            if input_format=="dma32":
                adapter=DMAAdapter(self.config,self.ingest_pcm,self.ingest_iq,self.ingest_metric)
                for record in records(stream):
                    if self.stop_requested.is_set():
                        failed=True
                        return
                    adapter.accept(record)
                adapter.finish()
                return
            if input_format!="pmw1":
                raise ValueError("unsupported input format")
            while not self.stop_requested.is_set():
                rec=read_frame(stream)
                if rec is None:
                    break
                h,p=rec
                if h.get("type")!="PCM_BLOCK":
                    raise ValueError("unsupported adapter record")
                ch=h.get("channel_id")
                if type(ch) is not int or ch not in self.audio.states:
                    raise ValueError("invalid voice route")
                if h.get("sample_rate_hz")!=16000 or len(p)>32000:
                    raise ValueError("invalid PCM format")
                self.ingest_pcm(ch,h["sample_index"],p,h["active"])
        except Exception as exc:
            failed=True
            if self._ingest_timing is not None:self._ingest_timing.freeze_fault(exc)
            if isinstance(exc,NativeDMAReadError) and exc.errno==errno.ENOBUFS:
                native_overflow=exc.pages
            with self.lock:
                self.last_error=str(exc)
                self.state="adapter_error"
                self.metrics.clear()
            raise
        finally:
            final_start=self._ingest_timing.start_stage(force=True) if self._ingest_timing is not None else None
            try:
                try:
                    if reader_lib is not None:
                        # Stop producer/dup then close the originating file
                        # before archiving the final GAP/END on the host.
                        try:
                            if reader is not None:
                                reader.close()
                        finally:
                            stream.close()
                except Exception:
                    failed=True
                    raise
                finally:
                    try:
                        self.audio.close(fault=failed or self.stop_requested.is_set())
                    finally:
                        if writer is not None:
                            try:
                                writer.close()
                            finally:
                                self.audio.log=self.log
                                self._archive_final=self._archive_status(writer)
                                self._archive_writer=None
            except Exception as exc:
                with self.lock:
                    self.last_error=str(exc)
                    self.state="adapter_error"
                    self.metrics.clear()
                raise
            finally:
                if self._ingest_timing is not None:
                    self._ingest_timing.finish_stage("finalize",final_start)
                    with self.lock:
                        self._ingest_timing_health=self._ingest_timing.snapshot()
                    self._ingest_timing=None
            with self.lock:
                # Any exception from reader.close(), stream.close(), audio GAP,
                # archive close or writer failure skips this eligibility point.
                h=self._reader_health
                if (native_overflow is not None and reader is not None and reader.handle is None
                        and stream.closed and writer is not None and not getattr(writer,"failed",True)
                        and self.dma_backend=="native" and h.get("dma_reader_sticky_errno")==errno.ENOBUFS
                        and h.get("dma_reader_queued")==0
                        and h.get("dma_reader_pages_read")==h.get("dma_reader_pages_delivered")==native_overflow
                        and not self.stop_requested.is_set()):
                    self._recovery_candidate=native_overflow
                if self.state!="adapter_error":
                    self.state="stopped" if self.stop_requested.is_set() else "adapter_eof"
                for metric in self.metrics.values():
                    metric["rx_active"]=False
                    metric["stale"]=True

    def confirm_recovery_ready(self,bench):
        """Called only after the outer stream context and all cleanup return."""
        if not bench or self._recovery_candidate is None or self.stop_requested.is_set():return
        if self.capture is not None:
            from .iq_capture import read_status,TERMINAL
            try:
                cap=read_status()
                if not self.capture.terminal or not cap or cap.get("state") not in TERMINAL:return
            except (OSError,ValueError,TypeError):return
        with self.lock:
            self.recovery_ready=True


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",required=True)
    p.add_argument("--ais-decode",action="store_true",help="Opt-in experimental native AIS RX from validated PMD1 pages")
    p.add_argument("--bench-quiet-calibration",type=Path,help="legacy offline replay only")
    p.add_argument("--fm-squelch",action="store_true",help="continuous FM noise SQL without calibration")
    p.add_argument("--bench-sql-settings",type=Path)
    p.add_argument("--quota-bytes",type=int,required=True)
    p.add_argument("--physical-limit",type=int)
    p.add_argument("--reserve-bytes",type=int,default=0)
    p.add_argument("--input",required=True,help="Adapter file or named pipe")
    p.add_argument("--input-format",choices=("pmw1","dma32","dma_compact","dma_pages"),default="pmw1")
    p.add_argument("--dma-reader",choices=("auto","sync","native"),default="auto",
                   help="native background full-page reader for PMD1; auto selects it for Pluto only")
    p.add_argument("--archive-worker",choices=("sync","process"),default="sync",
                   help="Pluto-tested default: synchronous batched SQLite; process is experimental")
    p.add_argument("--device-id",default="pluto")
    p.add_argument("--profile",choices=("standard","compact"),default="standard")
    p.add_argument("--standard-capacity",type=int,choices=STANDARD_CAPACITIES,default=STANDARD_CHANNELS)
    p.add_argument("--port",type=int,default=8090)
    p.add_argument("--nmea",help="Optional read-only tcp://host:port or udp://bind-address:port navigation input; disabled by default")
    p.add_argument("--ui-bind",default="127.0.0.1",help="Explicit trusted USB/LAN interface address; no authentication yet")
    p.add_argument("--machine-port",type=int,default=8091)
    p.add_argument("--plan",type=Path,help="Explicit plan request; restart required")
    p.add_argument("--allow-extended-tuning",action="store_true")
    p.add_argument("--rx-only-board",action="store_true",help="Require RX-only board DT and verified AD9361 sampling rate/LO")
    p.add_argument("--bench-route-control",type=Path,help="Explicit routes sysfs file for the epoch-controlled DMA bench driver")
    p.add_argument("--confirm-bench-rf-configured",action="store_true",
                   help="Confirm external RF setup matches the plan LO; this service does not retune")
    args=p.parse_args()
    if args.ais_decode and (args.profile!="standard" or args.input_format!="dma_pages" or not (args.bench_quiet_calibration or args.fm_squelch)):
        p.error("--ais-decode requires adjustable SQL and Standard DMA pages")
    if args.bench_sql_settings and not (args.bench_quiet_calibration or args.fm_squelch):
        p.error("SQL settings require adjustable SQL")
    if args.fm_squelch and (args.bench_quiet_calibration or args.profile!="standard" or args.input_format!="dma_pages"):
        p.error("FM SQL requires Standard DMA pages, without calibration")
    if args.bench_quiet_calibration and (args.profile!="standard" or args.input_format not in ("dma_pages","dma_compact")):
        p.error("bench quiet calibration requires Standard PMW2")
    if args.profile!="standard" and args.standard_capacity!=STANDARD_CHANNELS:
        p.error("--standard-capacity 30 requires Standard")
    if args.bench_route_control and (args.profile!="standard" or args.input_format!="dma_pages"
                                    or not args.confirm_bench_rf_configured):
        p.error("bench route programming requires Standard, dma_pages and explicit RF setup confirmation")
    if args.rx_only_board and not args.bench_route_control:
        p.error("--rx-only-board requires explicit bench route programming")
    if args.confirm_bench_rf_configured and not args.bench_route_control:
        p.error("RF setup confirmation is only used with --bench-route-control")
    # Do not open a navigation socket unless an operator explicitly supplied an endpoint.
    nav_receiver=None
    if args.nmea:
        from .nmea import Receiver as NavigationReceiver
        try:nav_receiver=NavigationReceiver(args.nmea)
        except (ValueError,TypeError) as exc:p.error(str(exc))
    nav_provider=nav_receiver.navigation_fix if nav_receiver is not None else None
    plan=json.loads(args.plan.read_text(encoding="utf-8")) if args.plan else factory_request(args.profile,standard_capacity=args.standard_capacity)
    log=ReceiverLog(args.db,args.quota_bytes,args.physical_limit,args.reserve_bytes)
    service=ReceiverService(log,plan,args.device_id,args.profile,allow_extended_tuning=args.plan is None or args.allow_extended_tuning,
                            standard_capacity=args.standard_capacity,
                            bench_calibration=(json.loads(args.bench_quiet_calibration.read_text())
                                               if args.bench_quiet_calibration else None),bench_sql_settings=args.bench_sql_settings,ais_decode=args.ais_decode,fm_squelch=args.fm_squelch)
    capture_seconds=os.environ.get("PMW_AIS_CAPTURE_SECONDS")
    if capture_seconds is not None:
        from .iq_capture import CaptureTap
        if (not capture_seconds.isascii() or not capture_seconds.isdecimal() or len(capture_seconds)>3 or
                not 10<=int(capture_seconds)<=300 or not args.bench_route_control or args.input_format!="dma_pages"):
            p.error("AIS capture requires prepared Standard bench DMA")
        service.capture=CaptureTap(int(capture_seconds))
    log.start_bounds_monitor(service.stop_requested)

    def ingest():
        try:
            device=os.stat(args.input) if args.input_format=="dma_pages" else None
            service.prepare_ingest(args.input_format,archive_backend=args.archive_worker,
                dma_reader=args.dma_reader,
                is_dma_device=bool(device and args.bench_route_control and stat.S_ISCHR(device.st_mode)))
            if args.input_format=="dma_pages" and args.profile=="standard":
                if stat.S_ISCHR(device.st_mode) and not args.bench_route_control:
                    raise ValueError("direct Standard DMA needs explicit bench route staging")
                if args.bench_route_control:
                    if not stat.S_ISCHR(device.st_mode):
                        raise ValueError("bench route staging requires a DMA character device")
                    control=Path(f"/sys/dev/char/{os.major(device.st_rdev)}:{os.minor(device.st_rdev)}/routes")
                    if not args.bench_route_control.samefile(control):
                        raise ValueError("route control does not belong to the selected DMA device")
                    verify_rx_only(service.config,required=args.rx_only_board)
                    verify_device_capacity(control,service.config["hardware_channels"])
                    stage(control,service.config)
            # Character-device reads are already whole verified PMD1 pages.
            # Do not let Python buffer/read ahead across DMA slot returns.
            buffering=0 if args.input_format=="dma_pages" else -1
            with open(args.input,"rb",buffering=buffering) as stream:
                service.consume(stream,args.input_format)
        except Exception as exc:
            with service.lock:
                service.last_error=str(exc)
                service.state="adapter_error"
        finally:
            if service.capture is not None and not service.capture.terminal:
                service.capture.abort("receiver stopped before capture completion")
            try:
                service.close_prepared_ingest()
                service.confirm_recovery_ready(bool(args.bench_route_control and args.rx_only_board))
            except OSError as exc:
                with service.lock:
                    service.last_error=str(exc)
                    service.state="adapter_error"
    def machine_status():
        status=service.snapshot()
        status["digital_routes"]=[dict(route_id=i,frequency_hz=r["frequency_hz"],
                                       label=r.get("channel",""),mode=r["mode"],processing_enabled=i not in service._route_mask)
                                  for i,r in enumerate(service.routes) if r["kind"]=="digital"]
        status["digital_sample_rate_hz"]=service.config["sample_rate_hz"]//service.config["hop"]
        status["squelch"]=(service.bench_gate.health_summary() if service.bench_gate else
                            dict(enabled=False,global_level=3,calibrated=0,qualified=0,fail_open=0,overrides=0))
        for key,server in (("http_ui",ui),("http_machine",machine)):
            diagnostics=getattr(server,"diagnostics",None)
            if diagnostics is not None:
                status[key]=diagnostics()
        monitor_snapshot=getattr(ui.RequestHandlerClass,"monitor_snapshot",None)
        if monitor_snapshot is not None:status["live_transport"]=monitor_snapshot()
        return status

    archive_clear_token=None
    if args.bench_route_control and args.rx_only_board and args.archive_worker=="sync":
        from .archive_control import create_authority
        try:archive_clear_token=create_authority()
        except OSError:pass # fail closed: stopped-only clear still available
        service._clear_authorized=archive_clear_token is not None

    with BoundedHTTPServer((args.ui_bind,args.port),handler(log,args.device_id,receiver_config=service.config,live=service.live,continuous_live=True,status_provider=service.snapshot,metric_provider=service.metric_snapshot,squelch_provider=service.squelch_settings,ais_provider=service.ais_store,receiver_priority=bool(args.bench_route_control),pressure_provider=service.pressure_snapshot,navigation_provider=nav_provider,processing_provider=service.processing),quiet_requests=bool(args.bench_route_control)) as ui, BoundedHTTPServer(("127.0.0.1",args.machine_port),handler(log,args.device_id,machine_only=True,status_provider=machine_status,receiver_priority=bool(args.bench_route_control),pressure_provider=service.pressure_snapshot,navigation_provider=nav_provider,internal_clear=(archive_clear_token,service.boot_id,service.request_archive_clear) if archive_clear_token else None),max_workers=4,quiet_requests=bool(args.bench_route_control)) as machine:
        nav_worker=None
        if nav_receiver is not None:
            nav_worker=threading.Thread(target=nav_receiver.run,daemon=True,name="pmw-nmea-readonly")
            nav_worker.start()
        worker=threading.Thread(target=machine.serve_forever,daemon=True)
        worker.start()
        ingestion=threading.Thread(target=ingest,daemon=True)
        ingestion.start()
        def stop_signal(signum,frame):
            raise KeyboardInterrupt
        signal.signal(signal.SIGTERM,stop_signal)
        try:
            ui.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            service.stop_requested.set()
            if nav_receiver is not None:nav_receiver.stop.set()
            if nav_worker is not None:nav_worker.join(timeout=3)
            ingestion.join(timeout=11 if args.input_format=="dma_pages" else 3)
            if ingestion.is_alive():
                print('PMW: adapter blocked; incomplete recording remains unplayable',flush=True)
            machine.shutdown()
            worker.join()

if __name__=="__main__":
    main()
