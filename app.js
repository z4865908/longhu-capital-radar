
const demo=[
 {name:"通信设备",flow:18.6,change:2.8,source:"演示数据"},
 {name:"半导体",flow:12.4,change:1.6,source:"演示数据"},
 {name:"CPO概念",flow:9.8,change:3.5,source:"演示数据"},
 {name:"PCB概念",flow:6.2,change:2.1,source:"演示数据"},
 {name:"人形机器人",flow:3.7,change:1.2,source:"演示数据"},
 {name:"锂电池",flow:-4.3,change:-0.8,source:"演示数据"},
 {name:"房地产",flow:-7.1,change:-1.4,source:"演示数据"},
 {name:"光伏设备",flow:-9.2,change:-2.1,source:"演示数据"}
];
let data=demo, filter="all", mode="unavailable", sourceText="尚未连接", refreshTimer=null, analysisData=[];
const $=id=>document.getElementById(id);
const fmt=n=>(Number(n)>0?"+":"")+Number(n||0).toFixed(2)+"亿元";
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function showPage(name){
 document.querySelectorAll(".page").forEach(p=>p.classList.toggle("active",p.id==="page-"+name));
 document.querySelectorAll(".navitem").forEach(b=>b.classList.toggle("selected",b.dataset.page===name));
 window.scrollTo({top:0,behavior:"smooth"});
 if(name==="alerts") renderAlerts();
 if(name==="trend") renderTrend();
 if(name==="settings") renderSettings();
}
function filteredRows(){
 return data.filter(x=>filter==="all"||(filter==="in"?Number(x.flow)>0:Number(x.flow)<0)).slice().sort((a,b)=>Number(b.flow)-Number(a.flow));
}
function render(){
 const rows=filteredRows();
 $("sectorList").innerHTML=rows.map((x,i)=>'<div class="row"><div><div class="name">'+(i+1)+'. '+esc(x.name)+'</div><div class="meta">涨跌 '+(Number(x.change)>0?"+":"")+Number(x.change||0).toFixed(2)+'% · '+esc(x.source||sourceText)+'</div><div class="bar"><span style="width:'+Math.min(100,Math.abs(Number(x.flow)||0)/20*100)+'%;background:'+(x.flow>0?'#f87171':'#34d399')+'"></span></div></div><div><div class="amount '+(x.flow>0?'up':'down')+'">'+fmt(x.flow)+'</div><div class="change '+(x.flow>0?'up':'down')+'">资金'+(x.flow>0?'流入':'流出')+'</div></div></div>').join("")||'<div class="empty">当前筛选条件下暂无数据</div>';
 $("sectorCount").textContent=data.length;
 $("inCount").textContent=data.filter(x=>Number(x.flow)>0).length;
 $("outCount").textContent=data.filter(x=>Number(x.flow)<0).length;
 renderAlerts();
}
function buildAlerts(){
 const fromApi=window.apiAlerts||[];
 const local=data.filter(x=>Math.abs(Number(x.flow))>=10).map(x=>({level:x.flow>0?"in":"out",title:x.flow>0?"较大净流入":"较大净流出",message:x.name+" 当前主力净流入估算 "+fmt(x.flow)+"，请结合行情和后续数据观察。"}));
 const streaks=analysisData.filter(x=>Number(x.streak_count)>=3 && ["inflow","outflow"].includes(x.streak_direction)).map(x=>({level:x.streak_direction==="inflow"?"in":"out",title:x.streak_direction==="inflow"?"连续净流入":"连续净流出",message:x.name+" 已连续 "+x.streak_count+" 次记录为"+(x.streak_direction==="inflow"?"净流入":"净流出")+"，历史样本 "+x.history_count+" 条。"}));
 return [...fromApi,...local,...streaks].filter((a,i,arr)=>arr.findIndex(b=>b.title===a.title&&b.message===a.message)===i).slice(0,30);
}
function renderAlerts(){
 const alerts=buildAlerts();
 $("alertList").innerHTML=alerts.map(a=>'<div class="alert"><span class="badge '+(a.level==="out"?"green":"")+'">'+esc(a.title||"资金异动")+'</span>'+esc(a.message||"")+'</div>').join("")||'<div class="empty">当前数据未触发设定的异动阈值。</div>';
 $("alertDataState").textContent=mode==="live"?"当前为接口实时返回数据":mode==="cache"?"当前为接口缓存数据":mode==="stale"?"当前为上次成功缓存数据":"当前为演示数据，不能用于交易判断";
}
function renderTrend(){
 const sorted=(analysisData.length?analysisData:data).slice().sort((a,b)=>Number(b.score||0)-Number(a.score||0));
 $("trendList").innerHTML=sorted.map(x=>{
  const streak=x.streak_count!==null&&x.streak_count!==undefined?"连续"+x.streak_count+"次"+(x.streak_direction==="inflow"?"流入":x.streak_direction==="outflow"?"流出":"持平"):"历史积累中";
  const score=x.score??"—";
  return '<div class="trend-row"><div class="trend-head"><b>'+esc(x.name)+'</b><strong class="'+(Number(x.flow)>0?'up':'down')+'">评分 '+score+' · '+fmt(x.flow)+'</strong></div><div class="meta">'+streak+' · 历史快照 '+(x.history_count??0)+' 条</div><div class="bar"><span style="width:'+Math.min(100,Number(score)||0)+'%;background:'+(Number(score)>=65?'#f87171':'#60a5fa')+'"></span></div><div class="meta">'+esc((x.signals||[]).join(" · ")||"暂无明确异动信号")+'</div></div>';
 }).join("")||'<div class="empty">暂无数据</div>';
 $("trendNote").textContent=analysisData.length?"板块评分综合单次资金、涨跌方向及历史连续性；历史不足3次独立快照时不会判定连续流入/流出。":"分析接口暂不可用，当前仅展示原始快照排序。";
 loadResonance();
}

