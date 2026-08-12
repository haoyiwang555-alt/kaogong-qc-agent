---
name: risk-gate
description: 动作风险门控(L0/L1/L2/L3 判级, 决定自主执行/需审批/禁止自动执行)。策略引擎异常时 fail-closed 一律按 L3。任何写操作执行前必须调用。
version: 0.1.0
license: Apache-2.0
input: action_spec {action_type,target,params,actor}, policy_version
output: {action_id, risk_level, required_approver_level, rationale, rollback_required, idempotency_key}
failure: fail-closed —— 策略缺失/异常一律 L3 禁止自动执行
---
