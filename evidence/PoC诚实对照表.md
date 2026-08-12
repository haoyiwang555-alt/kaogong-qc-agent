# 考工 PoC · 诚实对照表（实际做到 vs 方案设计）

> 用途: PPT「当前进展」页 / 方案书第七章更新。参照《PoC实施计划与证据清单》第八节格式。
> 日期: 2026-08-12 · 依据: 04_项目源码/evidence 内真实证据

| 能力 | 方案设计 | 初赛 PoC 实际状态 | 证据 |
|---|---|---|---|
| 多 Agent 在 AgentTeams 上协作 | 1 Manager + 7 Worker | ✅ 已跑通: Manager + 4 Worker(commander/inspector/adjudicator/remediation), Team Active, 2 Human | `evidence/matrix-export-20260812-v3/`、截图 |
| 任务拆解(commander) | 拆 Project/Task 图 | ✅ 已跑通: kg-commander 输出 5 图幅拆解计划并分配真实成员(首次虚构已纠正) | `worker_chat_kg_commander_decompose_v2.json` |
| 拓扑/属性/接边检查 Skill | 8 个 L2 检查 Skill | ✅ 已实现 3 个: topo-consistency / attr-conformance / completeness-check(在 Worker 容器内真实执行) | `skills/`、`worker_chat_kg_inspector_run_checks.json` |
| 错误定级与质量评分 | severity-grade + score-compute | ✅ 已实现并落库(qa_verdict 仅 INSERT) | `worker_chat_kg_adjudicator_run_checks.json`、`qa_ledger_verify_20260812.txt` |
| 风险门控 | risk-gate | ✅ 已实现 fail-closed(L1/L2/L3), Worker 真实调用 | `worker_chat_kg_remediation_risk_gate.json` |
| L1 自动整改 + L2 人类审批拦截 | safe-fix + 审批 | ⚠️ 部分: risk-gate 判级+人类叫停 HOLD 已跑通; L1 自动整改脚本未接入 Worker(复赛) | `worker_chat_kg-remediation_human_stop.json` |
| ★ 人类叫停 | 杀手镜头 | ✅ 真实发生: "接边调整先别做" → action-0007 置 HOLD | 截图 `02_room_kg_remediation_hold.png` |
| 判定不可篡改 | qa_verdict 只读追加 | ✅ 数据库触发器禁止 UPDATE/DELETE, 实测报错 | `qa_ledger_verify_20260812.txt` |
| 证据链(坐标+台账+trace) | evidence-pack | ✅ 简化版: 坐标+属性快照+渲染图 | `poc_run_snapshot/`、`evidence_pack` 输出 |
| 质检报告 | report-render | ✅ HTML+PDF 已生成 | `evidence/report/qa_report.pdf` |
| 规范自动编译 RuleSet | ruleset-compile ★ | ⏳ 设计完成, PoC 用**手工预置规则集 v1.0.0**, 复赛实现 | `deploy/ruleset_v1.0.0.json`(source_clause 为占位引文) |
| Nacos Skill 注册中心与灰度发布 | 生命周期治理 | ⏳ 设计完成, 复赛实现(本次为直投共享目录) | — |
| PolarDB / RocketMQ / LoongSuite | 生产选型 | ⏳ 设计完成, PoC 用开源 PostgreSQL+PostGIS+pgvector 等价替代; RocketMQ 复赛引入 | `deploy/qa_ledger_ddl.sql` |
| 其余检查类型(spatial-reference / geom-validity / positional-accuracy / raster...) | 8 个 L2 | ⏳ 设计完成, 复赛实现(数据集已含对应错误与 groundtruth) | `data/output/groundtruth.json` |

## 四项实测指标 (PPT P8, 以本项目实测为准)

| 指标 | 实测值 | 口径 |
|---|---|---|
| 单位成果(图幅)平均检查耗时 | **4.35 s/图幅** | topo+attr+completeness 全批, 本机 Docker Desktop |
| 缺陷检出率 Recall | **100%** (21/21) | 已实现 3 类 Skill 覆盖的 7 类错误 |
| 误报率 FP rate | **0%** (0/207 干净要素) | 干净要素误报; 另有 2 条错误要素上的类型错配单独列出 |
| 经验资产化率 | 未测(复赛) | 需 case-distill 蒸馏统计 |

> 不写任何无来源行业统计; 方案中"提效 X%"等表述均以本表实测替代。
