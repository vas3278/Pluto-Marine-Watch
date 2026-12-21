"use strict";
(() => {
 const el=id=>document.getElementById(id);
 const fmt=f=>(f/1e6).toFixed(3);
 const cell=(row,value)=>{const x=row.insertCell();x.textContent=value??"—";return x};
 let full=[],chosen=[],limit=null,validated=null,revision=0;
 async function get(path){const r=await fetch(path,{cache:"no-store"});if(!r.ok)throw Error("HTTP "+r.status);return r.json()}
 function routes(id,rows){
  const body=el(id);body.replaceChildren();
  for(const c of rows){const row=body.insertRow();cell(row,c.channel);cell(row,fmt(c.frequency_hz));cell(row,c.mode);cell(row,c.priority);cell(row,c.route_id)}
 }
 function invalidate(){
  revision++;validated=null;
  el("plan-export").disabled=true;
  el("plan-preview").replaceChildren();
  el("plan-validation").textContent="Черновик не проверен. Приёмник не изменён.";
 }
 function drawCatalog(){
  const body=el("plan-catalog");body.replaceChildren();
  for(const c of full){
   const f=c.frequency_hz,rank=chosen.indexOf(f);
   const row=body.insertRow(),input=document.createElement("input");
   input.type="checkbox";input.checked=rank>=0;input.disabled=rank<0&&chosen.length>=limit;
   input.setAttribute("aria-label","В черновик: "+c.channel+" · "+fmt(f)+" МГц");
   input.addEventListener("change",()=>{
    chosen=input.checked?[...chosen,f]:chosen.filter(v=>v!==f);
    drawCatalog();body.querySelectorAll("input")[full.indexOf(c)]?.focus();
   });
   cell(row,"").append(input);cell(row,c.channel);cell(row,fmt(f));cell(row,c.mode);
   cell(row,c.factory_priority);cell(row,rank<0?null:rank+1);
  }
  el("plan-selection").textContent=chosen.length+" / "+limit+" выбрано · порядок выбора задаёт приоритет";
  el("plan-use").disabled=chosen.length===0;
 }
 el("plan-factory").onclick=()=>{
  chosen=full.filter(c=>c.factory_priority!==null).sort((a,b)=>a.factory_priority-b.factory_priority).map(c=>c.frequency_hz);
  drawCatalog();
 };
 el("plan-clear").onclick=()=>{chosen=[];drawCatalog()};
 el("plan-use").onclick=()=>{
  const byFreq=new Map(full.map(c=>[c.frequency_hz,c]));
  const channels=chosen.map(f=>{const {channel,frequency_hz,mode}=byFreq.get(f);return {channel,frequency_hz,mode}});
  el("draft-json").value=JSON.stringify({channels},null,2);
  invalidate();
 };
 el("draft-json").oninput=invalidate;
 el("plan-extended").onchange=invalidate;
 el("plan-form").onsubmit=async event=>{
  event.preventDefault();invalidate();const ticket=revision;
  try{
   const draft=JSON.parse(el("draft-json").value);
   if(!draft||typeof draft!=="object"||Array.isArray(draft))throw Error("Нужен объект JSON");
   draft.allow_extended_tuning=el("plan-extended").checked;
   const r=await fetch("/api/v1/plans/validate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(draft)});
   const data=await r.json();if(ticket!==revision)return;
   if(!r.ok)throw Error(data.error||"HTTP "+r.status);
   validated=data.draft_request;el("plan-export").disabled=false;
   routes("plan-preview",data.preview.routes);
   el("plan-validation").textContent=data.preview.channels+" / "+limit+" частот · LO "+fmt(data.preview.lo_hz)+" МГц. "+
    (data.requires_extended_tuning_opt_in?"При запуске с файлом нужен явный допуск расширенного диапазона. ":"")+
    "Структурная проверка пройдена. План не применён, работа RF не подтверждена.";
  }catch(e){if(ticket===revision)el("plan-validation").textContent="План не прошёл проверку: "+e.message}
 };
 el("plan-export").onclick=()=>{
  if(!validated)return;
  const url=URL.createObjectURL(new Blob([JSON.stringify(validated,null,2)+"\n"],{type:"application/json"}));
  const a=document.createElement("a");a.href=url;a.download="pmw-standard-plan.json";a.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
 };
 get("/api/v1/plans/current").then(p=>{
  routes("plan-routes",p.configured_routes);
  const state=p.input_configured?"План запущенной службы — состояние входа: "+p.input_state:"Заводский список для просмотра; приёмник не подключён";
  el("plan-current").textContent=p.configured_routes.length+(p.channel_limit?" / "+p.channel_limit:"")+" частот. "+state+".";
 }).catch(()=>{el("plan-current").textContent="Текущий план недоступен."});
 get("/api/v1/plans/catalog").then(p=>{
  full=p.channels;limit=p.standard_limit;
  el("plan-limit").textContent=String(limit);drawCatalog();
  el("plan-factory").disabled=false;el("plan-clear").disabled=false;
 }).catch(()=>{el("plan-selection").textContent="Морской каталог недоступен."});
})();
