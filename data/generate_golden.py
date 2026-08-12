#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
考工 KaoGong - Golden Set 合成测试数据集生成器
=================================================
生成 5 个图幅(A-E)的矢量数据并注入 12 类已知错误, 同步产出 groundtruth.json。

合规声明:
  - 全部为程序化自造合成数据, 不包含任何真实测绘成果或涉密数据。
  - 数据可用于公共评测基准 (计划 CC BY 4.0 开源)。

用法:
  python generate_golden.py [--out <dir>] [--seed <int>]

产出:
  output/unit_A.gpkg ... unit_E.gpkg
  output/dataset_manifest.json
  output/groundtruth.json
"""
from __future__ import annotations

import argparse
import json
import random
import shutil
from pathlib import Path

import geopandas as gpd
import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------
SHEET_SIZE = 1000.0          # 每图幅 1000m x 1000m
SHEET_ORIGINS = {            # 图幅左下角原点 (米, 平面网格)
    "A": (0.0, 0.0),
    "B": (1000.0, 0.0),
    "C": (2000.0, 0.0),
    "D": (3000.0, 0.0),
    "E": (0.0, 1000.0),
}
PROJECT_CRS = "EPSG:4547"    # CGCS2000 / 3-degree Gauss-Kruger CM 114E (设计书声明)
UNIT_D_ACTUAL_CRS = "EPSG:4548"  # 错误1: D 图幅实际坐标系与声明不符

# 属性 Schema / 编码表 (与 deploy/ruleset_v1.0.0.json 对齐)
ROAD_CODES = ["A10", "A20", "A30", "B10"]
ROAD_SURFACES = ["asphalt", "concrete", "gravel", "dirt"]
ROAD_STATUS = ["normal", "under_construction", "closed"]
BUILDING_CODES = ["B01", "B02", "B03", "B04"]
BUILDING_MATERIALS = ["concrete", "brick", "steel", "wood"]
BUILDING_USES = ["residential", "commercial", "industrial", "public"]
WATER_CODES = ["W01", "W02", "W03"]
WATER_KINDS = ["lake", "river", "pond", "reservoir"]

REQUIRED_ATTRS = {
    "road": ["code", "name", "surface", "lanes", "status"],
    "building": ["code", "name", "floors", "material", "use"],
    "water": ["code", "name", "kind", "area_ha"],
}
CODE_LISTS = {
    "road.code": ROAD_CODES,
    "road.surface": ROAD_SURFACES,
    "road.status": ROAD_STATUS,
    "building.code": BUILDING_CODES,
    "building.material": BUILDING_MATERIALS,
    "building.use": BUILDING_USES,
    "water.code": WATER_CODES,
    "water.kind": WATER_KINDS,
}

ERROR_META = {
    # type -> (expected_skill, expected_severity, description)
    "crs_mismatch":       ("spatial-reference", "A", "坐标系声明与实际不符"),
    "elevation_datum_missing": ("spatial-reference", "B", "高程基准缺失"),
    "self_intersection":  ("geom-validity", "B", "面自相交"),
    "zero_area":          ("geom-validity", "C", "零面积多边形"),
    "duplicate_vertex":   ("geom-validity", "D", "重复顶点"),
    "dangle":             ("topo-consistency", "B", "悬挂线"),
    "pseudo_node":        ("topo-consistency", "C", "伪结点"),
    "overlap":            ("topo-consistency", "B", "面重叠"),
    "edge_gap":           ("completeness-check", "B", "接边裂缝"),
    "null_attr":          ("attr-conformance", "C", "必填属性为空"),
    "out_of_domain":      ("attr-conformance", "C", "属性值超出编码表值域"),
    "case_whitespace":    ("attr-conformance", "D", "属性大小写/首尾空格不规范"),
}

# ---------------------------------------------------------------------------
# 基础图元生成
# ---------------------------------------------------------------------------
ROAD_NAMES = ["解放路", "建设路", "人民路", "中山路", "迎宾大道", "环城路",
              "工业路", "科技大道", "文昌街", "和平路"]
BUILDING_NAMES = ["住宅楼", "商业中心", "行政办公楼", "学校教学楼", "医院门诊楼",
                  "体育馆", "图书馆", "酒店", "工厂车间", "科研楼"]
WATER_NAMES = ["东湖", "西湖", "南湖", "北湖", "荷花塘", "月亮湾", "青龙潭", "白鹭湖"]


def sheet_roads(rng: random.Random, unit: str):
    """干净的图幅道路网格: 3 横 3 纵, 均延伸至图幅边界。"""
    x0, y0 = SHEET_ORIGINS[unit]
    rows = []
    for i, ry in enumerate([250.0, 550.0, 850.0]):
        code = rng.choice(["A10", "A20", "A30", "B10"])
        rows.append({
            "name": rng.choice(ROAD_NAMES),
            "code": code,
            "surface": rng.choice(ROAD_SURFACES),
            "lanes": int(rng.choice([2, 4, 6, 8])),
            "status": "normal",
            "geometry": LineString([(x0, y0 + ry), (x0 + SHEET_SIZE, y0 + ry)]),
        })
    for i, cx in enumerate([250.0, 550.0, 850.0]):
        code = rng.choice(["A10", "A20", "A30", "B10"])
        rows.append({
            "name": rng.choice(ROAD_NAMES),
            "code": code,
            "surface": rng.choice(ROAD_SURFACES),
            "lanes": int(rng.choice([2, 4, 6, 8])),
            "status": "normal",
            "geometry": LineString([(x0 + cx, y0), (x0 + cx, y0 + SHEET_SIZE)]),
        })
    # 附加 2-3 条连接网格的支路 (端点必落在网格线上, 保证无悬挂; hx/vx 组合去重)
    used_branch = set()
    used_vx = set()
    for _ in range(rng.randint(2, 3)):
        hx = rng.choice([250.0, 550.0, 850.0])
        vx = rng.choice([120.0, 380.0, 640.0, 920.0])
        if (hx, vx) in used_branch or vx in used_vx:
            continue  # 避免两条支路端点重合形成伪结点
        used_branch.add((hx, vx))
        used_vx.add(vx)
        rows.append({
            "name": rng.choice(ROAD_NAMES),
            "code": rng.choice(["A30", "B10"]),
            "surface": rng.choice(ROAD_SURFACES),
            "lanes": 2,
            "status": "normal",
            "geometry": LineString([(x0 + hx, y0 + 250.0), (x0 + hx, y0 + 550.0),
                                    (x0 + vx, y0 + 550.0)]),
        })
    return rows


def sheet_buildings(rng: random.Random, unit: str):
    """干净的矩形建筑 (非重叠, 格网排布 + 少量随机抖动)。"""
    x0, y0 = SHEET_ORIGINS[unit]
    rows = []
    placed = []
    attempts = 0
    while len(placed) < 30 and attempts < 300:
        attempts += 1
        cx = x0 + rng.uniform(80, 920)
        cy = y0 + rng.uniform(80, 920)
        w = rng.uniform(35, 80)
        h = rng.uniform(25, 70)
        poly = Polygon([(cx, cy), (cx + w, cy), (cx + w, cy + h), (cx, cy + h)])
        # 与已放置建筑保持 8m 以上间距
        if any(poly.buffer(8).intersects(p.buffer(8)) for p in placed):
            continue
        placed.append(poly)
        rows.append({
            "name": rng.choice(BUILDING_NAMES),
            "code": rng.choice(BUILDING_CODES),
            "floors": int(rng.randint(1, 30)),
            "material": rng.choice(BUILDING_MATERIALS),
            "use": rng.choice(BUILDING_USES),
            "geometry": poly,
        })
    return rows


def sheet_water(rng: random.Random, unit: str):
    """干净的池塘/湖泊多边形。"""
    x0, y0 = SHEET_ORIGINS[unit]
    rows = []
    for _ in range(rng.randint(7, 9)):
        cx = x0 + rng.uniform(100, 900)
        cy = y0 + rng.uniform(100, 900)
        r = rng.uniform(20, 60)
        poly = Point(cx, cy).buffer(r, quad_segs=16)
        rows.append({
            "name": rng.choice(WATER_NAMES),
            "code": rng.choice(WATER_CODES),
            "kind": rng.choice(WATER_KINDS),
            "area_ha": round(poly.area / 10000.0, 4),
            "geometry": poly,
        })
    return rows


# ---------------------------------------------------------------------------
# 错误注入
# ---------------------------------------------------------------------------
def inject_errors(units: dict, rng: random.Random) -> list[dict]:
    """对已生成的各图层执行确定性错误注入, 返回错误清单 (后续写入 groundtruth)。

    units: {"A": {"road": rows, "building": rows, "water": rows}}
    每行含 'geometry' 与属性字段, 通过引用修改。
    """
    errors = []
    eid = 0

    def add(unit, layer, feature, etype, geom, detail):
        nonlocal eid
        eid += 1
        err = {
            "id": f"E{eid:03d}",
            "unit": unit,
            "layer": layer,
            "feature_id": None,
            "_feature": feature,
            "type": etype,
            "expected_skill": ERROR_META[etype][0],
            "expected_severity": ERROR_META[etype][1],
            "geom": geom,
            "detail": detail,
        }
        errors.append(err)
        return err

    # --- E6 悬挂线 dangle: A/B/D 各一条 ---
    for unit, x in [("A", 850.0), ("B", 250.0), ("D", 550.0)]:
        target = next(r for r in units[unit]["road"]
                      if r["geometry"].coords[0][0] == SHEET_ORIGINS[unit][0] + x
                      and r["geometry"].coords[0][1] == SHEET_ORIGINS[unit][1])
        geom = target["geometry"]
        # 缩短为原长的 60%, 产生一个不接网的端点
        c0 = geom.coords[0]
        new_line = LineString([c0, (c0[0], c0[1] + SHEET_SIZE * 0.6)])
        target["geometry"] = new_line
        dangle_pt = new_line.coords[1]
        add(unit, "road", target, "dangle", f"POINT({dangle_pt[0]:.3f} {dangle_pt[1]:.3f})",
            f"{unit} 图幅纵向道路被截断, 端点 ({dangle_pt[0]:.0f},{dangle_pt[1]:.0f}) 未与其他道路连接")

    # --- E7 伪结点 pseudo_node: B/C/E 各一条 ---
    for unit, y in [("B", 550.0), ("C", 850.0), ("E", 250.0)]:
        target = next(r for r in units[unit]["road"]
                      if r["geometry"].coords[0][1] == SHEET_ORIGINS[unit][1] + y
                      and r["geometry"].coords[0][0] == SHEET_ORIGINS[unit][0])
        geom = target["geometry"]
        c0, c1 = geom.coords[0], geom.coords[1]
        mid = ((c0[0] + c1[0]) / 2.0, (c0[1] + c1[1]) / 2.0)
        attrs = {k: v for k, v in target.items() if k not in ("geometry", "_fid")}
        left = dict(attrs, geometry=LineString([c0, mid]))
        right = dict(attrs, geometry=LineString([mid, c1]))
        # 用两条等属性线段替换原行
        idx = units[unit]["road"].index(target)
        units[unit]["road"][idx] = left
        units[unit]["road"].insert(idx + 1, right)
        add(unit, "road", left, "pseudo_node", f"POINT({mid[0]:.3f} {mid[1]:.3f})",
            f"{unit} 图幅道路在 ({mid[0]:.0f},{mid[1]:.0f}) 被无意义分割, 两侧属性一致")

    # --- E9 接边裂缝 edge_gap: A-B 边界, C-D 边界 ---
    # A 图幅东边界 y=250 的道路保持不变; B 图幅西边界同一条路起点右移 15m
    for unit, y, boundary_x in [("B", 250.0, 1000.0), ("D", 550.0, 3000.0)]:
        target = next(r for r in units[unit]["road"]
                      if r["geometry"].coords[0][0] == SHEET_ORIGINS[unit][0]
                      and r["geometry"].coords[0][1] == SHEET_ORIGINS[unit][1] + y)
        geom = target["geometry"]
        c0, c1 = geom.coords[0], geom.coords[1]
        shifted = LineString([(c0[0] + 15.0, c0[1]), c1])
        target["geometry"] = shifted
        gap_x = boundary_x + 7.5
        add(unit, "road", target, "edge_gap", f"POINT({gap_x:.3f} {y:.3f})",
            f"{unit} 图幅接边道路起点右移 15m, 与相邻图幅形成 {boundary_x:.0f} 处 15m 裂缝")

    # --- E10 必填属性为空 null_attr: road(C,D), building(A) ---
    for unit, layer, fname in [("C", "road", "name"), ("D", "road", "name"), ("A", "building", "name")]:
        target = units[unit][layer][0]
        target[fname] = ""
        add(unit, layer, target, "null_attr", None,
            f"{layer} 要素 fid=TBD 必填属性 '{fname}' 为空")

    # --- E11 属性超出编码表 out_of_domain: building(B,E), road(C) ---
    for unit, layer, fname in [("B", "building", "material"), ("E", "building", "use"), ("C", "road", "code")]:
        target = units[unit][layer][1]
        old = target[fname]
        target[fname] = "UNKNOWN_VALUE" if fname != "use" else "military_zone"
        add(unit, layer, target, "out_of_domain", None,
            f"{layer} 要素 fid=TBD 属性 '{fname}'='{target[fname]}' 不在编码表 {CODE_LISTS.get(f'{layer}.{fname}')} 中 (原值 {old})")

    # --- E12 大小写/首尾空格 case_whitespace: building(A,B,D,E) ---
    for unit, fname, bad in [("A", "name", "  新华大厦  "), ("B", "name", "hefei Railway Station"),
                             ("D", "name", " 中心广场"), ("E", "name", "ZHONGSHAN ROAD")]:
        target = units[unit]["building"][2]
        target[fname] = bad
        add(unit, "building", target, "case_whitespace", None,
            f"building 要素 fid=TBD 属性 '{fname}'='{bad}' 存在大小写/首尾空格不规范")

    # --- E3 面自相交 self_intersection: water(A,C) ---
    for unit in ["A", "C"]:
        target = units[unit]["water"][0]
        x0, y0 = SHEET_ORIGINS[unit]
        cx = x0 + 300.0
        cy = y0 + 300.0
        bowtie = Polygon([(cx, cy), (cx + 400, cy + 400), (cx + 400, cy), (cx, cy + 400), (cx, cy)])
        target["geometry"] = bowtie
        add(unit, "water", target, "self_intersection", None,
            f"water 要素 fid=TBD 为自相交蝴蝶结多边形")

    # --- E4 零面积多边形 zero_area: building(B,D) ---
    for unit in ["B", "D"]:
        target = units[unit]["building"][3]
        x0, y0 = SHEET_ORIGINS[unit]
        cx = x0 + 200.0
        cy = y0 + 200.0
        degenerate = Polygon([(cx, cy), (cx + 300, cy), (cx + 500, cy), (cx, cy)])
        target["geometry"] = degenerate
        add(unit, "building", target, "zero_area", None,
            f"building 要素 fid=TBD 为退化零面积多边形")

    # --- E5 重复顶点 duplicate_vertex: road(A,E), building(C) ---
    for unit in ["A", "E"]:
        target = units[unit]["road"][0]
        geom = target["geometry"]
        coords = list(geom.coords)
        mid = ((coords[0][0] + coords[1][0]) / 2.0, (coords[0][1] + coords[1][1]) / 2.0)
        target["geometry"] = LineString([coords[0], mid, mid, coords[1]])
        add(unit, "road", target, "duplicate_vertex", None,
            f"road 要素 fid=TBD 在 {mid} 处存在连续重复顶点")
    for unit in ["C"]:
        target = units[unit]["building"][4]
        ring = list(target["geometry"].exterior.coords)
        dup = ((ring[0][0] + ring[1][0]) / 2.0, (ring[0][1] + ring[1][1]) / 2.0)
        target["geometry"] = Polygon(ring[:2] + [dup, dup] + ring[2:])
        add(unit, "building", target, "duplicate_vertex", None,
            f"building 要素 fid=TBD 存在连续重复顶点")

    # --- E8 面重叠 overlap: building(A,D,E) ---
    for unit in ["A", "D", "E"]:
        # 选第 10 个建筑, 朝邻近建筑(第 11 个)方向移动, 使其真实压到邻居
        idx = 10
        target = units[unit]["building"][idx]
        neighbor = units[unit]["building"][idx + 1]
        g1 = target["geometry"]
        g2 = neighbor["geometry"]
        c1, c2 = g1.centroid, g2.centroid
        dx = (c2.x - c1.x) * 1.0
        dy = (c2.y - c1.y) * 1.0
        shifted = shapely.affinity.translate(g1, xoff=dx, yoff=dy)
        target["geometry"] = shifted
        inter = shifted.intersection(g2)
        if inter.is_empty:
            c = shifted.representative_point()
            area = 0.0
        else:
            c = inter.representative_point()
            area = inter.area
        add(unit, "building", target, "overlap", f"POINT({c.x:.3f} {c.y:.3f})",
            f"building 要素 fid=TBD 移动后与邻近建筑重叠 {area:.1f} m2")

    # 注: E1/E2 为图幅级错误, 在 build_units() 的 manifest/CRS 层面注入
    return errors


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def build_units(rng: random.Random) -> dict:
    units = {}
    for unit in ["A", "B", "C", "D", "E"]:
        units[unit] = {
            "road": sheet_roads(rng, unit),
            "building": sheet_buildings(rng, unit),
            "water": sheet_water(rng, unit),
        }
    return units


def assign_fids(units: dict) -> dict:
    """为每层要素按行序分配 1-based fid。"""
    fid_map = {}
    for unit, layers in units.items():
        fid_map[unit] = {}
        for layer, rows in layers.items():
            for i, row in enumerate(rows, start=1):
                row["_fid"] = i
            fid_map[unit][layer] = len(rows)
    return fid_map


def write_gpkg(units: dict, out_dir: Path):
    layer_cols = {
        "road": ["code", "name", "surface", "lanes", "status"],
        "building": ["code", "name", "floors", "material", "use"],
        "water": ["code", "name", "kind", "area_ha"],
    }
    for unit in ["A", "B", "C", "D", "E"]:
        crs = UNIT_D_ACTUAL_CRS if unit == "D" else PROJECT_CRS
        path = out_dir / f"unit_{unit}.gpkg"
        for layer in ["road", "building", "water"]:
            rows = units[unit][layer]
            gdf = gpd.GeoDataFrame(
                [{k: r[k] for k in layer_cols[layer]} for r in rows],
                geometry=[r["geometry"] for r in rows],
                crs=crs,
            )
            gdf.to_file(path, layer=layer, driver="GPKG", index=False)
        print(f"[write] {path.name} (CRS={crs})")


def build_manifest(units: dict, out_dir: Path) -> dict:
    manifest = {
        "dataset": "kaogong-golden-v0.1",
        "description": "考工 PoC 合成测试数据集 (自造, 非真实测绘成果)",
        "crs_note": "全部图幅设计书声明为 CGCS2000 / 3-degree GK CM 114E (EPSG:4547); D 图幅实际写入 EPSG:4548 用于错误1",
        "units": [],
    }
    for unit in ["A", "B", "C", "D", "E"]:
        entry = {
            "unit": unit,
            "file": f"output/unit_{unit}.gpkg",
            "declared_crs": {
                "epsg": 4547,
                "name": "CGCS2000 / 3-degree Gauss-Kruger CM 114E",
                "source": "项目技术设计书 v1.2 §3.2 (模拟)",
            },
            "layers": {k: v for k, v in {layer: len(units[unit][layer]) for layer in ["road", "building", "water"]}.items()},
        }
        if unit != "C":
            entry["elevation_datum"] = "1985国家高程基准"
        else:
            entry["elevation_datum_missing"] = True  # 错误2: 高程基准缺失
        if unit == "D":
            entry["file_actual_crs"] = {"epsg": 4548, "name": "CGCS2000 / 3-degree Gauss-Kruger CM 117E"}
            entry["crs_mismatch_injected"] = True    # 错误1
        manifest["units"].append(entry)
    return manifest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None, help="输出目录 (默认 data/output)")
    ap.add_argument("--seed", type=int, default=20260811)
    args = ap.parse_args()

    here = Path(__file__).resolve().parent
    out_dir = Path(args.out) if args.out else here / "output"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    rng = random.Random(args.seed)
    units = build_units(rng)
    unit_errors = [
        {
            "id": "E001",
            "unit": "D",
            "layer": None,
            "feature_id": None,
            "type": "crs_mismatch",
            "expected_skill": "spatial-reference",
            "expected_severity": "A",
            "geom": None,
            "detail": "D 图幅交付清单声明 EPSG:4547, 文件实际为 EPSG:4548, 坐标系声明与实际不符",
        },
        {
            "id": "E002",
            "unit": "C",
            "layer": None,
            "feature_id": None,
            "type": "elevation_datum_missing",
            "expected_skill": "spatial-reference",
            "expected_severity": "B",
            "geom": None,
            "detail": "C 图幅交付清单缺少高程基准声明 (应为 1985国家高程基准)",
        },
    ]
    # 特征级错误 id 从 E003 开始
    injected = inject_errors(units, rng)
    for i, e in enumerate(injected):
        e["id"] = f"E{i + 3:03d}"
    # 全部错误注入完成后再分配稳定 fid, 避免插入行导致 fid 错位
    fid_counts = assign_fids(units)
    for e in injected:
        e["feature_id"] = e["_feature"]["_fid"]
        del e["_feature"]

    write_gpkg(units, out_dir)
    manifest = build_manifest(units, out_dir)
    (out_dir / "dataset_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    # 统计
    total_features = sum(sum(v.values()) for v in fid_counts.values())
    err_features = { (e["unit"], e["layer"], e["feature_id"]) for e in injected if e["feature_id"] is not None }
    clean_features = total_features - len(err_features)

    groundtruth = {
        "dataset": "kaogong-golden-v0.1",
        "version": "1.0.0",
        "generated_at": "2026-08-12",
        "seed": args.seed,
        "crs": PROJECT_CRS,
        "units": ["A", "B", "C", "D", "E"],
        "unit_errors": unit_errors,
        "injected_errors": injected,
        "clean_features": clean_features,
        "total_features": total_features,
        "erroneous_features": len(err_features),
        "error_ratio": round(len(err_features) / max(clean_features, 1), 4),
        "note": "unit_errors 为图幅级错误(无 feature_id); injected_errors 为要素级错误。错误:正确要素比例约 1:10",
    }
    gt_path = out_dir / "groundtruth.json"
    gt_path.write_text(json.dumps(groundtruth, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[ok] total_features={total_features}, erroneous_features={len(err_features)}, "
          f"clean_features={clean_features}, ratio=1:{max(clean_features,1)/max(len(err_features),1):.1f}")
    print(f"[ok] injected feature-level errors: {len(injected)}, unit-level errors: {len(unit_errors)}")
    print(f"[ok] output -> {out_dir.resolve()}")


if __name__ == "__main__":
    main()








