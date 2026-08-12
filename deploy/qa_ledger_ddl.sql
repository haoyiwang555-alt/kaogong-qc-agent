-- ============================================================================
-- 考工 KaoGong · QA-Ledger 共享状态模型 DDL
-- 对应方案书 3.6 节: qa_task / qa_unit / qa_ruleset / qa_finding / qa_verdict /
--                    qa_action / qa_memory / audit_log
--
-- ★ 全案最关键的安全设计: qa_verdict 表数据库层约束 + 触发器禁止 UPDATE/DELETE,
--   只允许 INSERT —— "AI 无权给自己打分"的技术落点。
--
-- 可重复执行: 全部使用 IF NOT EXISTS / DO 块。
-- 用法: docker exec -i kaogong-db psql -U kaogong -d qa_ledger < qa_ledger_ddl.sql
-- ============================================================================

BEGIN;

-- ---------------------------------------------------------------------------
-- 0. Schema 与扩展
-- ---------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS qa;
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS vector;

-- ---------------------------------------------------------------------------
-- 1. 质检任务
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS qa.qa_task (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    task_no         text NOT NULL UNIQUE,              -- 如 QT-20260814-001
    project_id      text NOT NULL,                      -- 项目标识
    batch_no        text,
    standard_version text,                              -- 适用标准版本
    sample_plan     jsonb NOT NULL DEFAULT '{}'::jsonb, -- 抽样方案
    status          text NOT NULL DEFAULT 'CREATED'
                    CHECK (status IN ('CREATED','RUNNING','INSPECTING','ADJUDICATING','REMEDIATING','REPORTED','CLOSED')),
    created_by      text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    trace_id        text
);

-- ---------------------------------------------------------------------------
-- 2. 单位成果(图幅/数据集), 含 PostGIS 范围几何 + 乐观锁版本号
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS qa.qa_unit (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id      uuid NOT NULL REFERENCES qa.qa_task(id),
    unit_code    text NOT NULL,                          -- 图幅号 A/B/C/D/E
    layer_summary jsonb NOT NULL DEFAULT '{}'::jsonb,    -- 图层/要素统计
    geom         geometry(Polygon,4547),                 -- 图幅范围 (CGCS2000 3度带)
    status       text NOT NULL DEFAULT 'INTACT'
                 CHECK (status IN ('INTACT','INSPECTED','ADJUDICATED','REMEDIATING','VERIFIED','BLOCKED')),
    version      int NOT NULL DEFAULT 1,                 -- 乐观锁: 并发检查时 CAS
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (task_id, unit_code)
);

-- ---------------------------------------------------------------------------
-- 3. 规则集 (版本化, 每条规则带 source_clause 条款引文)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS qa.qa_ruleset (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id    uuid NOT NULL REFERENCES qa.qa_task(id),
    version    text NOT NULL,                            -- 语义化版本 1.0.0
    rules      jsonb NOT NULL DEFAULT '[]'::jsonb,       -- [ {rule_id, check_type, target_layer, params, threshold, severity_hint, source_clause, resolved_by, confidence} ]
    unresolved jsonb NOT NULL DEFAULT '[]'::jsonb,       -- 无法编译交人工的条款
    status     text NOT NULL DEFAULT 'PENDING_REVIEW'
               CHECK (status IN ('PENDING_REVIEW','ACTIVE','SUPERSEDED')),
    created_by text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (task_id, version)
);

-- ---------------------------------------------------------------------------
-- 4. 问题记录 (finding): 检查员只陈述事实, 精确定位 geom
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS qa.qa_finding (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    unit_id       uuid NOT NULL REFERENCES qa.qa_unit(id),
    rule_id       text NOT NULL,
    ruleset_version text NOT NULL,                      -- 结论永久绑定当时规则版本
    skill_version text,                                 -- 使用的 Skill 版本
    layer         text NOT NULL,
    feature_id    bigint,                               -- 数据侧 fid
    check_type    text NOT NULL,
    geom          geometry,                             -- 错误位置精确几何
    measured_value text,
    threshold     text,
    passed        boolean NOT NULL DEFAULT false,
    evidence_uri  text,                                 -- 证据包 URI (MinIO)
    trace_id      text,
    status        text NOT NULL DEFAULT 'OPEN'
                  CHECK (status IN ('OPEN','VERIFIED','REJECTED','REMEDIATED','SKIPPED')),
    created_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (unit_id, rule_id, feature_id)
);

