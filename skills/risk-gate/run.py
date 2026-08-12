#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
risk-gate - 动作风险门控 (PoC, fail-closed)
L0 只读 / L1 低风险自动整改(不改几何与语义) / L2 需人类审批(改几何或影响统计) / L3 禁止自动执行(成果定性)

用法:
  python run.py --action-spec '{"action_type":"edge_adjust","target":"unit_A","params":{"shift_m":15},"actor":"kg-remediation"}'
  python run.py --action-spec-file spec.json --out risk.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import uuid
from pathlib import Path

# L1: 不改变几何形态与业务语义的属性修复
L1_TYPES = {"trim_whitespace", "case_normalize", "remove_duplicate_vertex"}
# L2: 改变几何或影响统计
L2_TYPES = {"edge_adjust", "topology_fix", "merge_feature", "snap_vertex", "geometry_repair"}
# L3: 涉及成果定性, 永远由人执行
L3_TYPES = {"modify_score", "change_severity", "delete_finding", "alter_verdict", "publish_ruleset"}

APPROVER = {"L1": None, "L2": "L2", "L3": "L1"}


def classify(spec: dict) -> dict:
    action_type = spec.get("action_type", "")
    if action_type in L1_TYPES:
        return "L1"
    if action_type in L2_TYPES:
        return "L2"
    if action_type in L3_TYPES:
        return "L3"
    # 未知动作 -> fail-closed 按 L3
    return "L3"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--action-spec", default=None)
    ap.add_argument("--action-spec-file", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--policy-version", default="v1.0.0")
    args = ap.parse_args()

    if args.action_spec:
        spec = json.loads(args.action_spec)
    elif args.action_spec_file:
        spec = json.loads(Path(args.action_spec_file).read_text(encoding="utf-8"))
    else:
        print("[risk-gate] ERROR: --action-spec or --action-spec-file required", file=sys.stderr)
        sys.exit(2)

    try:
        risk = classify(spec)
        if spec.get("params") and risk == "L1":
            # L1 前提: 不改变几何/语义 (PoC 只允许白名单参数)
            allowed_params = {"fields": list, "target_layer": str}
            for k in spec.get("params", {}):
                if k not in allowed_params:
                    risk = "L2"  # 参数越界 -> 升级为 L2
    except Exception as e:
        print(f"[risk-gate] FAIL-CLOSED: policy engine error -> L3 ({e})", file=sys.stderr)
        risk = "L3"

    action_id = "act-" + uuid.uuid4().hex[:12]
    idem = hashlib.sha256(f"{spec.get('action_type')}:{spec.get('target')}:{spec.get('params')}".encode()).hexdigest()[:32]
    out = {
        "action_id": action_id,
        "risk_level": risk,
        "required_approver_level": APPROVER.get(risk),
        "rationale": f"动作类型 '{spec.get('action_type')}' 风险判级 {risk}",
        "rollback_required": risk in ("L1", "L2"),
        "idempotency_key": idem,
        "policy_version": args.policy_version,
    }
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
