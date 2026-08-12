--
-- PostgreSQL database dump
--

-- Dumped from database version 16.4 (Debian 16.4-1.pgdg110+2)
-- Dumped by pg_dump version 16.4 (Debian 16.4-1.pgdg110+2)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: qa; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA qa;


--
-- Name: qa_verdict_audit(); Type: FUNCTION; Schema: qa; Owner: -
--

CREATE FUNCTION qa.qa_verdict_audit() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'qa', 'pg_catalog'
    AS $$
BEGIN
    INSERT INTO qa.audit_log (trace_id, actor, action, object_type, object_id, detail)
    VALUES (NEW.trace_id, NEW.created_by, 'INSERT', 'qa_verdict', NEW.id::text,
            jsonb_build_object('unit_id', NEW.unit_id, 'severity', NEW.severity,
                               'unit_score', NEW.unit_score, 'version', NEW.version));
    RETURN NEW;
END; $$;


--
-- Name: qa_verdict_immutable(); Type: FUNCTION; Schema: qa; Owner: -
--

CREATE FUNCTION qa.qa_verdict_immutable() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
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


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: audit_log; Type: TABLE; Schema: qa; Owner: -
--

CREATE TABLE qa.audit_log (
    id bigint NOT NULL,
    trace_id text,
    actor text NOT NULL,
    action text NOT NULL,
    object_type text NOT NULL,
    object_id text,
    detail jsonb DEFAULT '{}'::jsonb NOT NULL,
    approval_id text,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: audit_log_id_seq; Type: SEQUENCE; Schema: qa; Owner: -
--

ALTER TABLE qa.audit_log ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME qa.audit_log_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: qa_action; Type: TABLE; Schema: qa; Owner: -
--

CREATE TABLE qa.qa_action (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    unit_id uuid NOT NULL,
    finding_id uuid,
    action_type text NOT NULL,
    risk_level text NOT NULL,
    approval_status text DEFAULT 'PENDING'::text NOT NULL,
    approval_token text,
    approval_by text,
    approval_at timestamp with time zone,
    snapshot_before_uri text,
    snapshot_after_uri text,
    idempotency_key text NOT NULL,
    rollback_point text,
    rationale text,
    trace_id text,
    created_by text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT qa_action_approval_status_check CHECK ((approval_status = ANY (ARRAY['PENDING'::text, 'APPROVED'::text, 'HOLD'::text, 'EXECUTED'::text, 'REJECTED'::text, 'ROLLED_BACK'::text]))),
    CONSTRAINT qa_action_risk_level_check CHECK ((risk_level = ANY (ARRAY['L1'::text, 'L2'::text, 'L3'::text])))
);


--
-- Name: qa_finding; Type: TABLE; Schema: qa; Owner: -
--

CREATE TABLE qa.qa_finding (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    unit_id uuid NOT NULL,
    rule_id text NOT NULL,
    ruleset_version text NOT NULL,
    skill_version text,
    layer text NOT NULL,
    feature_id bigint,
    check_type text NOT NULL,
    geom public.geometry,
    measured_value text,
    threshold text,
    passed boolean DEFAULT false NOT NULL,
    evidence_uri text,
    trace_id text,
    status text DEFAULT 'OPEN'::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT qa_finding_status_check CHECK ((status = ANY (ARRAY['OPEN'::text, 'VERIFIED'::text, 'REJECTED'::text, 'REMEDIATED'::text, 'SKIPPED'::text])))
);


--
-- Name: qa_memory; Type: TABLE; Schema: qa; Owner: -
--

CREATE TABLE qa.qa_memory (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    task_id uuid,
    project_meta jsonb DEFAULT '{}'::jsonb NOT NULL,
    content text NOT NULL,
    embedding public.vector(1024),
    rule_candidate jsonb,
    status text DEFAULT 'PENDING_REVIEW'::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT qa_memory_status_check CHECK ((status = ANY (ARRAY['PENDING_REVIEW'::text, 'APPROVED'::text, 'REJECTED'::text])))
);


--
-- Name: qa_ruleset; Type: TABLE; Schema: qa; Owner: -
--

CREATE TABLE qa.qa_ruleset (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    task_id uuid NOT NULL,
    version text NOT NULL,
    rules jsonb DEFAULT '[]'::jsonb NOT NULL,
    unresolved jsonb DEFAULT '[]'::jsonb NOT NULL,
    status text DEFAULT 'PENDING_REVIEW'::text NOT NULL,
    created_by text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT qa_ruleset_status_check CHECK ((status = ANY (ARRAY['PENDING_REVIEW'::text, 'ACTIVE'::text, 'SUPERSEDED'::text])))
);


--
-- Name: qa_task; Type: TABLE; Schema: qa; Owner: -
--

CREATE TABLE qa.qa_task (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    task_no text NOT NULL,
    project_id text NOT NULL,
    batch_no text,
    standard_version text,
    sample_plan jsonb DEFAULT '{}'::jsonb NOT NULL,
    status text DEFAULT 'CREATED'::text NOT NULL,
    created_by text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    trace_id text,
    CONSTRAINT qa_task_status_check CHECK ((status = ANY (ARRAY['CREATED'::text, 'RUNNING'::text, 'INSPECTING'::text, 'ADJUDICATING'::text, 'REMEDIATING'::text, 'REPORTED'::text, 'CLOSED'::text])))
);


--
-- Name: qa_unit; Type: TABLE; Schema: qa; Owner: -
--

CREATE TABLE qa.qa_unit (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    task_id uuid NOT NULL,
    unit_code text NOT NULL,
    layer_summary jsonb DEFAULT '{}'::jsonb NOT NULL,
    geom public.geometry(Polygon,4547),
    status text DEFAULT 'INTACT'::text NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT qa_unit_status_check CHECK ((status = ANY (ARRAY['INTACT'::text, 'INSPECTED'::text, 'ADJUDICATED'::text, 'REMEDIATING'::text, 'VERIFIED'::text, 'BLOCKED'::text])))
);


--
-- Name: qa_verdict; Type: TABLE; Schema: qa; Owner: -
--

CREATE TABLE qa.qa_verdict (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    task_id uuid NOT NULL,
    unit_id uuid NOT NULL,
    finding_id uuid,
    severity text NOT NULL,
    deduction numeric(6,2) DEFAULT 0 NOT NULL,
    unit_score numeric(6,2) NOT NULL,
    batch_grade text,
    basis_clause text NOT NULL,
    evidence_level text DEFAULT '强'::text NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    created_by text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    trace_id text,
    CONSTRAINT qa_verdict_batch_grade_check CHECK ((batch_grade = ANY (ARRAY['优'::text, '良'::text, '合格'::text, '不合格'::text]))),
    CONSTRAINT qa_verdict_deduction_check CHECK ((deduction >= (0)::numeric)),
    CONSTRAINT qa_verdict_evidence_level_check CHECK ((evidence_level = ANY (ARRAY['强'::text, '弱'::text, '缺失'::text]))),
    CONSTRAINT qa_verdict_severity_check CHECK ((severity = ANY (ARRAY['A'::text, 'B'::text, 'C'::text, 'D'::text]))),
    CONSTRAINT qa_verdict_unit_score_check CHECK (((unit_score >= (0)::numeric) AND (unit_score <= (100)::numeric))),
    CONSTRAINT qa_verdict_version_check CHECK ((version >= 1))
);


--
-- Data for Name: audit_log; Type: TABLE DATA; Schema: qa; Owner: -
--

COPY qa.audit_log (id, trace_id, actor, action, object_type, object_id, detail, approval_id, created_at) FROM stdin;
1	trace-0001	kg-adjudicator	INSERT	qa_verdict	40000000-0000-0000-0000-000000000001	{"unit_id": "20000000-0000-0000-0000-000000000001", "version": 1, "severity": "B", "unit_score": 92.00}	\N	2026-08-12 03:30:02.720693+00
2	trace-0001	human-l2:zhang-san	INSERT	qa_verdict	40000000-0000-0000-0000-000000000002	{"unit_id": "20000000-0000-0000-0000-000000000001", "version": 2, "severity": "C", "unit_score": 96.00}	\N	2026-08-12 03:30:02.724628+00
3	trace-kaogong-poc	kg-adjudicator	INSERT	qa_verdict	4c3223ef-dbff-4dff-832c-672f72828c44	{"unit_id": "20000000-0000-0000-0000-000000000001", "version": 1, "severity": "B", "unit_score": 87.00}	\N	2026-08-12 03:48:00.773318+00
4	trace-kaogong-poc	kg-adjudicator	INSERT	qa_verdict	2d19aeb1-9087-44f7-8117-d7cd55432c85	{"unit_id": "20000000-0000-0000-0000-000000000001", "version": 1, "severity": "B", "unit_score": 87.00}	\N	2026-08-12 03:48:00.773318+00
5	trace-kaogong-poc	kg-adjudicator	INSERT	qa_verdict	8adec67d-6a09-4c64-b371-23cedf3295ff	{"unit_id": "20000000-0000-0000-0000-000000000001", "version": 1, "severity": "D", "unit_score": 87.00}	\N	2026-08-12 03:48:00.773318+00
6	trace-kaogong-poc	kg-adjudicator	INSERT	qa_verdict	0372dba4-6063-4eb4-96d2-42dd69513336	{"unit_id": "20000000-0000-0000-0000-000000000001", "version": 1, "severity": "C", "unit_score": 87.00}	\N	2026-08-12 03:48:00.773318+00
\.


--
-- Data for Name: qa_action; Type: TABLE DATA; Schema: qa; Owner: -
--

COPY qa.qa_action (id, unit_id, finding_id, action_type, risk_level, approval_status, approval_token, approval_by, approval_at, snapshot_before_uri, snapshot_after_uri, idempotency_key, rollback_point, rationale, trace_id, created_by, created_at, updated_at) FROM stdin;
\.


--
-- Data for Name: qa_finding; Type: TABLE DATA; Schema: qa; Owner: -
--

COPY qa.qa_finding (id, unit_id, rule_id, ruleset_version, skill_version, layer, feature_id, check_type, geom, measured_value, threshold, passed, evidence_uri, trace_id, status, created_at) FROM stdin;
30000000-0000-0000-0000-000000000001	20000000-0000-0000-0000-000000000001	KAOGONG-TOPO-006	1.0.0	topo-consistency@0.1.0	road	6	dangle	0101000020C31100000000000000908A400000000000C08240	endpoint not connected	tolerance=1m	f	\N	trace-0001	OPEN	2026-08-12 03:30:02.719038+00
\.


--
-- Data for Name: qa_memory; Type: TABLE DATA; Schema: qa; Owner: -
--

COPY qa.qa_memory (id, task_id, project_meta, content, embedding, rule_candidate, status, created_at) FROM stdin;
\.


--
-- Data for Name: qa_ruleset; Type: TABLE DATA; Schema: qa; Owner: -
--

COPY qa.qa_ruleset (id, task_id, version, rules, unresolved, status, created_by, created_at) FROM stdin;
\.


--
-- Data for Name: qa_task; Type: TABLE DATA; Schema: qa; Owner: -
--

COPY qa.qa_task (id, task_no, project_id, batch_no, standard_version, sample_plan, status, created_by, created_at, updated_at, trace_id) FROM stdin;
10000000-0000-0000-0000-000000000001	QT-20260814-001	示范项目 2026-A	BATCH-001	GB/T 24356 (v1.0.0 预置)	{"mode": "全检", "units": 5}	RUNNING	kg-commander	2026-08-12 03:30:02.70842+00	2026-08-12 03:30:02.70842+00	trace-0001
\.


--
-- Data for Name: qa_unit; Type: TABLE DATA; Schema: qa; Owner: -
--

COPY qa.qa_unit (id, task_id, unit_code, layer_summary, geom, status, version, created_at, updated_at) FROM stdin;
20000000-0000-0000-0000-000000000001	10000000-0000-0000-0000-000000000001	A	{"road": 9, "water": 7, "building": 30}	0103000020C31100000100000005000000000000000000000000000000000000000000000000408F4000000000000000000000000000408F400000000000408F4000000000000000000000000000408F4000000000000000000000000000000000	INSPECTED	1	2026-08-12 03:30:02.710004+00	2026-08-12 03:30:02.710004+00
\.


--
-- Data for Name: qa_verdict; Type: TABLE DATA; Schema: qa; Owner: -
--

COPY qa.qa_verdict (id, task_id, unit_id, finding_id, severity, deduction, unit_score, batch_grade, basis_clause, evidence_level, version, created_by, created_at, trace_id) FROM stdin;
40000000-0000-0000-0000-000000000001	10000000-0000-0000-0000-000000000001	20000000-0000-0000-0000-000000000001	30000000-0000-0000-0000-000000000001	B	3.00	92.00	良	GB/T 24356 附录A A.2 逻辑一致性(占位引文)	强	1	kg-adjudicator	2026-08-12 03:30:02.720693+00	trace-0001
40000000-0000-0000-0000-000000000002	10000000-0000-0000-0000-000000000001	20000000-0000-0000-0000-000000000001	30000000-0000-0000-0000-000000000001	C	1.00	96.00	良	GB/T 24356 附录A A.2 复核后调整(占位引文)	强	2	human-l2:zhang-san	2026-08-12 03:30:02.724628+00	trace-0001
4c3223ef-dbff-4dff-832c-672f72828c44	10000000-0000-0000-0000-000000000001	20000000-0000-0000-0000-000000000001	\N	B	5.00	87.00	良	GB/T 24356 附录A 逻辑一致性(占位, 待核验)	强	1	kg-adjudicator	2026-08-12 03:48:00.773318+00	trace-kaogong-poc
2d19aeb1-9087-44f7-8117-d7cd55432c85	10000000-0000-0000-0000-000000000001	20000000-0000-0000-0000-000000000001	\N	B	5.00	87.00	良	GB/T 24356 附录A 逻辑一致性(占位, 待核验)	强	1	kg-adjudicator	2026-08-12 03:48:00.773318+00	trace-kaogong-poc
8adec67d-6a09-4c64-b371-23cedf3295ff	10000000-0000-0000-0000-000000000001	20000000-0000-0000-0000-000000000001	\N	D	1.00	87.00	良	GB/T 24356 附录B 属性精度(占位, 待核验)	强	1	kg-adjudicator	2026-08-12 03:48:00.773318+00	trace-kaogong-poc
0372dba4-6063-4eb4-96d2-42dd69513336	10000000-0000-0000-0000-000000000001	20000000-0000-0000-0000-000000000001	\N	C	2.00	87.00	良	GB/T 24356 附录B 属性精度(占位, 待核验)	强	1	kg-adjudicator	2026-08-12 03:48:00.773318+00	trace-kaogong-poc
\.


--
-- Name: audit_log_id_seq; Type: SEQUENCE SET; Schema: qa; Owner: -
--

SELECT pg_catalog.setval('qa.audit_log_id_seq', 6, true);


--
-- Name: audit_log audit_log_pkey; Type: CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.audit_log
    ADD CONSTRAINT audit_log_pkey PRIMARY KEY (id);


--
-- Name: qa_action qa_action_idempotency_key_key; Type: CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_action
    ADD CONSTRAINT qa_action_idempotency_key_key UNIQUE (idempotency_key);


--
-- Name: qa_action qa_action_pkey; Type: CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_action
    ADD CONSTRAINT qa_action_pkey PRIMARY KEY (id);


--
-- Name: qa_finding qa_finding_pkey; Type: CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_finding
    ADD CONSTRAINT qa_finding_pkey PRIMARY KEY (id);


--
-- Name: qa_finding qa_finding_unit_id_rule_id_feature_id_key; Type: CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_finding
    ADD CONSTRAINT qa_finding_unit_id_rule_id_feature_id_key UNIQUE (unit_id, rule_id, feature_id);


--
-- Name: qa_memory qa_memory_pkey; Type: CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_memory
    ADD CONSTRAINT qa_memory_pkey PRIMARY KEY (id);


--
-- Name: qa_ruleset qa_ruleset_pkey; Type: CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_ruleset
    ADD CONSTRAINT qa_ruleset_pkey PRIMARY KEY (id);


--
-- Name: qa_ruleset qa_ruleset_task_id_version_key; Type: CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_ruleset
    ADD CONSTRAINT qa_ruleset_task_id_version_key UNIQUE (task_id, version);


--
-- Name: qa_task qa_task_pkey; Type: CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_task
    ADD CONSTRAINT qa_task_pkey PRIMARY KEY (id);


--
-- Name: qa_task qa_task_task_no_key; Type: CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_task
    ADD CONSTRAINT qa_task_task_no_key UNIQUE (task_no);


--
-- Name: qa_unit qa_unit_pkey; Type: CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_unit
    ADD CONSTRAINT qa_unit_pkey PRIMARY KEY (id);


--
-- Name: qa_unit qa_unit_task_id_unit_code_key; Type: CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_unit
    ADD CONSTRAINT qa_unit_task_id_unit_code_key UNIQUE (task_id, unit_code);


--
-- Name: qa_verdict qa_verdict_pkey; Type: CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_verdict
    ADD CONSTRAINT qa_verdict_pkey PRIMARY KEY (id);


--
-- Name: qa_verdict qa_verdict_unit_id_finding_id_version_key; Type: CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_verdict
    ADD CONSTRAINT qa_verdict_unit_id_finding_id_version_key UNIQUE (unit_id, finding_id, version);


--
-- Name: idx_audit_log_object; Type: INDEX; Schema: qa; Owner: -
--

CREATE INDEX idx_audit_log_object ON qa.audit_log USING btree (object_type, object_id);


--
-- Name: idx_audit_log_trace; Type: INDEX; Schema: qa; Owner: -
--

CREATE INDEX idx_audit_log_trace ON qa.audit_log USING btree (trace_id);


--
-- Name: idx_qa_memory_embedding; Type: INDEX; Schema: qa; Owner: -
--

CREATE INDEX idx_qa_memory_embedding ON qa.qa_memory USING hnsw (embedding public.vector_cosine_ops);


--
-- Name: qa_verdict trg_qa_verdict_audit; Type: TRIGGER; Schema: qa; Owner: -
--

CREATE TRIGGER trg_qa_verdict_audit AFTER INSERT ON qa.qa_verdict FOR EACH ROW EXECUTE FUNCTION qa.qa_verdict_audit();


--
-- Name: qa_verdict trg_qa_verdict_no_delete; Type: TRIGGER; Schema: qa; Owner: -
--

CREATE TRIGGER trg_qa_verdict_no_delete BEFORE DELETE ON qa.qa_verdict FOR EACH ROW EXECUTE FUNCTION qa.qa_verdict_immutable();


--
-- Name: qa_verdict trg_qa_verdict_no_update; Type: TRIGGER; Schema: qa; Owner: -
--

CREATE TRIGGER trg_qa_verdict_no_update BEFORE UPDATE ON qa.qa_verdict FOR EACH ROW EXECUTE FUNCTION qa.qa_verdict_immutable();


--
-- Name: qa_action qa_action_finding_id_fkey; Type: FK CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_action
    ADD CONSTRAINT qa_action_finding_id_fkey FOREIGN KEY (finding_id) REFERENCES qa.qa_finding(id);


--
-- Name: qa_action qa_action_unit_id_fkey; Type: FK CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_action
    ADD CONSTRAINT qa_action_unit_id_fkey FOREIGN KEY (unit_id) REFERENCES qa.qa_unit(id);


--
-- Name: qa_finding qa_finding_unit_id_fkey; Type: FK CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_finding
    ADD CONSTRAINT qa_finding_unit_id_fkey FOREIGN KEY (unit_id) REFERENCES qa.qa_unit(id);


--
-- Name: qa_memory qa_memory_task_id_fkey; Type: FK CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_memory
    ADD CONSTRAINT qa_memory_task_id_fkey FOREIGN KEY (task_id) REFERENCES qa.qa_task(id);


--
-- Name: qa_ruleset qa_ruleset_task_id_fkey; Type: FK CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_ruleset
    ADD CONSTRAINT qa_ruleset_task_id_fkey FOREIGN KEY (task_id) REFERENCES qa.qa_task(id);


--
-- Name: qa_unit qa_unit_task_id_fkey; Type: FK CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_unit
    ADD CONSTRAINT qa_unit_task_id_fkey FOREIGN KEY (task_id) REFERENCES qa.qa_task(id);


--
-- Name: qa_verdict qa_verdict_finding_id_fkey; Type: FK CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_verdict
    ADD CONSTRAINT qa_verdict_finding_id_fkey FOREIGN KEY (finding_id) REFERENCES qa.qa_finding(id);


--
-- Name: qa_verdict qa_verdict_task_id_fkey; Type: FK CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_verdict
    ADD CONSTRAINT qa_verdict_task_id_fkey FOREIGN KEY (task_id) REFERENCES qa.qa_task(id);


--
-- Name: qa_verdict qa_verdict_unit_id_fkey; Type: FK CONSTRAINT; Schema: qa; Owner: -
--

ALTER TABLE ONLY qa.qa_verdict
    ADD CONSTRAINT qa_verdict_unit_id_fkey FOREIGN KEY (unit_id) REFERENCES qa.qa_unit(id);


--
-- Name: SCHEMA qa; Type: ACL; Schema: -; Owner: -
--

GRANT USAGE ON SCHEMA qa TO kaogong_app;
GRANT USAGE ON SCHEMA qa TO kaogong_verdict_writer;


--
-- Name: TABLE audit_log; Type: ACL; Schema: qa; Owner: -
--

GRANT SELECT,INSERT ON TABLE qa.audit_log TO kaogong_app;


--
-- Name: TABLE qa_action; Type: ACL; Schema: qa; Owner: -
--

GRANT SELECT,INSERT,UPDATE ON TABLE qa.qa_action TO kaogong_app;


--
-- Name: TABLE qa_finding; Type: ACL; Schema: qa; Owner: -
--

GRANT SELECT,INSERT,UPDATE ON TABLE qa.qa_finding TO kaogong_app;


--
-- Name: TABLE qa_memory; Type: ACL; Schema: qa; Owner: -
--

GRANT SELECT,INSERT,UPDATE ON TABLE qa.qa_memory TO kaogong_app;


--
-- Name: TABLE qa_ruleset; Type: ACL; Schema: qa; Owner: -
--

GRANT SELECT,INSERT,UPDATE ON TABLE qa.qa_ruleset TO kaogong_app;


--
-- Name: TABLE qa_task; Type: ACL; Schema: qa; Owner: -
--

GRANT SELECT,INSERT,UPDATE ON TABLE qa.qa_task TO kaogong_app;


--
-- Name: TABLE qa_unit; Type: ACL; Schema: qa; Owner: -
--

GRANT SELECT,INSERT,UPDATE ON TABLE qa.qa_unit TO kaogong_app;


--
-- Name: TABLE qa_verdict; Type: ACL; Schema: qa; Owner: -
--

GRANT SELECT ON TABLE qa.qa_verdict TO kaogong_app;
GRANT SELECT,INSERT ON TABLE qa.qa_verdict TO kaogong_verdict_writer;


--
-- PostgreSQL database dump complete
--

