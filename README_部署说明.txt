龙虎资金雷达 0.8.0 版本说明

当前部署：
- 手机网页：Render Web Service
- 代码仓库：GitHub main 分支
- 历史数据库：Neon PostgreSQL（Render 环境变量 DATABASE_URL）
- 数据来源：同花顺公开行情接口，失败时尝试东方财富公开行情接口
- 历史快照：每次成功获取真实行情时写入 Neon；cache/stale 不重复记为新快照
- 自动采集：服务运行期间后台每 15 分钟采集行业和概念板块
- 数据保留：自动清理 30 天以前的板块快照

主要 API：
- GET /api/health：服务版本、数据库类型、历史记录数量
- GET /api/sectors?type=industry|concept：板块资金排行
- GET /api/analysis?type=industry|concept：强度评分、历史连续性与观察信号
- GET /api/history?type=industry|concept&name=板块名称&limit=20：单板块历史快照
- GET /api/resonance?type=industry|concept：板块与成分股主力资金同向匹配

手机端功能：
- 资金雷达：行业/概念板块资金排行、流入流出筛选
- 异动预警：单次大额资金异动与历史连续流入/流出提示
- 趋势分析：资金强度评分、历史快照数量、连续性状态
- 龙头股共振：板块资金流入与成分股主力净流入交集
- 设置：刷新频率和板块类型保存在手机浏览器

数据说明：
1. 板块和个股资金流是行情平台根据成交数据估算的指标，不是交易所公布的真实账户流水。
2. 历史连续性至少需要 3 次独立成功快照；新部署初期显示“历史积累中”属于正常情况。
3. 概念板块成分可能重叠；同一只股票可能同时属于多个概念。
4. 龙头股共振接口需依赖 AkShare 的板块成分股及个股资金排名接口；上游不可用时页面会明确提示，不会伪造名单。
5. 自动采集线程只在 Render Web Service 实例运行时工作。Render Free 服务在长时间无访问后会休眠；休眠期间不会后台采集。要实现全天候不间断采集，需要常驻付费实例或独立定时任务。
6. Neon 数据表 public.capital_flow_snapshots 使用唯一约束避免同一板块同一时间重复记录。

部署依赖：
- requirements.txt 包含 psycopg[binary]，用于 Neon PostgreSQL。
- Render 必须配置 DATABASE_URL，当前服务已存在该变量。
- 不要把数据库连接字符串提交到 GitHub 或写入前端文件。

资金评分、连续性和共振均为观察工具，不是收益预测或买卖建议。
