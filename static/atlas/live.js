// Live overlays share the reference atlas camera; districts are clipped to land.
const districtPaths = new Map(), liveGroup = $('livePins'), tooltip = $('detail');
let snapshot = {districts:{}, markers:[]}, markerScale = base*zoom;
function showDetails(title, lines, event, target) {
  $('card').hidden = true;
  const heading = document.createElement('strong'); heading.textContent = title;
  tooltip.replaceChildren(heading, ...lines.map(line => {
    const row = document.createElement('div'); row.textContent = line; return row;
  }));
  tooltip.hidden = false;
  const box = stage.getBoundingClientRect(), rect = target.getBoundingClientRect();
  const x = (event.clientX ?? rect.x+rect.width/2)-box.x, y = (event.clientY ?? rect.y+rect.height/2)-box.y;
  tooltip.style.left = `${clamp(x+12,4,box.width-tooltip.offsetWidth-4)}px`;
  tooltip.style.top = `${clamp(y+12,4,box.height-tooltip.offsetHeight-4)}px`;
}
function hideDetails(){tooltip.hidden = true;}
function wire(el, getInfo) {
  function show(e){if(pointers.size || (e.type==='click' && dragged))return;const [title,lines]=getInfo();showDetails(title,lines,e,el);}
  for(const type of ['pointermove','focus','click'])el.addEventListener(type,show);
  for(const type of ['pointerleave','blur'])el.addEventListener(type,hideDetails);
  el.addEventListener('keydown',e=>{if(e.key==='Escape')hideDetails();});
}
function districtInfo(name){
  const d=snapshot.districts[name];if(!d)return [name,['暫無分區數據']];
  const lines=[`氣溫：${d.temp_c ?? '—'} °C`, `參考測站 AQHI：${d.aqhi ?? '—'}${d.anomaly?'（偏高）':''}`];
  if(d.aed_wait && d.aed_wait!=='--')lines.push(`區內輪候最長：${d.hospital_name}`,`該院中位／95% 輪候：${d.aed_wait}／${d.aed_p95}`);
  return [name,lines];
}
function markerInfo(m){
  const lines=[`${m.district} · ${m.anomaly?'此地點異常':'未標記異常'}`];
  if(m.kind==='hospital')lines.push(`急症中位輪候：${m.t45p50}`,`95% 輪候：${m.t45p95}`,`輪候 Z 分數：${m.z_score}`);
  else if(m.kind==='port')lines.push(`單日過關：${m.total_crossings?.toLocaleString() ?? '—'} 人次`,`入境／出境排隊：${m.arr_queue}／${m.dep_queue}`);
  else lines.push(`過海預計時間：${m.eta_min ?? '—'} 分鐘`);
  return [m.name,lines];
}
function placePins(){for(const el of liveGroup.children)el.setAttribute('transform',`translate(${el.dataset.xy}) scale(${1/markerScale})`);}
stage.addEventListener('atlas-scale', e=>{markerScale=e.detail;placePins();hideDetails();});
function paint(){
  hideDetails();
  for(const [name,el] of districtPaths)el.classList.toggle('air-alert',snapshot.districts[name]?.anomaly===true);
  liveGroup.replaceChildren();const kind=$('layer').value;
  const visible=snapshot.markers.filter(m=>kind==='all'||m.kind===kind).sort((a,b)=>Number(a.anomaly)-Number(b.anomaly));
  for(const m of visible){
    const el=svg('g',{class:`sensor ${m.anomaly?'alarm':m.kind==='hospital'&&m.minutes>=120?'watch':''}`,tabindex:0,role:'img','aria-label':`${m.name}，${m.anomaly?'此地點異常':'即時數據'}`},liveGroup);
    el.dataset.xy=xy(m.lng,m.lat).join(' ');
    svg('circle',{r:8,class:'halo'},el);svg('circle',{r:3.6,class:'signal'},el);wire(el,()=>markerInfo(m));
  }
  placePins();$('counts').textContent=`顯示 ${visible.length} 個地點 · ${visible.filter(m=>m.anomaly).length} 個異常`;
}
$('layer').addEventListener('change',paint);
stage.addEventListener('pointerdown',hideDetails);
stage.addEventListener('click',e=>{if(!e.target.closest('.sensor,.district'))hideDetails()});
window.addEventListener('message',e=>{
  if(e.source!==parent || e.origin!==location.origin || e.data?.type!=='hk-pulse-map')return;
  const data=e.data.map;if(!data?.districts || !Array.isArray(data.markers))return;
  snapshot=data;paint();
});
fetch('./districts.json').then(r=>{if(!r.ok)throw Error(r.status);return r.json()}).then(paths=>{
  $('districts').setAttribute('transform',`translate(${artX} ${artY}) scale(${artScale})`);
  for(const [name,d] of Object.entries(paths)){
    const el=svg('path',{d,class:'district',tabindex:0,role:'img','aria-label':name,'fill-rule':'evenodd','vector-effect':'non-scaling-stroke'},$('districts'));
    districtPaths.set(name,el);wire(el,()=>districtInfo(name));el.classList.toggle('air-alert',snapshot.districts[name]?.anomaly===true);
  }
}).catch(()=>{$('counts').after(document.createTextNode('分區界線未能載入'));});
