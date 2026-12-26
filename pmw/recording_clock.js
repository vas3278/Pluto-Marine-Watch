/* Local display of boot-scoped UTC anchor, otherwise browser estimate. */
(() => {
 let anchor=null,pending=null;
 const validBoot=x=>typeof x==='string'&&/^[0-9a-f]{32}$/.test(x);
 const local=ms=>new Date(ms).toLocaleString('ru-RU',{year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',timeZoneName:'short'});
 async function refresh(){
  const p=performance.now(),w=Date.now();
  if(anchor&&p-anchor.perf<15000&&Math.abs(w-anchor.wall-(p-anchor.perf))<1000)return;
  if(pending)return pending;
  pending=(async()=>{
   try{
    const r=await fetch('/api/v1/recording-clock',{cache:'no-store',signal:AbortSignal.timeout(2000)});
    if(!r.ok)throw Error();
    const x=await r.json(),end=performance.now(),now=Date.now(),dt=end-p;
    if(!x||!validBoot(x.clock_boot_id)||!Number.isSafeInteger(x.monotonic_ms)||x.monotonic_ms<0||dt>2000||Math.abs(now-w-dt)>500)throw Error();
    const a=x.utc_anchor;
    const valid=a&&a.clock_boot_id===x.clock_boot_id&&Number.isSafeInteger(a.utc_ms)&&a.utc_ms>=Date.UTC(2000,0,1)&&a.utc_ms<Date.UTC(2100,0,1)&&Number.isSafeInteger(a.monotonic_ms)&&a.monotonic_ms>=0&&a.monotonic_ms<=x.monotonic_ms&&['ais','nmea'].includes(a.source)&&Number.isSafeInteger(a.count)&&a.count>=1;
    anchor={boot:x.clock_boot_id,mono:x.monotonic_ms,wall:w+dt/2,perf:p+dt/2,external:valid?a:null};
   }catch{anchor=null}
   finally{pending=null}
  })();
  return pending;
 }
 function format(row){
  // Explicit UTC with a timezone is retained for protocol history; untrusted
  // UTC retains its original value and is visibly marked if present.
  if(typeof row.start_utc==='string'&&/T.*(?:Z|[+-]\d\d:\d\d)$/.test(row.start_utc)){
   const t=Date.parse(row.start_utc);
   if(Number.isFinite(t)&&t>=Date.UTC(2000,0,1))
    return local(t)+(row.clock_synchronized===true?'':' (UTC не подтверждено)');
  }
  if(anchor&&row.recording_clock==='approximate_ingest'&&row.clock_boot_id===anchor.boot&&
    Number.isSafeInteger(row.recording_monotonic_ms)&&row.recording_monotonic_ms>=0&&
    row.recording_monotonic_ms<=anchor.mono+Math.max(0,performance.now()-anchor.perf)+2000&&
    (anchor.external||Math.abs(Date.now()-anchor.wall-(performance.now()-anchor.perf))<1000)){
   const a=anchor.external;
   if(a){
    const t=a.utc_ms+row.recording_monotonic_ms-a.monotonic_ms;
    if(t>=Date.UTC(2000,0,1)&&t<Date.UTC(2100,0,1))return '≈ '+local(t)+' ('+(a.source==='nmea'?'GPS/NMEA':a.count===1?'AIS предварительно':'AIS уточнено')+')';
   }
   const t=anchor.wall+row.recording_monotonic_ms-anchor.mono;
   if(t>=Date.UTC(2000,0,1))return '≈ '+local(t)+' (время браузера)';
  }
  return 'Время записи неизвестно';
 }
 window.PMWRecordingClock={refresh,format};
})();
