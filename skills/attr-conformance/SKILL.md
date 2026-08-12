---
name: attr-conformance
description: 属性符合性检查(必填空值/编码表值域/大小写与首尾空格)。确定性计算。只陈述事实, 不做定级。
version: 0.1.0
license: Apache-2.0
input: unit_id, layer_name, ruleset 中 attr_conformance 规则
output: findings[] {rule_id, unit_id, layer, feature_id, check_type, geom(可空), measured_value, threshold, passed:false}
failure: 单要素异常 -> 跳过该要素并记录; 不静默跳过
---
