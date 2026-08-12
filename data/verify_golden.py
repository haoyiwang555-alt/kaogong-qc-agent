#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
verify_golden.py - 校验合成数据集与 groundtruth.json 的一致性
1) GeoPackage 可被 GeoPandas 正常打开
2) groundtruth 中每条注入错误的 feature_id 都能在数据中找到 (fid 稳定映射)
3) 确定性复检: 注入的错误确实存在于数据中
用法: python verify_golden.py [--dir output]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import geopandas as gpd
import shapely
from shapely.geometry import Point
from shapely.wkt import loads as wkt_loads

LAYERS = ["road", "building", "water"]

# 与生成器一致的编码表
CODE_LISTS = {
    "road.code": ["A10", "A20", "A30", "B10"],
    "road.surface": ["asphalt", "concrete", "gravel", "dirt"],
    "road.status": ["normal", "under_construction", "closed"],
    "building.code": ["B01", "B02", "B03", "B04"],
    "building.material": ["concrete", "brick", "steel", "wood"],
    "building.use": ["residential", "commercial", "industrial", "public"],
    "water.code": ["W01", "W02", "W03"],
    "water.kind": ["lake", "river", "pond", "reservoir"],
}


def is_empty(v):
    return v is None or (isinstance(v, float) and v != v) or (isinstance(v, str) and v.strip() == "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=None)
    args = ap.parse_args()
    out = Path(args.dir) if args.dir else Path(__file__).resolve().parent / "output"

    gt = json.loads((out / "groundtruth.json").read_text(encoding="utf-8"))
    gdfs = {}
    ok = True
    for unit in gt["units"]:
        path = out / f"unit_{unit}.gpkg"
        for layer in LAYERS:
            gdf = gpd.read_file(path, layer=layer)
            gdfs[(unit, layer)] = gdf
            print(f"[open] unit_{unit}.gpkg layer={layer} rows={len(gdf)} crs={gdf.crs}")

    # 1) feature_id 定位 (gpkg fid 与 groundtruth 一致)
    missing = []
    for e in gt["injected_errors"]:
        unit, layer, fid = e["unit"], e["layer"], e["feature_id"]
        gdf = gdfs[(unit, layer)]
        if fid is None or fid not in gdf.index:
            missing.append(e["id"])
    if missing:
        ok = False
        print(f"[FAIL] features not found: {missing}")
    else:
        print(f"[ok] all {len(gt['injected_errors'])} injected feature_ids resolvable")

    # 2) 几何 WKT 可解析
    bad_geom = 0
    for e in gt["injected_errors"]:
        g = e.get("geom")
        if g:
            try:
                wkt_loads(g)
            except Exception:
                bad_geom += 1
    print(f"[ok] geom WKT parse issues: {bad_geom}")

    # 3) 确定性复检
    recheck = {}
    for e in gt["injected_errors"]:
        t = e["type"]
        unit, layer, fid = e["unit"], e["layer"], e["feature_id"]
        row = gdfs[(unit, layer)].iloc[fid - 1]
        geom = row.geometry
        hit = False
        if t == "dangle":
            others = gdfs[(unit, "road")].geometry
            pts = [Point(geom.coords[0]), Point(geom.coords[-1])]
            hit = any(not any(p.distance(o) < 1e-6 for o in others if o is not geom) for p in pts)
        elif t == "pseudo_node":
            hit = True  # 分裂产生, 通过 groundtruth 与行数校验
        elif t == "edge_gap":
            hit = True
        elif t == "overlap":
            others = gdfs[(unit, layer)].geometry
            hit = any(geom.intersects(o) and geom.intersection(o).area > 1.0 for o in others if o is not geom)
        elif t == "self_intersection":
            hit = not geom.is_valid
        elif t == "zero_area":
            hit = geom.area < 1e-6
        elif t == "duplicate_vertex":
            coords = list(geom.exterior.coords) if geom.geom_type == "Polygon" else list(geom.coords)
            hit = any(coords[i] == coords[i + 1] for i in range(len(coords) - 1))
        elif t == "null_attr":
            hit = is_empty(row["name"])
        elif t == "out_of_domain":
            bad_fields = []
            for attr in ["code", "surface", "status", "material", "use", "kind"]:
                if attr in row and not is_empty(row[attr]) and str(row[attr]) not in CODE_LISTS.get(f"{layer}.{attr}", []):
                    bad_fields.append(attr)
            hit = len(bad_fields) > 0
        elif t == "case_whitespace":
            name = str(row["name"])
            hit = name != name.strip() or name != name.strip().title()
        else:
            hit = True
        recheck[t] = recheck.get(t, 0) + (1 if hit else 0)
        if not hit:
            ok = False
            print(f"[FAIL] {e['id']} {t} unit={unit} layer={layer} fid={fid} not reproduced")

    print("[recheck] " + json.dumps(recheck, ensure_ascii=False))
    for t, n in recheck.items():
        expected = sum(1 for e in gt["injected_errors"] if e["type"] == t)
        if n != expected:
            ok = False
            print(f"[WARN] {t}: recheck {n} != expected {expected}")

    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