-- ---------------------------------------------------------------------------
-- 5. ★ qa_verdict 判定结果 —— 只读追加, AI 无权给自己打分
--    约束 + 触发器: 禁止 UPDATE 与 DELETE, 只允许 INSERT
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS qa.qa_verdict (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id       uuid NOT NULL REFERENCES qa.qa_task(id),
    unit_id       uuid NOT NULL REFERENCES qa.qa_unit(id),
    finding_id    uuid REFERENCES qa.qa_finding(id),
    severity      text NOT NULL CHECK (severity IN ('A','B','C','D')),
    deduction     numeric(6,2) NOT NULL DEFAULT 0 CHECK (deduction >= 0),
    unit_score    numeric(6,2) NOT NULL CHECK (unit_score BETWEEN 0 AND 100),
    batch_grade   text CHECK (batch_grade IN ('优','良','合格','不合格')),
    basis_clause  text NOT NULL,                        -- 判定依据条款引文, 无引文不成结论
    evidence_level text NOT NULL DEFAULT '强'
                   CHECK (evidence_level IN ('强','弱','缺失')),
    version       int NOT NULL DEFAULT 1 CHECK (version >= 1),  -- 追加式版本链
    created_by    text NOT NULL,                        -- 仅 score-compute Skill
    created_at    timestamptz NOT NULL DEFAULT now(),
    trace_id      text,
    UNIQUE (unit_id, finding_id, version)
);

-- 数据库层触发器: 任何 UPDATE/DELETE 直接抛错
CREATE OR REPLACE FUNCTION qa.qa_verdict_immutable() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        RAISE EXCEPTION 'qa_verdict 只读追加: 禁止 UPDATE (id=%, unit_id=%, version=%) — 判定不可篡改, AI 无权给自己打分',
            OLD.id, OLD.unit_id, OLD.version;
    ELSIF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'qa_verdict 只读追加: 禁止 DELETE (id=%) — 判定永久保留, 分歧只能追加新版本',
            OLD.id;
    END IF;
    RETURN NULL;
END; $$;

DROP TRIGGER IF EXISTS trg_qa_verdict_no_update ON qa.qa_verdict;
CREATE TRIGGER trg_qa_verdict_no_update
    BEFORE UPDATE ON qa.qa_verdict
    FOR EACH ROW EXECUTE FUNCTION qa.qa_verdict_immutable();

DROP TRIGGER IF EXISTS trg_qa_verdict_no_delete ON qa.qa_verdict;
CREATE TRIGGER trg_qa_verdict_no_delete
    BEFORE DELETE ON qa.qa_verdict
    FOR EACH ROW EXECUTE FUNCTION qa.qa_verdict_immutable();

-- 追加写入审计: 每次 INSERT qa_verdict 自动写 audit_log
CREATE OR REPLACE FUNCTION qa.qa_verdict_audit() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = qa, pg_catalog AS $$
BEGIN
    INSERT INTO qa.audit_log (trace_id, actor, action, object_type, object_id, detail)
    VALUES (NEW.trace_id, NEW.created_by, 'INSERT', 'qa_verdict', NEW.id::text,
            jsonb_build_object('unit_id', NEW.unit_id, 'severity', NEW.severity,
                               'unit_score', NEW.unit_score, 'version', NEW.version));
    RETURN NEW;
END; $$;

DROP TRIGGER IF EXISTS trg_qa_verdict_audit ON qa.qa_verdict;
CREATE TRIGGER trg_qa_verdict_audit
    AFTER INSERT ON qa.qa_verdict
    FOR EACH ROW EXECUTE FUNCTION qa.qa_verdict_audit();

