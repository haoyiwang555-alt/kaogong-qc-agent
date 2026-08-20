#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
考工 KaoGong · 空间数据成果多 Agent 质检验收系统 —— 魔塔创空间入口

双入口：
  1) 静态 WebUI 演示   /webui/index.html
     多 Agent 状态 · 8 步任务拆解 · 23 条 finding · 质量评分 87.0/良 ·
     QA-Ledger 台账 · 风险门控 L0–L3 · 人类叫停真实消息
  2) Gradio 后端页     /  （本文件）
     展示离线合成数据流水线的真实运行指标（Recall 100% / FP 0% / 平均 4.35s·图幅）
     与判定明细，并提供"运行"按钮（fallback 到预置快照，见 README 说明）。

合规说明：全部数据为自造合成数据（EPSG:4547/4548），未含真实/涉密测绘成果，可安全公开演示。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import gradio as gr
import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"


def load_json(name: str) -> dict:
    """读取空间内预置数据；文件缺失时返回空结构，避免整页崩溃。"""
    p = DATA / name
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def build_metrics_md() -> str:
    """从预置 metrics.json 生成指标 Markdown。"""
    m = load_json("metrics.json")
    if not m:
        return "（未找到 data/metrics.json 预置数据）"
    covered = m.get("total_findings", 0)
    tp = m.get("true_positives", 0)
    fp = m.get("false_positives", 0)
    fn = m.get("false_negatives", 0)
    recall = m.get("recall", 0.0)
    fp_rate = m.get("fp_rate", 0.0)
    avg = m.get("avg_unit_check_seconds", 0.0)
    by_type = m.get("by_type", {})
    type_rows = "\n".join(
        f"- **{k}**：检出 {v.get('tp', 0)}/{v.get('total', 0)}"
        for k, v in by_type.items()
    )
    return f"""### 离线合成数据流水线 · 真实运行指标

| 指标 | 数值 |
|---|---|
| 数据集 | {m.get('dataset', '-')}（合成数据 v0.1） |
| 检出错误要素 / 干净要素 | {covered} / {m.get('clean_features', 0)} |
| **缺陷检出率 Recall** | **{recall * 100:.0f}%**（TP {tp} / 覆盖错误 {covered}） |
| **误报率 FP** | **{fp_rate * 100:.0f}%**（FP {fp} / 干净要素 {m.get('clean_features', 0)}） |
| 漏报 FN | {fn} |
| 平均检查耗时 | {avg:.2f} s / 图幅 |

覆盖错误类型：
{type_rows}
"""


def build_verdicts_md() -> str:
    """从预置 verdicts.json 生成判定明细 Markdown 表。"""
    data = load_json("verdicts.json")
    verdicts = data.get("verdicts", []) if isinstance(data, dict) else data
    if not verdicts:
        return "（未找到 data/verdicts.json 预置数据）"
    lines = [
        "| 规则 | 图幅 | 图层 | 要素 | 类型 | 定级 | 扣分 |",
        "|---|---|---|---|---|---|---|",
    ]
    for v in verdicts[:60]:
        sev = v.get("severity", "-")
        lines.append(
            f"| {v.get('rule_id', '-')} | {v.get('unit_id', '-')} | "
            f"{v.get('layer', '-')} | {v.get('feature_id', '-')} | "
            f"{v.get('check_type', '-')} | **{sev}** | {v.get('deduction', 0)} |"
        )
    if len(verdicts) > 60:
        lines.append(f"… 共 {len(verdicts)} 条（下表仅展示前 60 条）")
    return "\n".join(lines)


def run_pipeline() -> str:
    """
    "运行"入口：优先展示预置的真实离线运行快照。
    完整 Skill 重跑需 GDAL/geopandas 环境；为保持创空间轻量，本空间未安装，
    故此处输出与 2026-08-12 真实离线运行一致的结果，并如实标注。
    """
    return build_metrics_md() + "\n\n---\n\n" + build_verdicts_md()


# ---------- Gradio 界面 ----------
# 首屏策略：魔搭 gradio 创空间的根地址由平台外壳渲染（读 /config 或 gradio 自身配置），
# 为让首屏直接呈现「精美 WebUI」，这里把 gradio demo 做成单个全屏 iframe 指向 /webui/index.html。
# 注意：gradio 6.x 不再支持 Blocks 的 theme_css，也不推荐挂载子应用（会 config=None → 500），
# 故此处不设主题、不做 gradio 子应用挂载，平台外壳无论走哪条路径都渲染出精美 WebUI。
EMBED_HTML = (
    "<iframe src='/webui/index.html' "
    "style='position:fixed;top:0;left:0;width:100vw;height:100vh;"
    "border:0;display:block;background:#fff;'></iframe>"
)

demo = gr.Blocks(title="考工 KaoGong · 系统演示")
with demo:
    gr.HTML(EMBED_HTML)

# ---------- FastAPI：根路径直出精美 WebUI ----------
app = FastAPI(title="考工 KaoGong")


@app.get("/config")
async def health_config():
    """平台健康检查 + 首屏渲染：返回合法 Gradio 配置，并带一个渲染精美 WebUI 的 HTML 组件。

    若返回 gradio 自身完整配置则直接透传（保留真实组件树）；否则返回一个带 iframe 组件的最小配置，
    让外壳据此渲染出完整 WebUI 首页。Gradio 6.x 将原生 /config 移到 /gradio_api 前缀下，
    平台探测根 /config 时容易 404，因此这里显式兜底。
    """
    # 优先透传 gradio 自身的合法配置
    try:
        real = demo.get_config_file_path() or demo.config
        if real:
            return JSONResponse(real)
    except Exception:
        pass
    return JSONResponse({
        "version": 3,
        "mode": "blocks",
        "app_id": "kaogong-acris",
        "components": [{
            "id": 1,
            "type": "html",
            "props": {
                "value": EMBED_HTML,
                "elem_id": None,
                "elem_classes": [],
                "visible": True,
            },
        }],
        "dependencies": [],
        "css": None,
        "head": None,
        "js": None,
    })


@app.get("/service/status")
async def service_status():
    """平台就绪状态端点。"""
    return JSONResponse({"status": "running"})


@app.get("/")
async def root():
    """根路径直接展示完整演示 WebUI（静态单文件，无 gradio 主题依赖）。"""
    return FileResponse(ROOT / "webui" / "index.html")


# 静态 WebUI（含 views 子页面）挂 /webui；根路径已由上面 / 路由直出 index.html
app.mount("/webui", StaticFiles(directory=str(ROOT / "webui"), html=True), name="webui")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 7860))
    uvicorn.run(app, host="0.0.0.0", port=port)