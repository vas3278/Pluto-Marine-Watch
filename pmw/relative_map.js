/* Civilian receive-only relative situational display, not a navigation chart. */
(function(root,factory){
 const api=factory();
 if(typeof module==='object'&&module.exports)module.exports=api;
 if(root)root.PMWRelativeMap=api;
})(typeof window==='object'?window:null,function(){
 'use strict';
 const R=3440.065,rad=Math.PI/180,deg=180/Math.PI;
 const wrap=x=>((x%360)+360)%360;
 const pos=p=>!!p&&Number.isFinite(p.lat)&&Number.isFinite(p.lon)&&Math.abs(p.lat)<=90&&Math.abs(p.lon)<=180;
 const hdg=h=>Number.isFinite(h)&&h>=0&&h<=360;
 function reference(f){
  return f?.valid===true&&pos(f.position)&&(f.source==='manual'||f.source==='nmea'&&f.position_fresh===true)?f.position:null;
 }
 function orientation(f,mode,wmm,date){
  if(mode!=='auto')return {degrees:0,source:'north'};
  const p=reference(f);
  if(p&&f.heading_fresh===true&&hdg(f.magnetic_heading)&&wmm&&typeof wmm.declination==='function'){
   let d=null;
   // Browser clock; reject unsupported dates independently of model implementation.
   if(date instanceof Date&&Number.isFinite(date.getTime())&&date.getUTCFullYear()>=2025&&date.getUTCFullYear()<=2029){
    try{d=wmm.declination(p.lat,p.lon,date)}catch{}
   }
   if(Number.isFinite(d)&&Math.abs(d)<=180)return {degrees:wrap(f.magnetic_heading+d),source:'heading',declination:d};
  }
  if(p&&f.source==='nmea'&&f.position_fresh===true&&f.cog_fresh===true&&f.sog_fresh===true&&hdg(f.cog)&&Number.isFinite(f.sog)&&f.sog>3)
   return {degrees:wrap(f.cog),source:'cog'};
  return {degrees:0,source:'north'};
 }
 function relative(a,b){
  if(!pos(a)||!pos(b))return null;
  const p=a.lat*rad,q=b.lat*rad,d=(q-p),l=((b.lon-a.lon+540)%360-180)*rad;
  const h=Math.min(1,Math.max(0,Math.sin(d/2)**2+Math.cos(p)*Math.cos(q)*Math.sin(l/2)**2));
  const distance=2*R*Math.atan2(Math.sqrt(h),Math.sqrt(1-h));
  const y=Math.sin(l)*Math.cos(q),x=Math.cos(p)*Math.sin(q)-Math.sin(p)*Math.cos(q)*Math.cos(l);
  // Bearing undefined for coincident or antipodal points. Never invent one.
  return {distance_nm:distance,bearing_deg:Math.hypot(x,y)<1e-12?null:wrap(Math.atan2(y,x)*deg)};
 }
 function visibleTarget(t){return !!t&&t.stale===false&&pos(t.position)&&/^\d{9}$/.test(t.mmsi)}
 function mapPoints(f,targets,range,angle){
  const origin=reference(f);
  if(!origin||!Number.isFinite(range)||range<=0||!Number.isFinite(angle))return [];
  const out=[];
  for(const t of targets||[]){
   if(!visibleTarget(t))continue;
   const q=relative(origin,t.position);if(!q||q.distance_nm>range)continue;
   if(q.bearing_deg===null&&q.distance_nm>1e-7)continue;
   const bearing=q.bearing_deg??0,a=(bearing-angle)*rad;
   out.push({target:t,...q,x:240+204*q.distance_nm/range*Math.sin(a),y:240-204*q.distance_nm/range*Math.cos(a)});
  }
  return out;
 }
 const RANGES=Object.freeze([.5,1,2,5,10,20]);
 // The nearest acceptable step includes 15% breathing room. Grow immediately,
 // shrink only with an additional margin; keep the last scale on empty reports.
 function autoRange(distances,previous=null){
  const valid=(distances||[]).filter(d=>Number.isFinite(d)&&d>=0);
  const old=RANGES.includes(previous)?previous:null;
  if(!valid.length)return old??2;
  const far=Math.min(20,Math.max(...valid));
  const ideal=RANGES.find(r=>r>=far*1.15)??20;
  if(old===null||ideal>=old)return ideal;
  // Do not jump between adjacent scales when a target crosses one ring.
  return far<=ideal*.75?ideal:old;
 }
 function targetDistances(f,targets){
  const origin=reference(f);
  return origin?(targets||[]).filter(visibleTarget).map(t=>relative(origin,t.position)?.distance_nm).filter(Number.isFinite):[];
 }
 const collide=(a,b)=>a.x<b.x+b.w&&a.x+a.w>b.x&&a.y<b.y+b.h&&a.y+a.h>b.y;
 const crowded=(a,b)=>collide({x:a.x-3,y:a.y-3,w:a.w+6,h:a.h+6},b);
 // Deterministic non-overlapping labels. Reserve compass, rings, own marker,
 // and every contact marker. In a crowded region leave the target unlabeled;
 // all contacts remain listed below, never move a target to fit a label.
 function placeLabels(points,measure,occupied){
  const labels=[],used=occupied.slice();
  for(const p of points)used.push({x:p.x-6,y:p.y-6,w:12,h:12});
  const groups=[];
  for(const p of points){const near=groups.find(g=>Math.hypot(g[0].x-p.x,g[0].y-p.y)<14);if(near)near.push(p);else groups.push([p])}
  for(const group of groups){
   const p=group[0],text=group.length>1?group.length+' целей':(p.target.name||p.target.mmsi).slice(0,22),w=Math.ceil(measure(text))+4,h=20;
   const options=[[p.x+12,p.y-10],[p.x-w-12,p.y-10],[p.x-w/2,p.y-h-12],[p.x-w/2,p.y+12],[p.x+18,p.y-30],[p.x-w-18,p.y+16]];
   const chosen=options.map(([x,y])=>({x,y,w,h})).find(a=>a.x>=5&&a.y>=5&&a.x+a.w<=475&&a.y+a.h<=475&&!used.some(b=>crowded(a,b)));
   if(chosen){used.push(chosen);labels.push({...chosen,text,point:p})}
  }
  return labels;
 }
 function draw(canvas,fix,targets,range,mode,wmm,date){
  const g=canvas.getContext('2d'),origin=reference(fix),angle=orientation(fix,mode,wmm,date);
  g.clearRect(0,0,480,480);g.fillStyle='#112b36';g.fillRect(0,0,480,480);
  if(!origin)return {origin:null,angle,points:[],labels:[]};
  g.font='16px system-ui';g.textBaseline='top';
  const points=mapPoints(fix,targets,range,angle.degrees);
  const occupied=[{x:228,y:228,w:24,h:24},...points.map(p=>{const r=Math.hypot(p.x-240,p.y-240)<12?13:6;return{x:p.x-r,y:p.y-r,w:2*r,h:2*r}})];
  const a=-angle.degrees*rad,nx=240+222*Math.sin(a),ny=240-222*Math.cos(a);
  g.strokeStyle='#58717f';g.lineWidth=1;
  for(let i=1;i<=4;i++){
   const r=51*i;g.beginPath();g.arc(240,240,r,0,2*Math.PI);g.stroke();
   const text=Number((range*i/4).toFixed(2))+' NM',w=g.measureText(text).width+4,h=20;
   const candidate=[[240+r-w-5,245],[240-r+5,245],[240+5,240-r+5],[240+5,240+r-h-5]].map(([x,y])=>({x,y,w,h})).find(l=>l.x>=5&&l.y>=5&&l.x+l.w<=475&&l.y+l.h<=475&&!occupied.some(o=>crowded(l,o)));
   if(candidate){g.fillStyle='#112b36';g.fillRect(candidate.x,candidate.y,w,h);g.fillStyle='#a7bccb';g.fillText(text,candidate.x+2,candidate.y+1);occupied.push(candidate)}

  }
  // True north arrow rotated into the displayed frame.
  g.fillStyle='#f8dd91';g.textAlign='center';g.fillText('N',nx,ny-8);g.textAlign='left';
  g.strokeStyle='#f8dd91';g.beginPath();g.moveTo(240+204*Math.sin(a),240-204*Math.cos(a));g.lineTo(240+214*Math.sin(a),240-214*Math.cos(a));g.stroke();
  for(const p of points){
   const close=Math.hypot(p.x-240,p.y-240)<12;
   g.beginPath();g.arc(p.x,p.y,close?11:4,0,2*Math.PI);
   if(close){g.strokeStyle='#80d9ef';g.stroke()}else{g.fillStyle='#80d9ef';g.fill();g.strokeStyle='#112b36';g.stroke()}
  }
  g.strokeStyle='#a0e9ce';g.beginPath();g.arc(240,240,7,0,2*Math.PI);g.stroke();g.beginPath();g.moveTo(232,240);g.lineTo(248,240);g.moveTo(240,232);g.lineTo(240,248);g.stroke();
  const labels=placeLabels(points,s=>g.measureText(s).width,occupied);
  for(const l of labels){g.fillStyle='#112b36';g.fillRect(l.x,l.y,l.w,l.h);g.fillStyle='#d5eff7';g.fillText(l.text,l.x+2,l.y+1)}
  return {origin,angle,points,labels,occupied};
 }
 return {wrap,pos,reference,orientation,relative,visibleTarget,mapPoints,RANGES,autoRange,targetDistances,placeLabels,collide,draw};
});
