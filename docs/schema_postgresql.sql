-- 由 backend/scripts/dump_schema.py 从 SQLAlchemy 元数据生成
-- 表数量: 21

CREATE TABLE audit_logs (
	actor VARCHAR(64) NOT NULL, 
	action VARCHAR(64) NOT NULL, 
	resource_type VARCHAR(64) NOT NULL, 
	resource_id VARCHAR(64) NOT NULL, 
	detail JSON NOT NULL, 
	ip VARCHAR(64) NOT NULL, 
	id BIGSERIAL NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_audit_logs PRIMARY KEY (id)
);
CREATE INDEX ix_audit_logs_created_at ON audit_logs (created_at);
CREATE INDEX ix_audit_logs_action ON audit_logs (action);
CREATE INDEX ix_audit_logs_actor ON audit_logs (actor);
CREATE INDEX ix_audit_logs_resource_id ON audit_logs (resource_id);

CREATE TABLE flow_attachments (
	flow_id VARCHAR(64) NOT NULL, 
	direction VARCHAR(8) NOT NULL, 
	filename VARCHAR(255) NOT NULL, 
	content_type VARCHAR(128) NOT NULL, 
	content BYTEA NOT NULL, 
	size INTEGER NOT NULL, 
	id BIGSERIAL NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_flow_attachments PRIMARY KEY (id)
);
CREATE INDEX ix_flow_attachments_created_at ON flow_attachments (created_at);
CREATE INDEX ix_flow_attachments_flow_id ON flow_attachments (flow_id);

CREATE TABLE projects (
	code VARCHAR(64) NOT NULL, 
	name VARCHAR(128) NOT NULL, 
	description TEXT NOT NULL, 
	owner VARCHAR(64) NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	id BIGSERIAL NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	is_deleted BOOLEAN NOT NULL, 
	CONSTRAINT pk_projects PRIMARY KEY (id)
);
CREATE INDEX ix_projects_created_at ON projects (created_at);
CREATE INDEX ix_projects_is_deleted ON projects (is_deleted);
CREATE INDEX ix_projects_status ON projects (status);
CREATE UNIQUE INDEX ix_projects_code ON projects (code);

CREATE TABLE system_logs (
	level VARCHAR(16) NOT NULL, 
	logger VARCHAR(128) NOT NULL, 
	message TEXT NOT NULL, 
	context JSON NOT NULL, 
	id BIGSERIAL NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_system_logs PRIMARY KEY (id)
);
CREATE INDEX ix_system_logs_level ON system_logs (level);
CREATE INDEX ix_system_log_level_time ON system_logs (level, created_at);
CREATE INDEX ix_system_log_logger ON system_logs (logger);
CREATE INDEX ix_system_logs_created_at ON system_logs (created_at);

CREATE TABLE system_settings (
	key VARCHAR(64) NOT NULL, 
	value JSON NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_system_settings PRIMARY KEY (key)
);
CREATE INDEX ix_system_settings_created_at ON system_settings (created_at);

CREATE TABLE users (
	username VARCHAR(64) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	display_name VARCHAR(64) NOT NULL, 
	role VARCHAR(32) NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	last_login_at TIMESTAMP WITHOUT TIME ZONE, 
	id BIGSERIAL NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	is_deleted BOOLEAN NOT NULL, 
	CONSTRAINT pk_users PRIMARY KEY (id)
);
CREATE INDEX ix_users_is_deleted ON users (is_deleted);
CREATE INDEX ix_users_role ON users (role);
CREATE INDEX ix_users_created_at ON users (created_at);
CREATE UNIQUE INDEX ix_users_username ON users (username);

CREATE TABLE variables (
	scope VARCHAR(16) NOT NULL, 
	ref_id INTEGER NOT NULL, 
	name VARCHAR(128) NOT NULL, 
	value TEXT NOT NULL, 
	is_secret BOOLEAN NOT NULL, 
	description TEXT NOT NULL, 
	id BIGSERIAL NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	is_deleted BOOLEAN NOT NULL, 
	CONSTRAINT pk_variables PRIMARY KEY (id), 
	CONSTRAINT uq_var_scope_ref_name UNIQUE (scope, ref_id, name)
);
CREATE INDEX ix_variables_created_at ON variables (created_at);
CREATE INDEX ix_variables_is_deleted ON variables (is_deleted);
CREATE INDEX ix_variables_scope ON variables (scope);
CREATE INDEX ix_variables_ref_id ON variables (ref_id);

