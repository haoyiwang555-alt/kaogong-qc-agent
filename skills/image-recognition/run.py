#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
image-recognition - NVIDIA NIM 图片识别适配 Skill（证据理解 / 截图质检 / 报告辅助 / 渲染图核验）

输出契约 recognize_image:
  { task, mode, quality, model, elapsed_ms,
    items: [ { type, text?, bbox?, confidence, note? } ], summary, evidence_uri? }

设计原则（对齐方案书 2.5 边界声明）:
  - 视觉模型不参与几何/拓扑/属性计算判定，本 Skill 输出仅用于证据理解与人工复核。
  - 不伪造坐标：模型返回的 bbox 经过有效性过滤，退化/越界/全图框置为 null 并如实标注。
  - 失败重试：整体调用指数退避重试（最多 3 次）；bbox 结构化提取失败自动降级为纯文本。

用法:
  python run.py --request '{"image_ref":"...","task":"auto","mode":"auto","quality":false,"bbox":false,"prompt":"...","roi":{"x":..,"y":..,"w":..,"h":..}}'
  python run.py --request-file req.json --out result.json
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
from pathlib import Path

TASKS = {"ocr", "screenshot_audit", "render_qa", "evidence_verify", "auto"}
MODES = {"auto", "multi", "single"}
ITEM_TYPES = {"text", "object", "defect", "chart"}
CONF_THRESHOLD = 0.5

DEFAULT_CLI_CANDIDATES = [
    r"K:\项目\比赛\AI先锋未来人才大赛\scripts\nvidia_vision.mjs",
    "scripts/nvidia_vision.mjs",
]

TASK_PROMPTS = {
    "ocr": "请仔细识别这张图片中的所有可见文字，逐条列出（含大致位置描述）。看不清就写'看不清'，不要编造。用中文回答。",
    "screenshot_audit": "你是一名资深 B 端产品视觉设计评审专家。请仔细查看这张界面截图，输出：1) 界面整体观感与层级问题（P0/P1/P2）；2) 布局、间距、对齐、留白问题（具体到元素与大致位置）；3) 色彩/字体/圆角/阴影的一致性问题；4) 最高优先级改进建议 3-5 条。要求具体、克制，用中文回答。",
    "render_qa": "请核验这张地图/数据渲染图：1) 渲染是否清晰、完整、有无空白/截断；2) 标注与文字是否可读、有无重叠遮挡；3) 颜色层级是否可区分、图例是否一致；4) 明显问题逐条列出（含大致位置）。看不清就写'看不清'，不要编造。用中文回答。",
    "evidence_verify": "请核验这张证据截图：1) 截图内容与证据描述是否一致（可见的关键信息：房间名、消息、时间、状态）；2) 关键证据要素是否清晰可读；3) 有无明显遮挡/截断导致证据不可信；4) 逐条列出你确认看到的内容与问题。严格基于截图，不要推测。用中文回答。",
    "auto": "请仔细查看这张图片，客观、具体地描述你看到的内容（布局、文字、元素、颜色、层级），并指出明显问题。严格基于图片，看不清就说看不清，不要编造。用中文回答。",
}

STRUCTURED_PROMPT = (
    "请仔细分析这张界面/图片截图。只输出 JSON（不要输出任何其他内容），格式："
    '{"items":[{"type":"text|object|defect|chart","text":"简短描述","bbox":[x,y,w,h],"confidence":0~1}]}。'
    "bbox 为百分比坐标 [左上x%, 左上y%, 宽%, 高%]，必须满足：0<=x,y<=100、0<w,h<=100、且 w<95、h<95（禁止全图框）；"
    "按从左到右、从上到下列出 5~10 个主要 UI 区块/元素。"
    "如果你对某个元素的位置没有把握，把 bbox 设为 null，不要给全图框。confidence 反映真实把握，不要全部给 1.0。"
)


class VisionError(RuntimeError):
    pass


# ---------------- 依赖定位 ----------------

def find_nvidia_cli() -> Path:
    env = os.environ.get("NVIDIA_VISION_CLI", "").strip()
    candidates = [Path(env)] if env else []
    candidates += [Path(p) for p in DEFAULT_CLI_CANDIDATES]
    for c in candidates:
        if c.is_file():
            return c
    raise VisionError(
        "未找到 NVIDIA NIM CLI（scripts/nvidia_vision.mjs）。请设置环境变量 "
        "NVIDIA_VISION_CLI 指向实际脚本路径（本机: K:\\项目\\比赛\\AI先锋未来人才大赛\\scripts\\nvidia_vision.mjs）。"
    )


