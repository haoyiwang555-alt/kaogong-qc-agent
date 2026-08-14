#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
考工 · 视觉识别本地网关（vision_gateway）

为纯静态 WebUI 提供跨进程调用 NVIDIA NIM 图片识别能力的轻量 HTTP 网关：
  POST /api/vision/recognize        识别（消费令牌鉴权，每次调用写 audit_log）
  POST /api/vision/evidence         关联 finding / 写入 evidence-pack（追加式）
  GET  /api/vision/evidence-images  证据库图片清单（前端"从证据库选取"）
  GET  /api/vision/file?path=...    读取证据库图片（路径白名单校验）
  GET  /api/vision/status           网关与 Key 状态（前端健康检查）
  GET  /api/vision/audit?limit=50   最近审计记录（调试/演示）

安全边界：
  - 消费令牌（Bearer / X-Vision-Token），默认 kaogong-demo-token，生产必须改；
  - 本地文件读取仅允许项目证据/数据/webui 根目录内；
  - 不接触 NVIDIA_API_KEY（由外部 CLI 脚本从进程环境或该脚本项目 .env 读取）；
  - 审计日志不记录密钥。

启动:
  python webui/vision_gateway/app.py            # http://127.0.0.1:8787
  python webui/vision_gateway/app.py --port 8787 --host 127.0.0.1
环境变量:
  KAOGONG_VISION_TOKEN  消费令牌（默认 kaogong-demo-token）
  NVIDIA_VISION_CLI     NVIDIA NIM CLI 脚本路径（默认自动探测）
  VISION_ALLOWED_ORIGIN 额外允许的 CORS 源（逗号分隔）
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[2]                       # 04_项目源码
SKILL_RUN = ROOT / "skills" / "image-recognition" / "run.py"
VISION_DIR = ROOT / "evidence" / "vision"
ALLOWED_ROOTS = [ROOT.resolve(), (ROOT / "evidence").resolve(), (ROOT / "data").resolve(), (ROOT / "webui").resolve()]
TOKEN = os.environ.get("KAOGONG_VISION_TOKEN", "kaogong-demo-token")

TASKS = {"ocr", "screenshot_audit", "render_qa", "evidence_verify", "auto"}
MODES = {"auto", "multi", "single"}

# 模式语义（与 Skill / 前端一致，如实标注耗时差异）
MODE_META = {
    "auto": {"label": "auto：11B 粗框架 → ising-31B 细节主力", "est_seconds": 20, "slow": False},
    "multi": {"label": "multi：多模型分别输出（较慢）", "est_seconds": 40, "slow": True},
    "single": {"label": "single：单模型快速输出", "est_seconds": 15, "slow": False},
}


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def ensure_dirs() -> None:
    VISION_DIR.mkdir(parents=True, exist_ok=True)