-- ---------------------------------------------------------------------------
-- 6. 整改动作 (风险分级 / 审批状态 / 幂等 / 回滚)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS qa.qa_action (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    unit_id            uuid NOT NULL REFERENCES qa.qa_unit(id),
    finding_id         uuid REFERENCES qa.qa_finding(id),
    action_type        text NOT NULL,                   -- trim_whitespace / case_normalize / edge_adjust ...
    risk_level         text NOT NULL CHECK (risk_level IN ('L1','L2','L3')),
    approval_status    text NOT NULL DEFAULT 'PENDING'
                       CHECK (approval_status IN ('PENDING','APPROVED','HOLD','EXECUTED','REJECTED','ROLLED_BACK')),
    approval_token     text,                            -- 绑定 Matrix 审批消息 event_id, 不可伪造
    approval_by        text,
    approval_at        timestamptz,
    snapshot_before_uri text,
    snapshot_after_uri  text,
    idempotency_key    text NOT NULL UNIQUE,
    rollback_point     text,
    rationale          text,
    trace_id           text,
    created_by         text NOT NULL,
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- 7. 记忆库 (pgvector): 项目特征 → 高发错误模式
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS qa.qa_memory (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id    uuid REFERENCES qa.qa_task(id),
    project_meta jsonb NOT NULL DEFAULT '{}'::jsonb,
    content    text NOT NULL,                           -- 案例描述 / 规则候选
    embedding  vector(1024),                            -- 1024 维(如 text-embedding-v4); pgvector 索引上限 2000 维
    rule_candidate jsonb,                               -- 新规则候选, 默认待审核
    status     text NOT NULL DEFAULT 'PENDING_REVIEW'
               CHECK (status IN ('PENDING_REVIEW','APPROVED','REJECTED')),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_qa_memory_embedding ON qa.qa_memory USING hnsw (embedding vector_cosine_ops);

-- ---------------------------------------------------------------------------
-- 8. 审计日志: who / what / when / trace_id / approval_id
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS qa.audit_log (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    trace_id    text,
    actor       text NOT NULL,
    action      text NOT NULL,                          -- INSERT/UPDATE/DELETE/APPROVE/HOLD...
    object_type text NOT NULL,
    object_id   text,
    detail      jsonb NOT NULL DEFAULT '{}'::jsonb,
    approval_id text,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_audit_log_trace ON qa.audit_log (trace_id);
CREATE INDEX IF NOT EXISTS idx_audit_log_object ON qa.audit_log (object_type, object_id);

-- ---------------------------------------------------------------------------
-- 9. 角色与权限 (PoC 级职责隔离)
--    kaogong_app           : 所有 Agent 的默认身份, qa_verdict 只读
--    kaogong_verdict_writer: 仅 score-compute Skill, qa_verdict 仅 INSERT
-- ---------------------------------------------------------------------------
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'kaogong_app') THEN
        CREATE ROLE kaogong_app LOGIN PASSWORD 'KaogongApp2026';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'kaogong_verdict_writer') THEN
        CREATE ROLE kaogong_verdict_writer LOGIN PASSWORD 'KaogongVerdict2026';
    END IF;
END $$;

GRANT USAGE ON SCHEMA qa TO kaogong_app, kaogong_verdict_writer;
GRANT SELECT ON ALL TABLES IN SCHEMA qa TO kaogong_app;
GRANT INSERT, UPDATE ON qa.qa_task, qa.qa_unit, qa.qa_ruleset, qa.qa_finding, qa.qa_action, qa.qa_memory TO kaogong_app;
GRANT INSERT ON qa.audit_log TO kaogong_app;

-- 判定写入通道: 仅 INSERT, 永不 UPDATE/DELETE (权限层再兜底)
GRANT SELECT ON qa.qa_verdict TO kaogong_app;
GRANT INSERT ON qa.qa_verdict TO kaogong_verdict_writer;
GRANT SELECT ON qa.qa_verdict TO kaogong_verdict_writer;
REVOKE UPDATE, DELETE ON qa.qa_verdict FROM kaogong_app, kaogong_verdict_writer, PUBLIC;

COMMIT;




