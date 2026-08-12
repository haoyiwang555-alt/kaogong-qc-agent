#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
severity-grade + score-compute (PoC 合并实现)
按规则集 grading_table 对 finding 定级(A/B/C/D), 计算单位成果质量得分与批次质量等级。
可选写 qa_verdict (仅 INSERT, 通过 kaogong_verdict_writer 角色)。

用法:
  python run.py --findings <findings.json> --ruleset <ruleset.json> --out verdicts.json
  python run.py ... --db-host 127.0.0.1 --db-port 5432 --db-name qa_ledger --db-user kaogong_verdict_writer --db-password ... --task-id ... --unit-id ...
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--findings", required=True)
    ap.add_argument("--ruleset", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--db-host", default=None)
    ap.add_argument("--db-port", type=int, default=5432)
    ap.add_argument("--db-name", default="qa_ledger")
    ap.add_argument("--db-user", default="kaogong_verdict_writer")
    ap.add_argument("--db-password", default="KaogongVerdict2026")
    ap.add_argument("--task-id", default=None)
    ap.add_argument("--unit-id", default=None)
    ap.add_argument("--trace-id", default="trace-demo")
    args = ap.parse_args()

    rs = json.loads(Path(args.ruleset).read_text(encoding="utf-8"))
    grading = rs["grading_table"]
    thresholds = rs["score_thresholds"]
    findings = json.loads(Path(args.findings).read_text(encoding="utf-8"))

    severity_by_rule = {r["rule_id"]: r["severity_hint"] for r in rs["rules"]}

    # 1) 定级
    verdicts = []
    needs_human = []
    for f in findings:
        sev = severity_by_rule.get(f["rule_id"])
        if sev is None:
            verdicts.append({**f, "severity": "UNGRADED", "needs_human_review": True})
            needs_human.append(f["rule_id"])
            continue
        verdicts.append({**f, "severity": sev, "needs_human_review": False,
                         "deduction": grading[sev]["deduction"],
                         "basis_clause": next((r["source_clause"] for r in rs["rules"] if r["rule_id"] == f["rule_id"]), "N/A")})

    # 2) 评分 (按 unit 汇总)
    by_unit = {}
    for v in verdicts:
        if v.get("severity") == "UNGRADED":
            continue
        by_unit.setdefault(v["unit_id"], []).append(v)
    scores = {}
    for unit, vs in by_unit.items():
        total = sum(v["deduction"] for v in vs)
        score = max(0.0, round(100.0 - total, 2))
        grade = next((g for g, t in sorted(thresholds.items(), key=lambda kv: -kv[1]) if score >= t), "不合格")
        scores[unit] = {"unit_score": score, "batch_grade": grade, "findings": len(vs), "deduction": round(total, 2)}

    out = {"verdicts": verdicts, "scores": scores, "needs_human_review_rules": sorted(set(needs_human))}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[severity-grade] verdicts={len(verdicts)} units={list(scores)} -> {args.out}")

    # 3) 可选: 写 qa_verdict (仅 INSERT)
    if args.db_host and args.task_id and args.unit_id:
        try:
            import psycopg
        except ImportError:
            print("[severity-grade] psycopg not installed; skip DB write", file=sys.stderr)
            return
        conn = psycopg.connect(host=args.db_host, port=args.db_port, dbname=args.db_name,
                               user=args.db_user, password=args.db_password)
        with conn.cursor() as cur:
            for v in verdicts:
                if v.get("severity") == "UNGRADED":
                    continue
                cur.execute(
                    """INSERT INTO qa.qa_verdict
                       (task_id, unit_id, finding_id, severity, deduction, unit_score, batch_grade, basis_clause, evidence_level, version, created_by, trace_id)
                       VALUES (%s,%s,NULL,%s,%s,%s,%s,%s,'强',1,'kg-adjudicator',%s)""",
                    (args.task_id, args.unit_id, v["severity"], v["deduction"],
                     scores[v["unit_id"]]["unit_score"], scores[v["unit_id"]]["batch_grade"],
                     v["basis_clause"], args.trace_id))
            conn.commit()
        conn.close()
        print(f"[severity-grade] qa_verdict INSERT committed ({len(verdicts)} rows)")


if __name__ == "__main__":
    main()