def audit_append(entry: dict) -> None:
    ensure_dirs()
    with (VISION_DIR / "audit_log.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def evidence_append(entry: dict) -> None:
    ensure_dirs()
    with (VISION_DIR / "evidence_records.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def is_within_roots(path: Path) -> bool:
    try:
        resolved = path.resolve()
        return any(resolved.is_relative_to(root) for root in ALLOWED_ROOTS)
    except Exception:  # noqa: BLE001
        return False


def resolve_local_image(image_ref: str) -> Path:
    p = Path(image_ref).expanduser()
    if not p.is_absolute():
        p = ROOT / p
    if not p.is_file():
        raise HTTPException(400, f"图片文件不存在: {image_ref}")
    if not is_within_roots(p):
        raise HTTPException(403, "仅允许读取项目证据/数据/webui 目录内的图片")
    return p


# ---------------- 请求模型 ----------------

class RecognizeRequest(BaseModel):
    image_ref: str = Field(..., min_length=1)
    task: str = "auto"
    mode: str = "auto"
    quality: bool = False
    bbox: bool = False
    prompt: str | None = None
    roi: dict | None = None
    caller: str = "webui"


class EvidenceRequest(BaseModel):
    trace_id: str = ""
    image_ref: str = ""
    task: str = "auto"
    mode: str = "auto"
    quality: bool = False
    model: str = ""
    elapsed_ms: int = 0
    summary: str = ""
    items: list = []
    finding_id: str = ""
    note: str = ""
    caller: str = "webui"


def create_app() -> FastAPI:
    ensure_dirs()
    app = FastAPI(title="考工 · 视觉识别网关", version="0.1.0",
                  description="NVIDIA NIM 图片识别本地网关（recognize_image 契约）")

    origins = ["http://127.0.0.1:8080", "http://localhost:8080",
               "http://127.0.0.1:5173", "http://localhost:5173",
               "http://127.0.0.1:7860", "http://localhost:7860"]
    extra = os.environ.get("VISION_ALLOWED_ORIGIN", "").strip()
    if extra:
        origins += [o.strip() for o in extra.split(",") if o.strip()]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])

    def require_token(request: Request) -> None:
        auth = request.headers.get("authorization", "")
        if auth.startswith("Bearer "):
            token = auth[7:].strip()
        else:
            token = request.headers.get("x-vision-token", "").strip()
        if token != TOKEN:
            raise HTTPException(401, "消费令牌无效（X-Vision-Token 或 Authorization: Bearer）")

    # ---------- status ----------
    @app.get("/api/vision/status")
    def status():
        cli = os.environ.get("NVIDIA_VISION_CLI", "")
        cli_ok = bool(cli and Path(cli).is_file())
        if not cli_ok:
            candidates = [r"K:\项目\比赛\AI先锋未来人才大赛\scripts\nvidia_vision.mjs", "scripts/nvidia_vision.mjs"]
            cli_ok = any(Path(c).is_file() for c in candidates)
        return {
            "ok": True,
            "service": "kaogong-vision-gateway",
            "version": "0.1.0",
            "nvidia_cli": cli_ok,
            "engines": {
                "nvidia": {"available": cli_ok, "label": "NVIDIA NIM（默认）"},
                "mimo": {"available": False, "label": "MiMo V2.5",
                         "reason": "opencode.ai 直连 API 实测 403，本环境无可用网关；预留接入点"}
            },
            "modes": MODE_META,
            "tasks": sorted(TASKS),
            "allowed_roots": [str(r) for r in ALLOWED_ROOTS],
            "audit_log": str(VISION_DIR / "audit_log.jsonl"),
        }

    # ---------- recognize ----------
    @app.post("/api/vision/recognize")
    def recognize(req: RecognizeRequest, request: Request):
        require_token(request)
        if req.task not in TASKS:
            raise HTTPException(422, f"task 不合法: {req.task}，可选 {sorted(TASKS)}")
        if req.mode not in MODES:
            raise HTTPException(422, f"mode 不合法: {req.mode}，可选 {sorted(MODES)}")
        trace_id = "trc-" + uuid.uuid4().hex[:12]
        payload = req.model_dump()
        payload["image_ref"] = req.image_ref
        t0 = time.perf_counter()
        proc = subprocess.run(
            [sys.executable, str(SKILL_RUN), "--request", json.dumps(payload, ensure_ascii=False)],
            capture_output=True, text=True, timeout=600, encoding="utf-8", errors="replace",
        )
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        ok = proc.returncode == 0
        try:
            result = json.loads(proc.stdout or "{}")
        except json.JSONDecodeError:
            result = {"ok": False, "error_code": "BAD_OUTPUT", "error_message": proc.stdout[-800:] or proc.stderr[-800:]}
        entry = {
            "ts": utcnow(), "trace_id": trace_id, "caller": req.caller,
            "task": req.task, "mode": req.mode, "quality": req.quality, "bbox": req.bbox,
            "status": "ok" if ok else "error",
            "elapsed_ms": elapsed_ms,
            "model": result.get("model", ""),
            "items_count": len(result.get("items", [])),
            "error": None if ok else result.get("error_message", ""),
            "image": Path(req.image_ref).name if not req.image_ref.startswith("data:") else "dataURI",
        }
        audit_append(entry)
        result["trace_id"] = trace_id
        result["gateway_elapsed_ms"] = elapsed_ms
        result["ok"] = ok
        return JSONResponse(result, status_code=200 if ok else 502)

    # ---------- evidence-images ----------
    @app.get("/api/vision/evidence-images")
    def evidence_images(request: Request):
        require_token(request)
        images = []
        dirs = [
            (ROOT / "evidence" / "screenshots", "evidence/screenshots"),
            (ROOT / "data" / "output" / "poc_run", "data/output/poc_run"),
            (ROOT / "evidence" / "report", "evidence/report"),
            (ROOT / "evidence" / "vision", "evidence/vision"),
        ]
        exts = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
        for d, label in dirs:
            if not d.is_dir():
                continue
            for p in sorted(d.iterdir()):
                if p.suffix.lower() in exts:
                    try:
                        size = p.stat().st_size
                    except OSError:
                        size = 0
                    images.append({"path": str(p), "name": p.name, "kind": label, "size": size})
        return {"ok": True, "images": images}

    # ---------- file ----------
    @app.get("/api/vision/file")
    def vision_file(path: str, request: Request):
        require_token(request)
        p = resolve_local_image(path)
        if p.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
            raise HTTPException(403, "仅允许图片文件")
        return FileResponse(p)

    # ---------- evidence ----------
    @app.post("/api/vision/evidence")
    def write_evidence(req: EvidenceRequest, request: Request):
        require_token(request)
        trace_id = req.trace_id or ("trc-" + uuid.uuid4().hex[:12])
        slug = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff_-]", "", req.task or "vision")[:40] or "vision"
        rec_id = "ev-" + uuid.uuid4().hex[:10]
        evidence_uri = f"vision://{trace_id}/{slug}/{rec_id}"
        record = {
            "id": rec_id,
            "ts": utcnow(),
            "evidence_uri": evidence_uri,
            "trace_id": trace_id,
            "caller": req.caller,
            "task": req.task, "mode": req.mode, "quality": req.quality,
            "model": req.model, "elapsed_ms": req.elapsed_ms,
            "summary": req.summary,
            "items": req.items,
            "finding_id": req.finding_id or None,
            "note": req.note,
            "image_ref": req.image_ref,
        }
        evidence_append(record)
        out_file = VISION_DIR / f"evidence_{rec_id}.json"
        out_file.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"ok": True, "evidence_uri": evidence_uri,
                "record_file": (str(out_file.relative_to(ROOT)) if out_file.is_relative_to(ROOT) else out_file.name)}

    # ---------- audit ----------
    @app.get("/api/vision/audit")
    def audit(limit: int = 50, request: Request = None):
        require_token(request)
        lines = []
        p = VISION_DIR / "audit_log.jsonl"
        if p.is_file():
            all_lines = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
            lines = all_lines[-max(1, min(limit, 500)):]
        return {"ok": True, "total": len(lines), "audit": lines}

    return app


app = create_app()

if __name__ == "__main__":
    import argparse
    import uvicorn
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8787)
    args = ap.parse_args()
    print(f"[vision-gateway] http://{args.host}:{args.port}  token: {TOKEN[:4]}...")
    uvicorn.run(app, host=args.host, port=args.port)

