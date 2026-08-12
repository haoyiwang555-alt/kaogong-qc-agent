---
name: severity-grade
description: 缺陷定级与质量评分(A/B/C/D 定级 + 单位成果得分 + 批次质量等级)。唯一允许向 qa_verdict INSERT 的 Skill; qa_verdict 对所有角色只读追加。
version: 0.1.0
license: Apache-2.0
input: findings[], ruleset.grading_table, evidence_level, context
output: verdicts[] {finding_id, severity, deduction, unit_score, basis_clause, evidence_level, needs_human_review}
permission: 写 qa_verdict 仅 INSERT(数据库触发器禁止 UPDATE/DELETE); 证据缺失时拒绝定级
---