CREATE TABLE api_endpoints (
	fingerprint VARCHAR(255) NOT NULL, 
	project_id BIGINT, 
	name VARCHAR(255) NOT NULL, 
	method VARCHAR(16) NOT NULL, 
	host VARCHAR(255) NOT NULL, 
	path_template TEXT NOT NULL, 
	category VARCHAR(64) NOT NULL, 
	tags JSON NOT NULL, 
	owner VARCHAR(64) NOT NULL, 
	importance VARCHAR(16) NOT NULL, 
	version VARCHAR(32) NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	hit_count INTEGER NOT NULL, 
	last_seen_at TIMESTAMP WITHOUT TIME ZONE, 
	ai_category VARCHAR(128) NOT NULL, 
	ai_reviewed BOOLEAN NOT NULL, 
	notes TEXT NOT NULL, 
	id BIGSERIAL NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	is_deleted BOOLEAN NOT NULL, 
	CONSTRAINT pk_api_endpoints PRIMARY KEY (id), 
	CONSTRAINT uq_endpoint_fingerprint UNIQUE (project_id, method, host, path_template), 
	CONSTRAINT uq_api_endpoints_fingerprint UNIQUE (fingerprint), 
	CONSTRAINT fk_api_endpoints_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL
);
CREATE INDEX ix_api_endpoints_is_deleted ON api_endpoints (is_deleted);
CREATE INDEX ix_api_endpoints_project_id ON api_endpoints (project_id);
CREATE INDEX ix_api_endpoints_host ON api_endpoints (host);
CREATE INDEX ix_api_endpoints_created_at ON api_endpoints (created_at);
CREATE INDEX ix_api_endpoints_method ON api_endpoints (method);
CREATE INDEX ix_api_endpoints_category ON api_endpoints (category);
CREATE UNIQUE INDEX ix_endpoint_fingerprint ON api_endpoints (fingerprint);
CREATE INDEX ix_api_endpoints_importance ON api_endpoints (importance);

CREATE TABLE applications (
	project_id BIGINT NOT NULL, 
	name VARCHAR(128) NOT NULL, 
	app_type VARCHAR(32) NOT NULL, 
	package_name VARCHAR(128) NOT NULL, 
	description TEXT NOT NULL, 
	id BIGSERIAL NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	is_deleted BOOLEAN NOT NULL, 
	CONSTRAINT pk_applications PRIMARY KEY (id), 
	CONSTRAINT uq_app_project_name UNIQUE (project_id, name), 
	CONSTRAINT fk_applications_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE
);
CREATE INDEX ix_applications_is_deleted ON applications (is_deleted);
CREATE INDEX ix_applications_app_type ON applications (app_type);
CREATE INDEX ix_applications_created_at ON applications (created_at);
CREATE INDEX ix_applications_project_id ON applications (project_id);

CREATE TABLE business_scenarios (
	project_id BIGINT, 
	name VARCHAR(128) NOT NULL, 
	description TEXT NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	ai_generated BOOLEAN NOT NULL, 
	ai_reviewed BOOLEAN NOT NULL, 
	id BIGSERIAL NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	is_deleted BOOLEAN NOT NULL, 
	CONSTRAINT pk_business_scenarios PRIMARY KEY (id), 
	CONSTRAINT fk_business_scenarios_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL
);
CREATE INDEX ix_business_scenarios_created_at ON business_scenarios (created_at);
CREATE INDEX ix_business_scenarios_project_id ON business_scenarios (project_id);
CREATE INDEX ix_business_scenarios_is_deleted ON business_scenarios (is_deleted);

