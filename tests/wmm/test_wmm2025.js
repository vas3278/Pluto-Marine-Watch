const assert=require('node:assert/strict'),fs=require('fs');
const w=require('../../pmw/wmm2025.js'),path=require('path');
const lines=fs.readFileSync(path.join(__dirname,'WMM2025COF/WMM2025_TestValues.txt'),'utf8').trim().split(/\r?\n/).filter(x=>!x.startsWith('#'));
let maxField=0,maxD=0,maxI=0,n=0,blackout=0;
const ang=(a,b)=>Math.abs(((a-b+540)%360)-180);
for(const line of lines){
 const [year,alt,lat,lon,D,I,H,X,Y,Z,F]=line.trim().split(/\s+/).map(Number);
 const f=w.field(lat,lon,year,alt);
 assert(f, line);
 for(const [key,expected] of Object.entries({H,X,Y,Z,F})){
  const e=Math.abs(f[key]-expected);maxField=Math.max(maxField,e);assert(e<0.1,key+' '+line+' got '+f[key]);
 }
 maxD=Math.max(maxD,ang(f.D,D));maxI=Math.max(maxI,ang(f.I,I));
 assert(ang(f.D,D)<=0.0051);assert(ang(f.I,I)<=0.0051);
 if(H<2000)blackout++;
 n++;
}
const date='2026-07-01';
const hel=w.declination(60.17,24.94,date),ny=w.declination(40.71,-74.00,date);
assert(hel>0&&ny<0);
assert.equal(w.declination(60.17,24.94+360,date),hel);
assert.equal(w.declination(89,-121,'2025-01-01'),null);
for(const bad of [null,undefined,'bad','2025-02-29','2024-12-31','2030-01-01',new Date(NaN),2025])assert.equal(w.declination(0,0,bad),null);
for(const bad of [NaN,Infinity,-91,91,'60',null])assert.equal(w.declination(bad,0,date),null);
assert.equal(w.declination(0,NaN,date),null);
assert(Number.isFinite(w.field(90,180,2025).D));
assert(Number.isFinite(w.field(-90,-180,2025).D));
assert(w.declination(0,0,'2029-12-31')!==null);
assert.equal(w.decimalYear('2028-07-02'),2028.5);
console.log({officialRows:n,blackout,maxField_nT:maxField,maxDeclination_deg:maxD,maxInclination_deg:maxI,Helsinki:hel,NewYork:ny});
