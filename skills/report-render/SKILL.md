---
name: report-render
description: 按 QA-Ledger 台账渲染质检报告(HTML + PDF)。LLM 仅用于文本润色, 数据来自确定性台账。
version: 0.1.0
license: Apache-2.0
input: findings[], verdicts{scores}, task meta
output: report.html / report.pdf
failure: 渲染失败重试1次后输出原始 JSON 附件, 不伪造报告
---
