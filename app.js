const demo=[
{name:"通信设备",flow:18.6,change:2.8,turnover:426,trend:"in"},
{name:"半导体",flow:12.4,change:1.6,turnover:582,trend:"in"},
{name:"CPO概念",flow:9.8,change:3.5,turnover:318,trend:"in"},
{name:"PCB概念",flow:6.2,change:2.1,turnover:205,trend:"in"},
{name:"人形机器人",flow:3.7,change:1.2,turnover:267,trend:"in"},
{name:"锂电池",flow:-4.3,change:-0.8,turnover:391,trend:"out"},
{name:"房地产",flow:-7.1,change:-1.4,turnover:183,trend:"out"},
{name:"光伏设备",flow:-9.2,change:-2.1,turnover:244,trend:"out"}
];
let data=demo, filter="all", live=false;
const fmt=n=>(n>0?"+":"")+Number(n).toFixed(2)+"亿元";
function render(){
 const list=document.getElementById("sectorList");
 const rows=data.filter(x=>filter==="all"||(filter==="in"?x.flow>0:x.flow<0)).sort((a,b)=>b.flow-a.flow);
 list.innerHTML=rows.map((x,i)=>`<div class="row"><div><div class="name">${i+1}. ${x.name}</div><div class="meta">涨跌 ${Number(x.change||0)>0?"+":""}${Number(x.change||0).toFixed(2)}% · ${x.source||"数据源未标注"}</div><div class="bar"><span style="width:${Math.min(100,Math.abs(x.flow)/20*100)}%;background:${x.flow>0?'#f87171':'#34d399'}"></span></div></div><div><div class="amount" style="color:${x.flow>0?'#f87171':'#34d399'}">${fmt(x.flow)}</div><div class="change" style="color:${x.flow>0?'#f87171':'#34d399'}">资金${x.flow>0?'流入':'流出'}</div></div></div>`).join("")||'<div class="alert">当前筛选条件下暂无数据</div>';
 document.getElementById("sectorCount").textContent=data.length;
 document.getElementById("inCount").textContent=data.filter(x=>x.flow>0).length;
 document.getElementById("outCount").textContent=data.filter(x=>x.flow<0).length;
}
async function loadData(){
 const stamp=document.getElementById("updated");
 try{
  const r=await fetch("/api/sectors?type=industry",{cache:"no-store"});
  if(!r.ok) throw new Error("API "+r.status);
  const j=await r.json();
  if(!j.data||!j.data.length) throw new Error("暂无上游数据");
  data=j.data; live=true;
  document.querySelector(".status").textContent=j.mode==="live"?"数据已接入":"缓存数据";
  document.querySelector(".status").style.color="#86efac";
  stamp.textContent="更新时间："+new Date(j.updated_at).toLocaleString("zh-CN")+" · "+j.source;
  document.getElementById("alerts").innerHTML=(j.alerts||[]).map(a=>`<div class="alert"><span class="badge ${a.level==='out'?'green':''}">${a.title}</span>${a.message}</div>`).join("")||'<div class="alert">暂未触发异动规则</div>';
 }catch(e){
  data=demo; live=false;
  document.querySelector(".status").textContent="演示数据";
  document.querySelector(".status").style.color="#fbbf24";
  stamp.textContent="真实数据服务未连接 · 当前为演示数据";
  document.getElementById("alerts").innerHTML='<div class="alert">尚未连接云端行情服务。下方排行为模拟数据，不可用于交易判断。</div>';
 }
 render();
}
document.querySelectorAll(".tab").forEach(b=>b.addEventListener("click",()=>{document.querySelectorAll(".tab").forEach(t=>t.classList.remove("active"));b.classList.add("active");filter=b.dataset.filter;render()}));
document.getElementById("refresh").addEventListener("click",loadData);
document.getElementById("updated").textContent="正在连接数据服务…";
loadData();
setInterval(loadData,60000);
if("serviceWorker" in navigator) window.addEventListener("load",()=>navigator.serviceWorker.register("./sw.js").catch(()=>{}));