CREATE TABLE environments (
	project_id BIGINT NOT NULL, 
	name VARCHAR(64) NOT NULL, 
	base_url VARCHAR(512) NOT NULL, 
	description TEXT NOT NULL, 
	is_default BOOLEAN NOT NULL, 
	variables JSON NOT NULL, 
	id BIGSERIAL NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	is_deleted BOOLEAN NOT NULL, 
	CONSTRAINT pk_environments PRIMARY KEY (id), 
	CONSTRAINT uq_env_project_name UNIQUE (project_id, name), 
	CONSTRAINT fk_environments_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE
);
CREATE INDEX ix_environments_created_at ON environments (created_at);
CREATE INDEX ix_environments_project_id ON environments (project_id);
CREATE INDEX ix_environments_is_deleted ON environments (is_deleted);

CREATE TABLE api_parameters (
	endpoint_id BIGINT NOT NULL, 
	location VARCHAR(16) NOT NULL, 
	name VARCHAR(128) NOT NULL, 
	data_type VARCHAR(32) NOT NULL, 
	required_inferred BOOLEAN NOT NULL, 
	required_confirmed BOOLEAN, 
	sample_value TEXT NOT NULL, 
	description TEXT NOT NULL, 
	is_sensitive BOOLEAN NOT NULL, 
	ai_usage TEXT NOT NULL, 
	ai_reviewed BOOLEAN NOT NULL, 
	id BIGSERIAL NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	is_deleted BOOLEAN NOT NULL, 
	CONSTRAINT pk_api_parameters PRIMARY KEY (id), 
	CONSTRAINT uq_param_endpoint_loc_name UNIQUE (endpoint_id, location, name), 
	CONSTRAINT fk_api_parameters_endpoint_id_api_endpoints FOREIGN KEY(endpoint_id) REFERENCES api_endpoints (id) ON DELETE CASCADE
);
CREATE INDEX ix_api_parameters_created_at ON api_parameters (created_at);
CREATE INDEX ix_api_parameters_endpoint_id ON api_parameters (endpoint_id);
CREATE INDEX ix_api_parameters_is_deleted ON api_parameters (is_deleted);

CREATE TABLE api_schemas (
	endpoint_id BIGINT NOT NULL, 
	direction VARCHAR(8) NOT NULL, 
	content_type VARCHAR(64) NOT NULL, 
	structure JSON NOT NULL, 
	example TEXT NOT NULL, 
	source_flow_id VARCHAR(64) NOT NULL, 
	id BIGSERIAL NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	is_deleted BOOLEAN NOT NULL, 
	CONSTRAINT pk_api_schemas PRIMARY KEY (id), 
	CONSTRAINT fk_api_schemas_endpoint_id_api_endpoints FOREIGN KEY(endpoint_id) REFERENCES api_endpoints (id) ON DELETE CASCADE
);
CREATE INDEX ix_api_schemas_source_flow_id ON api_schemas (source_flow_id);
CREATE INDEX ix_api_schemas_is_deleted ON api_schemas (is_deleted);
CREATE INDEX ix_api_schemas_endpoint_id ON api_schemas (endpoint_id);
CREATE INDEX ix_api_schemas_created_at ON api_schemas (created_at);

CREATE TABLE capture_sessions (
	name VARCHAR(128) NOT NULL, 
	project_id BIGINT, 
	application_id BIGINT, 
	status VARCHAR(32) NOT NULL, 
	proxy_host VARCHAR(64) NOT NULL, 
	proxy_port INTEGER NOT NULL, 
	listen_port INTEGER NOT NULL, 
	capture_id VARCHAR(64) NOT NULL, 
	started_at TIMESTAMP WITHOUT TIME ZONE, 
	stopped_at TIMESTAMP WITHOUT TIME ZONE, 
	flow_count INTEGER NOT NULL, 
	error_message TEXT NOT NULL, 
	config JSON NOT NULL, 
	id BIGSERIAL NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	is_deleted BOOLEAN NOT NULL, 
	CONSTRAINT pk_capture_sessions PRIMARY KEY (id), 
	CONSTRAINT fk_capture_sessions_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL, 
	CONSTRAINT fk_capture_sessions_application_id_applications FOREIGN KEY(application_id) REFERENCES applications (id) ON DELETE SET NULL
);
CREATE INDEX ix_capture_sessions_project_id ON capture_sessions (project_id);
CREATE INDEX ix_capture_sessions_capture_id ON capture_sessions (capture_id);
CREATE INDEX ix_capture_status_created ON capture_sessions (status, created_at);
CREATE INDEX ix_capture_sessions_status ON capture_sessions (status);
CREATE INDEX ix_capture_sessions_created_at ON capture_sessions (created_at);
CREATE INDEX ix_capture_sessions_is_deleted ON capture_sessions (is_deleted);
CREATE INDEX ix_capture_sessions_application_id ON capture_sessions (application_id);