async function loadResonance(){
 const box=$("resonanceList");
 if(!box) return;
 box.innerHTML='<div class="empty">正在获取板块成分股及个股资金排名…</div>';
 try{
  const type=localStorage.getItem("sectorType")||"industry";
  const r=await fetch("/api/resonance?type="+encodeURIComponent(type),{cache:"no-store"});
  const j=await r.json();
  if(j.mode==="unavailable") throw new Error(j.message||"共振接口暂不可用");
  const groups=Array.isArray(j.data)?j.data:[];
  if(!groups.length){box.innerHTML='<div class="empty">当前没有符合条件的正向资金共振板块。</div>';return;}
  box.innerHTML=groups.map(g=>{
   const stocks=(g.stocks||[]).map(s=>'<div class="res-stock"><span>'+esc(s.name)+' <small>'+esc(s.code)+'</small></span><strong class="up">'+fmt(s.flow)+'</strong><em>'+(Number(s.change)>0?'+':'')+Number(s.change||0).toFixed(2)+'%</em></div>').join("");
   return '<div class="res-group"><div class="trend-head"><b>'+esc(g.sector)+'</b><strong class="up">板块 '+fmt(g.sector_flow)+'</strong></div><div class="meta">匹配到 '+(g.stock_count||0)+' 只正向资金成分股</div>'+(stocks||'<div class="empty">暂无成分股资金正向匹配</div>')+'</div>';
  }).join("");
 }catch(e){
  box.innerHTML='<div class="empty">共振数据暂不可用：'+esc(e.message||e)+'</div>';
 }
}
function renderSettings(){
 $("refreshSelect").value=localStorage.getItem("refreshSeconds")||"60";
 $("typeSelect").value=localStorage.getItem("sectorType")||"industry";
 $("settingStatus").textContent=mode==="live"?"接口数据已接通":mode==="cache"?"接口缓存数据":mode==="stale"?"上次成功数据（缓存）":"真实数据接口当前不可用；页面会明确显示演示数据";
 $("sourceInfo").textContent=sourceText;
}
async function loadData(){
 $("updated").textContent="正在请求数据…";
 try{
  const type=localStorage.getItem("sectorType")||"industry";
  const r=await fetch("/api/sectors?type="+encodeURIComponent(type),{cache:"no-store"});
  if(!r.ok) throw new Error("API "+r.status);
  const j=await r.json();
  if(!Array.isArray(j.data)||!j.data.length||j.mode==="unavailable") throw new Error(j.error||"接口暂无可用数据");
  data=j.data; mode=j.mode||"live"; sourceText=j.source||"数据源未标注"; window.apiAlerts=j.alerts||[];
  try{const ar=await fetch("/api/analysis?type="+encodeURIComponent(type),{cache:"no-store"});const aj=await ar.json();analysisData=Array.isArray(aj.data)?aj.data:[];}catch(_){analysisData=[];}
  document.querySelector(".status").textContent=mode==="live"?"数据已接入":mode==="stale"?"缓存数据":"数据已接入";
  document.querySelector(".status").className="status good";
  $("updated").textContent="更新时间："+(j.updated_at?new Date(j.updated_at).toLocaleString("zh-CN"):"未知")+" · "+sourceText;
  $("dataDisclaimer").textContent=j.disclaimer||"资金流数据为第三方平台估算值，不等于真实主力账户流水。";
 }catch(e){
  data=demo; mode="unavailable"; window.apiAlerts=[]; analysisData=[];
  sourceText="真实数据服务未连接";
  document.querySelector(".status").textContent="演示数据";
  document.querySelector(".status").className="status";
  $("updated").textContent="真实数据服务未连接 · 当前为演示数据";
  $("dataDisclaimer").textContent="当前展示模拟数据，不代表真实行情或真实资金流，不可用于交易判断。接口错误："+String(e.message||e);
 }
 render();
 if($("page-trend").classList.contains("active")) renderTrend();
 if($("page-settings").classList.contains("active")) renderSettings();
}
function scheduleRefresh(){
 if(refreshTimer) clearInterval(refreshTimer);
 const seconds=Number(localStorage.getItem("refreshSeconds")||60);
 refreshTimer=setInterval(loadData,seconds*1000);
}
document.querySelectorAll(".navitem").forEach(b=>b.addEventListener("click",()=>showPage(b.dataset.page)));
document.querySelectorAll(".tab").forEach(b=>b.addEventListener("click",()=>{
 document.querySelectorAll(".tab").forEach(t=>t.classList.remove("active"));
 b.classList.add("active"); filter=b.dataset.filter; render();
}));
$("refresh").addEventListener("click",loadData);
$("refreshNow").addEventListener("click",loadData);
$("refreshSelect").addEventListener("change",e=>{localStorage.setItem("refreshSeconds",e.target.value);scheduleRefresh();$("settingSaved").textContent="刷新频率已保存";});
$("typeSelect").addEventListener("change",e=>{localStorage.setItem("sectorType",e.target.value);$("settingSaved").textContent="板块类型已保存，正在重新加载…";loadData();});
$("clearLocal").addEventListener("click",()=>{localStorage.removeItem("refreshSeconds");localStorage.removeItem("sectorType");$("refreshSelect").value="60";$("typeSelect").value="industry";scheduleRefresh();$("settingSaved").textContent="已恢复默认设置";loadData();});
$("updated").textContent="正在连接数据服务…";
scheduleRefresh();
loadData();
if("serviceWorker" in navigator) window.addEventListener("load",()=>navigator.serviceWorker.register("./sw.js").catch(()=>{}));