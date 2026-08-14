# 考工 KaoGong · PoC 源码包

> GOAI 全球大赛 · 赛道一「新智基座 Agent Infra」· 空间数据成果多 Agent 质检验收系统
> 本目录为初赛 PoC 的可复现代码与证据。合规声明: 全部数据为**自造合成数据**, 不包含真实测绘成果。

## 目录

```
data/
  generate_golden.py      生成 5 图幅合成数据 + 注入 12 类错误 + groundtruth.json
  verify_golden.py        校验数据与 groundtruth 一致性 (PASS)
  output/                 生成的 gpkg / groundtruth / manifest / PoC 运行快照
skills/
  topo-consistency/       悬挂线/伪结点/面重叠 (确定性)
  attr-conformance/       必填空值/编码表值域/大小写空格 (确定性)
  completeness-check/     接边裂缝 (确定性)
  severity-grade/         定级 + 评分 + 写 qa_verdict(仅 INSERT)
  risk-gate/              动作风险门控 (L1/L2/L3, fail-closed)
  evidence-pack/          证据打包(坐标+属性快照+可选渲染图)
  report-render/          质检报告渲染 (HTML+PDF)
deploy/
  qa_ledger_ddl.sql       QA-Ledger 8 表 + ★qa_verdict 只读追加触发器
  verify_qa_ledger.sql    关键验证(UPDATE/DELETE 被拒原文)
  ruleset_v1.0.0.json     预置规则集(12+ 条, 带 source_clause 占位引文)
  kaogong-team.yaml       AgentTeams 声明式资源(4 Worker + Team + 2 Human)
eval/
  run_pipeline.py         离线全链路(检查→定级→证据)
  evaluate.py             Recall / FP rate / 平均耗时
evidence/                 六类证据 + 说明 README
webui/
  index.html              考工演示 WebUI(单页, iOS/macOS 质感, 决赛现场 Demo 用)
  views/qa_report.html    自动质检报告页
  views/qa_ledger.html    QA-Ledger 判定台账页
  vision_gateway/         NVIDIA NIM 图片识别本地网关(FastAPI, 令牌鉴权+审计+证据关联)
skills/
  image-recognition/      图片识别适配 Skill(recognize_image 契约, 供前端/Worker 共用)
tests/
  test_image_recognition.py  Skill+网关 pytest(16 用例, mock, 不依赖真实 NIM)
```

## 图片识别（NVIDIA NIM）

> 2026-08-14 新增。链路：**上传 → 识别 → 标注 → 关联证据**。
> 视觉模型仅用于证据理解/截图质检/报告辅助/渲染图核验，**不参与几何/拓扑/属性计算判定**。

```bash
# 一键启动（网关 :8787 + 静态 WebUI :8080）
powershell -ExecutionPolicy Bypass -File webui/vision_gateway/start.ps1

# 或分开
python webui/vision_gateway/app.py --port 8787
cd webui && python -m http.server 8080
```

浏览器打开 `http://127.0.0.1:8080/` → 导航「图片识别」。
- 默认令牌 `kaogong-demo-token`（环境变量 `KAOGONG_VISION_TOKEN` 覆盖，演示外必改）；
- 每次识别写 `evidence/vision/audit_log.jsonl`；「写入 evidence-pack」生成 `evidence/vision/evidence_<id>.json`（追加式，不改历史证据）；
- 模式语义：auto 约 10–20s / single 约 3–15s / multi 更慢 / quality 1–3 分钟（UI 如实标注）；
- 结构化 bbox 为可选开关，模型定位不可靠时自动过滤并如实标注，不伪造坐标；
- 引擎说明：当前可用引擎为 **NVIDIA NIM**；MiMo V2.5 直连 API 实测 403 不可用（见根目录 CHANGELOG.md v0.2.0）。

测试与指标：
```bash
python -m pytest tests/ -q                      # 16 passed
python ../eval/evaluate.py --measure-time       # 从项目根目录运行（Recall/FP/耗时）
```


## 演示 WebUI(决赛现场 Demo)

纯静态, 零依赖, 直接以任意静态服务器打开 `webui/index.html` 即可:

```bash
cd webui
# 方式一(python 内置)
python -m http.server 8080
# 方式二(node)
npx http-server -p 8080
```

浏览器访问 `http://127.0.0.1:8080/`。内含: 多 Agent 状态(4 Worker + 2 Human)、任务拆解八步流程、23 条 finding(坐标级)、质量评分(87.0/良)、QA-Ledger 台账、风险门控 L0–L3 与人类叫停真实消息、团队介绍。数据全部来自 `evidence/poc_run_snapshot/` 与 `data/output/poc_run/` 的真实运行输出。

## 快速复现

1. **数据**: `python data/generate_golden.py && python data/verify_golden.py`
2. **数据库**: `docker run -d --name kaogong-db -e POSTGRES_PASSWORD=Kaogong2026 -e POSTGRES_USER=kaogong -e POSTGRES_DB=qa_ledger -p 5432:5432 postgis/postgis:16-3.4`
   (容器内 `apt-get install postgresql-16-pgvector` 后) 执行 `deploy/qa_ledger_ddl.sql`
3. **流水线**: `python eval/run_pipeline.py --render`
4. **指标**: `python eval/evaluate.py --measure-time`
5. **AgentTeams**: 本地部署 AgentTeams 后 `bash install/agentteams-apply.sh -f deploy/kaogong-team.yaml`

## 环境备注(2026-08-12)

- AgentTeams 运行于 Docker Desktop; LLM 为 NVIDIA NIM(`openai/gpt-oss-120b`, 经 Higress 网关)。
- Docker 镜像拉取依赖本机 relay(`99_工具与归档/01_脚本/docker-proxy-relay.py`, 7898→7897)。
- Clash Verge 节点为 🇭🇰 香港Y03(IEPL), 并加了 `cr.aliyuncs.com` 代理规则(可回退)。
- 登录: Element http://127.0.0.1:18088 (admin / Kaogong2026); 数据库 kaogong / Kaogong2026。