CREATE TABLE scenario_steps (
	scenario_id BIGINT NOT NULL, 
	endpoint_id BIGINT, 
	order_no INTEGER NOT NULL, 
	name VARCHAR(128) NOT NULL, 
	request_config JSON NOT NULL, 
	extract_config JSON NOT NULL, 
	assert_config JSON NOT NULL, 
	id BIGSERIAL NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	is_deleted BOOLEAN NOT NULL, 
	CONSTRAINT pk_scenario_steps PRIMARY KEY (id), 
	CONSTRAINT fk_scenario_steps_scenario_id_business_scenarios FOREIGN KEY(scenario_id) REFERENCES business_scenarios (id) ON DELETE CASCADE, 
	CONSTRAINT fk_scenario_steps_endpoint_id_api_endpoints FOREIGN KEY(endpoint_id) REFERENCES api_endpoints (id) ON DELETE SET NULL
);
CREATE INDEX ix_scenario_steps_is_deleted ON scenario_steps (is_deleted);
CREATE INDEX ix_scenario_steps_scenario_id ON scenario_steps (scenario_id);
CREATE INDEX ix_scenario_steps_created_at ON scenario_steps (created_at);

CREATE TABLE test_cases (
	case_no VARCHAR(64) NOT NULL, 
	project_id BIGINT, 
	endpoint_id BIGINT, 
	name VARCHAR(255) NOT NULL, 
	precondition TEXT NOT NULL, 
	method VARCHAR(16) NOT NULL, 
	path TEXT NOT NULL, 
	request_config JSON NOT NULL, 
	expected_status INTEGER, 
	expected_response TEXT NOT NULL, 
	assertions JSON NOT NULL, 
	priority VARCHAR(16) NOT NULL, 
	case_type VARCHAR(32) NOT NULL, 
	expected_confirmed BOOLEAN NOT NULL, 
	enabled BOOLEAN NOT NULL, 
	source VARCHAR(32) NOT NULL, 
	ai_reviewed BOOLEAN NOT NULL, 
	notes TEXT NOT NULL, 
	id BIGSERIAL NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	is_deleted BOOLEAN NOT NULL, 
	CONSTRAINT pk_test_cases PRIMARY KEY (id), 
	CONSTRAINT uq_case_project_no UNIQUE (project_id, case_no), 
	CONSTRAINT fk_test_cases_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL, 
	CONSTRAINT fk_test_cases_endpoint_id_api_endpoints FOREIGN KEY(endpoint_id) REFERENCES api_endpoints (id) ON DELETE SET NULL
);
CREATE INDEX ix_test_cases_case_no ON test_cases (case_no);
CREATE INDEX ix_test_cases_case_type ON test_cases (case_type);
CREATE INDEX ix_test_cases_is_deleted ON test_cases (is_deleted);
CREATE INDEX ix_test_cases_created_at ON test_cases (created_at);
CREATE INDEX ix_test_cases_project_id ON test_cases (project_id);
CREATE INDEX ix_test_cases_endpoint_id ON test_cases (endpoint_id);
CREATE INDEX ix_test_cases_priority ON test_cases (priority);

