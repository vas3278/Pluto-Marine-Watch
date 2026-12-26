/* NOAA/NCEI WMM2025 degree/order 12, epoch 2025.0 (valid through 2029).
 * Numerical coefficients from official WMM.COF, SHA256
 * dfa8597825af4e0b87ff4198a5b4fb661b3c49f4cd090cd0164e0259b075582f.
 * https://www.ncei.noaa.gov/products/world-magnetic-model
 * doi:10.25921/aqfd-sd83. Independent scalar implementation of standard
 * Schmidt semi-normalized spherical harmonics and WGS84 conversion.
 * Declination positive east; sea-level approximation h=0 WGS84 ellipsoid.
 * Not a certified compass/navigation source. H<2000 nT => null.
 */ 
(() => {
 'use strict';
 const C=[
  [1,0,-29351.8,0.0,12.0,0.0],
  [1,1,-1410.8,4545.4,9.7,-21.5],
  [2,0,-2556.6,0.0,-11.6,0.0],
  [2,1,2951.1,-3133.6,-5.2,-27.7],
  [2,2,1649.3,-815.1,-8.0,-12.1],
  [3,0,1361.0,0.0,-1.3,0.0],
  [3,1,-2404.1,-56.6,-4.2,4.0],
  [3,2,1243.8,237.5,0.4,-0.3],
  [3,3,453.6,-549.5,-15.6,-4.1],
  [4,0,895.0,0.0,-1.6,0.0],
  [4,1,799.5,278.6,-2.4,-1.1],
  [4,2,55.7,-133.9,-6.0,4.1],
  [4,3,-281.1,212.0,5.6,1.6],
  [4,4,12.1,-375.6,-7.0,-4.4],
  [5,0,-233.2,0.0,0.6,0.0],
  [5,1,368.9,45.4,1.4,-0.5],
  [5,2,187.2,220.2,0.0,2.2],
  [5,3,-138.7,-122.9,0.6,0.4],
  [5,4,-142.0,43.0,2.2,1.7],
  [5,5,20.9,106.1,0.9,1.9],
  [6,0,64.4,0.0,-0.2,0.0],
  [6,1,63.8,-18.4,-0.4,0.3],
  [6,2,76.9,16.8,0.9,-1.6],
  [6,3,-115.7,48.8,1.2,-0.4],
  [6,4,-40.9,-59.8,-0.9,0.9],
  [6,5,14.9,10.9,0.3,0.7],
  [6,6,-60.7,72.7,0.9,0.9],
  [7,0,79.5,0.0,-0.0,0.0],
  [7,1,-77.0,-48.9,-0.1,0.6],
  [7,2,-8.8,-14.4,-0.1,0.5],
  [7,3,59.3,-1.0,0.5,-0.8],
  [7,4,15.8,23.4,-0.1,0.0],
  [7,5,2.5,-7.4,-0.8,-1.0],
  [7,6,-11.1,-25.1,-0.8,0.6],
  [7,7,14.2,-2.3,0.8,-0.2],
  [8,0,23.2,0.0,-0.1,0.0],
  [8,1,10.8,7.1,0.2,-0.2],
  [8,2,-17.5,-12.6,0.0,0.5],
  [8,3,2.0,11.4,0.5,-0.4],
  [8,4,-21.7,-9.7,-0.1,0.4],
  [8,5,16.9,12.7,0.3,-0.5],
  [8,6,15.0,0.7,0.2,-0.6],
  [8,7,-16.8,-5.2,-0.0,0.3],
  [8,8,0.9,3.9,0.2,0.2],
  [9,0,4.6,0.0,-0.0,0.0],
  [9,1,7.8,-24.8,-0.1,-0.3],
  [9,2,3.0,12.2,0.1,0.3],
  [9,3,-0.2,8.3,0.3,-0.3],
  [9,4,-2.5,-3.3,-0.3,0.3],
  [9,5,-13.1,-5.2,0.0,0.2],
  [9,6,2.4,7.2,0.3,-0.1],
  [9,7,8.6,-0.6,-0.1,-0.2],
  [9,8,-8.7,0.8,0.1,0.4],
  [9,9,-12.9,10.0,-0.1,0.1],
  [10,0,-1.3,0.0,0.1,0.0],
  [10,1,-6.4,3.3,0.0,0.0],
  [10,2,0.2,0.0,0.1,-0.0],
  [10,3,2.0,2.4,0.1,-0.2],
  [10,4,-1.0,5.3,-0.0,0.1],
  [10,5,-0.6,-9.1,-0.3,-0.1],
  [10,6,-0.9,0.4,0.0,0.1],
  [10,7,1.5,-4.2,-0.1,0.0],
  [10,8,0.9,-3.8,-0.1,-0.1],
  [10,9,-2.7,0.9,-0.0,0.2],
  [10,10,-3.9,-9.1,-0.0,-0.0],
  [11,0,2.9,0.0,0.0,0.0],
  [11,1,-1.5,0.0,-0.0,-0.0],
  [11,2,-2.5,2.9,0.0,0.1],
  [11,3,2.4,-0.6,0.0,-0.0],
  [11,4,-0.6,0.2,0.0,0.1],
  [11,5,-0.1,0.5,-0.1,-0.0],
  [11,6,-0.6,-0.3,0.0,-0.0],
  [11,7,-0.1,-1.2,-0.0,0.1],
  [11,8,1.1,-1.7,-0.1,-0.0],
  [11,9,-1.0,-2.9,-0.1,0.0],
  [11,10,-0.2,-1.8,-0.1,0.0],
  [11,11,2.6,-2.3,-0.1,0.0],
  [12,0,-2.0,0.0,0.0,0.0],
  [12,1,-0.2,-1.3,0.0,-0.0],
  [12,2,0.3,0.7,-0.0,0.0],
  [12,3,1.2,1.0,-0.0,-0.1],
  [12,4,-1.3,-1.4,-0.0,0.1],
  [12,5,0.6,-0.0,-0.0,-0.0],
  [12,6,0.6,0.6,0.1,-0.0],
  [12,7,0.5,-0.1,-0.0,-0.0],
  [12,8,-0.1,0.8,0.0,0.0],
  [12,9,-0.4,0.1,0.0,-0.0],
  [12,10,-0.2,-1.0,-0.1,-0.0],
  [12,11,-1.3,0.1,-0.0,0.0],
  [12,12,-0.7,0.2,-0.1,-0.1],
 ];
 const DEG=Math.PI/180,N=12,A=6378.137,B=6356.752314245179,REF=6371.2;
 const norm=Array.from({length:N+1},(_,n)=>Array.from({length:n+1},(_,m)=>{
  let v=m?2:1;
  for(let k=n-m+1;k<=n+m;k++)v/=k;
  return Math.sqrt(v);
 }));
 function decimalYear(date){
  if(typeof date==='string'){
   // Only explicit ISO calendar dates or timezone-bearing timestamps.
   const match=/^(\d{4})-(\d{2})-(\d{2})(?:T.*(?:Z|[+-]\d{2}:\d{2}))?$/.exec(date);
   if(!match)return null;
   const check=new Date(Date.UTC(+match[1],+match[2]-1,+match[3]));
   if(check.getUTCFullYear()!==+match[1]||check.getUTCMonth()!==+match[2]-1||check.getUTCDate()!==+match[3])return null;
   date=new Date(date);
  }
  if(!(date instanceof Date)||!Number.isFinite(date.getTime()))return null;
  const y=date.getUTCFullYear();
  if(y<2025||y>=2030)return null;
  return y+(date.getTime()-Date.UTC(y,0,1))/(Date.UTC(y+1,0,1)-Date.UTC(y,0,1));
 }
 function field(lat,lon,year,alt=0){
  if(![lat,lon,year,alt].every(Number.isFinite)||Math.abs(lat)>90||
     year<2025||year>=2030||alt< -1||alt>850)return null;
  // Avoid the removable singularity P_n^m/sin(theta) at exact geographic
  // poles. Use the meridian-specific limiting field at 1e-8 degrees.
  const phi=Math.max(-90+1e-8,Math.min(90-1e-8,lat))*DEG;
  const lambda=(((lon%360)+540)%360-180)*DEG;
  // WGS84 geodetic -> geocentric cylindrical coordinates, km.
  const sp=Math.sin(phi),cp=Math.cos(phi);
  const e2=1-B*B/(A*A),rn=A/Math.sqrt(1-e2*sp*sp);
  const rho=(rn+alt)*cp,z=(rn*(1-e2)+alt)*sp;
  const r=Math.hypot(rho,z),gc=Math.atan2(z,rho),s=rho/r,c=z/r;
  // P and dP/dtheta (theta=geocentric colatitude), no Condon-Shortley
  // phase; ordinary associated Legendre recurrence followed by Schmidt
  // semi-normalization. At n<=12 unnormalized values remain well scaled.
  const P=Array.from({length:N+1},()=>Array(N+1).fill(0));
  const D=Array.from({length:N+1},()=>Array(N+1).fill(0));
  P[0][0]=1;
  for(let n=1;n<=N;n++){
   for(let m=0;m<=n;m++){
    if(n===m){
     P[n][m]=(2*n-1)*s*P[n-1][m-1];
     D[n][m]=(2*n-1)*(c*P[n-1][m-1]+s*D[n-1][m-1]);
    }else{
     const p2=n>1?P[n-2][m]:0,d2=n>1?D[n-2][m]:0;
     P[n][m]=((2*n-1)*c*P[n-1][m]-(n+m-1)*p2)/(n-m);
     D[n][m]=((2*n-1)*(-s*P[n-1][m]+c*D[n-1][m])-(n+m-1)*d2)/(n-m);
    }
   }
  }
  const sin=Array.from({length:N+1},(_,m)=>Math.sin(m*lambda));
  const cos=Array.from({length:N+1},(_,m)=>Math.cos(m*lambda));
  const scale=Array.from({length:N+1},(_,n)=>(REF/r)**(n+2));
  let br=0,bt=0,bp=0;
  for(const [n,m,g0,h0,dg,dh] of C){
   const g=g0+(year-2025)*dg,h=h0+(year-2025)*dh;
   const radial=scale[n]*norm[n][m],k=g*cos[m]+h*sin[m];
   br+=(n+1)*radial*k*P[n][m];
   bt-=radial*k*D[n][m];
   if(m)bp+=m*radial*(g*sin[m]-h*cos[m])*P[n][m]/s;
  }
  // Spherical field to local WGS84 north/east/down.
  const delta=phi-gc,cd=Math.cos(delta),sd=Math.sin(delta);
  const X=-bt*cd-br*sd,Y=bp,Z=bt*sd-br*cd,H=Math.hypot(X,Y);
  return {X,Y,Z,H,F:Math.hypot(H,Z),D:Math.atan2(Y,X)/DEG,I:Math.atan2(Z,H)/DEG};
 }
 function declination(lat,lon,date){
  const year=decimalYear(date);
  if(year===null)return null;
  const f=field(lat,lon,year,0);
  return f&&f.H>=2000?f.D:null;
 }
 const api=Object.freeze({declination,field,decimalYear});
 if(typeof window!=='undefined')window.PMWWMM=api;
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
})();
