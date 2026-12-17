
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
let data=demo, filter="all", mode="unavailable", sourceText="尚未连接", refreshTimer=null;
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
 return fromApi.length?fromApi:local;
}
function renderAlerts(){
 const alerts=buildAlerts();
 $("alertList").innerHTML=alerts.map(a=>'<div class="alert"><span class="badge '+(a.level==="out"?"green":"")+'">'+esc(a.title||"资金异动")+'</span>'+esc(a.message||"")+'</div>').join("")||'<div class="empty">当前数据未触发设定的异动阈值。</div>';
 $("alertDataState").textContent=mode==="live"?"当前为接口实时返回数据":mode==="cache"?"当前为接口缓存数据":mode==="stale"?"当前为上次成功缓存数据":"当前为演示数据，不能用于交易判断";
}
function renderTrend(){
 const sorted=data.slice().sort((a,b)=>Number(b.flow)-Number(a.flow));
 $("trendList").innerHTML=sorted.map(x=>'<div class="trend-row"><div class="trend-head"><b>'+esc(x.name)+'</b><strong class="'+(x.flow>0?'up':'down')+'">'+fmt(x.flow)+'</strong></div><div class="bar"><span style="width:'+Math.min(100,Math.abs(Number(x.flow)||0)/20*100)+'%;background:'+(x.flow>0?'#f87171':'#34d399')+'"></span></div></div>').join("")||'<div class="empty">暂无数据</div>';
 $("trendNote").textContent=mode==="unavailable"?"演示数据：仅用于查看页面交互。":"当前展示的是本次接口快照的资金强弱分布，不是历史走势图；后端尚未保存多日/分钟级历史序列。";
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
  document.querySelector(".status").textContent=mode==="live"?"数据已接入":mode==="stale"?"缓存数据":"数据已接入";
  document.querySelector(".status").className="status good";
  $("updated").textContent="更新时间："+(j.updated_at?new Date(j.updated_at).toLocaleString("zh-CN"):"未知")+" · "+sourceText;
  $("dataDisclaimer").textContent=j.disclaimer||"资金流数据为第三方平台估算值，不等于真实主力账户流水。";
 }catch(e){
  data=demo; mode="unavailable"; window.apiAlerts=[];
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