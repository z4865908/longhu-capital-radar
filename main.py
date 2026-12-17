import os, time, threading
from datetime import datetime, timezone
from fastapi import FastAPI, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="龙虎资金雷达 API", version="0.3.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

CACHE = {"industry": None, "concept": None}
LAST_FETCH = {"industry": 0, "concept": 0}
LOCK = threading.Lock()
TTL = max(30, int(os.getenv("CACHE_TTL_SECONDS", "60")))

def number(value):
    try:
        if value is None or value == "-" or value == "":
            return 0.0
        return float(str(value).replace(",", "").replace("%", "").strip())
    except (TypeError, ValueError):
        return 0.0

def fetch_eastmoney(kind):
    import requests
    board_filter = "m:90+t:2" if kind == "industry" else "m:90+t:3"
    url = "https://push2.eastmoney.com/api/qt/clist/get"
    params = {
        "pn": "1", "pz": "100", "po": "1", "np": "1",
        "fltt": "2", "invt": "2", "fid": "f62",
        "fs": board_filter,
        "fields": "f12,f14,f2,f3,f6,f62,f184"
    }
    headers = {
        "User-Agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36",
        "Referer": "https://quote.eastmoney.com/"
    }
    response = requests.get(url, params=params, headers=headers, timeout=12)
    response.raise_for_status()
    payload = response.json()
    block = payload.get("data") or {}
    diff = block.get("diff") or []
    if isinstance(diff, dict):
        diff = list(diff.values())

    rows = []
    for item in diff:
        name = str(item.get("f14") or "").strip()
        if not name:
            continue
        # f62：平台估算的主力净流入金额，原始单位为元，换算为亿元。
        amount = number(item.get("f62"))
        change = number(item.get("f3"))
        rows.append({
            "name": name,
            "flow": round(amount / 100000000, 3),
            "change": round(change, 3),
            "source": "东方财富公开行情接口（主力资金估算）"
        })
    if not rows:
        raise RuntimeError("东方财富接口未返回有效板块数据")
    rows.sort(key=lambda x: x["flow"], reverse=True)
    return rows

def fetch_akshare_backup(kind):
    import akshare as ak
    sector_type = "行业资金流" if kind == "industry" else "概念资金流"
    df = ak.stock_fund_flow_sector_rank_em(indicator="今日", sector_type=sector_type)
    rows = []
    for _, r in df.iterrows():
        row = r.to_dict()
        name = str(row.get("名称", row.get("板块名称", ""))).strip()
        if not name or name == "nan":
            continue
        raw = row.get("今日主力净流入-净额", row.get("主力净流入-净额", 0))
        amount = number(raw)
        if abs(amount) > 100000:
            amount /= 100000000
        change = number(row.get("今日涨跌幅", row.get("涨跌幅", 0)))
        rows.append({
            "name": name, "flow": round(amount, 3), "change": round(change, 3),
            "source": "AKShare / 东方财富资金流估算"
        })
    if not rows:
        raise RuntimeError("AKShare 备用接口未返回有效数据")
    rows.sort(key=lambda x: x["flow"], reverse=True)
    return rows

def fetch_sector(kind):
    errors = []
    for provider in (fetch_eastmoney, fetch_akshare_backup):
        try:
            return provider(kind)
        except Exception as exc:
            errors.append(f"{provider.__name__}: {type(exc).__name__}: {exc}")
    raise RuntimeError("；".join(errors))

def make_alerts(rows):
    alerts = []
    for x in rows:
        if x["flow"] >= 10:
            alerts.append({
                "level": "in", "title": "较大净流入",
                "message": f'{x["name"]} 主力净流入估算约 {x["flow"]:.2f} 亿元。'
            })
        elif x["flow"] <= -10:
            alerts.append({
                "level": "out", "title": "较大净流出",
                "message": f'{x["name"]} 主力净流出估算约 {abs(x["flow"]):.2f} 亿元。'
            })
    return alerts[:20]

@app.get("/api/health")
def health():
    return {
        "ok": True, "service": "longhu-radar",
        "time": datetime.now(timezone.utc).isoformat()
    }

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
                        return {
                            "mode": "unavailable",
                            "source": "东方财富 / AKShare",
                            "updated_at": datetime.now(timezone.utc).isoformat(),
                            "data": [], "alerts": [], "error": str(exc)
                        }

    return {
        "mode": mode,
        "source": "东方财富公开行情接口（AKShare备用）",
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "data": rows,
        "alerts": make_alerts(rows),
        "disclaimer": "主力净流入为行情平台按成交规则估算的数据，并非交易所公布的真实账户资金；板块之间可能重叠，仅供参考。"
    }

@app.get("/")
def home():
    return FileResponse("index.html")

app.mount("/", StaticFiles(directory=".", html=True), name="web")