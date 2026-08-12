#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
report-render - 质检报告渲染 (PoC: HTML + PDF)
数据来源: findings_all.json + verdicts.json (确定性台账)
用法:
  python run.py --findings ... --verdicts ... --task "QT-20260814-001" --project "示范项目 2026-A" --out-dir ...
"""
from __future__ import annotations

import argparse
import html
import json
import time
from pathlib import Path


def render_html(task, project, findings, verdicts) -> str:
    scores = verdicts.get("scores", {})
    rows = ""
    sev_count = {}
    for v in verdicts.get("verdicts", []):
        s = v.get("severity", "?")
        sev_count[s] = sev_count.get(s, 0) + 1
    sev_label = "".join(f"<span class='sev'>{k}: {sev_count.get(k,0)}</span>" for k in "ABCD")
    for u in sorted(scores):
        sc = scores[u]
        rows += f"<tr><td>{html.escape(u)}</td><td>{sc['unit_score']}</td><td>{sc['batch_grade']}</td><td>{sc['findings']}</td><td>{sc['deduction']}</td></tr>"
    flist = ""
    for f in findings:
        flist += (
            f"<tr><td>{html.escape(f.get('unit_id',''))}</td><td>{html.escape(f.get('layer',''))}</td>"
            f"<td>{f.get('feature_id')}</td><td>{html.escape(f.get('check_type',''))}</td>"
            f"<td>{html.escape(f.get('geom') or '')}</td><td>{html.escape(f.get('measured_value',''))}</td></tr>"
        )
    return f"""<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8">
<title>考工质检报告 {html.escape(task)}</title>
<style>
 body{{font-family:"Microsoft YaHei",sans-serif;margin:40px;color:#222}}
 h1{{font-size:22px}} h2{{font-size:17px;border-left:4px solid #2f6fed;padding-left:8px;margin-top:30px}}
 table{{border-collapse:collapse;width:100%;font-size:13px}} td,th{{border:1px solid #ccc;padding:6px 8px;text-align:left}}
 th{{background:#f0f4ff}} .sev{{background:#fff3e0;padding:2px 8px;margin-right:6px;border-radius:4px}}
 .meta{{color:#666;font-size:13px}} .footer{{color:#999;font-size:12px;margin-top:40px}}
</style></head><body>
<h1>空间数据成果质检报告</h1>
<p class="meta">任务号: {html.escape(task)} · 项目: {html.escape(project)} · 生成时间: {time.strftime('%Y-%m-%d %H:%M:%S')}</p>
<h2>一、批次判定汇总</h2><div>{sev_label}</div>
<h2>二、单位成果质量得分</h2>
<table><tr><th>图幅</th><th>得分</th><th>等级</th><th>finding数</th><th>总扣分</th></tr>{rows}</table>
<h2>三、问题明细（坐标级定位）</h2>
<table><tr><th>图幅</th><th>图层</th><th>要素ID</th><th>检查项</th><th>定位</th><th>测量值</th></tr>{flist}</table>
<p class="footer">本报告由考工系统自动生成；判定数据存于 QA-Ledger(qa_verdict 只读追加)。初赛 PoC 使用预置规则集 v1.0.0。</p>
</body></html>"""


def render_pdf(out_html: Path, out_pdf: Path) -> bool:
    try:
        import pdfkit
        pdfkit.from_file(str(out_html), str(out_pdf))
        return True
    except Exception:
        pass
    try:
        # 兜底: 用 reportlab 生成简易 PDF
        from reportlab.lib.pagesizes import A4
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
        from reportlab.lib.styles import getSampleStyleSheet
        import re
        text = re.sub(r"<[^>]+>", " ", out_html.read_text(encoding="utf-8"))
        doc = SimpleDocTemplate(str(out_pdf), pagesize=A4)
        styles = getSampleStyleSheet()
        doc.build([Paragraph(line.strip(), styles["Normal"]) for line in text.splitlines() if line.strip()][:200])
        return True
    except Exception as e:
        print("[report-render] pdf fallback failed:", e)
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--findings", required=True)
    ap.add_argument("--verdicts", required=True)
    ap.add_argument("--task", default="QT-20260814-001")
    ap.add_argument("--project", default="示范项目 2026-A")
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()

    findings = json.loads(Path(args.findings).read_text(encoding="utf-8"))
    verdicts = json.loads(Path(args.verdicts).read_text(encoding="utf-8"))
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    html_text = render_html(args.task, args.project, findings, verdicts)
    (out / "qa_report.html").write_text(html_text, encoding="utf-8")
    pdf_ok = render_pdf(out / "qa_report.html", out / "qa_report.pdf")
    print(f"[report-render] report -> {out / 'qa_report.html'} pdf={pdf_ok}")


if __name__ == "__main__":
    main()
