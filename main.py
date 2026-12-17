import os, time, threading, re, sqlite3
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from fastapi import FastAPI, Query, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fastapi.middleware.cors import CORSMiddleware

APP_VERSION = "0.8.0"
app = FastAPI(title="龙虎资金雷达 API", version=APP_VERSION)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

CACHE = {"industry": None, "concept": None}
LAST_FETCH = {"industry": 0, "concept": 0}
LOCK = threading.Lock()
RESONANCE_LOCK = threading.Lock()
RESONANCE_CACHE = {"industry": {"at": 0, "data": None}, "concept": {"at": 0, "data": None}}
TTL = max(60, int(os.getenv("CACHE_TTL_SECONDS", "300")))
CONCEPT_LIMIT = max(20, min(100, int(os.getenv("THS_CONCEPT_LIMIT", "60"))))
# Render 持久磁盘挂载到 /var/data 后，设置 DATA_DIR=/var/data。
DATA_DIR = os.getenv("DATA_DIR", ".")
os.makedirs(DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(DATA_DIR, "longhu_history.db")
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
USE_POSTGRES = bool(DATABASE_URL)

def pg_conn():
    if not USE_POSTGRES:
        raise RuntimeError("DATABASE_URL 未配置，无法连接 Neon PostgreSQL")
    return psycopg.connect(DATABASE_URL, connect_timeout=10, row_factory=dict_row)

def now_iso():
    return datetime.now(timezone.utc).isoformat()

def db_conn():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db_conn() as conn:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS sector_snapshots (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          kind TEXT NOT NULL,
          name TEXT NOT NULL,
          flow REAL NOT NULL,
          change REAL NOT NULL,
          source TEXT,
          captured_at TEXT NOT NULL
        )""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_snap_kind_name_time ON sector_snapshots(kind,name,captured_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_snap_time ON sector_snapshots(captured_at)")
init_db()

def save_snapshot(kind, rows):
    """仅在本次真实获取成功时保存；使用 Neon PostgreSQL 持久化。"""
    stamp = datetime.now(timezone.utc)
    trading_date = stamp.date()
    if USE_POSTGRES:
        values = [(kind, str(x.get("name","")), float(x.get("flow",0) or 0),
                   float(x.get("change",0) or 0), str(x.get("source","")), stamp,
                   trading_date, Jsonb(x)) for x in rows if x.get("name")]
        if values:
            with pg_conn() as conn:
                with conn.cursor() as cur:
                    cur.executemany(
                        """INSERT INTO capital_flow_snapshots
                        (category_type,name,flow,change_pct,source,captured_at,trading_date,raw_data)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (category_type,name,captured_at) DO NOTHING""",
                        values
                    )
                    cur.execute("DELETE FROM capital_flow_snapshots WHERE captured_at < now() - interval '30 days'")
        return stamp.isoformat()
    values = [(kind, str(x.get("name","")), float(x.get("flow",0) or 0),
               float(x.get("change",0) or 0), str(x.get("source","")), stamp.isoformat())
              for x in rows if x.get("name")]
    if values:
        with db_conn() as conn:
            conn.executemany(
                "INSERT INTO sector_snapshots(kind,name,flow,change,source,captured_at) VALUES(?,?,?,?,?,?)",
                values
            )
    return stamp.isoformat()

def history_rows(kind, name=None, limit=12):
    if USE_POSTGRES:
        with pg_conn() as conn:
            with conn.cursor() as cur:
                if name:
                    cur.execute(
                        """SELECT name,flow,change_pct AS change,source,captured_at
                        FROM capital_flow_snapshots WHERE category_type=%s AND name=%s
                        ORDER BY captured_at DESC,id DESC LIMIT %s""",
                        (kind, name, limit)
                    )
                else:
                    cur.execute(
                        """SELECT name,flow,change_pct AS change,source,captured_at
                        FROM capital_flow_snapshots WHERE category_type=%s
                        ORDER BY captured_at DESC,id DESC LIMIT %s""",
                        (kind, limit)
                    )
                return cur.fetchall()
    with db_conn() as conn:
        if name:
            rows = conn.execute(
                "SELECT name,flow,change,source,captured_at FROM sector_snapshots WHERE kind=? AND name=? ORDER BY id DESC LIMIT ?",
                (kind, name, limit)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT name,flow,change,source,captured_at FROM sector_snapshots WHERE kind=? ORDER BY id DESC LIMIT ?",
                (kind, limit)
            ).fetchall()
    return [dict(x) for x in rows]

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
        rows.append({"name": name, "flow": round(number(r.get("净流入")), 3),
                     "change": round(number(r.get("涨跌幅")), 3),
                     "source": "同花顺行业板块公开数据（净流入估算，亿元）"})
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
    return {"name": name, "flow": round(number(values.get(flow_key)), 3),
            "change": round(number(values.get(change_key)), 3) if change_key else 0.0,
            "source": "同花顺概念板块公开数据（净流入估算，亿元）"}

def ths_concept():
    import akshare as ak
    names_df = ak.stock_board_concept_name_ths()
    if names_df is None or names_df.empty or "name" not in names_df.columns:
        raise RuntimeError("同花顺概念板块名称接口返回空数据")
    names = [str(x).strip() for x in names_df["name"].tolist() if str(x).strip()]
    names = names[:CONCEPT_LIMIT]
    rows, errors = [], 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(_ths_concept_one, ak, name): name for name in names}
        try:
            for future in as_completed(futures, timeout=100):
                try:
                    item = future.result()
                    if item:
                        rows.append(item)
                except Exception:
                    errors += 1
        except TimeoutError:
            errors += len([f for f in futures if not f.done()])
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

COLLECTOR_INTERVAL = max(300, int(os.getenv("COLLECTOR_INTERVAL_SECONDS", "900")))

def collector_loop():
    """服务运行期间每15分钟主动采集行业/概念快照，减少依赖用户手动刷新。"""
    while True:
        for kind in ("industry", "concept"):
            try:
                with LOCK:
                    rows = fetch_sector(kind)
                    CACHE[kind] = rows
                    LAST_FETCH[kind] = time.time()
                    try:
                        save_snapshot(kind, rows)
                    except Exception as db_exc:
                        print(f"[collector] {kind} history save failed: {type(db_exc).__name__}: {db_exc}", flush=True)
            except Exception as exc:
                print(f"[collector] {kind} fetch failed: {type(exc).__name__}: {exc}", flush=True)
        time.sleep(COLLECTOR_INTERVAL)

@app.on_event("startup")
def start_collector():
    worker = threading.Thread(target=collector_loop, name="capital-flow-collector", daemon=True)
    worker.start()

def make_alerts(rows):
    alerts = []
    for x in rows:
        if x["flow"] >= 10:
            alerts.append({"level":"in","title":"较大净流入","message":f'{x["name"]} 主力净流入估算约 {x["flow"]:.2f} 亿元。'})
        elif x["flow"] <= -10:
            alerts.append({"level":"out","title":"较大净流出","message":f'{x["name"]} 主力净流出估算约 {abs(x["flow"]):.2f} 亿元。'})
    return alerts[:20]

def build_analysis(kind, rows):
    result = []
    for item in rows:
        hist = history_rows(kind, item["name"], 8)
        # 历史查询按时间倒序。仅用至少3条真实独立快照判断连续性。
        flows = [float(x["flow"]) for x in hist]
        enough = len(flows) >= 3
        streak = 0
        direction = "insufficient_history"
        if enough:
            sign = 1 if flows[0] > 0 else (-1 if flows[0] < 0 else 0)
            direction = "inflow" if sign > 0 else ("outflow" if sign < 0 else "flat")
            if sign:
                for value in flows:
                    if (value > 0 and sign > 0) or (value < 0 and sign < 0):
                        streak += 1
                    else:
                        break
        flow = float(item.get("flow", 0) or 0)
        change = float(item.get("change", 0) or 0)
        signals = []
        if flow >= 10:
            signals.append("单次大额净流入")
        elif flow <= -10:
            signals.append("单次大额净流出")
        if enough and streak >= 3 and direction == "inflow":
            signals.append("连续3次及以上净流入")
        elif enough and streak >= 3 and direction == "outflow":
            signals.append("连续3次及以上净流出")
        if flow > 0 and change > 0:
            signals.append("资金与涨幅同向")
        score = min(100, max(0, round(35 + min(abs(flow), 20) * 1.5 + (10 if flow > 0 and change > 0 else 0)
                                                   + (10 if enough and streak >= 3 and direction == "inflow" else 0))))
        result.append({**item, "history_count":len(hist), "history_status":"ready" if enough else "insufficient_history",
                       "streak_direction":direction, "streak_count":streak if enough else None,
                       "score":score, "signals":signals,
                       "analysis_note":"连续性基于本服务实际保存的独立成功快照；历史不足3条时不判断连续流入/流出。"})
    result.sort(key=lambda x:(x["score"], x["flow"]), reverse=True)
    return result

@app.get("/api/health")
def health():
    if USE_POSTGRES:
        with pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS n, MAX(captured_at) AS latest FROM capital_flow_snapshots")
                stats = cur.fetchone()
        return {"ok":True,"service":"longhu-radar","version":app.version,"time":now_iso(),
                "database":"Neon PostgreSQL","history_records":stats["n"],"latest_snapshot":stats["latest"]}
    with db_conn() as conn:
        count = conn.execute("SELECT COUNT(*) FROM sector_snapshots").fetchone()[0]
    return {"ok":True,"service":"longhu-radar","version":app.version,"time":now_iso(),
            "database":"SQLite fallback","history_records":count,"database_path":DB_PATH,
            "storage_note":"当前使用本地 SQLite，容器重建后历史可能丢失。"}

@app.get("/api/sectors")
def sectors(type: str = Query("industry", pattern="^(industry|concept)$")):
    now = time.time()
    cached = CACHE[type]
    history_saved = False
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
                    try:
                        save_snapshot(type, rows)
                        history_saved = True
                    except Exception as db_exc:
                        print(f"[api] {type} history save failed: {type(db_exc).__name__}: {db_exc}", flush=True)
                except Exception as exc:
                    if cached:
                        rows, mode = cached, "stale"
                    else:
                        return {"mode":"unavailable","source":"同花顺（主）/ 东方财富（备用）",
                                "updated_at":now_iso(),"data":[],"alerts":[],"error":str(exc)}
    return {"mode":mode,"source":rows[0].get("source","公开行情数据") if rows else "无",
            "updated_at":now_iso(),"data":rows,"alerts":make_alerts(rows),
            "disclaimer":"板块资金净流入为行情平台按成交规则估算的数据，并非交易所公布的真实账户资金；概念板块本次最多抓取配置数量，板块之间可能重叠，仅供参考。",
            "history_saved": history_saved}

@app.get("/api/analysis")
def analysis(type: str = Query("industry", pattern="^(industry|concept)$")):
    # 优先使用已有缓存，避免分析页额外重复请求上游。
    rows = CACHE[type]
    mode = "cache"
    if not rows:
        response = sectors(type)
        rows = response.get("data", [])
        mode = response.get("mode", "unavailable")
    if not rows:
        return {"mode":"unavailable","type":type,"data":[],"message":"当前没有可分析的真实行情数据。"}
    return {"mode":mode,"type":type,"data":build_analysis(type, rows),
            "message":"评分为规则化观察指标，不是收益预测或买卖建议。历史不足3次真实快照的板块会显示“历史积累中”。"}

def build_resonance(kind, sector_limit=5, stock_limit=20):
    """把资金净流入靠前的板块与全市场个股主力净流入排名做交集。"""
    cached = RESONANCE_CACHE[kind]
    if cached["data"] and time.time() - cached["at"] < 900:
        return {**cached["data"], "mode": "cache"}
    with RESONANCE_LOCK:
        cached = RESONANCE_CACHE[kind]
        if cached["data"] and time.time() - cached["at"] < 900:
            return {**cached["data"], "mode": "cache"}
        import akshare as ak
        boards = CACHE[kind]
        if not boards:
            boards = fetch_sector(kind)
            CACHE[kind] = boards
            LAST_FETCH[kind] = time.time()
        leaders = [x for x in sorted(boards, key=lambda x: float(x.get("flow", 0)), reverse=True)
                   if float(x.get("flow", 0)) > 0][:sector_limit]
        if not leaders:
            return {"mode":"live","type":kind,"data":[],"message":"当前没有净流入为正的板块，暂不生成共振名单。"}
        rank_fn = getattr(ak, "stock_fund_flow_individual_rank_em", None)
        if rank_fn is None:
            rank_fn = getattr(ak, "stock_individual_fund_flow_rank", None)
        if rank_fn is None:
            raise RuntimeError("当前 AkShare 版本没有可用的个股主力资金排名接口")
        rank_df = rank_fn(indicator="今日")
        if rank_df is None or rank_df.empty:
            raise RuntimeError("个股主力资金排名接口未返回数据")
        columns = list(rank_df.columns)
        code_col = next((x for x in columns if str(x) in ("代码","股票代码","证券代码")), None)
        name_col = next((x for x in columns if str(x) in ("名称","股票名称","证券名称")), None)
        flow_col = next((x for x in columns if "主力净流入" in str(x) and "净额" in str(x)), None)
        if flow_col is None:
            flow_col = next((x for x in columns if "主力净流入" in str(x)), None)
        change_col = next((x for x in columns if "涨跌幅" in str(x)), None)
        if not code_col or not name_col or not flow_col:
            raise RuntimeError("个股资金排名字段发生变化，暂时无法安全匹配")
        stock_map = {}
        for _, row in rank_df.iterrows():
            code = str(row.get(code_col, "")).strip().split(".")[0].zfill(6)
            if not code or code == "000nan":
                continue
            flow_yi = number(row.get(flow_col)) / 100000000
            if flow_yi <= 0:
                continue
            stock_map[code] = {"code":code,"name":str(row.get(name_col,"")).strip(),
                               "flow":round(flow_yi,3),
                               "change":round(number(row.get(change_col)),3) if change_col else 0.0}
        def get_components(board_name):
            fn = ak.stock_board_industry_cons_em if kind == "industry" else ak.stock_board_concept_cons_em
            df = fn(symbol=board_name)
            if df is None or df.empty:
                return board_name, set()
            code_key = next((x for x in df.columns if str(x) in ("代码","股票代码","证券代码")), None)
            if not code_key:
                return board_name, set()
            return board_name, {str(x).strip().split(".")[0].zfill(6) for x in df[code_key].tolist() if str(x).strip()}
        components = {}
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = [pool.submit(get_components, x["name"]) for x in leaders]
            for future in as_completed(futures, timeout=75):
                try:
                    name, codes = future.result()
                    components[name] = codes
                except Exception as exc:
                    print(f"[resonance] constituent fetch failed: {type(exc).__name__}: {exc}", flush=True)
        result = []
        for board in leaders:
            matches = [stock_map[code] for code in components.get(board["name"], set()) if code in stock_map]
            matches.sort(key=lambda x:x["flow"], reverse=True)
            result.append({"sector":board["name"],"sector_flow":board["flow"],
                           "sector_change":board["change"],"stock_count":len(matches),
                           "stocks":matches[:stock_limit]})
        payload = {"type":kind,"data":result,"source":"板块成分股与东方财富个股主力资金排名交集（估算）",
                   "captured_at":now_iso(),
                   "disclaimer":"只展示板块净流入为正且成分股主力资金净流入为正的交集；个股资金为第三方估算值，非真实账户流水。"}
        RESONANCE_CACHE[kind] = {"at":time.time(),"data":payload}
        return {**payload,"mode":"live"}

@app.get("/api/resonance")
def resonance(type: str = Query("industry", pattern="^(industry|concept)$")):
    try:
        return build_resonance(type)
    except Exception as exc:
        return {"mode":"unavailable","type":type,"data":[],
                "message":"当前无法可靠生成板块与个股共振名单："+str(exc)[:240]}

@app.get("/api/history")
def history(type: str = Query("industry", pattern="^(industry|concept)$"),
            name: str = Query(..., min_length=1, max_length=80),
            limit: int = Query(20, ge=1, le=100)):
    rows = history_rows(type, name, limit)
    return {"type":type,"name":name,"count":len(rows),"data":rows,
            "history_status":"ready" if len(rows)>=3 else "insufficient_history"}

@app.get("/")
def home():
    return FileResponse("index.html")

app.mount("/", StaticFiles(directory=".", html=True), name="web")