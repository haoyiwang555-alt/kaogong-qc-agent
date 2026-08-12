---
name: completeness-check
description: 完整性检查 - 接边裂缝(相邻图幅道路在边界处不衔接)。确定性计算。只陈述事实, 不做定级。
version: 0.1.0
license: Apache-2.0
input: unit_id/batch, layer_name, tolerance
output: findings[] {rule_id, unit_id, layer, feature_id, check_type:edge_gap, geom, measured_value, threshold, passed:false}
failure: 无边界上下文时标记 SKIPPED 上报, 不静默跳过
---
