# 考工 · 视觉识别网关（vision_gateway）

为纯静态 WebUI 提供跨进程调用 **NVIDIA NIM 图片识别** 的轻量 HTTP 网关。
输出统一 `recognize_image` 契约，每次调用写审计日志，支持 ROI 局部识别、图片压缩、
结构化 bbox（可选，自动过滤退化框）、失败重试与证据关联。

## 架构

```
WebUI (index.html, 纯静态 :8080)
   │ fetch + Bearer 令牌
   ▼
vision_gateway (FastAPI :8787)
   │ POST /api/vision/recognize
   ▼
skills/image-recognition/run.py   ← recognize_image 契约归一化
   │ node scripts/nvidia_vision.mjs（外部脚本，含 .env，不提交仓库）
   ▼
NVIDIA NIM (integrate.api.nvidia.com)
```

## 配置项

| 项 | 默认 | 说明 |
|---|---|---|
| 网关地址 | `http://127.0.0.1:8787` | 前端设置面板可改并持久化（localStorage） |
| 消费令牌 | `kaogong-demo-token` | 环境变量 `KAOGONG_VISION_TOKEN`；**演示外必须改** |
| NIM CLI | 自动探测 | 环境变量 `NVIDIA_VISION_CLI` 指向 `scripts/nvidia_vision.mjs` 实际路径 |
| NIM Key | 由 CLI 从进程环境/其项目 .env 读取 | 网关与仓库均不接触 Key |
| 证据白名单 | 项目 evidence/data/webui | 网关只读这些目录内的图片 |
| 额外 CORS | 无 | 环境变量 `VISION_ALLOWED_ORIGIN`（逗号分隔） |

## 启动命令

```bash
# 一键：网关 :8787 + 静态 WebUI :8080
powershell -ExecutionPolicy Bypass -File webui/vision_gateway/start.ps1

# 或分开启动
python webui/vision_gateway/app.py --port 8787          # 网关
cd webui && python -m http.server 8080                  # 静态 WebUI
```

浏览器打开 `http://127.0.0.1:8080/` → 导航「图片识别」。

## 模式语义（UI 如实标注）

| mode | 语义 | 预计耗时 |
|---|---|---|
| auto（默认） | 11B 粗框架 → ising-31B 细节主力 | 约 10–20 s |
| multi | 多模型分别输出（较慢） | 约 30–60 s |
| single | 单模型快速输出 | 约 3–15 s |
| quality=true | 追加 nemotron 深度（很慢） | 1–3 分钟 |

## 数据产物（evidence/vision/）

- `audit_log.jsonl`：每次调用的 trace_id / caller / task / mode / quality / 耗时 / 模型 / 状态
- `evidence_records.jsonl` + `evidence_<id>.json`：前端「写入 evidence-pack」生成的证据记录
- 全部为追加式；不修改历史证据 JSON。