# ---------------- 图片解析与预处理 ----------------

def resolve_image_ref(image_ref: str, workdir: Path) -> Path:
    """image_ref: 绝对路径 | http(s) URL | dataURI -> 本地文件。"""
    s = str(image_ref).strip()
    if s.startswith("data:"):
        m = re.match(r"^data:([^;]+);base64,(.*)$", s, re.S)
        if not m:
            raise VisionError("dataURI 格式不支持（仅支持 base64 dataURI）")
        raw = base64.b64decode(m.group(2))
        ext = {".png": ".png", "image/png": ".png", "image/jpeg": ".jpg", "image/jpg": ".jpg",
               "image/webp": ".webp", "image/gif": ".gif"}.get(m.group(1).lower(), ".png")
        p = workdir / f"upload_{uuid.uuid4().hex[:8]}{ext}"
        p.write_bytes(raw)
        return p
    if s.lower().startswith(("http://", "https://")):
        p = workdir / f"url_{uuid.uuid4().hex[:8]}.img"
        with urllib.request.urlopen(s, timeout=60) as r:
            p.write_bytes(r.read())
        return p
    p = Path(s).expanduser()
    if not p.is_absolute():
        p = Path.cwd() / p
    if not p.is_file():
        raise VisionError(f"图片文件不存在: {p}")
    return p


def prepare_image(src: Path, roi: dict | None, max_edge: int = 2048, out_dir: Path | None = None) -> Path:
    """ROI 裁剪（百分比）+ 长边压缩 -> 返回处理后的临时文件路径。"""
    from PIL import Image, ImageOps
    out_dir = out_dir or src.parent
    img = Image.open(src)
    img = ImageOps.exif_transpose(img)
    if roi:
        x = float(roi.get("x", 0)); y = float(roi.get("y", 0))
        w = float(roi.get("w", 100)); h = float(roi.get("h", 100))
        if not (0 <= x < 100 and 0 <= y < 100 and 0 < w <= 100 and 0 < h <= 100):
            raise VisionError(f"ROI 参数非法: {roi}")
        W, H = img.size
        box = (int(x / 100 * W), int(y / 100 * H), int(min(100, x + w) / 100 * W), int(min(100, y + h) / 100 * H))
        if box[2] - box[0] <= 0 or box[3] - box[1] <= 0:
            raise VisionError("ROI 裁剪后为空区域")
        img = img.crop(box)
    if max(img.size) > max_edge:
        img.thumbnail((max_edge, max_edge), Image.LANCZOS)
    out = out_dir / f"prep_{uuid.uuid4().hex[:8]}.png"
    img.convert("RGB").save(out, "PNG")
    return out


# ---------------- NIM CLI 调用 ----------------

def run_node_cli(cli: Path, image: Path, prompt: str, mode: str, quality: bool, timeout_s: int,
                 models: list[str] | None = None) -> subprocess.CompletedProcess:
    node = os.environ.get("NODE_BIN", "node")
    cmd = [node, str(cli), str(image), "--prompt", prompt, "--mode", mode]
    if quality:
        cmd.append("--quality")
    if models:
        cmd += ["--models", ",".join(models)]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, encoding="utf-8", errors="replace")


def parse_report(stdout: str) -> dict:
    """解析 CLI 输出的 Markdown 报告 -> {status, mode, model, ms, error, text, parts:[...]}"""
    result = {"status": "?", "mode": "", "model": "", "ms": 0, "error": "", "text": "", "parts": []}
    for line in stdout.splitlines():
        line = line.strip()
        if line.startswith("- 状态："):
            result["status"] = line[len("- 状态："):].strip()
            m = re.search(r"失败（(.*)）", result["status"])
            if m:
                result["error"] = m.group(1)
        elif line.startswith("- 模式："):
            result["mode"] = line[len("- 模式："):].strip()
        elif line.startswith("- 模型："):
            result["model"] = line[len("- 模型："):].strip()
        elif line.startswith("- 耗时："):
            m = re.search(r"(\d+)", line)
            if m:
                result["ms"] = int(m.group(1))
    # 提取正文（### 标题后的所有内容）
    idx = stdout.find("###")
    body = stdout[idx:] if idx >= 0 else stdout
    # 去掉元数据行
    lines = body.splitlines()
    out_lines = []
    seen_blank_after_meta = False
    for ln in lines:
        s = ln.strip()
        if s.startswith(("###", "- 状态", "- 模式", "- 模型", "- 耗时", "- 过程")):
            continue
        if not s and not out_lines:
            continue
        out_lines.append(ln)
    body = "\n".join(out_lines).strip()
    result["text"] = body
    # 解析 parts: 【角色 · 模型】（ms）\n 文本
    parts = []
    pattern = re.compile(r"【([^】]+?)】[（(](\d+)ms[)）]\s*\n(.*?)(?=\n\n【|【[^】]+】[（(]\d+ms|$)", re.S)
    for m in pattern.finditer(body):
        text = m.group(3).strip()
        if text:
            parts.append({"label": m.group(1).strip(), "ms": int(m.group(2)), "text": text})
    result["parts"] = parts
    if not parts and body:
        # single/plain 模式无【】分段头，整段视为单模型输出
        result["parts"] = [{"label": "模型输出", "ms": result.get("ms", 0), "text": body}]
    return result