CREATE TABLE test_suites (
	project_id BIGINT, 
	name VARCHAR(128) NOT NULL, 
	description TEXT NOT NULL, 
	environment_id BIGINT, 
	case_ids JSON NOT NULL, 
	scenario_ids JSON NOT NULL, 
	enabled BOOLEAN NOT NULL, 
	id BIGSERIAL NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	is_deleted BOOLEAN NOT NULL, 
	CONSTRAINT pk_test_suites PRIMARY KEY (id), 
	CONSTRAINT fk_test_suites_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL, 
	CONSTRAINT fk_test_suites_environment_id_environments FOREIGN KEY(environment_id) REFERENCES environments (id) ON DELETE SET NULL
);
CREATE INDEX ix_test_suites_created_at ON test_suites (created_at);
CREATE INDEX ix_test_suites_project_id ON test_suites (project_id);
CREATE INDEX ix_test_suites_is_deleted ON test_suites (is_deleted);

CREATE TABLE http_flows (
	flow_id VARCHAR(64) NOT NULL, 
	client_id VARCHAR(64) NOT NULL, 
	capture_id VARCHAR(64) NOT NULL, 
	session_id BIGINT, 
	project_id BIGINT, 
	application_id BIGINT, 
	endpoint_id BIGINT, 
	method VARCHAR(16) NOT NULL, 
	url TEXT NOT NULL, 
	host VARCHAR(255) NOT NULL, 
	path TEXT NOT NULL, 
	query TEXT NOT NULL, 
	http_version VARCHAR(16) NOT NULL, 
	protocol VARCHAR(16) NOT NULL, 
	content_type VARCHAR(128) NOT NULL, 
	request_headers JSON NOT NULL, 
	request_body TEXT NOT NULL, 
	request_body_encoding VARCHAR(32) NOT NULL, 
	response_status INTEGER, 
	response_headers JSON NOT NULL, 
	response_body TEXT NOT NULL, 
	response_body_encoding VARCHAR(32) NOT NULL, 
	request_size INTEGER NOT NULL, 
	response_size INTEGER NOT NULL, 
	duration_ms INTEGER NOT NULL, 
	started_at TIMESTAMP WITHOUT TIME ZONE, 
	finished_at TIMESTAMP WITHOUT TIME ZONE, 
	error_message TEXT NOT NULL, 
	is_binary BOOLEAN NOT NULL, 
	body_truncated BOOLEAN NOT NULL, 
	redacted_fields JSON NOT NULL, 
	id BIGSERIAL NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	is_deleted BOOLEAN NOT NULL, 
	CONSTRAINT pk_http_flows PRIMARY KEY (id), 
	CONSTRAINT fk_http_flows_session_id_capture_sessions FOREIGN KEY(session_id) REFERENCES capture_sessions (id) ON DELETE SET NULL, 
	CONSTRAINT fk_http_flows_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL, 
	CONSTRAINT fk_http_flows_application_id_applications FOREIGN KEY(application_id) REFERENCES applications (id) ON DELETE SET NULL, 
	CONSTRAINT fk_http_flows_endpoint_id_api_endpoints FOREIGN KEY(endpoint_id) REFERENCES api_endpoints (id) ON DELETE SET NULL
);
CREATE INDEX ix_http_flows_method ON http_flows (method);
CREATE INDEX ix_http_flows_capture_id ON http_flows (capture_id);
CREATE INDEX ix_flow_project_time ON http_flows (project_id, created_at);
CREATE INDEX ix_http_flows_is_deleted ON http_flows (is_deleted);
CREATE INDEX ix_flow_endpoint ON http_flows (endpoint_id);
CREATE INDEX ix_http_flows_host ON http_flows (host);
CREATE INDEX ix_http_flows_response_status ON http_flows (response_status);
CREATE INDEX ix_http_flows_created_at ON http_flows (created_at);
CREATE INDEX ix_http_flows_started_at ON http_flows (started_at);
CREATE INDEX ix_flow_capture_flow ON http_flows (capture_id, flow_id);
CREATE UNIQUE INDEX ix_http_flows_flow_id ON http_flows (flow_id);
CREATE INDEX ix_http_flows_project_id ON http_flows (project_id);

