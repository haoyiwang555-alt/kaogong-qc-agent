---
name: topo-consistency
description: 拓扑一致性检查(悬挂线/伪结点/面重叠)。确定性计算, LLM 不参与判定。只陈述事实, 不做定级。
version: 0.1.0
license: Apache-2.0
input: unit_id, layer_name, geometry_type, checks[], tolerance, scope_geom(可选)
output: findings[] {rule_id, unit_id, layer, feature_id, check_type, geom(WKT), measured_value, threshold, passed:false}
failure: 单要素异常 -> 记为 finding 并继续; 超时按网格分片重试; 三次失败 -> SKIPPED 上报, 绝不静默跳过
---
