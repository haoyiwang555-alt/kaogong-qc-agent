---
name: image-recognition
description: NVIDIA NIM 图片识别适配（证据理解/截图质检/报告辅助/渲染图核验）。把 NIM 视觉输出归一化为 recognize_image 契约；支持 auto/multi/single/quality 模式、ROI 局部识别、图片压缩、结构化 bbox 可选提取（自动过滤退化框）、失败重试(指数退避最多3次)。视觉模型不参与几何/拓扑/属性计算判定，输出仅用于证据理解与人工复核。
version: 0.1.0
license: Apache-2.0
input: {image_ref: 绝对路径|URL|dataURI, task: "ocr"|"screenshot_audit"|"render_qa"|"evidence_verify"|"auto", mode?: "auto"|"multi"|"single", quality?: boolean, bbox?: boolean, prompt?: string, roi?: {x,y,w,h}(百分比)}
output: {task, mode, quality, model, elapsed_ms, items: [{type:"text"|"object"|"defect"|"chart", text?, bbox?: [x,y,w,h]百分比, confidence: 0~1, note?}], summary, evidence_uri?}
failure: 底层 NIM 调用失败时重试(指数退避,最多3次)后仍失败则返回 error_code/error_message 并退出码3；bbox 结构化提取失败自动降级为纯文本条目(不伪造坐标)。依赖 node + NVIDIA NIM CLI(scripts/nvidia_vision.mjs, 经环境变量 NVIDIA_VISION_CLI 或默认路径定位)，缺失时明确报错。
---


# image-recognition · NVIDIA NIM 图片识别适配 Skill

## 用途

把既有 NVIDIA NIM 视觉识别能力（`scripts/nvidia_vision.mjs`，Key 已配置）适配为统一契约
`recognize_image`，供前端（图片识别面板）与 Worker（如 kg-evidence 截图质检）共用。

**边界声明（与方案书 2.5 一致）**：视觉模型只做证据理解、截图质检、报告辅助、渲染图核验；
**不输出任何坐标级几何判定**，不替代 GDAL/PostGIS 的确定性计算。模型返回的 bbox 仅作为
UI 人工复核标注，且经过有效性过滤；不可用时不伪造。

## 模式语义（如实标注耗时差异）

| mode | 语义 | 预期耗时 |
|---|---|---|
| auto（默认） | 11B 粗框架 → ising-31B 细节主力 | 约 10–20 s/张 |
| multi | 多个模型分别输出，供人工交叉核对 | 更慢 |
| single | 单模型快速输出 | 约 3–15 s |
| quality=true | auto 基础上追加 nemotron 深度分析 | 很慢（可能 1–3 分钟） |

## 任务提示词模板

| task | 场景 |
|---|---|
| ocr | 提取图中全部可见文字 |
| screenshot_audit | 界面截图质检（层级/布局/一致性 P0-P2） |
| render_qa | 渲染图核验（清晰度/完整性/标注可读） |
| evidence_verify | 证据核验（截图与描述一致性） |
| auto | 通用描述 + 明显问题 |

## 用法

```bash
# 直接调用（输出契约 JSON 到 stdout）
python run.py --request '{"image_ref":"D:/x.png","task":"screenshot_audit","mode":"auto"}'

# 带 ROI（百分比坐标，先裁剪再识别）
python run.py --request '{"image_ref":"D:/x.png","task":"ocr","mode":"single","roi":{"x":10,"y":20,"w":50,"h":40}}'

# 结构化 bbox 可选提取（较慢 +约15-30s；模型定位不可靠时会过滤并如实标注）
python run.py --request '{"image_ref":"D:/x.png","task":"screenshot_audit","mode":"auto","bbox":true}'

# 从文件读请求
python run.py --request-file req.json --out result.json
```

## 依赖定位（不提交外部脚本）

- `node`（必需）
- NVIDIA NIM CLI：`scripts/nvidia_vision.mjs`，优先取环境变量 `NVIDIA_VISION_CLI`；
  未设置时按默认候选路径探测（本机实际路径为
  `K:\项目\比赛\AI先锋未来人才大赛\scripts\nvidia_vision.mjs`，该脚本及其 .env 不提交仓库）。
- 图片预处理：Pillow（ROI 裁剪/尺寸压缩，长边 >2048 自动缩到 2048）。
- Key：NVIDIA_API_KEY 由 CLI 脚本从进程环境或该项目 .env 读取，Skill 不接触 Key。

## 失败处理

1. 底层 CLI 失败 → 整体重试，指数退避（1s、2s），最多 3 次。
2. 结构化 bbox 提取失败 → 降级为纯文本条目，note 标注"结构化提取失败，已降级为文本"。
3. bbox 有效性过滤：越界/全图/宽高占比≥95% 等退化框置为 null，note 如实标注。
4. 超时：单次 CLI 调用默认 420s（quality 模式可能更久），可 `--timeout` 覆盖。
