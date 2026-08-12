#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
completeness-check - 接边裂缝检查 (PoC)
在整批(多图幅)模式下, 检测相邻图幅边界处 15m 内的未连接线端点。
只报"偏离边界"一侧(0.5*tol ~ tol), 避免与正常接边端点重复。

用法:
  python run.py --gpkg-dir data/output --ruleset ruleset.json --out findings.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import geopandas as gpd
from shapely.geometry import Point


def load_road_rows(gpkg_dir: str):
    rows = []
    for gpkg in sorted(Path(gpkg_dir).glob("unit_*.gpkg")):
        unit = gpkg.stem.replace("unit_", "")
        gdf = gpd.read_file(gpkg, layer="road")
        for i, geom in enumerate(gdf.geometry, start=1):
            rows.append((unit, i, geom))
    return rows


def internal_boundaries(rows):
    """由各图幅外接矩形推导内部接边线: 某图幅 maxx == 另一图幅 minx 等。"""
    units = {}
    for unit, _, geom in rows:
        if geom is None or geom.is_empty:
            continue
        b = geom.bounds
        units.setdefault(unit, [b[0], b[1], b[2], b[3]])
        e = units[unit]
        e[0], e[1] = min(e[0], b[0]), min(e[1], b[1])
        e[2], e[3] = max(e[2], b[2]), max(e[3], b[3])
    xs, ys = [], []
    items = list(units.items())
    for i in range(len(items)):
        for j in range(len(items)):
            if i == j:
                continue
            _, a = items[i]
            _, b = items[j]
            if abs(a[2] - b[0]) < 1e-6:
                y0, y1 = max(a[1], b[1]), min(a[3], b[3])
                if y1 - y0 > 1.0:
                    xs.append((a[2], y0, y1))
            if abs(a[3] - b[1]) < 1e-6:
                x0, x1 = max(a[0], b[0]), min(a[2], b[2])
                if x1 - x0 > 1.0:
                    ys.append((a[3], x0, x1))
    return xs, ys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gpkg-dir", required=True)
    ap.add_argument("--ruleset", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tolerance", type=float, default=15.0)
    args = ap.parse_args()

    rules = [r for r in json.loads(Path(args.ruleset).read_text(encoding="utf-8"))["rules"]
             if r["check_type"] == "completeness_check" and r["params"].get("sub_check") == "edge_gap"]
    if not rules:
        print("[completeness-check] no edge_gap rule in ruleset", file=sys.stderr)
        sys.exit(0)

    rows = load_road_rows(args.gpkg_dir)
    bxs, bys = internal_boundaries(rows)
    geoms = [r[2] for r in rows]
    tol = rules[0]["params"].get("tolerance_m", args.tolerance)
    findings = []
    for k, (unit, fid, geom) in enumerate(rows):
        if geom is None or geom.is_empty:
            continue
        for pt in (geom.coords[0], geom.coords[-1]):
            p = Point(pt)
            # 连接判据用 1m 小容差: 只有真正衔接的端点才算"已连接", 接边裂缝端点(15m)不算
            connect_tol = 1.0
            touched = any(o is not None and not o.is_empty and o.distance(p) <= connect_tol for j, o in enumerate(geoms) if j != k)
            if touched:
                continue
            for bx, y0, y1 in bxs:
                if y0 - tol <= p.y <= y1 + tol:
                    dist = p.x - bx
                    if 0.5 * tol <= abs(dist) <= tol:
                        findings.append({
                            "rule_id": rules[0]["rule_id"], "unit_id": unit, "layer": "road",
                            "feature_id": fid, "check_type": "edge_gap",
                            "geom": f"POINT({p.x:.3f} {p.y:.3f})",
                            "measured_value": f"接边端点距边界 {abs(dist):.1f}m 未衔接",
                            "threshold": f"tolerance={tol}m", "passed": False,
                        })
                        break
            for by, x0, x1 in bys:
                if x0 - tol <= p.x <= x1 + tol:
                    dist = p.y - by
                    if 0.5 * tol <= abs(dist) <= tol:
                        findings.append({
                            "rule_id": rules[0]["rule_id"], "unit_id": unit, "layer": "road",
                            "feature_id": fid, "check_type": "edge_gap",
                            "geom": f"POINT({p.x:.3f} {p.y:.3f})",
                            "measured_value": f"接边端点距边界 {abs(dist):.1f}m 未衔接",
                            "threshold": f"tolerance={tol}m", "passed": False,
                        })
                        break

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(findings, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[completeness-check] edge_gap findings={len(findings)} -> {args.out}")


if __name__ == "__main__":
    main()

