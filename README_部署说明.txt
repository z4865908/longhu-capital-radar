
龙虎资金雷达 0.5.0 后端升级包

本包只替换仓库根目录的 main.py，兼容现有手机前端和原有 API。
新增：
- SQLite 保存每次成功的 live 行业/概念快照；cache/stale 不重复保存。
- GET /api/analysis?type=industry|concept：评分、资金与涨幅同向、连续流入/流出观察。
- GET /api/history?type=industry|concept&name=板块名称&limit=20：查看指定板块历史。
- /api/health 增加历史条数和数据库路径。

注意：
1. 历史连续性至少需要 3 次独立成功快照；升级前没有历史，初期显示“历史积累中”是正常的。
2. 当前 Render 配置没有声明 Persistent Disk。未挂载持久磁盘时，容器重建/重新部署可能清空 SQLite 历史。
3. 若已在 Render 为服务挂载持久磁盘到 /var/data，请设置环境变量 DATA_DIR=/var/data。若没有磁盘，先按当前目录运行也可测试，但历史仅是临时存储。
4. 资金流是第三方估算值，不是交易所真实账户流水。
5. 龙头股/成分股共振尚未接入，本版不会编造个股名单；下一步需要单独验证真实成分股数据源。
部署：替换 GitHub 仓库根目录 main.py，提交后在 Render Manual Deploy。