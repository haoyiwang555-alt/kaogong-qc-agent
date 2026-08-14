#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
image-recognition Skill 与视觉网关测试（全部 mock，不依赖真实 NVIDIA NIM / 网络）
运行:  python -m pytest tests/ -q
"""
from __future__ import annotations

import base64
import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


skill_mod = load_module("kg_skill_image_recognition", ROOT / "skills" / "image-recognition" / "run.py")
gw = load_module("kg_vision_gateway", ROOT / "webui" / "vision_gateway" / "app.py")


def make_png(path: Path):
    from PIL import Image
    Image.new("RGB", (64, 48), "green").save(path)
    return path


# ---------------- Skill 单元测试 ----------------

def sample_stdout():
    return (
        "### demo.png\n"
        "- 状态：✅ 成功\n"
        "- 模式：auto\n"
        "- 模型：meta/llama-3.2-11b-vision-instruct+nvidia/ising-calibration-1.5-31b\n"
        "- 耗时：1234ms\n"
        "\n"
        "【粗框架 · Llama-3.2-11B-Vision（粗框架）】（300ms）\n"
        "整体是一张深色界面截图，左侧栏、中部消息区。\n"
        "\n"
        "【细节 · Ising-Calibration-1.5-31B（细节主力）】（900ms）\n"
        "顶部标题「考工 KaoGong」，右侧按钮「质检报告」，无 P0 级问题。\n"
    )


def test_parse_report():
    r = skill_mod.parse_report(sample_stdout())
    assert r["status"] == "✅ 成功"
    assert r["model"].startswith("meta/llama")
    assert r["ms"] == 1234
    assert len(r["parts"]) == 2
    assert "考工 KaoGong" in r["parts"][1]["text"]


def test_validate_bbox():
    assert skill_mod.validate_bbox([10, 20, 30, 40]) == [10.0, 20.0, 30.0, 40.0]
    assert skill_mod.validate_bbox([0, 0, 100, 100]) is None       # 全图退化框
    assert skill_mod.validate_bbox([22.5, 101.5, 40.5, 110.5]) is None  # 越界
    assert skill_mod.validate_bbox([-1, 0, 10, 10]) is None        # 负坐标
    assert skill_mod.validate_bbox([10, 20, 96, 30]) is None       # 宽≥95
    assert skill_mod.validate_bbox([10, 20, "x", 30]) is None      # 非数值
    assert skill_mod.validate_bbox([10, 20, 30]) is None           # 长度不足


def test_normalize_result_parts_confidence():
    parts = [{"label": "粗框架 · A", "ms": 100, "text": "t1"},
             {"label": "细节 · B", "ms": 200, "text": "t2"}]
    out = skill_mod.normalize_result("ocr", "auto", False, "m1", 1000, "summary", parts)
    assert out["task"] == "ocr" and out["mode"] == "auto"
    assert out["elapsed_ms"] == 1000
    confs = [it["confidence"] for it in out["items"]]
    assert 0.6 in confs and 0.9 in confs
    assert all(it["bbox"] is None for it in out["items"])


def test_normalize_result_structured_filters_degenerate_bbox():
    structured = [
        {"type": "text", "text": "标题", "bbox": [1, 2, 30, 10], "confidence": 0.9},
        {"type": "text", "text": "退化框", "bbox": [0, 0, 100, 100], "confidence": 1.0},
        {"type": "object", "text": "低置信", "bbox": [5, 5, 20, 20], "confidence": 0.2},
        {"type": "chart", "text": "无框元素", "bbox": None, "confidence": 0.7},
    ]
    out = skill_mod.normalize_result("screenshot_audit", "auto", False, "m", 1, "s", [], structured)
    items = out["items"]
    assert items[0]["bbox"] == [1.0, 2.0, 30.0, 10.0]
    assert items[0]["type"] == "text"
    deg = next(it for it in items if it["text"] == "退化框")
    assert deg["bbox"] is None and "过滤" in deg["note"]
    assert not any(it["text"] == "低置信" for it in items)
    assert items[0]["bbox"] is not None and items[-1]["bbox"] is None


def test_resolve_image_ref_data_uri(tmp_path):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buf, "PNG")
    data_uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    p = skill_mod.resolve_image_ref(data_uri, tmp_path)
    assert p.is_file() and p.suffix == ".png"
    assert Image.open(p).size == (8, 8)


def test_prepare_image_roi_and_downscale(tmp_path):
    from PIL import Image
    src = tmp_path / "big.png"
    Image.new("RGB", (3000, 2000), "blue").save(src)
    out = skill_mod.prepare_image(src, roi={"x": 0, "y": 0, "w": 50, "h": 50}, max_edge=1024, out_dir=tmp_path)
    from PIL import Image as I2
    w, h = I2.open(out).size
    assert w <= 1024 and h <= 1024
    assert abs(w / h - 3000 / 2000) < 0.02


def test_recognize_retry_then_success(monkeypatch, tmp_path):
    monkeypatch.setattr(skill_mod, "find_nvidia_cli", lambda: Path("fake-cli.mjs"))
    monkeypatch.setattr(skill_mod.time, "sleep", lambda s: None)
    img = make_png(tmp_path / "in.png")
    calls = {"n": 0}

    def fake_runner(cli, image, prompt, mode, quality, timeout_s, models=None):
        calls["n"] += 1
        if calls["n"] < 3:
            class P:
                returncode = 1
                stdout = ""
                stderr = "boom"
            return P()
        class P2:
            returncode = 0
            stdout = sample_stdout()
            stderr = ""
        return P2()

    out = skill_mod.recognize({"image_ref": str(img)}, runner=fake_runner)
    assert calls["n"] == 3
    assert out["model"].startswith("meta/llama")
    assert len(out["items"]) == 2


def test_recognize_all_fail_raises(monkeypatch, tmp_path):
    monkeypatch.setattr(skill_mod, "find_nvidia_cli", lambda: Path("fake-cli.mjs"))
    monkeypatch.setattr(skill_mod.time, "sleep", lambda s: None)
    img = make_png(tmp_path / "in2.png")

    def fake_runner(cli, image, prompt, mode, quality, timeout_s, models=None):
        class P:
            returncode = 1
            stdout = ""
            stderr = "always fail"
        return P()

    with pytest.raises(skill_mod.VisionError, match="3 次"):
        skill_mod.recognize({"image_ref": str(img)}, runner=fake_runner)


def test_recognize_bad_task(monkeypatch):
    monkeypatch.setattr(skill_mod, "find_nvidia_cli", lambda: Path("fake-cli.mjs"))
    with pytest.raises(skill_mod.VisionError, match="task"):
        skill_mod.recognize({"image_ref": "x.png", "task": "nope"})


# ---------------- 网关测试 ----------------

@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(gw, "VISION_DIR", tmp_path / "vision")
    gw.ensure_dirs()
    app = gw.create_app()
    from fastapi.testclient import TestClient
    return TestClient(app), tmp_path / "vision"


def test_gateway_status_ok(client):
    c, _ = client
    r = c.get("/api/vision/status")
    assert r.status_code == 200
    assert r.json()["service"] == "kaogong-vision-gateway"


def test_gateway_recognize_requires_auth(client):
    c, _ = client
    r = c.post("/api/vision/recognize", json={"image_ref": "x.png"})
    assert r.status_code == 401


def test_gateway_recognize_bad_task(client):
    c, _ = client
    r = c.post("/api/vision/recognize", json={"image_ref": "x.png", "task": "nope"},
               headers={"X-Vision-Token": "kaogong-demo-token"})
    assert r.status_code == 422


def test_gateway_recognize_success_and_audit(client, monkeypatch):
    c, vdir = client
    fake_result = json.dumps({
        "ok": True, "task": "screenshot_audit", "mode": "auto", "quality": False,
        "model": "nvidia/ising-calibration-1.5-31b", "elapsed_ms": 1234,
        "items": [{"type": "text", "text": "标题", "bbox": None, "confidence": 0.9, "note": "模型输出"}],
        "summary": "界面正常",
    }, ensure_ascii=False)

    class FakeProc:
        returncode = 0
        stdout = fake_result
        stderr = ""

    monkeypatch.setattr(gw.subprocess, "run", lambda *a, **k: FakeProc())

    r = c.post("/api/vision/recognize", json={
        "image_ref": str(ROOT / "evidence" / "screenshots" / "01_element_login.png"),
        "task": "screenshot_audit", "mode": "auto", "caller": "test",
    }, headers={"Authorization": "Bearer kaogong-demo-token"})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["trace_id"].startswith("trc-")
    assert body["items"][0]["text"] == "标题"

    audit = (vdir / "audit_log.jsonl").read_text(encoding="utf-8")
    assert "trace_id" in audit and "screenshot_audit" in audit


def test_gateway_evidence_writes_record(client):
    c, vdir = client
    r = c.post("/api/vision/evidence", json={
        "trace_id": "trc-test123", "task": "ocr", "mode": "single",
        "model": "m", "elapsed_ms": 100, "summary": "s", "items": [],
        "finding_id": "F-001", "note": "测试", "image_ref": "demo.png",
    }, headers={"X-Vision-Token": "kaogong-demo-token"})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["evidence_uri"].startswith("vision://trc-test123/")
    rec_file = vdir / Path(body["record_file"]).name
    assert rec_file.is_file()
    record = json.loads(rec_file.read_text(encoding="utf-8"))
    assert record["finding_id"] == "F-001"
    lines = (vdir / "evidence_records.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1


def test_gateway_file_endpoint_blocks_outside_roots(client):
    c, _ = client
    r = c.get("/api/vision/file", params={"path": "C:/Windows/win.ini"},
              headers={"X-Vision-Token": "kaogong-demo-token"})
    assert r.status_code in (400, 403)


def test_gateway_file_endpoint_serves_evidence_image(client):
    c, _ = client
    img = ROOT / "evidence" / "screenshots" / "01_element_login.png"
    if not img.is_file():
        pytest.skip("evidence screenshot missing")
    r = c.get("/api/vision/file", params={"path": str(img)},
              headers={"X-Vision-Token": "kaogong-demo-token"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/")
