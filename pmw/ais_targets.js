/* Receive-only AIS list: no own fix, no relative geometry, no synthetic targets. */
window.PMWAIS=(()=> {
  let latest=[],stats={},state='not_connected',generation=0,staleData=false;
  const by=id=>document.getElementById(id);
  const elem=(tag,text)=>{const e=document.createElement(tag);e.textContent=text;return e};
  const number=(x,n)=>Number.isFinite(x)?x.toFixed(n):'—';
  const label=()=>state==='receiving'?'AIS: принят кадр с верной CRC':
    state==='waiting_signal'?'AIS: ожидание достоверного кадра':'AIS: декодер не подключён';
  function renderAt(node,limit,origin=null,positions=null,fresh=true){
    if(!node)return;
    const signature=JSON.stringify([generation,origin,fresh,positions?.length??null]);
    if(node.dataset.aisGeneration===signature&&node.childElementCount)return;
    node.dataset.aisGeneration=signature;
    const frag=document.createDocumentFragment();
    frag.append(elem('p',label()+' · кадров '+(stats.crc_valid??0)+' · AIS1 '+(stats.ais1??0)+' / AIS2 '+(stats.ais2??0)+' · целей '+latest.length));
    if(staleData)frag.append(elem('p','Данные целей устарели; показан последний полученный список.'));
    frag.append(elem('p','Время UTC не синхронизировано; возраст по локальному таймеру. Не для навигации.'));
    if(!latest.length){frag.append(elem('p','Нет подтверждённых целей'));node.replaceChildren(frag);return}
    const rows=document.createElement('div'),groups=[[],[]],usable=t=>t.stale===false&&window.PMWRelativeMap?.pos(t.position);
    for(const t of latest)groups[usable(t)?0:1].push(t);
    const allowed=Array.isArray(positions)?new Set(positions.map(t=>t.mmsi)):null;
    let shown=0;
    const reserve=groups[0].length&&groups[1].length?Math.min(groups[1].length,Math.max(1,Math.floor(limit/4))):0;
    for(const [index,group] of groups.entries()){
      if(!group.length||shown>=limit)continue;
      const cap=index===0?limit-reserve:limit-shown;
      rows.append(elem('h4',(index===0?'Цели с актуальными координатами':'Без актуальных координат')+' ('+group.length+')'));
      for(const t of group.slice(0,cap)){
       shown++;
       const row=document.createElement('div');
       row.style.cssText='padding:5px 0;border-bottom:1px solid #344d5c;overflow-wrap:anywhere';
       row.append(elem('strong',(t.name?t.name+' · ':'')+'MMSI '+t.mmsi));
       const p=t.position;
       row.append(elem('div',(p?(t.stale?'Последняя известная: ':'')+number(p.lat,5)+', '+number(p.lon,5):'Координаты отсутствуют')+(t.stale?' · позиция неактуальна':'')));
       row.append(elem('div','COG '+number(t.cog,1)+'° · SOG '+(t.sog_at_least?'≥':'')+number(t.sog,1)+' уз · возраст позиции '+number(t.position_age_seconds,1)+' с'));
       if(origin&&fresh&&allowed?.has(t.mmsi)&&usable(t)){
        const q=window.PMWRelativeMap.relative(origin,p);
        if(q)row.append(elem('div','Дальность '+q.distance_nm.toFixed(2)+' NM · истинный пеленг '+(q.bearing_deg===null?'не определён':q.bearing_deg.toFixed(1)+'°')));
       }
       rows.append(row);
      }
    }
    frag.append(rows);
    if(latest.length>limit)frag.append(elem('p','Показано '+shown+' из '+latest.length));
    node.replaceChildren(frag);
  }
  return {
    render(targets,health,deferSituation=false){generation++;staleData=false;latest=Array.isArray(targets)?targets.filter(t=>/^\d{9}$/.test(t?.mmsi)):[];stats=health?.ais_stats||{};state=health?.ais||'not_connected';renderAt(by('aisList'),100);if(!deferSituation)renderAt(by('details'),40)},
    renderSituation(origin=null,positions=null,fresh=true){renderAt(by('details'),40,origin,positions,fresh)},
    targets(){return latest.slice()},
    markStale(){if(!staleData){generation++;staleData=true;renderAt(by('aisList'),100);renderAt(by('details'),40,null,null,false)}}
  };
})();