def tier_of(label: str) -> str:
    label = label or ""
    if "粗框架" in label:
        return "fast"
    if "细节" in label:
        return "detail"
    if "深度" in label:
        return "deep"
    if "补充" in label or "PaliGemma" in label:
        return "supplement"
    return "text"


TIER_CONF = {"fast": 0.6, "detail": 0.9, "deep": 0.85, "supplement": 0.5, "text": 0.7}


def validate_bbox(b):
    """bbox 有效性过滤。返回合法 [x,y,w,h]（浮点，四舍五入到 0.1）或 None。"""
    if not isinstance(b, (list, tuple)) or len(b) != 4:
        return None
    try:
        x, y, w, h = [float(v) for v in b]
    except (TypeError, ValueError):
        return None
    if not (0 <= x <= 100 and 0 <= y <= 100 and 0 < w <= 100 and 0 < h <= 100):
        return None
    if w >= 95 or h >= 95:          # 全图/近全图退化框
        return None
    if x + w > 105 or y + h > 105:  # 明显越界
        return None
    return [round(x, 1), round(y, 1), round(w, 1), round(h, 1)]


def parse_structured_json(stdout: str) -> list[dict]:
    """从 CLI 输出中提取模型返回的 JSON 数组/对象。"""
    text = stdout
    start = text.find("{")
    if start < 0:
        return []
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                candidate = text[start:i + 1]
                try:
                    obj = json.loads(candidate)
                    items = obj.get("items", []) if isinstance(obj, dict) else obj
                    return items if isinstance(items, list) else []
                except json.JSONDecodeError:
                    return []
    return []


def structured_extract(cli: Path, image: Path, timeout_s: int) -> list[dict]:
    proc = run_node_cli(cli, image, STRUCTURED_PROMPT, "single", False, timeout_s,
                        models=["nvidia/ising-calibration-1.5-31b"])
    if proc.returncode != 0:
        return []
    return parse_structured_json(proc.stdout)


# ---------------- 归一化 ----------------

def normalize_result(task: str, mode: str, quality: bool, model: str, elapsed_ms: int,
                     summary: str, parts: list[dict], structured: list[dict] | None = None) -> dict:
    items: list[dict] = []
    if structured:
        for s in structured:
            if not isinstance(s, dict):
                continue
            itype = str(s.get("type", "text")).lower()
            if itype not in ITEM_TYPES:
                itype = "text"
            text = str(s.get("text", "")).strip()
            if not text:
                continue
            try:
                conf = max(0.0, min(1.0, float(s.get("confidence", 0.7))))
            except (TypeError, ValueError):
                conf = 0.7
            bbox = validate_bbox(s.get("bbox"))
            note = "结构化提取"
            if bbox is None:
                note += "；模型未给出有效局部坐标，已过滤为无框"
            items.append({"type": itype, "text": text, "bbox": bbox,
                          "confidence": round(conf, 2), "note": note})
    else:
        for p in parts:
            tier = tier_of(p.get("label", ""))
            items.append({
                "type": "text",
                "text": p.get("text", ""),
                "bbox": None,
                "confidence": TIER_CONF.get(tier, 0.7),
                "note": f"模型输出 · {p.get('label', '')}",
            })
    # 置信度过滤：保留 >= 阈值；若全部低于阈值，保留最高置信度一条并标注
    kept = [it for it in items if it["confidence"] >= CONF_THRESHOLD]
    if not kept and items:
        top = max(items, key=lambda it: it["confidence"])
        top = dict(top)
        top["note"] = (top.get("note", "") + "；低于置信度阈值，保留最高项供人工复核").strip("；")
        kept = [top]
    # 有有效 bbox 的按位置排序（y 再 x）
    with_box = [it for it in kept if it.get("bbox")]
    without_box = [it for it in kept if not it.get("bbox")]
    with_box.sort(key=lambda it: (it["bbox"][1], it["bbox"][0]))
    items = with_box + without_box

    return {
        "task": task,
        "mode": mode,
        "quality": bool(quality),
        "engine": "nvidia",   # 本环境可用引擎；MiMo V2.5 直连 API 实测 403，未启用（见 CHANGELOG）
        "model": model,
        "elapsed_ms": int(elapsed_ms),
        "items": items,
        "summary": (summary or "").strip()[:4000],
    }


