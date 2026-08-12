#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
attr-conformance - 属性符合性检查 (PoC)
子检查: required(必填空值) / domain(编码表值域) / case_whitespace(大小写/首尾空格)
确定性计算, LLM 不参与。只陈述事实, 不做定级。

用法:
  python run.py --gpkg <unit.gpkg> --unit <A|...> --ruleset <ruleset.json> --out findings.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import geopandas as gpd

# 内置缺省 Schema/编码表 (与数据集生成器一致; 规则集可覆盖)
DEFAULT_REQUIRED = {
    "road": ["code", "name", "surface", "lanes", "status"],
    "building": ["code", "name", "floors", "material", "use"],
    "water": ["code", "name", "kind", "area_ha"],
}
DEFAULT_DOMAIN = {
    "road": {"code": ["A10", "A20", "A30", "B10"], "surface": ["asphalt", "concrete", "gravel", "dirt"], "status": ["normal", "under_construction", "closed"]},
    "building": {"code": ["B01", "B02", "B03", "B04"], "material": ["concrete", "brick", "steel", "wood"], "use": ["residential", "commercial", "industrial", "public"]},
    "water": {"code": ["W01", "W02", "W03"], "kind": ["lake", "river", "pond", "reservoir"]},
}


def is_empty(v) -> bool:
    return v is None or (isinstance(v, float) and v != v) or (isinstance(v, str) and v.strip() == "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gpkg", required=True)
    ap.add_argument("--unit", required=True)
    ap.add_argument("--ruleset", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    rules = [r for r in json.loads(Path(args.ruleset).read_text(encoding="utf-8"))["rules"]
             if r["check_type"] == "attr_conformance"]
    findings = []

    for rule in rules:
        layer = rule["target_layer"]
        try:
            gdf = gpd.read_file(args.gpkg, layer=layer)
        except Exception as e:
            print(f"[SKIPPED] layer={layer} rule={rule['rule_id']} reason={e}", file=sys.stderr)
            continue
        required = rule["params"].get("required", [])
        domain = rule["params"].get("domain", {})
        normalize = rule["params"].get("normalize", [])

        for i, (_, row) in enumerate(gdf.iterrows(), start=1):
            if "required" in rule["params"]:
                for attr in required:
                    if attr in row and is_empty(row[attr]):
                        findings.append({
                            "rule_id": rule["rule_id"], "unit_id": args.unit, "layer": layer,
                            "feature_id": i, "check_type": "null_attr",
                            "geom": None, "measured_value": f"{attr}=<空>",
                            "threshold": f"必填属性 {attr} 不得为空", "passed": False,
                        })
                        break
            if domain:
                for attr, allowed in domain.items():
                    if attr in row and not is_empty(row[attr]) and str(row[attr]) not in allowed:
                        findings.append({
                            "rule_id": rule["rule_id"], "unit_id": args.unit, "layer": layer,
                            "feature_id": i, "check_type": "out_of_domain",
                            "geom": None, "measured_value": f"{attr}={row[attr]}",
                            "threshold": f"{attr} ∈ {allowed}", "passed": False,
                        })
                        break
            if normalize:
                for attr in normalize:
                    if attr in row and not is_empty(row[attr]):
                        v = str(row[attr])
                        bad = v != v.strip()
                        if re.search(r"[A-Za-z]", v):
                            bad = bad or (v != v.title() and v != v.upper())
                            if v == v.upper() and len(v) > 1:
                                bad = True
                        if bad:
                            findings.append({
                                "rule_id": rule["rule_id"], "unit_id": args.unit, "layer": layer,
                                "feature_id": i, "check_type": "case_whitespace",
                                "geom": None, "measured_value": f"{attr}={v!r}",
                                "threshold": "规范大小写且无首尾空格", "passed": False,
                            })
                        break

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(findings, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[attr-conformance] unit={args.unit} findings={len(findings)} -> {args.out}")


if __name__ == "__main__":
    main()

