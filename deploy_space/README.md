# 考工 KaoGong · 空间数据成果多 Agent 质检验收系统

GOAI 全球大赛 · 赛道一「新智基座 Agent Infra」 · 中国地质大学（武汉）· 考工团队

## 这是什么

基于 AgentTeams 的多 Agent 空间数据质检/验收系统。Leader 统领规范、检查、判定、整改、
归档等 7 类角色的分工；用 GDAL/PostGIS 做确定性计算，判定写入 QA-Ledger 台账（只读追加、
触发器禁止 UPDATE/DELETE），风险门控 L0–L3，L2 及以上高风险动作需人类在 Matrix 房间审批。

本创空间提供**双入口**：

1. **静态 WebUI 演示**（`/webui/index.html`）
   - 多 Agent 协作状态、8 步任务拆解、23 条 finding、质量评分 87.0/良
   - QA-Ledger 台账、风险门控 L0–L3、人类叫停真实消息、团队介绍
2. **Gradio 后端页**（`/`）
   - 展示离线合成数据流水线的真实运行指标与判定明细
   - 提供"运行"按钮（读取预置真实快照）

## 数据与合规（重要，如实说明）

- 全部数据为**自造合成数据**（EPSG:4547/4548，5 图幅，注入 12 类错误 + groundtruth），
  **不含任何真实/涉密测绘成果**，可安全公开演示。
- **前端为静态演示**；**后端为离线合成数据流水线**，本空间展示其 2026-08-12 真实运行的结果快照。
- 完整 Skill 重跑需 GDAL/PostGIS 环境（geopandas 等），为满足创空间资源配置的轻量约束，
  本空间**未安装**这些重型 GIS 依赖，故"运行"按钮输出与离线真实运行一致的结果，不夸大能力。

## 目录结构

```
├── app.py            # Gradio 入口（FastAPI 挂载 /webui 静态 + Gradio 流水线页）
├── requirements.txt  # gradio / fastapi / uvicorn
├── README.md
├── webui/            # 静态演示前端（自包含，无外部依赖）
│   ├── index.html
│   └── views/{qa_report.html, qa_ledger.html}
└── data/             # 预置真实运行数据（metrics / verdicts / findings）