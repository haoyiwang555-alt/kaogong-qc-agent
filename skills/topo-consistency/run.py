#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
topo-consistency - 拓扑一致性检查 (PoC)
子检查: dangle(悬挂线) / pseudo_node(伪结点) / overlap(面重叠)
确定性计算, LLM 不参与。只陈述事实, 不做定级。

支持两种输入:
  单图幅: python run.py --gpkg unit_A.gpkg --unit A ...
  整批:   python run.py --gpkg-dir <dir> --ruleset ... --out ...
整批模式将多图幅同名图层合并计算, 跨图幅接边连接可见, 避免把接边端点误报为悬挂线。
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

import geopandas as gpd
from shapely.geometry import Point


def load_rules(ruleset_path: str) -> list[dict]:
    d = json.loads(Path(ruleset_path).read_text(encoding="utf-8"))
    return [r for r in d["rules"] if r["check_type"] == "topo_consistency"]


def load_layer(args, layer: str) -> tuple[list[tuple[str, int, object]], str]:
    """返回 (rows, layer_name); rows: (unit, fid1based, geometry)"""
    rows = []
    if args.gpkg_dir:
        for gpkg in sorted(Path(args.gpkg_dir).glob("unit_*.gpkg")):
            unit = gpkg.stem.replace("unit_", "")
            gdf = gpd.read_file(gpkg, layer=layer)
            for i, geom in enumerate(gdf.geometry, start=1):
                rows.append((unit, i, geom))
        return rows, layer
    gdf = gpd.read_file(args.gpkg, layer=layer)
    for i, geom in enumerate(gdf.geometry, start=1):
        rows.append((args.unit, i, geom))
    return rows, layer


def unit_extents(rows):
    """每个单元(图幅)自身的线要素外包围盒; 端点落在图幅边界上不算悬挂线(成果边/接边端点)。"""
    ext = {}
    for unit, _, geom in rows:
        if geom is None or geom.is_empty:
            continue
        b = geom.bounds
        e = ext.setdefault(unit, [b[0], b[1], b[2], b[3]])
        e[0], e[1] = min(e[0], b[0]), min(e[1], b[1])
        e[2], e[3] = max(e[2], b[2]), max(e[3], b[3])
    return ext


def find_dangles(rows, rule, tol: float) -> list[dict]:
    findings = []
    geoms = [r[2] for r in rows]
    ext = unit_extents(rows)
    for k, (unit, fid, geom) in enumerate(rows):
        if geom is None or geom.is_empty:
            continue
        coords = list(geom.coords)
        for pt in (coords[0], coords[-1]):
            p = Point(pt)
            if unit in ext:
                e = ext[unit]
                if (abs(p.x - e[0]) <= tol or abs(p.x - e[2]) <= tol or
                        abs(p.y - e[1]) <= tol or abs(p.y - e[3]) <= tol):
                    continue  # 端点落在图幅边界上(成果边或接边端点)
            touched = False
            for j, other in enumerate(geoms):
                if j == k or other is None or other.is_empty:
                    continue
                if other.distance(p) <= tol:
                    touched = True
                    break
            if not touched:
                findings.append({
                    "rule_id": rule["rule_id"], "unit_id": unit, "layer": "road",
                    "feature_id": fid, "check_type": "dangle",
                    "geom": f"POINT({pt[0]:.3f} {pt[1]:.3f})",
                    "measured_value": f"endpoint ({pt[0]:.1f},{pt[1]:.1f}) 未连接",
                    "threshold": f"tolerance={tol}m", "passed": False,
                })
                break
    return findings


def find_pseudo_nodes(rows, rule) -> list[dict]:
    findings = []
    segments = []
    for unit, fid, geom in rows:
        if geom is None or geom.is_empty or geom.geom_type != "LineString":
            continue
        coords = list(geom.coords)
        for a, b in zip(coords[:-1], coords[1:]):
            segments.append((a, b, unit, fid))
    node_edges = defaultdict(list)
    for idx, (a, b, unit, fid) in enumerate(segments):
        node_edges[a].append((idx, unit, fid))
        node_edges[b].append((idx, unit, fid))
    for node, edges in node_edges.items():
        if len(edges) != 2:
            continue
        (i1, u1, f1), (i2, u2, f2) = edges
        if i1 == i2:
            continue
        # 跨图幅接边拼缝是正常节点, 不是伪结点; 同要素内部的折点也不是伪结点
        if u1 != u2 or f1 == f2:
            continue
        # 简化判据: 两条线段共线(方向相反)且端点在此相接 -> 伪结点
        s1 = segments[i1]
        s2 = segments[i2]
        v1 = (s1[1][0] - s1[0][0], s1[1][1] - s1[0][1])
        v2 = (s2[1][0] - s2[0][0], s2[1][1] - s2[0][1])
        cross = v1[0] * v2[1] - v1[1] * v2[0]
        dot = v1[0] * v2[0] + v1[1] * v2[1]
        if abs(cross) < 1e-6 and abs(dot) > 1e-6:  # 共线(方向无关)
            findings.append({
                "rule_id": rule["rule_id"], "unit_id": u1, "layer": "road",
                "feature_id": f1, "check_type": "pseudo_node",
                "geom": f"POINT({node[0]:.3f} {node[1]:.3f})",
                "measured_value": "同属性线段无意义分割(共线相接)",
                "threshold": "deg=2 且两侧共线", "passed": False,
            })
    return findings


def find_overlaps(rows, rule) -> list[dict]:
    findings = []
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            u1, f1, g1 = rows[i]
            u2, f2, g2 = rows[j]
            if g1 is None or g2 is None or g1.is_empty or g2.is_empty:
                continue
            try:
                inter = g1.intersection(g2)
            except Exception:
                continue
            if not inter.is_empty and inter.geom_type in ("Polygon", "MultiPolygon") and inter.area > 0.01:
                c = inter.representative_point()
                findings.append({
                    "rule_id": rule["rule_id"], "unit_id": u1, "layer": "building",
                    "feature_id": f1, "check_type": "overlap",
                    "geom": f"POINT({c.x:.3f} {c.y:.3f})",
                    "measured_value": f"overlap_area={inter.area:.1f} m2",
                    "threshold": "overlap_area > 0.01 m2", "passed": False,
                })
    return findings


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gpkg", default=None)
    ap.add_argument("--gpkg-dir", default=None)
    ap.add_argument("--unit", default="A")
    ap.add_argument("--ruleset", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tolerance", type=float, default=1.0)
    args = ap.parse_args()
    if not args.gpkg and not args.gpkg_dir:
        print("[topo-consistency] ERROR: --gpkg or --gpkg-dir required", file=sys.stderr)
        sys.exit(2)

    rules = load_rules(args.ruleset)
    findings = []
    for rule in rules:
        sub = rule["params"].get("sub_check")
        tol = rule["params"].get("tolerance_m", args.tolerance)
        layer = rule["target_layer"]
        try:
            rows, _ = load_layer(args, layer)
        except Exception as e:
            print(f"[SKIPPED] layer={layer} rule={rule['rule_id']} reason={e}", file=sys.stderr)
            continue
        if sub == "dangle":
            findings.extend(find_dangles(rows, rule, tol))
        elif sub == "pseudo_node":
            findings.extend(find_pseudo_nodes(rows, rule))
        elif sub == "overlap":
            findings.extend(find_overlaps(rows, rule))

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(findings, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[topo-consistency] findings={len(findings)} -> {args.out}")


if __name__ == "__main__":
    main()


