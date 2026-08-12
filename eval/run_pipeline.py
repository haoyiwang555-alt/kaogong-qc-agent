#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_pipeline.py - PoC 全链路离线流水线 (skill 级验证)
1) topo-consistency (整批) + attr-conformance (逐图幅) -> findings
2) severity-grade + score-compute -> verdicts/scores
3) evidence-pack -> 证据包 + 渲染图
用法: python run_pipeline.py --data-dir data/output --ruleset deploy/ruleset_v1.0.0.json --out data/output/poc_run
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"


def run(cmd: list[str]) -> None:
    print("$ " + " ".join(cmd), flush=True)
    r = subprocess.run(cmd)
    if r.returncode != 0:
        raise SystemExit(f"command failed: {cmd}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=str(ROOT / "data" / "output"))
    ap.add_argument("--ruleset", default=str(ROOT / "deploy" / "ruleset_v1.0.0.json"))
    ap.add_argument("--out", default=str(ROOT / "data" / "output" / "poc_run"))
    ap.add_argument("--render", action="store_true")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    py = sys.executable

    # 1) topo (整批)
    topo_out = out / "findings_topo.json"
    run([py, str(SKILLS / "topo-consistency" / "run.py"),
         "--gpkg-dir", args.data_dir, "--ruleset", args.ruleset, "--out", str(topo_out)])

    # 1b) completeness-check (整批, 接边裂缝)
    comp_out = out / "findings_comp.json"
    run([py, str(SKILLS / "completeness-check" / "run.py"),
         "--gpkg-dir", args.data_dir, "--ruleset", args.ruleset, "--out", str(comp_out)])

    # 2) attr (逐图幅)
    attr_all = []
    for gpkg in sorted(Path(args.data_dir).glob("unit_*.gpkg")):
        unit = gpkg.stem.replace("unit_", "")
        attr_out = out / f"findings_attr_{unit}.json"
        run([py, str(SKILLS / "attr-conformance" / "run.py"),
             "--gpkg", str(gpkg), "--unit", unit, "--ruleset", args.ruleset, "--out", str(attr_out)])
        attr_all.extend(json.loads(attr_out.read_text(encoding="utf-8")))
    (out / "findings_attr.json").write_text(json.dumps(attr_all, ensure_ascii=False, indent=2), encoding="utf-8")

    # 3) 合并 findings
    findings = (json.loads(topo_out.read_text(encoding="utf-8"))
                + json.loads(comp_out.read_text(encoding="utf-8"))
                + attr_all)
    merged = out / "findings_all.json"
    merged.write_text(json.dumps(findings, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[pipeline] merged findings = {len(findings)} -> {merged}")

    # 4) 定级评分
    verdicts = out / "verdicts.json"
    run([py, str(SKILLS / "severity-grade" / "run.py"),
         "--findings", str(merged), "--ruleset", args.ruleset, "--out", str(verdicts)])

    # 5) 证据打包 (用整批 findings, 渲染时用对应图幅 gpkg)
    if args.render:
        for gpkg in sorted(Path(args.data_dir).glob("unit_*.gpkg")):
            unit = gpkg.stem.replace("unit_", "")
            unit_findings = [f for f in findings if f["unit_id"] == unit]
            if not unit_findings:
                continue
            uf = out / f"findings_unit_{unit}.json"
            uf.write_text(json.dumps(unit_findings, ensure_ascii=False, indent=2), encoding="utf-8")
            ev_dir = out / f"evidence_{unit}"
            run([py, str(SKILLS / "evidence-pack" / "run.py"),
                 "--findings", str(uf), "--gpkg", str(gpkg), "--out-dir", str(ev_dir), "--render"])
    print("[pipeline] DONE")


if __name__ == "__main__":
    main()

