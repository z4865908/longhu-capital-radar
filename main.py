import os, time, threading
from datetime import datetime, timezone
from typing import Optional
from fastapi import FastAPI, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="龙虎资金雷达 API", version="0.2.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
CACHE = {"industry": None, "concept": None}
LOCK = threading.Lock()
LAST_FETCH = {"industry": 0, "concept": 0}
TTL = int(os.getenv("CACHE_TTL_SECONDS", "90"))

def as_float(v):
    try:
        if v is None: return 0.0
        return float(str(v).replace(",", "").replace("%", "").strip())
    except Exception:
        return 0.0

def get_col(row, candidates, default=0):
    for c in candidates:
        if c in row and row[c] is not None:
            return row[c]
    return default

def fetch_sector(kind: str):
    # The latest AKShare naming convention uses the _em suffix.
    import akshare as ak
    sector_type = "行业资金流" if kind == "industry" else "概念资金流"
    df = ak.stock_fund_flow_sector_rank_em(indicator="今日", sector_type=sector_type)
    records = []
    for _, r in df.iterrows():
        row = r.to_dict()
        name = str(get_col(row, ["名称", "板块名称", "行业名称"], ""))
        if not name or name == "nan": continue
        flow = as_float(get_col(row, ["今日主力净流入-净额", "主力净流入-净额", "今日主力净流入"], 0))
        # Eastmoney reports this field in yuan; convert to 100-million yuan.
        if abs(flow) > 100000:
            flow = flow / 100000000
        change = as_float(get_col(row, ["今日涨跌幅", "涨跌幅"], 0))
        records.append({
            "name": name, "flow": round(flow, 3), "change": round(change, 3),
            "source": "东方财富资金流估算"
        })
    records.sort(key=lambda x: x["flow"], reverse=True)
    return records

def refresh(kind):
    now = time.time()
    if CACHE[kind] is not None and now - LAST_FETCH[kind] < TTL:
        return CACHE[kind], "cache"
    with LOCK:
        now = time.time()
        if CACHE[kind] is not None and now - LAST_FETCH[kind] < TTL:
            return CACHE[kind], "cache"
        try:
            rows = fetch_sector(kind)
            if rows:
                CACHE[kind] = rows
                LAST_FETCH[kind] = time.time()
                return rows, "live"
        except Exception as exc:
            # Keep last good cache; do not hammer a rate-limited upstream.
            if CACHE[kind] is not None:
                return CACHE[kind], "stale"
            raise RuntimeError(f"上游数据暂不可用：{type(exc).__name__}: {exc}") from exc
    return CACHE[kind] or [], "stale"

def make_alerts(rows):
    alerts=[]
    for x in rows[:8]:
        if x["flow"] >= 10:
            alerts.append({"level":"in","title":"大额净流入","message":f'{x["name"]} 主力净流入估算约 {x["flow"]:.2f} 亿元；请观察后续持续性。'})
        elif x["flow"] <= -10:
            alerts.append({"level":"out","title":"大额净流出","message":f'{x["name"]} 主力净流出估算约 {abs(x["flow"]):.2f} 亿元；留意风险。'})
    return alerts

@app.get("/api/health")
def health():
    return {"ok": True, "service": "longhu-radar", "time": datetime.now(timezone.utc).isoformat()}

@app.get("/api/sectors")
def sectors(type: str = Query("industry", pattern="^(industry|concept)$")):
    try:
        rows, mode = refresh(type)
        return {
            "mode": mode, "source": "东方财富（经 AKShare 获取）",
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "data": rows, "alerts": make_alerts(rows),
            "disclaimer": "资金流为平台按成交规则估算的统计值，不是交易所公布的真实主力账户资金。"
        }
    except Exception as exc:
        return {"mode":"unavailable","source":"东方财富（经 AKShare 获取）","updated_at":datetime.now(timezone.utc).isoformat(),"data":[],"alerts":[],"error":str(exc)}

@app.get("/")
def home():
    return FileResponse("index.html")

# Serve the PWA files (CSS, JS, manifest, service worker) from the site root.
app.mount("/", StaticFiles(directory=".", html=True), name="web")
