const assert=require('node:assert/strict');
let p=1000,w=Date.parse('2026-01-01T00:00:00Z'),boot='1'.repeat(32);
global.window=global;global.performance={now:()=>p};Date.now=()=>w;
global.fetch=async()=>({ok:true,json:async()=>({clock_boot_id:boot,monotonic_ms:5000})});
require('../pmw/recording_clock.js');
(async()=>{
 await PMWRecordingClock.refresh();
 const row={clock_boot_id:boot,recording_clock:'approximate_ingest',recording_monotonic_ms:4000};
 assert.match(PMWRecordingClock.format(row),/≈.*01:59:59.*время браузера/);
 assert.equal(PMWRecordingClock.format({}), 'Время записи неизвестно');
 assert.equal(PMWRecordingClock.format({...row,clock_boot_id:'2'.repeat(32)}),'Время записи неизвестно');
 assert.equal(PMWRecordingClock.format({...row,recording_monotonic_ms:10000}),'Время записи неизвестно');
 // Browser wall-clock discontinuity must invalidate cached anchor.
 w+=3600000;
 assert.equal(PMWRecordingClock.format(row),'Время записи неизвестно');
 boot='2'.repeat(32);p+=16000;w+=16000;await PMWRecordingClock.refresh();
 assert.equal(PMWRecordingClock.format(row),'Время записи неизвестно');
 assert.match(PMWRecordingClock.format({...row,clock_boot_id:boot}),/≈/);
 assert.equal(PMWRecordingClock.format({start_utc:'1970-01-01T00:00:00Z'}),'Время записи неизвестно');
 assert.match(PMWRecordingClock.format({start_utc:'2026-01-01T00:00:00Z',clock_synchronized:true}),/02:00:00/);
 console.log('Clock anchor, browser timezone, old/unknown, reset and time jump PASS');
})().catch(e=>{console.error(e);process.exit(1)});