CREATE TABLE test_executions (
	execution_no VARCHAR(64) NOT NULL, 
	project_id BIGINT, 
	environment_id BIGINT, 
	suite_id BIGINT, 
	trigger VARCHAR(32) NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	total INTEGER NOT NULL, 
	passed INTEGER NOT NULL, 
	failed INTEGER NOT NULL, 
	skipped INTEGER NOT NULL, 
	errored INTEGER NOT NULL, 
	pass_rate FLOAT NOT NULL, 
	avg_duration_ms FLOAT NOT NULL, 
	p95_duration_ms FLOAT NOT NULL, 
	started_at TIMESTAMP WITHOUT TIME ZONE, 
	finished_at TIMESTAMP WITHOUT TIME ZONE, 
	error_message TEXT NOT NULL, 
	id BIGSERIAL NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	is_deleted BOOLEAN NOT NULL, 
	CONSTRAINT pk_test_executions PRIMARY KEY (id), 
	CONSTRAINT fk_test_executions_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL, 
	CONSTRAINT fk_test_executions_environment_id_environments FOREIGN KEY(environment_id) REFERENCES environments (id) ON DELETE SET NULL, 
	CONSTRAINT fk_test_executions_suite_id_test_suites FOREIGN KEY(suite_id) REFERENCES test_suites (id) ON DELETE SET NULL
);
CREATE INDEX ix_test_executions_status ON test_executions (status);
CREATE INDEX ix_test_executions_started_at ON test_executions (started_at);
CREATE INDEX ix_test_executions_created_at ON test_executions (created_at);
CREATE INDEX ix_test_executions_project_id ON test_executions (project_id);
CREATE INDEX ix_test_executions_is_deleted ON test_executions (is_deleted);
CREATE UNIQUE INDEX ix_test_executions_execution_no ON test_executions (execution_no);

CREATE TABLE execution_logs (
	execution_id BIGINT NOT NULL, 
	case_id INTEGER, 
	level VARCHAR(16) NOT NULL, 
	message TEXT NOT NULL, 
	context JSON NOT NULL, 
	id BIGSERIAL NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	is_deleted BOOLEAN NOT NULL, 
	CONSTRAINT pk_execution_logs PRIMARY KEY (id), 
	CONSTRAINT fk_execution_logs_execution_id_test_executions FOREIGN KEY(execution_id) REFERENCES test_executions (id) ON DELETE CASCADE
);
CREATE INDEX ix_execution_logs_created_at ON execution_logs (created_at);
CREATE INDEX ix_execution_logs_execution_id ON execution_logs (execution_id);
CREATE INDEX ix_execution_logs_is_deleted ON execution_logs (is_deleted);

CREATE TABLE execution_results (
	execution_id BIGINT NOT NULL, 
	case_id BIGINT, 
	case_no VARCHAR(64) NOT NULL, 
	case_name VARCHAR(255) NOT NULL, 
	endpoint_id INTEGER, 
	status VARCHAR(16) NOT NULL, 
	duration_ms INTEGER NOT NULL, 
	status_code INTEGER, 
	request_summary TEXT NOT NULL, 
	response_summary TEXT NOT NULL, 
	assertion_details JSON NOT NULL, 
	error_message TEXT NOT NULL, 
	extracted_vars JSON NOT NULL, 
	id BIGSERIAL NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	is_deleted BOOLEAN NOT NULL, 
	CONSTRAINT pk_execution_results PRIMARY KEY (id), 
	CONSTRAINT fk_execution_results_execution_id_test_executions FOREIGN KEY(execution_id) REFERENCES test_executions (id) ON DELETE CASCADE, 
	CONSTRAINT fk_execution_results_case_id_test_cases FOREIGN KEY(case_id) REFERENCES test_cases (id) ON DELETE SET NULL
);
CREATE INDEX ix_execution_results_execution_id ON execution_results (execution_id);
CREATE INDEX ix_execution_results_created_at ON execution_results (created_at);
CREATE INDEX ix_execution_results_is_deleted ON execution_results (is_deleted);
CREATE INDEX ix_execution_results_status ON execution_results (status);
CREATE INDEX ix_result_execution_case ON execution_results (execution_id, case_id);

