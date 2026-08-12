#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
evidence-pack - 证据打包 (PoC 简化版: 坐标 + 属性文本, 截图可选)
用法:
  python run.py --findings <findings.json> --gpkg <unit.gpkg> --out-dir <evidence_dir> [--render]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import geopandas as gpd
from shapely.wkt import loads as wkt_loads


def render_png(gdf, fid, geom, path: Path) -> bool:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(6, 6))
        gdf.plot(ax=ax, color="#cccccc", edgecolor="#888888")
        if geom is not None and not geom.is_empty:
            x, y = geom.x, geom.y
            ax.plot(x, y, marker="x", color="red", markersize=12)
            ax.annotate(f"fid={fid}", (x, y), textcoords="offset points", xytext=(8, 8), color="red")
        ax.set_title(f"finding evidence fid={fid}")
        ax.set_aspect("equal")
        fig.tight_layout()
        fig.savefig(path, dpi=120)
        plt.close(fig)
        return True
    except Exception as e:
        print(f"[evidence-pack] render failed: {e}", file=sys.stderr)
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--findings", required=True)
    ap.add_argument("--gpkg", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--trace-id", default="trace-demo")
    args = ap.parse_args()

    findings = json.loads(Path(args.findings).read_text(encoding="utf-8"))
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    bundles = []

    for f in findings:
        unit = f["unit_id"]
        layer = f["layer"]
        fid = f["feature_id"]
        gdf = gpd.read_file(args.gpkg, layer=layer)
        row = gdf.iloc[fid - 1]
        attrs = {k: str(v) for k, v in row.drop(columns="geometry").to_dict().items()}
        geom = None
        if f.get("geom"):
            try:
                geom = wkt_loads(f["geom"])
            except Exception:
                geom = None
        render_ok = False
        png_name = None
        if args.render:
            png_name = f"ev_{unit}_{layer}_{fid}.png"
            render_ok = render_png(gdf, fid, geom, out_dir / png_name)
        bundle = {
            "subject_type": "finding",
            "subject_id": f.get("id", f"{unit}-{layer}-{fid}"),
            "unit_id": unit,
            "layer": layer,
            "feature_id": fid,
            "coords": {"x": round(geom.x, 3), "y": round(geom.y, 3)} if geom is not None else None,
            "attrs_snapshot": attrs,
            "render_failed": bool(args.render and not render_ok),
            "png": png_name if render_ok else None,
            "trace_id": f.get("trace_id", args.trace_id),
            "uri": f"minio://kaogong-evidence/{unit}/{layer}/{fid}.json",
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        bundles.append(bundle)

    (out_dir / "evidence_index.json").write_text(json.dumps(bundles, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[evidence-pack] bundles={len(bundles)} -> {out_dir}")


if __name__ == "__main__":
    main()
