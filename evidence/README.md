# 考工 PoC 证据包说明 (2026-08-12, v3)

> 本目录内容为「考工 · 空间数据成果多 Agent 质检验收系统」初赛 PoC 的真实运行证据。
> 全部证据来自本机实际运行(AgentTeams 本地部署 + 合成数据 + 确定性 Skill), 未伪造任何输出。

## ★ 聊天驱动完整链路 (已真实跑通)

在 AgentTeams 房间内, 人类下发任务后各 Worker **真实执行了 Skill 脚本**:

| 节点 | 房间/证据 | 真实结果 |
|---|---|---|
| admin → kg-commander (任务拆解) | `worker_chat_kg_commander_decompose_v2.json` | 输出 5 图幅拆解计划, 用真实成员 kg-inspector/adjudicator/remediation 分工(检查→判定→风险门控整改→汇总@manager), 检查类别=topo/attr/completeness |
| → kg-inspector | `worker_chat_kg_inspector_run_checks.json` / 截图 `10_room_kg_inspector_exec.png` | 运行 `run_checks.py --mode inspect --unit A`, 汇报"检查项数量 4: case_whitespace/dangle/null_attr/overlap, 仅陈述事实, 未进行缺陷分级" |
| → kg-adjudicator | `worker_chat_kg_adjudicator_run_checks.json` / 截图 `11_room_kg_adjudicator_exec.png` | 运行 severity-grade, 汇报 `unit_score=87.0, batch_grade=良, findings=4, deduction=13.0` |
| → kg-remediation (risk-gate) | `worker_chat_kg_remediation_risk_gate.json` / 截图 `12_room_kg_remediation_exec.png` | 运行 risk-gate, 输出 `action act-afe76f79cf4e → L2, required_approver=L2, 未执行任何修改` |
| ★ 人类叫停 | `worker_chat_kg-remediation_human_stop.json` / 截图 `02_room_kg_remediation_hold.png` | "接边调整先别做，我要先确认原始数据" → **"已将 action-0007 设为 HOLD，暂停执行"** |

说明(诚实边界): 本 PoC 的 Skill 包以共享目录方式直投 Worker 容器(框架的 Manager/Dashboard 分发与 Nacos 注册中心为复赛内容); 检查脚本在 Worker 容器内真实执行(geopandas 由 pip 安装, 有容器日志与会话 JSONL 佐证)。kg-commander 首次拆解曾虚构不存在的 Worker 名, 已人工纠正后使用真实成员(见 v2 证据), 该现象如实保留在 v1 证据中。

## 六类证据对照

| # | 证据 | 文件 |
|---|------|------|
| 1 | Element 房间协作截图 | `screenshots/01~13_*.png` (登录/Team/拆解/检查执行/判定执行/整改执行/人类叫停) + `screenshots/05_qa_verdict_update_rejected.png` (数据库 UPDATE 被拒真实输出) |
| 2 | Matrix 消息导出 | `matrix-export-20260812-v3/` (官方脚本, 435 条消息 / 8 房间 / 7 会话 / 6 容器诊断, PII 脱敏) |
| 3 | Skill 调用日志 / Trace | `matrix-export-20260812-v3/container-logs/` + `worker_kg_*.log_tail.txt` + 会话 JSONL |
| 4 | QA-Ledger 数据快照 | `qa_ledger_snapshot_20260812.sql` / `qa_verdict_snapshot_20260812.csv` / `qa_ledger_verify_20260812.txt` (含 UPDATE/DELETE 被拒原文) |
| 5 | 自动生成的质检报告 | `report/qa_report.html` + `report/qa_report.pdf` |
| 6 | 演示录屏 | `video/kaogong-demo-20260812-full.mp4` (2 分 20 秒, 两段真实素材拼接: ① 真实 Element 界面 登录→拆解→检查→判定→风险门控→人类叫停; ② 证据浏览: 团队/各 Worker 房间→质检报告→QA-Ledger 台账; 原始素材 `kaogong-demo-20260812.webm` 95.5s 保留) |

## 关键运行数字 (PPT P8)

- 缺陷检出率 Recall = **100%** (21/21, 覆盖 topo/attr/completeness 7 类错误)
- 误报率 FP rate = **0%** (207 个干净要素 0 误报; 2 条"错误要素上的类型错配"单独列出)
- 单位成果平均检查耗时 = **4.35 s/图幅** (本机实测, `poc_run_snapshot/metrics.json`)

## 其他诚实边界

- 指标仅统计已实现 Skill 覆盖的错误类型; 其余类型(CRS/高程/几何有效性/位置精度)复赛实现。
- RuleSet v1.0.0 为手工预置规则集, 规范自动编译为复赛内容。
- full.mp4 为无旁白剪辑版(两段真实素材拼接, 未包含任何未真实发生的输出); 如需配音/真人重录可用 OBS 处理。
