#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
evaluate.py - 对照 groundtruth.json 计算 Recall / FP rate / 平均检查耗时
匹配规则: finding 与注入错误按 (unit, layer, feature_id, check_type→type) 精确匹配。
FP = 命中干净要素(或未命中任何注入错误)的 finding。
指标范围: 已实现 Skill 覆盖的错误类型 (topo/attr/completeness), 其余类型如实标注未覆盖。

用法: python evaluate.py --data-dir data/output --findings data/output/poc_run/findings_all.json --out metrics.json
"""
from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from pathlib import Path

CHECK_TO_TYPE = {
    "dangle": "dangle", "pseudo_node": "pseudo_node", "overlap": "overlap",
    "edge_gap": "edge_gap",
    "null_attr": "null_attr", "out_of_domain": "out_of_domain", "case_whitespace": "case_whitespace",
}
COVERED_SKILLS = {"topo-consistency", "attr-conformance", "completeness-check"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="04_项目源码/data/output")
    ap.add_argument("--findings", default="04_项目源码/data/output/poc_run/findings_all.json")
    ap.add_argument("--out", default="04_项目源码/data/output/poc_run/metrics.json")
    ap.add_argument("--measure-time", action="store_true")
    args = ap.parse_args()

    data_dir = Path(args.data_dir)
    gt = json.loads((data_dir / "groundtruth.json").read_text(encoding="utf-8"))
    findings = json.loads(Path(args.findings).read_text(encoding="utf-8"))

    # 覆盖的错误: 只统计 expected_skill 属于已实现 Skill 的要素级错误
    covered = [e for e in gt["injected_errors"] if e["expected_skill"] in COVERED_SKILLS]
    covered_keys = {(e["unit"], e["layer"], e["feature_id"], e["type"]) for e in covered}

    # 错误要素集合(任何类型), 用于区分"干净要素误报"与"错误要素类型错配"
    error_feature_keys = {(e["unit"], e["layer"], e["feature_id"]) for e in gt["injected_errors"] if e["feature_id"] is not None}

    # finding -> 匹配
    matched = set()
    fp = []
    type_mismatch = []
    for f in findings:
        t = CHECK_TO_TYPE.get(f["check_type"])
        key = (f["unit_id"], f["layer"], f["feature_id"], t)
        if t is not None and key in covered_keys and key not in matched:
            matched.add(key)
        elif (f["unit_id"], f["layer"], f["feature_id"]) in error_feature_keys:
            type_mismatch.append(f)   # 落在错误要素上但类型不同: 不算干净要素误报
        else:
            fp.append(f)              # 干净要素上的误报

    tp = len(matched)
    fn = [e for e in covered if (e["unit"], e["layer"], e["feature_id"], e["type"]) not in matched]
    recall = tp / (tp + len(fn)) if (tp + len(fn)) else 0.0
    fp_rate = len(fp) / gt["clean_features"] if gt["clean_features"] else 0.0

    # 按错误类型分解
    by_type = {}
    for e in covered:
        by_type.setdefault(e["type"], {"total": 0, "tp": 0})
        by_type[e["type"]]["total"] += 1
    for k in matched:
        by_type[k[3]]["tp"] += 1

    metrics = {
        "dataset": gt["dataset"],
        "coverage_note": "指标仅统计已实现 Skill 覆盖的错误类型(topology/attr/completeness); 其余类型(CRS/高程/几何有效性/位置精度)复赛实现",
        "covered_error_types": sorted({e["type"] for e in covered}),
        "covered_errors": len(covered),
        "clean_features": gt["clean_features"],
        "total_findings": len(findings),
        "true_positives": tp,
        "false_negatives": len(fn),
        "false_positives": len(fp),
        "recall": round(recall, 4),
        "fp_rate": round(fp_rate, 4),
        "by_type": {k: v for k, v in by_type.items()},
        "fp_findings": [
            {"unit": f.get("unit_id"), "layer": f.get("layer"), "feature_id": f.get("feature_id"),
             "check_type": f.get("check_type"), "geom": f.get("geom")} for f in fp
        ],
        "type_mismatch_on_error_features": [
            {"unit": f.get("unit_id"), "layer": f.get("layer"), "feature_id": f.get("feature_id"),
             "check_type": f.get("check_type"), "geom": f.get("geom")} for f in type_mismatch
        ],
        "fn_findings": [
            {"id": e["id"], "unit": e["unit"], "layer": e["layer"], "feature_id": e["feature_id"], "type": e["type"]}
            for e in fn
        ],
    }

    # 平均检查耗时: 逐图幅跑 topo+attr+completeness 计时 (确定性脚本)
    if args.measure_time:
        import subprocess, sys
        times = {}
        for gpkg in sorted(data_dir.glob("unit_*.gpkg")):
            unit = gpkg.stem.replace("unit_", "")
            t0 = time.perf_counter()
            subprocess.run([sys.executable, str(Path(__file__).resolve().parent.parent / "skills" / "topo-consistency" / "run.py"),
                            "--gpkg-dir", str(data_dir), "--ruleset", str(Path(__file__).resolve().parent.parent / "deploy" / "ruleset_v1.0.0.json"),
                            "--out", str(data_dir / "poc_run" / "_t.json")], capture_output=True)
            subprocess.run([sys.executable, str(Path(__file__).resolve().parent.parent / "skills" / "attr-conformance" / "run.py"),
                            "--gpkg", str(gpkg), "--unit", unit, "--ruleset", str(Path(__file__).resolve().parent.parent / "deploy" / "ruleset_v1.0.0.json"),
                            "--out", str(data_dir / "poc_run" / "_a.json")], capture_output=True)
            subprocess.run([sys.executable, str(Path(__file__).resolve().parent.parent / "skills" / "completeness-check" / "run.py"),
                            "--gpkg-dir", str(data_dir), "--ruleset", str(Path(__file__).resolve().parent.parent / "deploy" / "ruleset_v1.0.0.json"),
                            "--out", str(data_dir / "poc_run" / "_c.json")], capture_output=True)
            times[unit] = round(time.perf_counter() - t0, 3)
        metrics["unit_check_seconds"] = times
        metrics["avg_unit_check_seconds"] = round(sum(times.values()) / len(times), 3)

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: metrics[k] for k in
                      ("covered_errors", "clean_features", "total_findings", "true_positives",
                       "false_negatives", "false_positives", "recall", "fp_rate",
                       "avg_unit_check_seconds") if k in metrics}, ensure_ascii=False, indent=2))
    print("[by_type]", json.dumps(by_type, ensure_ascii=False))
    print("[fp]", len(metrics["fp_findings"]))
    for x in metrics["fp_findings"][:20]:
        print("  FP", x)
    print("[fn]", len(metrics["fn_findings"]))
    for x in metrics["fn_findings"][:20]:
        print("  FN", x)


if __name__ == "__main__":
    main()

