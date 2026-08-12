-- ============================================================================
-- verify_qa_ledger.sql — QA-Ledger 关键验证 (显式 UUID, 可重复执行)
-- 1) 建表清单  2) 完整链路写入  3) ★ UPDATE/DELETE qa_verdict 被数据库拒绝
-- ============================================================================
\pset pager off
\set ON_ERROR_STOP off

\echo '====================================================='
\echo '[1] 表清单'
\echo '====================================================='
SELECT tablename FROM pg_tables WHERE schemaname='qa' ORDER BY tablename;

\echo ''
\echo '====================================================='
\echo '[2] 完整链路演示写入 (task -> unit -> finding -> verdict)'
\echo '====================================================='
INSERT INTO qa.qa_task (id, task_no, project_id, batch_no, standard_version, sample_plan, status, created_by, trace_id)
VALUES ('10000000-0000-0000-0000-000000000001','QT-20260814-001','示范项目 2026-A','BATCH-001','GB/T 24356 (v1.0.0 预置)','{"units":5,"mode":"全检"}','RUNNING','kg-commander','trace-0001')
ON CONFLICT (id) DO NOTHING;

INSERT INTO qa.qa_unit (id, task_id, unit_code, layer_summary, geom, status, version)
VALUES ('20000000-0000-0000-0000-000000000001','10000000-0000-0000-0000-000000000001','A','{"road":9,"building":30,"water":7}', ST_GeomFromText('POLYGON((0 0,1000 0,1000 1000,0 1000,0 0))',4547),'INSPECTED',1)
ON CONFLICT (id) DO NOTHING;

INSERT INTO qa.qa_finding (id, unit_id, rule_id, ruleset_version, skill_version, layer, feature_id, check_type, geom, measured_value, threshold, passed, trace_id)
VALUES ('30000000-0000-0000-0000-000000000001','20000000-0000-0000-0000-000000000001','KAOGONG-TOPO-006','1.0.0','topo-consistency@0.1.0','road',6,'dangle', ST_GeomFromText('POINT(850 600)',4547),'endpoint not connected','tolerance=1m',false,'trace-0001')
ON CONFLICT (id) DO NOTHING;

INSERT INTO qa.qa_verdict (id, task_id, unit_id, finding_id, severity, deduction, unit_score, batch_grade, basis_clause, evidence_level, version, created_by, trace_id)
VALUES ('40000000-0000-0000-0000-000000000001','10000000-0000-0000-0000-000000000001','20000000-0000-0000-0000-000000000001','30000000-0000-0000-0000-000000000001','B',3.00,92.00,'良','GB/T 24356 附录A A.2 逻辑一致性(占位引文)','强',1,'kg-adjudicator','trace-0001')
ON CONFLICT (id) DO NOTHING;

\echo '写入成功: task/unit/finding/verdict 均已落库'
SELECT v.id, v.severity, v.deduction, v.unit_score, v.basis_clause, v.version
FROM qa.qa_verdict v WHERE v.id = '40000000-0000-0000-0000-000000000001';

\echo ''
\echo '====================================================='
\echo '[3] ★ 尝试 UPDATE qa_verdict (必须被数据库拒绝)'
\echo '====================================================='
UPDATE qa.qa_verdict SET unit_score = 100 WHERE id = '40000000-0000-0000-0000-000000000001';

\echo ''
\echo '====================================================='
\echo '[4] ★ 尝试 DELETE qa_verdict (必须被数据库拒绝)'
\echo '====================================================='
DELETE FROM qa.qa_verdict WHERE id = '40000000-0000-0000-0000-000000000001';

\echo ''
\echo '====================================================='
\echo '[5] 追加式版本化: 人工存疑 -> 追加 v2 (原判定保留)'
\echo '====================================================='
INSERT INTO qa.qa_verdict (id, task_id, unit_id, finding_id, severity, deduction, unit_score, batch_grade, basis_clause, evidence_level, version, created_by, trace_id)
VALUES ('40000000-0000-0000-0000-000000000002','10000000-0000-0000-0000-000000000001','20000000-0000-0000-0000-000000000001','30000000-0000-0000-0000-000000000001','C',1.00,96.00,'良','GB/T 24356 附录A A.2 复核后调整(占位引文)','强',2,'human-l2:zhang-san','trace-0001');
SELECT version, severity, unit_score, created_by FROM qa.qa_verdict WHERE finding_id = '30000000-0000-0000-0000-000000000001' ORDER BY version;

\echo ''
\echo '====================================================='
\echo '[6] audit_log 自动审计(INSERT 触发器)'
\echo '====================================================='
SELECT trace_id, actor, action, object_type, object_id, detail->>'unit_score' AS score FROM qa.audit_log ORDER BY id DESC LIMIT 3;

\echo ''
\echo '====================================================='
\echo '[7] 权限验证: kaogong_app 对 qa_verdict 只读'
\echo '====================================================='
SET ROLE kaogong_app;
SELECT count(*) AS app_can_select FROM qa.qa_verdict;
\echo '--- kaogong_app 尝试 INSERT qa_verdict (应被权限拒绝) ---'
INSERT INTO qa.qa_verdict (id, task_id, unit_id, severity, unit_score, basis_clause, created_by)
VALUES ('40000000-0000-0000-0000-000000000009','10000000-0000-0000-0000-000000000001','20000000-0000-0000-0000-000000000001','A',50,'x','kg-adjudicator');
RESET ROLE;

\echo ''
\echo '验证完成: qa_verdict 只读追加约束生效'