# ---------------- 主流程 ----------------

def recognize(request: dict, runner=None, timeout_s: int = 420) -> dict:
    """执行识别并返回契约。runner 可注入以便测试。"""
    task = str(request.get("task", "auto")).lower()
    mode = str(request.get("mode", "auto")).lower()
    quality = bool(request.get("quality", False))
    bbox_enabled = bool(request.get("bbox", False))
    prompt = str(request.get("prompt", "")).strip() or TASK_PROMPTS.get(task, TASK_PROMPTS["auto"])
    roi = request.get("roi") if isinstance(request.get("roi"), dict) else None

    if task not in TASKS:
        raise VisionError(f"task 不合法: {task}，可选 {sorted(TASKS)}")
    if mode not in MODES:
        raise VisionError(f"mode 不合法: {mode}，可选 {sorted(MODES)}")

    cli = find_nvidia_cli()
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="kg_vision_") as td:
        work = Path(td)
        image = resolve_image_ref(request["image_ref"], work)
        prepared = prepare_image(image, roi, max_edge=int(request.get("max_edge", 2048)), out_dir=work)

        runner = runner or run_node_cli
        proc = None
        last_err = ""
        for attempt in range(1, 4):  # 指数退避重试，最多 3 次
            try:
                proc = runner(cli, prepared, prompt, mode, quality, timeout_s)
            except subprocess.TimeoutExpired as e:
                last_err = f"timeout({timeout_s}s)"
                proc = None
            except Exception as e:  # noqa: BLE001
                last_err = str(e)
                proc = None
            if proc is not None and proc.returncode == 0:
                break
            if proc is not None:
                last_err = (proc.stderr or proc.stdout or "").strip()[-500:]
            if attempt < 3:
                time.sleep(2 ** (attempt - 1))  # 1s, 2s
        if proc is None or proc.returncode != 0:
            raise VisionError(f"NVIDIA NIM 调用失败（已重试 3 次）: {last_err}")

        report = parse_report(proc.stdout)
        if "失败" in report["status"]:
            raise VisionError(f"NVIDIA NIM 返回失败: {report.get('error') or report['status']}")

        structured = None
        if bbox_enabled:
            try:
                structured = structured_extract(cli, prepared, timeout_s)
            except Exception:  # noqa: BLE001
                structured = None

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    model = report.get("model") or "(unknown)"
    if bbox_enabled:
        model += "|structured"
    return normalize_result(task, mode, quality, model, elapsed_ms,
                            summary=report.get("text", ""),
                            parts=report.get("parts", []),
                            structured=structured)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="image-recognition Skill")
    ap.add_argument("--request", default=None, help="JSON 请求字符串")
    ap.add_argument("--request-file", default=None, help="JSON 请求文件")
    ap.add_argument("--out", default=None, help="结果 JSON 输出文件")
    ap.add_argument("--timeout", type=int, default=420, help="单次 CLI 调用超时秒数")
    args = ap.parse_args()

    if args.request:
        req = json.loads(args.request)
    elif args.request_file:
        req = json.loads(Path(args.request_file).read_text(encoding="utf-8"))
    else:
        print("[image-recognition] ERROR: --request 或 --request-file 必填", file=sys.stderr)
        sys.exit(2)

    try:
        result = recognize(req, timeout_s=args.timeout)
    except VisionError as e:
        out = {"ok": False, "error_code": "VISION_FAILED", "error_message": str(e)}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        sys.exit(3)
    except Exception as e:  # noqa: BLE001
        out = {"ok": False, "error_code": "INTERNAL_ERROR", "error_message": str(e)}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        sys.exit(3)

    result["ok"] = True
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
