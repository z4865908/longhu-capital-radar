import os, time, threading, re
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from fastapi import FastAPI, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="龙虎资金雷达 API", version="0.4.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

CACHE = {"industry": None, "concept": None}
LAST_FETCH = {"industry": 0, "concept": 0}
LOCK = threading.Lock()
TTL = max(60, int(os.getenv("CACHE_TTL_SECONDS", "300")))
CONCEPT_LIMIT = max(20, min(100, int(os.getenv("THS_CONCEPT_LIMIT", "60"))))

def number(value):
    try:
        if value is None:
            return 0.0
        s = str(value).replace(",", "").replace("%", "").replace("亿元", "").replace("亿", "").strip()
        if s in ("", "-", "--", "—", "None", "nan"):
            return 0.0
        m = re.search(r"-?\d+(?:\.\d+)?", s)
        return float(m.group(0)) if m else 0.0
    except (TypeError, ValueError):
        return 0.0

def ths_industry():
    import akshare as ak
    df = ak.stock_board_industry_summary_ths()
    if df is None or df.empty:
        raise RuntimeError("同花顺行业板块接口返回空数据")
    rows = []
    for _, r in df.iterrows():
        name = str(r.get("板块", "")).strip()
        if not name or name == "nan":
            continue
        rows.append({
            "name": name, "flow": round(number(r.get("净流入")), 3),
            "change": round(number(r.get("涨跌幅")), 3),
            "source": "同花顺行业板块公开数据（净流入估算，亿元）"
        })
    if not rows:
        raise RuntimeError("同花顺行业板块数据字段无法识别")
    rows.sort(key=lambda x: x["flow"], reverse=True)
    return rows

def _ths_concept_one(ak, name):
    df = ak.stock_board_concept_info_ths(symbol=name)
    if df is None or df.empty:
        return None
    values = {}
    for _, r in df.iterrows():
        values[str(r.get("项目", "")).strip()] = r.get("值")
    flow_key = next((k for k in values if "资金净流入" in k), None)
    change_key = next((k for k in values if "板块涨幅" in k), None)
    if not flow_key:
        return None
    return {
        "name": name, "flow": round(number(values.get(flow_key)), 3),
        "change": round(number(values.get(change_key)), 3) if change_key else 0.0,
        "source": "同花顺概念板块公开数据（净流入估算，亿元）"
    }

def ths_concept():
    import akshare as ak
    names_df = ak.stock_board_concept_name_ths()
    if names_df is None or names_df.empty or "name" not in names_df.columns:
        raise RuntimeError("同花顺概念板块名称接口返回空数据")
    names = [str(x).strip() for x in names_df["name"].tolist() if str(x).strip()]
    names = names[:CONCEPT_LIMIT]
    rows = []
    errors = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(_ths_concept_one, ak, name): name for name in names}
        for future in as_completed(futures, timeout=100):
            try:
                item = future.result()
                if item:
                    rows.append(item)
            except Exception:
                errors += 1
    if not rows:
        raise RuntimeError(f"同花顺概念资金接口未取得有效数据（已尝试{len(names)}个概念，失败{errors}个）")
    rows.sort(key=lambda x: x["flow"], reverse=True)
    return rows

def fetch_eastmoney(kind):
    import requests
    board_filter = "m:90+t:2" if kind == "industry" else "m:90+t:3"
    url = "https://push2.eastmoney.com/api/qt/clist/get"
    params = {"pn":"1","pz":"100","po":"1","np":"1","fltt":"2","invt":"2","fid":"f62",
              "fs":board_filter,"fields":"f12,f14,f2,f3,f6,f62,f184"}
    headers = {"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
               "Referer":"https://quote.eastmoney.com/"}
    response = requests.get(url, params=params, headers=headers, timeout=10)
    response.raise_for_status()
    payload = response.json()
    diff = ((payload.get("data") or {}).get("diff") or [])
    if isinstance(diff, dict):
        diff = list(diff.values())
    rows = []
    for item in diff:
        name = str(item.get("f14") or "").strip()
        if name:
            rows.append({"name":name,"flow":round(number(item.get("f62"))/100000000,3),
                         "change":round(number(item.get("f3")),3),
                         "source":"东方财富公开行情接口（主力资金估算）"})
    if not rows:
        raise RuntimeError("东方财富接口未返回有效板块数据")
    rows.sort(key=lambda x:x["flow"], reverse=True)
    return rows

def fetch_sector(kind):
    errors = []
    providers = (ths_industry, fetch_eastmoney) if kind == "industry" else (ths_concept, fetch_eastmoney)
    for provider in providers:
        try:
            return provider()
        except Exception as exc:
            errors.append(f"{provider.__name__}: {type(exc).__name__}: {str(exc)[:240]}")
    raise RuntimeError("；".join(errors))

def make_alerts(rows):
    alerts = []
    for x in rows:
        if x["flow"] >= 10:
            alerts.append({"level":"in","title":"较大净流入","message":f'{x["name"]} 主力净流入估算约 {x["flow"]:.2f} 亿元。'})
        elif x["flow"] <= -10:
            alerts.append({"level":"out","title":"较大净流出","message":f'{x["name"]} 主力净流出估算约 {abs(x["flow"]):.2f} 亿元。'})
    return alerts[:20]

@app.get("/api/health")
def health():
    return {"ok":True,"service":"longhu-radar","version":app.version,"time":datetime.now(timezone.utc).isoformat()}

@app.get("/api/sectors")
def sectors(type: str = Query("industry", pattern="^(industry|concept)$")):
    now = time.time()
    cached = CACHE[type]
    if cached and now - LAST_FETCH[type] < TTL:
        rows, mode = cached, "cache"
    else:
        with LOCK:
            now = time.time()
            cached = CACHE[type]
            if cached and now - LAST_FETCH[type] < TTL:
                rows, mode = cached, "cache"
            else:
                try:
                    rows = fetch_sector(type)
                    CACHE[type] = rows
                    LAST_FETCH[type] = time.time()
                    mode = "live"
                except Exception as exc:
                    if cached:
                        rows, mode = cached, "stale"
                    else:
                        return {"mode":"unavailable","source":"同花顺（主）/ 东方财富（备用）",
                                "updated_at":datetime.now(timezone.utc).isoformat(),
                                "data":[],"alerts":[],"error":str(exc)}
    return {"mode":mode,"source":rows[0].get("source","公开行情数据") if rows else "无",
            "updated_at":datetime.now(timezone.utc).isoformat(),"data":rows,"alerts":make_alerts(rows),
            "disclaimer":"板块资金净流入为行情平台按成交规则估算的数据，并非交易所公布的真实账户资金；概念板块本次最多抓取配置数量，板块之间可能重叠，仅供参考。"}

@app.get("/")
def home():
    return FileResponse("index.html")

app.mount("/", StaticFiles(directory=".", html=True), name="web")