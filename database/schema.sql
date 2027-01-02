-- GENERATED from database/migrations by `python -m app.db.init --sql`. Do not edit by hand.

BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001

CREATE TABLE departments (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    key VARCHAR(50) NOT NULL, 
    name_en VARCHAR(100) NOT NULL, 
    name_ar VARCHAR(100) NOT NULL, 
    description TEXT, 
    sort_order INTEGER DEFAULT '0' NOT NULL, 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_departments PRIMARY KEY (id), 
    CONSTRAINT ck_departments_key_format CHECK (key ~ '^[a-z][a-z0-9_.-]*$'), 
    CONSTRAINT ck_departments_names_not_blank CHECK (length(trim(name_en)) > 0 AND length(trim(name_ar)) > 0), 
    CONSTRAINT ck_departments_sort_order_positive CHECK (sort_order >= 0), 
    CONSTRAINT uq_departments_key UNIQUE (key)
);

CREATE TABLE permissions (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    key VARCHAR(100) NOT NULL, 
    description TEXT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_permissions PRIMARY KEY (id), 
    CONSTRAINT ck_permissions_key_format CHECK (key ~ '^[a-z][a-z0-9_.-]*$'), 
    CONSTRAINT uq_permissions_key UNIQUE (key)
);

CREATE TABLE roles (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    key VARCHAR(50) NOT NULL, 
    name VARCHAR(100) NOT NULL, 
    description TEXT, 
    is_system BOOLEAN DEFAULT false NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_roles PRIMARY KEY (id), 
    CONSTRAINT ck_roles_key_format CHECK (key ~ '^[a-z][a-z0-9_.-]*$'), 
    CONSTRAINT uq_roles_key UNIQUE (key)
);

CREATE TABLE users (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    email VARCHAR(254) NOT NULL, 
    full_name VARCHAR(120) NOT NULL, 
    password_hash VARCHAR(255), 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    preferred_language VARCHAR(2) DEFAULT 'ar' NOT NULL, 
    last_login_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_users PRIMARY KEY (id), 
    CONSTRAINT ck_users_email_format CHECK (email = lower(email) AND position('@' in email) > 1), 
    CONSTRAINT ck_users_preferred_language CHECK (preferred_language IN ('ar', 'en')), 
    CONSTRAINT ck_users_full_name_not_blank CHECK (length(trim(full_name)) > 0), 
    CONSTRAINT uq_users_email UNIQUE (email)
);

CREATE TABLE agents (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    key VARCHAR(50) NOT NULL, 
    name VARCHAR(100) NOT NULL, 
    name_ar VARCHAR(100), 
    job_title VARCHAR(120) NOT NULL, 
    job_title_ar VARCHAR(120), 
    department_id UUID NOT NULL, 
    avatar_initials VARCHAR(3) NOT NULL, 
    description TEXT, 
    responsibilities JSONB DEFAULT '[]'::jsonb NOT NULL, 
    system_instructions TEXT, 
    model_provider VARCHAR(50), 
    model_name VARCHAR(100), 
    tools JSONB DEFAULT '[]'::jsonb NOT NULL, 
    permissions JSONB DEFAULT '[]'::jsonb NOT NULL, 
    memory_config JSONB DEFAULT '{}'::jsonb NOT NULL, 
    status VARCHAR(20) DEFAULT 'draft' NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_agents PRIMARY KEY (id), 
    CONSTRAINT ck_agents_memory_config_is_object CHECK (jsonb_typeof(memory_config) = 'object'), 
    CONSTRAINT ck_agents_permissions_is_array CHECK (jsonb_typeof(permissions) = 'array'), 
    CONSTRAINT ck_agents_responsibilities_is_array CHECK (jsonb_typeof(responsibilities) = 'array'), 
    CONSTRAINT ck_agents_tools_is_array CHECK (jsonb_typeof(tools) = 'array'), 
    CONSTRAINT ck_agents_key_format CHECK (key ~ '^[a-z][a-z0-9_.-]*$'), 
    CONSTRAINT ck_agents_status CHECK (status IN ('draft', 'active', 'paused', 'disabled')), 
    CONSTRAINT ck_agents_avatar_initials_length CHECK (length(avatar_initials) BETWEEN 1 AND 3), 
    CONSTRAINT ck_agents_names_not_blank CHECK (length(trim(name)) > 0 AND length(trim(job_title)) > 0), 
    CONSTRAINT fk_agents_department_id_departments FOREIGN KEY(department_id) REFERENCES departments (id) ON DELETE RESTRICT, 
    CONSTRAINT uq_agents_key UNIQUE (key)
);

CREATE INDEX ix_agents_department_id ON agents (department_id);

CREATE INDEX ix_agents_status ON agents (status);

CREATE TABLE notifications (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    user_id UUID NOT NULL, 
    type VARCHAR(50) NOT NULL, 
    severity VARCHAR(10) DEFAULT 'info' NOT NULL, 
    title VARCHAR(200) NOT NULL, 
    body TEXT, 
    link VARCHAR(500), 
    read_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_notifications PRIMARY KEY (id), 
    CONSTRAINT ck_notifications_severity CHECK (severity IN ('info', 'success', 'warning', 'error')), 
    CONSTRAINT ck_notifications_title_not_blank CHECK (length(trim(title)) > 0), 
    CONSTRAINT fk_notifications_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_notifications_user_id ON notifications (user_id);

CREATE INDEX ix_notifications_user_unread ON notifications (user_id) WHERE read_at IS NULL;

CREATE TABLE role_permissions (
    role_id UUID NOT NULL, 
    permission_id UUID NOT NULL, 
    CONSTRAINT pk_role_permissions PRIMARY KEY (role_id, permission_id), 
    CONSTRAINT fk_role_permissions_permission_id_permissions FOREIGN KEY(permission_id) REFERENCES permissions (id) ON DELETE CASCADE, 
    CONSTRAINT fk_role_permissions_role_id_roles FOREIGN KEY(role_id) REFERENCES roles (id) ON DELETE CASCADE
);

CREATE INDEX ix_role_permissions_permission_id ON role_permissions (permission_id);

CREATE TABLE user_roles (
    user_id UUID NOT NULL, 
    role_id UUID NOT NULL, 
    CONSTRAINT pk_user_roles PRIMARY KEY (user_id, role_id), 
    CONSTRAINT fk_user_roles_role_id_roles FOREIGN KEY(role_id) REFERENCES roles (id) ON DELETE CASCADE, 
    CONSTRAINT fk_user_roles_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_user_roles_role_id ON user_roles (role_id);

CREATE TABLE audit_logs (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    occurred_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    actor_type VARCHAR(10) NOT NULL, 
    actor_user_id UUID, 
    actor_agent_id UUID, 
    actor_label VARCHAR(200), 
    action VARCHAR(100) NOT NULL, 
    entity_type VARCHAR(50), 
    entity_id UUID, 
    details JSONB DEFAULT '{}'::jsonb NOT NULL, 
    ip_address INET, 
    request_id VARCHAR(64), 
    CONSTRAINT pk_audit_logs PRIMARY KEY (id), 
    CONSTRAINT ck_audit_logs_actor_type CHECK (actor_type IN ('user', 'agent', 'system')), 
    CONSTRAINT ck_audit_logs_action_not_blank CHECK (length(trim(action)) > 0), 
    CONSTRAINT fk_audit_logs_actor_agent_id_agents FOREIGN KEY(actor_agent_id) REFERENCES agents (id) ON DELETE SET NULL, 
    CONSTRAINT fk_audit_logs_actor_user_id_users FOREIGN KEY(actor_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_audit_logs_actor_agent_id ON audit_logs (actor_agent_id);

CREATE INDEX ix_audit_logs_actor_user_id ON audit_logs (actor_user_id);

CREATE INDEX ix_audit_logs_entity ON audit_logs (entity_type, entity_id);

CREATE INDEX ix_audit_logs_occurred_at ON audit_logs (occurred_at);

CREATE FUNCTION set_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            NEW.updated_at = now();
            RETURN NEW;
        END $$;;

CREATE TRIGGER trg_departments_updated_at BEFORE UPDATE ON departments FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_permissions_updated_at BEFORE UPDATE ON permissions FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_roles_updated_at BEFORE UPDATE ON roles FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_users_updated_at BEFORE UPDATE ON users FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_agents_updated_at BEFORE UPDATE ON agents FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_notifications_updated_at BEFORE UPDATE ON notifications FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE FUNCTION audit_logs_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            -- Allow only the FK "ON DELETE SET NULL" of the actor columns.
            IF TG_OP = 'UPDATE'
               AND (NEW.actor_user_id IS NOT DISTINCT FROM OLD.actor_user_id OR NEW.actor_user_id IS NULL)
               AND (NEW.actor_agent_id IS NOT DISTINCT FROM OLD.actor_agent_id OR NEW.actor_agent_id IS NULL)
               AND (NEW.id, NEW.occurred_at, NEW.actor_type, NEW.actor_label, NEW.action, NEW.entity_type,
                    NEW.entity_id, NEW.details, NEW.ip_address, NEW.request_id)
                   IS NOT DISTINCT FROM
                   (OLD.id, OLD.occurred_at, OLD.actor_type, OLD.actor_label, OLD.action, OLD.entity_type,
                    OLD.entity_id, OLD.details, OLD.ip_address, OLD.request_id)
            THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'audit_logs is append-only: %% is not allowed', TG_OP
                USING ERRCODE = 'insufficient_privilege';
        END $$;;

CREATE TRIGGER trg_audit_logs_append_only BEFORE UPDATE OR DELETE ON audit_logs FOR EACH ROW EXECUTE FUNCTION audit_logs_append_only();

CREATE TRIGGER trg_audit_logs_no_truncate BEFORE TRUNCATE ON audit_logs FOR EACH STATEMENT EXECUTE FUNCTION audit_logs_append_only();

INSERT INTO alembic_version (version_num) VALUES ('0001') RETURNING alembic_version.version_num;

-- Running upgrade 0001 -> 0002

CREATE TABLE sessions (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    user_id UUID NOT NULL, 
    token_hash VARCHAR(64) NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    last_seen_at TIMESTAMP WITH TIME ZONE, 
    revoked_at TIMESTAMP WITH TIME ZONE, 
    ip_address INET, 
    user_agent VARCHAR(300), 
    CONSTRAINT pk_sessions PRIMARY KEY (id), 
    CONSTRAINT ck_sessions_expires_after_created CHECK (expires_at > created_at), 
    CONSTRAINT fk_sessions_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    CONSTRAINT uq_sessions_token_hash UNIQUE (token_hash)
);

CREATE INDEX ix_sessions_active_user ON sessions (user_id) WHERE revoked_at IS NULL;

ALTER TABLE users ADD COLUMN failed_login_attempts INTEGER DEFAULT '0' NOT NULL;

ALTER TABLE users ADD COLUMN locked_until TIMESTAMP WITH TIME ZONE;

ALTER TABLE users ADD CONSTRAINT ck_users_failed_login_attempts_positive CHECK (failed_login_attempts >= 0);

UPDATE alembic_version SET version_num='0002' WHERE alembic_version.version_num = '0001';

-- Running upgrade 0002 -> 0003

ALTER TABLE departments ADD COLUMN manager_user_id UUID;

ALTER TABLE departments ADD COLUMN head_agent_id UUID;

CREATE INDEX ix_departments_head_agent_id ON departments (head_agent_id);

CREATE INDEX ix_departments_manager_user_id ON departments (manager_user_id);

CREATE UNIQUE INDEX uq_departments_name_ar ON departments (name_ar);

CREATE UNIQUE INDEX uq_departments_name_en_lower ON departments (lower(name_en));

ALTER TABLE departments ADD CONSTRAINT fk_departments_head_agent_id_agents FOREIGN KEY(head_agent_id) REFERENCES agents (id) ON DELETE SET NULL;

ALTER TABLE departments ADD CONSTRAINT fk_departments_manager_user_id_users FOREIGN KEY(manager_user_id) REFERENCES users (id) ON DELETE SET NULL;

UPDATE alembic_version SET version_num='0003' WHERE alembic_version.version_num = '0002';

-- Running upgrade 0003 -> 0004

CREATE TABLE clients (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    name VARCHAR(200) NOT NULL, 
    contact_name VARCHAR(120), 
    email VARCHAR(254), 
    phone VARCHAR(30), 
    website VARCHAR(255), 
    country VARCHAR(80), 
    city VARCHAR(80), 
    industry VARCHAR(100), 
    source VARCHAR(30) DEFAULT 'other' NOT NULL, 
    status VARCHAR(20) DEFAULT 'active' NOT NULL, 
    preferred_language VARCHAR(2) DEFAULT 'ar' NOT NULL, 
    notes TEXT, 
    owner_user_id UUID, 
    created_by_user_id UUID, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_clients PRIMARY KEY (id), 
    CONSTRAINT ck_clients_language_valid CHECK (preferred_language IN ('ar', 'en')), 
    CONSTRAINT ck_clients_source_valid CHECK (source IN ('referral', 'website', 'social_media', 'freelance_platform', 'outreach', 'event', 'other')), 
    CONSTRAINT ck_clients_status_valid CHECK (status IN ('active', 'on_hold', 'former')), 
    CONSTRAINT ck_clients_name_not_blank CHECK (length(trim(name)) > 0), 
    CONSTRAINT fk_clients_created_by_user_id_users FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_clients_owner_user_id_users FOREIGN KEY(owner_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_clients_owner_user_id ON clients (owner_user_id);

CREATE INDEX ix_clients_status ON clients (status);

CREATE UNIQUE INDEX uq_clients_email_lower ON clients (lower(email)) WHERE email IS NOT NULL;

CREATE UNIQUE INDEX uq_clients_name_lower ON clients (lower(name));

CREATE TRIGGER trg_clients_updated_at BEFORE UPDATE ON clients FOR EACH ROW EXECUTE FUNCTION set_updated_at();

UPDATE alembic_version SET version_num='0004' WHERE alembic_version.version_num = '0003';

-- Running upgrade 0004 -> 0005

ALTER TABLE clients ALTER COLUMN phone TYPE VARCHAR(16);

ALTER TABLE clients ADD CONSTRAINT ck_clients_phone_e164 CHECK (phone ~ '^\+[1-9][0-9]{6,14}$');

UPDATE alembic_version SET version_num='0005' WHERE alembic_version.version_num = '0004';

-- Running upgrade 0005 -> 0006

CREATE TABLE leads (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    name VARCHAR(200) NOT NULL, 
    contact_name VARCHAR(120), 
    email VARCHAR(254), 
    phone VARCHAR(16), 
    website VARCHAR(255), 
    country VARCHAR(80), 
    city VARCHAR(80), 
    service VARCHAR(200), 
    source VARCHAR(30) DEFAULT 'other' NOT NULL, 
    stage VARCHAR(20) DEFAULT 'new' NOT NULL, 
    estimated_value NUMERIC(12, 2), 
    currency VARCHAR(3) DEFAULT 'EGP' NOT NULL, 
    lost_reason VARCHAR(500), 
    notes TEXT, 
    next_follow_up_at TIMESTAMP WITH TIME ZONE, 
    next_follow_up_note VARCHAR(300), 
    owner_user_id UUID, 
    created_by_user_id UUID, 
    converted_client_id UUID, 
    converted_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_leads PRIMARY KEY (id), 
    CONSTRAINT ck_leads_currency_valid CHECK (currency IN ('EGP', 'USD', 'EUR', 'SAR', 'AED', 'KWD', 'QAR', 'GBP')), 
    CONSTRAINT ck_leads_phone_e164 CHECK (phone ~ '^\+[1-9][0-9]{6,14}$'), 
    CONSTRAINT ck_leads_source_valid CHECK (source IN ('referral', 'website', 'social_media', 'freelance_platform', 'outreach', 'event', 'other')), 
    CONSTRAINT ck_leads_lost_needs_reason CHECK (stage <> 'lost' OR length(trim(coalesce(lost_reason, ''))) > 0), 
    CONSTRAINT ck_leads_stage_valid CHECK (stage IN ('new', 'contacted', 'qualified', 'proposal', 'won', 'lost')), 
    CONSTRAINT ck_leads_converted_has_date CHECK (converted_client_id IS NULL OR converted_at IS NOT NULL), 
    CONSTRAINT ck_leads_value_not_negative CHECK (estimated_value IS NULL OR estimated_value >= 0), 
    CONSTRAINT ck_leads_name_not_blank CHECK (length(trim(name)) > 0), 
    CONSTRAINT fk_leads_converted_client_id_clients FOREIGN KEY(converted_client_id) REFERENCES clients (id) ON DELETE SET NULL, 
    CONSTRAINT fk_leads_created_by_user_id_users FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_leads_owner_user_id_users FOREIGN KEY(owner_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_leads_converted_client_id ON leads (converted_client_id);

CREATE INDEX ix_leads_email ON leads (email);

CREATE INDEX ix_leads_next_follow_up_at ON leads (next_follow_up_at);

CREATE INDEX ix_leads_owner_user_id ON leads (owner_user_id);

CREATE INDEX ix_leads_stage ON leads (stage);

CREATE TABLE lead_activities (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    lead_id UUID NOT NULL, 
    kind VARCHAR(20) NOT NULL, 
    body TEXT NOT NULL, 
    occurred_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    created_by_user_id UUID, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_lead_activities PRIMARY KEY (id), 
    CONSTRAINT ck_lead_activities_kind_valid CHECK (kind IN ('note', 'call', 'whatsapp', 'email', 'meeting')), 
    CONSTRAINT ck_lead_activities_body_not_blank CHECK (length(trim(body)) > 0), 
    CONSTRAINT fk_lead_activities_created_by_user_id_users FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_lead_activities_lead_id_leads FOREIGN KEY(lead_id) REFERENCES leads (id) ON DELETE CASCADE
);

CREATE INDEX ix_lead_activities_lead_id ON lead_activities (lead_id);

CREATE TRIGGER trg_leads_updated_at BEFORE UPDATE ON leads FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_lead_activities_updated_at BEFORE UPDATE ON lead_activities FOR EACH ROW EXECUTE FUNCTION set_updated_at();

UPDATE alembic_version SET version_num='0006' WHERE alembic_version.version_num = '0005';

-- Running upgrade 0006 -> 0007

CREATE SEQUENCE project_number_seq;

CREATE TABLE projects (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    number INTEGER DEFAULT nextval('project_number_seq') NOT NULL, 
    name VARCHAR(200) NOT NULL, 
    client_id UUID, 
    type VARCHAR(30) DEFAULT 'website' NOT NULL, 
    status VARCHAR(20) DEFAULT 'planning' NOT NULL, 
    priority VARCHAR(10) DEFAULT 'normal' NOT NULL, 
    description TEXT, 
    start_date DATE, 
    due_date DATE, 
    completed_at TIMESTAMP WITH TIME ZONE, 
    budget NUMERIC(12, 2), 
    currency VARCHAR(3) DEFAULT 'EGP' NOT NULL, 
    manager_user_id UUID, 
    department_id UUID, 
    created_by_user_id UUID, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_projects PRIMARY KEY (id), 
    CONSTRAINT ck_projects_completed_has_date CHECK ((status = 'completed') = (completed_at IS NOT NULL)), 
    CONSTRAINT ck_projects_currency_valid CHECK (currency IN ('EGP', 'USD', 'EUR', 'SAR', 'AED', 'KWD', 'QAR', 'GBP')), 
    CONSTRAINT ck_projects_priority_valid CHECK (priority IN ('low', 'normal', 'high', 'urgent')), 
    CONSTRAINT ck_projects_status_valid CHECK (status IN ('planning', 'in_progress', 'on_hold', 'review', 'completed', 'cancelled')), 
    CONSTRAINT ck_projects_type_valid CHECK (type IN ('website', 'online_store', 'redesign', 'landing_page', 'maintenance', 'custom_development', 'seo', 'other')), 
    CONSTRAINT ck_projects_budget_not_negative CHECK (budget IS NULL OR budget >= 0), 
    CONSTRAINT ck_projects_due_after_start CHECK (due_date IS NULL OR start_date IS NULL OR due_date >= start_date), 
    CONSTRAINT ck_projects_name_not_blank CHECK (length(trim(name)) > 0), 
    CONSTRAINT fk_projects_client_id_clients FOREIGN KEY(client_id) REFERENCES clients (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_projects_created_by_user_id_users FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_projects_department_id_departments FOREIGN KEY(department_id) REFERENCES departments (id) ON DELETE SET NULL, 
    CONSTRAINT fk_projects_manager_user_id_users FOREIGN KEY(manager_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT uq_projects_number UNIQUE (number)
);

CREATE INDEX ix_projects_client_id ON projects (client_id);

CREATE INDEX ix_projects_department_id ON projects (department_id);

CREATE INDEX ix_projects_due_date ON projects (due_date);

CREATE INDEX ix_projects_manager_user_id ON projects (manager_user_id);

CREATE INDEX ix_projects_status ON projects (status);

CREATE TABLE project_milestones (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    project_id UUID NOT NULL, 
    title VARCHAR(200) NOT NULL, 
    due_date DATE, 
    done BOOLEAN DEFAULT false NOT NULL, 
    done_at TIMESTAMP WITH TIME ZONE, 
    position INTEGER DEFAULT 0 NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_project_milestones PRIMARY KEY (id), 
    CONSTRAINT ck_project_milestones_done_has_date CHECK (done = (done_at IS NOT NULL)), 
    CONSTRAINT ck_project_milestones_title_not_blank CHECK (length(trim(title)) > 0), 
    CONSTRAINT ck_project_milestones_position_not_negative CHECK (position >= 0), 
    CONSTRAINT fk_project_milestones_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE
);

CREATE INDEX ix_project_milestones_project_id ON project_milestones (project_id);

CREATE TRIGGER trg_projects_updated_at BEFORE UPDATE ON projects FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_project_milestones_updated_at BEFORE UPDATE ON project_milestones FOR EACH ROW EXECUTE FUNCTION set_updated_at();

UPDATE alembic_version SET version_num='0007' WHERE alembic_version.version_num = '0006';

-- Running upgrade 0007 -> 0008

CREATE SEQUENCE task_number_seq;

CREATE TABLE tasks (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    number INTEGER DEFAULT nextval('task_number_seq') NOT NULL, 
    title VARCHAR(200) NOT NULL, 
    description TEXT, 
    project_id UUID, 
    parent_task_id UUID, 
    assignee_user_id UUID, 
    status VARCHAR(20) DEFAULT 'todo' NOT NULL, 
    priority VARCHAR(10) DEFAULT 'normal' NOT NULL, 
    due_date DATE, 
    completed_at TIMESTAMP WITH TIME ZONE, 
    position INTEGER DEFAULT 0 NOT NULL, 
    created_by_user_id UUID, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_tasks PRIMARY KEY (id), 
    CONSTRAINT ck_tasks_completed_has_date CHECK ((status = 'done') = (completed_at IS NOT NULL)), 
    CONSTRAINT ck_tasks_priority_valid CHECK (priority IN ('low', 'normal', 'high', 'urgent')), 
    CONSTRAINT ck_tasks_status_valid CHECK (status IN ('todo', 'in_progress', 'review', 'done')), 
    CONSTRAINT ck_tasks_title_not_blank CHECK (length(trim(title)) > 0), 
    CONSTRAINT ck_tasks_not_own_parent CHECK (parent_task_id IS NULL OR parent_task_id <> id), 
    CONSTRAINT ck_tasks_position_not_negative CHECK (position >= 0), 
    CONSTRAINT fk_tasks_assignee_user_id_users FOREIGN KEY(assignee_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_tasks_created_by_user_id_users FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_tasks_parent_task_id_tasks FOREIGN KEY(parent_task_id) REFERENCES tasks (id) ON DELETE CASCADE, 
    CONSTRAINT fk_tasks_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE, 
    CONSTRAINT uq_tasks_number UNIQUE (number)
);

CREATE INDEX ix_tasks_assignee_user_id ON tasks (assignee_user_id);

CREATE INDEX ix_tasks_due_date ON tasks (due_date);

CREATE INDEX ix_tasks_parent_task_id ON tasks (parent_task_id);

CREATE INDEX ix_tasks_project_id ON tasks (project_id);

CREATE INDEX ix_tasks_status ON tasks (status);

CREATE TRIGGER trg_tasks_updated_at BEFORE UPDATE ON tasks FOR EACH ROW EXECUTE FUNCTION set_updated_at();

UPDATE alembic_version SET version_num='0008' WHERE alembic_version.version_num = '0007';

-- Running upgrade 0008 -> 0009

CREATE SEQUENCE approval_number_seq;

CREATE TABLE system_controls (
    id SERIAL NOT NULL, 
    emergency_stop BOOLEAN DEFAULT false NOT NULL, 
    emergency_reason VARCHAR(500), 
    emergency_changed_at TIMESTAMP WITH TIME ZONE, 
    emergency_changed_by_user_id UUID, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_system_controls PRIMARY KEY (id), 
    CONSTRAINT ck_system_controls_stop_has_reason CHECK (NOT emergency_stop OR length(trim(coalesce(emergency_reason, ''))) > 0), 
    CONSTRAINT ck_system_controls_single_row CHECK (id = 1), 
    CONSTRAINT fk_system_controls_emergency_changed_by_user_id_users FOREIGN KEY(emergency_changed_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE TABLE approval_requests (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    number INTEGER DEFAULT nextval('approval_number_seq') NOT NULL, 
    action VARCHAR(30) NOT NULL, 
    risk VARCHAR(10) NOT NULL, 
    title VARCHAR(200) NOT NULL, 
    payload JSONB NOT NULL, 
    payload_hash VARCHAR(64) NOT NULL, 
    status VARCHAR(20) DEFAULT 'pending' NOT NULL, 
    requested_by_user_id UUID, 
    requested_by_agent_id UUID, 
    related_type VARCHAR(20), 
    related_id UUID, 
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    decided_by_user_id UUID, 
    decided_at TIMESTAMP WITH TIME ZONE, 
    decision_note VARCHAR(1000), 
    executed_at TIMESTAMP WITH TIME ZONE, 
    execution_note TEXT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_approval_requests PRIMARY KEY (id), 
    CONSTRAINT ck_approval_requests_action_valid CHECK (action IN ('email.send', 'client.contact', 'social.publish', 'proposal.send', 'payment.make', 'website.modify', 'data.delete')), 
    CONSTRAINT ck_approval_requests_payload_hash_sha256 CHECK (payload_hash ~ '^[0-9a-f]{64}$'), 
    CONSTRAINT ck_approval_requests_related_type_valid CHECK (related_type IS NULL OR related_type IN ('lead', 'client', 'project', 'task')), 
    CONSTRAINT ck_approval_requests_risk_valid CHECK (risk IN ('medium', 'high')), 
    CONSTRAINT ck_approval_requests_executed_has_date CHECK (status <> 'executed' OR executed_at IS NOT NULL), 
    CONSTRAINT ck_approval_requests_rejection_has_reason CHECK (status <> 'rejected' OR length(trim(coalesce(decision_note, ''))) > 0), 
    CONSTRAINT ck_approval_requests_decided_has_date CHECK (status = 'pending' OR decided_at IS NOT NULL OR status = 'expired'), 
    CONSTRAINT ck_approval_requests_status_valid CHECK (status IN ('pending', 'approved', 'rejected', 'cancelled', 'expired', 'executed')), 
    CONSTRAINT ck_approval_requests_related_together CHECK ((related_type IS NULL) = (related_id IS NULL)), 
    CONSTRAINT ck_approval_requests_title_not_blank CHECK (length(trim(title)) > 0), 
    CONSTRAINT ck_approval_requests_single_requester CHECK (requested_by_user_id IS NULL OR requested_by_agent_id IS NULL), 
    CONSTRAINT fk_approval_requests_decided_by_user_id_users FOREIGN KEY(decided_by_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_approval_requests_requested_by_agent_id_agents FOREIGN KEY(requested_by_agent_id) REFERENCES agents (id) ON DELETE SET NULL, 
    CONSTRAINT fk_approval_requests_requested_by_user_id_users FOREIGN KEY(requested_by_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT uq_approval_requests_number UNIQUE (number)
);

CREATE INDEX ix_approval_requests_action ON approval_requests (action);

CREATE INDEX ix_approval_requests_expires_at ON approval_requests (expires_at);

CREATE INDEX ix_approval_requests_requested_by_agent_id ON approval_requests (requested_by_agent_id);

CREATE INDEX ix_approval_requests_requested_by_user_id ON approval_requests (requested_by_user_id);

CREATE INDEX ix_approval_requests_status ON approval_requests (status);

CREATE TRIGGER trg_approval_requests_updated_at BEFORE UPDATE ON approval_requests FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_system_controls_updated_at BEFORE UPDATE ON system_controls FOR EACH ROW EXECUTE FUNCTION set_updated_at();

INSERT INTO system_controls (id, emergency_stop) VALUES (1, false);

UPDATE alembic_version SET version_num='0009' WHERE alembic_version.version_num = '0008';

-- Running upgrade 0009 -> 0010

ALTER TABLE notifications ADD COLUMN params JSONB DEFAULT '{}'::jsonb NOT NULL;

ALTER TABLE notifications ADD COLUMN entity_type VARCHAR(30);

ALTER TABLE notifications ADD COLUMN entity_id UUID;

ALTER TABLE notifications ADD COLUMN dedupe_key VARCHAR(200);

ALTER TABLE notifications ADD CONSTRAINT ck_notifications_entity_together CHECK ((entity_type IS NULL) = (entity_id IS NULL));

CREATE INDEX ix_notifications_user_created ON notifications (user_id, created_at);

CREATE UNIQUE INDEX uq_notifications_user_dedupe ON notifications (user_id, dedupe_key) WHERE dedupe_key IS NOT NULL;

UPDATE alembic_version SET version_num='0010' WHERE alembic_version.version_num = '0009';

-- Running upgrade 0010 -> 0011

CREATE TABLE ai_runs (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    purpose VARCHAR(50) NOT NULL, 
    provider VARCHAR(30) NOT NULL, 
    model VARCHAR(150), 
    model_used VARCHAR(150), 
    status VARCHAR(10) DEFAULT 'running' NOT NULL, 
    error_code VARCHAR(50), 
    error_message VARCHAR(500), 
    http_status INTEGER, 
    latency_ms INTEGER, 
    prompt_tokens INTEGER, 
    completion_tokens INTEGER, 
    total_tokens INTEGER, 
    usage_reported BOOLEAN DEFAULT false NOT NULL, 
    structured BOOLEAN DEFAULT false NOT NULL, 
    attempts INTEGER DEFAULT 1 NOT NULL, 
    input_preview TEXT, 
    output_preview TEXT, 
    requested_by_user_id UUID, 
    agent_id UUID, 
    started_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    finished_at TIMESTAMP WITH TIME ZONE, 
    CONSTRAINT pk_ai_runs PRIMARY KEY (id), 
    CONSTRAINT ck_ai_runs_finished_has_date CHECK (status = 'running' OR finished_at IS NOT NULL), 
    CONSTRAINT ck_ai_runs_failure_has_code CHECK (status IN ('running', 'success') OR error_code IS NOT NULL), 
    CONSTRAINT ck_ai_runs_status_valid CHECK (status IN ('running', 'success', 'error', 'blocked')), 
    CONSTRAINT ck_ai_runs_tokens_non_negative CHECK (coalesce(prompt_tokens, 0) >= 0 AND coalesce(completion_tokens, 0) >= 0 AND coalesce(total_tokens, 0) >= 0), 
    CONSTRAINT ck_ai_runs_latency_non_negative CHECK (latency_ms IS NULL OR latency_ms >= 0), 
    CONSTRAINT ck_ai_runs_purpose_not_blank CHECK (length(trim(purpose)) > 0), 
    CONSTRAINT fk_ai_runs_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE SET NULL, 
    CONSTRAINT fk_ai_runs_requested_by_user_id_users FOREIGN KEY(requested_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_ai_runs_agent_id ON ai_runs (agent_id);

CREATE INDEX ix_ai_runs_requested_by_user_id ON ai_runs (requested_by_user_id);

CREATE INDEX ix_ai_runs_started_at ON ai_runs (started_at);

CREATE INDEX ix_ai_runs_status_started ON ai_runs (status, started_at);

ALTER TABLE system_controls ADD COLUMN ai_paused BOOLEAN DEFAULT false NOT NULL;

ALTER TABLE system_controls ADD COLUMN ai_pause_reason VARCHAR(500);

ALTER TABLE system_controls ADD COLUMN ai_pause_changed_at TIMESTAMP WITH TIME ZONE;

ALTER TABLE system_controls ADD COLUMN ai_pause_changed_by_user_id UUID;

ALTER TABLE system_controls ADD CONSTRAINT fk_system_controls_ai_pause_changed_by_user_id_users FOREIGN KEY(ai_pause_changed_by_user_id) REFERENCES users (id) ON DELETE SET NULL;

ALTER TABLE system_controls ADD CONSTRAINT ck_system_controls_ai_pause_has_reason CHECK (NOT ai_paused OR length(trim(coalesce(ai_pause_reason, ''))) > 0);

UPDATE alembic_version SET version_num='0011' WHERE alembic_version.version_num = '0010';

-- Running upgrade 0011 -> 0012

CREATE SEQUENCE agent_task_number_seq START 1;

CREATE TABLE agent_tasks (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    number INTEGER DEFAULT nextval('agent_task_number_seq') NOT NULL, 
    agent_id UUID, 
    kind VARCHAR(20) NOT NULL, 
    input_text TEXT, 
    status VARCHAR(10) DEFAULT 'running' NOT NULL, 
    requested_by_user_id UUID, 
    started_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    finished_at TIMESTAMP WITH TIME ZONE, 
    error_code VARCHAR(50), 
    error_message VARCHAR(500), 
    tools JSONB DEFAULT '[]'::jsonb NOT NULL, 
    report JSONB, 
    checks JSONB DEFAULT '{}'::jsonb NOT NULL, 
    approval_ids JSONB DEFAULT '[]'::jsonb NOT NULL, 
    ai_run_id UUID, 
    model_used VARCHAR(150), 
    total_tokens INTEGER, 
    latency_ms INTEGER, 
    CONSTRAINT pk_agent_tasks PRIMARY KEY (id), 
    CONSTRAINT ck_agent_tasks_question_has_text CHECK (kind <> 'question' OR length(trim(coalesce(input_text, ''))) > 0), 
    CONSTRAINT ck_agent_tasks_kind_valid CHECK (kind IN ('daily_brief', 'weekly_report', 'question')), 
    CONSTRAINT ck_agent_tasks_failure_has_code CHECK (status <> 'failed' OR error_code IS NOT NULL), 
    CONSTRAINT ck_agent_tasks_success_has_report CHECK (status <> 'succeeded' OR report IS NOT NULL), 
    CONSTRAINT ck_agent_tasks_finished_has_date CHECK (status = 'running' OR finished_at IS NOT NULL), 
    CONSTRAINT ck_agent_tasks_status_valid CHECK (status IN ('running', 'succeeded', 'failed')), 
    CONSTRAINT fk_agent_tasks_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE SET NULL, 
    CONSTRAINT fk_agent_tasks_ai_run_id_ai_runs FOREIGN KEY(ai_run_id) REFERENCES ai_runs (id) ON DELETE SET NULL, 
    CONSTRAINT fk_agent_tasks_requested_by_user_id_users FOREIGN KEY(requested_by_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT uq_agent_tasks_number UNIQUE (number)
);

CREATE INDEX ix_agent_tasks_agent_started ON agent_tasks (agent_id, started_at);

CREATE INDEX ix_agent_tasks_requested_by_user_id ON agent_tasks (requested_by_user_id);

CREATE UNIQUE INDEX uq_agent_tasks_one_running ON agent_tasks (agent_id) WHERE status = 'running';

CREATE TABLE agent_memory (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    agent_id UUID NOT NULL, 
    kind VARCHAR(10) NOT NULL, 
    content TEXT NOT NULL, 
    task_id UUID, 
    created_by_user_id UUID, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    expires_at TIMESTAMP WITH TIME ZONE, 
    CONSTRAINT pk_agent_memory PRIMARY KEY (id), 
    CONSTRAINT ck_agent_memory_report_from_task CHECK (kind <> 'report' OR task_id IS NOT NULL OR expires_at IS NOT NULL), 
    CONSTRAINT ck_agent_memory_kind_valid CHECK (kind IN ('note', 'report')), 
    CONSTRAINT ck_agent_memory_content_length CHECK (length(trim(content)) > 0 AND length(content) <= 2000), 
    CONSTRAINT fk_agent_memory_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE CASCADE, 
    CONSTRAINT fk_agent_memory_created_by_user_id_users FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_agent_memory_task_id_agent_tasks FOREIGN KEY(task_id) REFERENCES agent_tasks (id) ON DELETE SET NULL
);

CREATE INDEX ix_agent_memory_agent_kind_created ON agent_memory (agent_id, kind, created_at);

UPDATE agents SET tools = '["tasks.overview", "projects.overview", "leads.overview", "approvals.overview", "clients.overview", "activity.recent"]'::jsonb, permissions = '["company.read", "audit.read", "drafts.create"]'::jsonb, memory_config = '{"enabled": true, "recent_reports": 3}'::jsonb
            WHERE key = 'executive-assistant' AND status = 'draft' AND tools = '[]'::jsonb AND permissions = '[]'::jsonb;

UPDATE alembic_version SET version_num='0012' WHERE alembic_version.version_num = '0011';

-- Running upgrade 0012 -> 0013

CREATE SEQUENCE workflow_run_number_seq START 1;

CREATE TABLE workflows (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    key VARCHAR(50) NOT NULL, 
    name VARCHAR(120) NOT NULL, 
    name_ar VARCHAR(120), 
    description TEXT, 
    description_ar TEXT, 
    steps JSONB NOT NULL, 
    trigger VARCHAR(10) DEFAULT 'manual' NOT NULL, 
    trigger_time VARCHAR(5), 
    trigger_weekday INTEGER, 
    enabled BOOLEAN DEFAULT false NOT NULL, 
    enabled_at TIMESTAMP WITH TIME ZONE, 
    owner_user_id UUID, 
    built_in BOOLEAN DEFAULT false NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_workflows PRIMARY KEY (id), 
    CONSTRAINT ck_workflows_has_steps CHECK (jsonb_typeof(steps) = 'array' AND jsonb_array_length(steps) > 0), 
    CONSTRAINT ck_workflows_weekly_has_day CHECK (trigger <> 'weekly' OR (trigger_weekday BETWEEN 0 AND 6)), 
    CONSTRAINT ck_workflows_scheduled_has_time CHECK (trigger = 'manual' OR trigger_time ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$'), 
    CONSTRAINT ck_workflows_trigger_valid CHECK (trigger IN ('manual', 'daily', 'weekly')), 
    CONSTRAINT ck_workflows_enabled_has_owner CHECK (NOT enabled OR owner_user_id IS NOT NULL), 
    CONSTRAINT fk_workflows_owner_user_id_users FOREIGN KEY(owner_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT uq_workflows_key UNIQUE (key)
);

CREATE TABLE workflow_runs (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    number INTEGER DEFAULT nextval('workflow_run_number_seq') NOT NULL, 
    workflow_id UUID, 
    workflow_key VARCHAR(50) NOT NULL, 
    workflow_name VARCHAR(120) NOT NULL, 
    steps JSONB NOT NULL, 
    trigger VARCHAR(10) NOT NULL, 
    scheduled_for TIMESTAMP WITH TIME ZONE, 
    status VARCHAR(20) DEFAULT 'queued' NOT NULL, 
    requested_by_user_id UUID, 
    current_step VARCHAR(50), 
    next_attempt_at TIMESTAMP WITH TIME ZONE, 
    claimed_at TIMESTAMP WITH TIME ZONE, 
    error_code VARCHAR(50), 
    error_message VARCHAR(500), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    started_at TIMESTAMP WITH TIME ZONE, 
    finished_at TIMESTAMP WITH TIME ZONE, 
    CONSTRAINT pk_workflow_runs PRIMARY KEY (id), 
    CONSTRAINT ck_workflow_runs_retry_has_time CHECK (status <> 'waiting_retry' OR next_attempt_at IS NOT NULL), 
    CONSTRAINT ck_workflow_runs_status_valid CHECK (status IN ('queued', 'running', 'waiting_approval', 'waiting_retry', 'succeeded', 'failed', 'rejected', 'cancelled')), 
    CONSTRAINT ck_workflow_runs_failure_has_code CHECK (status NOT IN ('failed', 'rejected') OR error_code IS NOT NULL), 
    CONSTRAINT ck_workflow_runs_finished_has_date CHECK (status NOT IN ('succeeded', 'failed', 'rejected', 'cancelled') OR finished_at IS NOT NULL), 
    CONSTRAINT ck_workflow_runs_scheduled_has_slot CHECK (trigger <> 'schedule' OR scheduled_for IS NOT NULL), 
    CONSTRAINT ck_workflow_runs_trigger_valid CHECK (trigger IN ('manual', 'schedule')), 
    CONSTRAINT fk_workflow_runs_requested_by_user_id_users FOREIGN KEY(requested_by_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_workflow_runs_workflow_id_workflows FOREIGN KEY(workflow_id) REFERENCES workflows (id) ON DELETE SET NULL, 
    CONSTRAINT uq_workflow_runs_number UNIQUE (number)
);

CREATE INDEX ix_workflow_runs_requested_by_user_id ON workflow_runs (requested_by_user_id);

CREATE INDEX ix_workflow_runs_status ON workflow_runs (status, next_attempt_at);

CREATE INDEX ix_workflow_runs_workflow_created ON workflow_runs (workflow_id, created_at);

CREATE UNIQUE INDEX uq_workflow_runs_slot ON workflow_runs (workflow_id, scheduled_for) WHERE scheduled_for IS NOT NULL;

CREATE TABLE workflow_run_steps (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    run_id UUID NOT NULL, 
    step_key VARCHAR(50) NOT NULL, 
    step_type VARCHAR(20) NOT NULL, 
    position INTEGER NOT NULL, 
    status VARCHAR(10) DEFAULT 'running' NOT NULL, 
    attempts INTEGER DEFAULT 0 NOT NULL, 
    output JSONB DEFAULT '{}'::jsonb NOT NULL, 
    errors JSONB DEFAULT '[]'::jsonb NOT NULL, 
    error_code VARCHAR(50), 
    error_message VARCHAR(500), 
    agent_task_id UUID, 
    approval_id UUID, 
    started_at TIMESTAMP WITH TIME ZONE, 
    finished_at TIMESTAMP WITH TIME ZONE, 
    CONSTRAINT pk_workflow_run_steps PRIMARY KEY (id), 
    CONSTRAINT ck_workflow_run_steps_failure_has_code CHECK (status <> 'failed' OR error_code IS NOT NULL), 
    CONSTRAINT ck_workflow_run_steps_status_valid CHECK (status IN ('running', 'waiting', 'succeeded', 'failed', 'skipped')), 
    CONSTRAINT ck_workflow_run_steps_attempts_non_negative CHECK (attempts >= 0), 
    CONSTRAINT fk_workflow_run_steps_agent_task_id_agent_tasks FOREIGN KEY(agent_task_id) REFERENCES agent_tasks (id) ON DELETE SET NULL, 
    CONSTRAINT fk_workflow_run_steps_approval_id_approval_requests FOREIGN KEY(approval_id) REFERENCES approval_requests (id) ON DELETE SET NULL, 
    CONSTRAINT fk_workflow_run_steps_run_id_workflow_runs FOREIGN KEY(run_id) REFERENCES workflow_runs (id) ON DELETE CASCADE, 
    CONSTRAINT uq_workflow_run_steps_run_step UNIQUE (run_id, step_key)
);

CREATE INDEX ix_workflow_run_steps_run_id ON workflow_run_steps (run_id);

ALTER TABLE approval_requests ADD COLUMN workflow_run_id UUID;

CREATE INDEX ix_approval_requests_workflow_run_id ON approval_requests (workflow_run_id);

ALTER TABLE approval_requests ADD CONSTRAINT fk_approval_requests_workflow_run_id_workflow_runs FOREIGN KEY(workflow_run_id) REFERENCES workflow_runs (id) ON DELETE SET NULL;

CREATE TRIGGER trg_workflows_updated_at BEFORE UPDATE ON workflows FOR EACH ROW EXECUTE FUNCTION set_updated_at();

ALTER TABLE approval_requests DROP CONSTRAINT ck_approval_requests_action_valid;

ALTER TABLE approval_requests ADD CONSTRAINT ck_approval_requests_action_valid CHECK (action IN ('email.send', 'client.contact', 'social.publish', 'proposal.send', 'payment.make', 'website.modify', 'data.delete', 'team.announce'));

ALTER TABLE approval_requests DROP CONSTRAINT ck_approval_requests_risk_valid;

ALTER TABLE approval_requests ADD CONSTRAINT ck_approval_requests_risk_valid CHECK (risk IN ('low', 'medium', 'high'));

ALTER TABLE approval_requests ADD CONSTRAINT ck_approval_requests_workflow_is_requester CHECK (workflow_run_id IS NULL OR (requested_by_user_id IS NULL AND requested_by_agent_id IS NULL));

UPDATE alembic_version SET version_num='0013' WHERE alembic_version.version_num = '0012';

-- Running upgrade 0013 -> 0014

ALTER TABLE agent_tasks ADD COLUMN project_id UUID;

CREATE INDEX ix_agent_tasks_project_id ON agent_tasks (project_id);

ALTER TABLE agent_tasks ADD CONSTRAINT fk_agent_tasks_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL;

ALTER TABLE agent_tasks DROP CONSTRAINT ck_agent_tasks_kind_valid;

ALTER TABLE agent_tasks ADD CONSTRAINT ck_agent_tasks_kind_valid CHECK (kind IN ('daily_brief', 'weekly_report', 'question', 'project_review', 'project_plan'));

UPDATE agents SET tools = '["projects.overview", "tasks.overview", "project.detail", "team.workload"]'::jsonb, permissions = '["company.read", "drafts.create"]'::jsonb, memory_config = '{"enabled": true, "recent_reports": 3}'::jsonb
            WHERE key = 'project-manager' AND status = 'draft' AND tools = '[]'::jsonb AND permissions = '[]'::jsonb;

UPDATE alembic_version SET version_num='0014' WHERE alembic_version.version_num = '0013';

-- Running upgrade 0014 -> 0015

ALTER TABLE agent_tasks ADD COLUMN lead_id UUID;

CREATE INDEX ix_agent_tasks_lead_id ON agent_tasks (lead_id);

ALTER TABLE agent_tasks ADD CONSTRAINT fk_agent_tasks_lead_id_leads FOREIGN KEY(lead_id) REFERENCES leads (id) ON DELETE SET NULL;

ALTER TABLE agent_tasks DROP CONSTRAINT ck_agent_tasks_kind_valid;

ALTER TABLE agent_tasks ADD CONSTRAINT ck_agent_tasks_kind_valid CHECK (kind IN ('daily_brief', 'weekly_report', 'question', 'project_review', 'project_plan', 'pipeline_review', 'lead_strategy'));

UPDATE agents SET tools = '["leads.overview", "leads.pipeline", "lead.detail"]'::jsonb, permissions = '["company.read", "drafts.create"]'::jsonb, memory_config = '{"enabled": true, "recent_reports": 3}'::jsonb
            WHERE key = 'sales-manager' AND status = 'draft' AND tools = '[]'::jsonb AND permissions = '[]'::jsonb;

UPDATE alembic_version SET version_num='0015' WHERE alembic_version.version_num = '0014';

-- Running upgrade 0015 -> 0016

ALTER TABLE agent_tasks DROP CONSTRAINT ck_agent_tasks_kind_valid;

ALTER TABLE agent_tasks ADD CONSTRAINT ck_agent_tasks_kind_valid CHECK (kind IN ('daily_brief', 'weekly_report', 'question', 'project_review', 'project_plan', 'pipeline_review', 'lead_strategy', 'lead_research'));

UPDATE agents SET tools = '["leads.pipeline", "lead.detail", "website.check"]'::jsonb, permissions = '["company.read", "drafts.create", "research.public"]'::jsonb, memory_config = '{"enabled": true, "recent_reports": 3}'::jsonb
            WHERE key = 'sales-researcher' AND status = 'draft' AND tools = '[]'::jsonb AND permissions = '[]'::jsonb;

UPDATE alembic_version SET version_num='0016' WHERE alembic_version.version_num = '0015';

-- Running upgrade 0016 -> 0017

ALTER TABLE agent_tasks DROP CONSTRAINT ck_agent_tasks_kind_valid;

ALTER TABLE agent_tasks ADD CONSTRAINT ck_agent_tasks_kind_valid CHECK (kind IN ('daily_brief', 'weekly_report', 'question', 'project_review', 'project_plan', 'pipeline_review', 'lead_strategy', 'lead_research', 'site_audit', 'implementation_plan'));

UPDATE agents SET tools = '["projects.overview", "project.detail", "site.audit"]'::jsonb, permissions = '["company.read", "drafts.create", "research.public"]'::jsonb, memory_config = '{"enabled": true, "recent_reports": 3}'::jsonb
            WHERE key = 'wordpress-developer' AND status = 'draft' AND tools = '[]'::jsonb AND permissions = '[]'::jsonb;

UPDATE alembic_version SET version_num='0017' WHERE alembic_version.version_num = '0016';

-- Running upgrade 0017 -> 0018

CREATE SEQUENCE service_number_seq START 1;

CREATE TABLE services (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    number INTEGER DEFAULT nextval('service_number_seq') NOT NULL, 
    name VARCHAR(150) NOT NULL, 
    name_ar VARCHAR(150), 
    category VARCHAR(30) DEFAULT 'website' NOT NULL, 
    pricing VARCHAR(20) DEFAULT 'fixed' NOT NULL, 
    description TEXT, 
    description_ar TEXT, 
    includes JSONB DEFAULT '[]'::jsonb NOT NULL, 
    delivery_days INTEGER, 
    active BOOLEAN DEFAULT true NOT NULL, 
    sort_order INTEGER DEFAULT 0 NOT NULL, 
    created_by_user_id UUID, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_services PRIMARY KEY (id), 
    CONSTRAINT ck_services_category_valid CHECK (category IN ('website', 'online_store', 'landing_page', 'redesign', 'maintenance', 'seo', 'hosting', 'custom_development', 'other')), 
    CONSTRAINT ck_services_includes_is_list CHECK (jsonb_typeof(includes) = 'array'), 
    CONSTRAINT ck_services_pricing_valid CHECK (pricing IN ('fixed', 'starting_from', 'hourly', 'monthly', 'yearly')), 
    CONSTRAINT ck_services_delivery_days_range CHECK (delivery_days IS NULL OR delivery_days BETWEEN 1 AND 365), 
    CONSTRAINT ck_services_name_not_blank CHECK (length(trim(name)) > 0), 
    CONSTRAINT fk_services_created_by_user_id_users FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT uq_services_number UNIQUE (number)
);

CREATE INDEX ix_services_active_sort ON services (active, sort_order);

CREATE UNIQUE INDEX uq_services_name ON services (lower(name));

CREATE TABLE service_prices (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    service_id UUID NOT NULL, 
    currency VARCHAR(3) NOT NULL, 
    amount NUMERIC(14, 2) NOT NULL, 
    CONSTRAINT pk_service_prices PRIMARY KEY (id), 
    CONSTRAINT ck_service_prices_currency_valid CHECK (currency IN ('EGP', 'USD', 'EUR', 'SAR', 'AED', 'KWD', 'QAR', 'GBP')), 
    CONSTRAINT ck_service_prices_amount_positive CHECK (amount > 0), 
    CONSTRAINT fk_service_prices_service_id_services FOREIGN KEY(service_id) REFERENCES services (id) ON DELETE CASCADE, 
    CONSTRAINT one_price_per_currency UNIQUE (service_id, currency)
);

CREATE INDEX ix_service_prices_service_id ON service_prices (service_id);

CREATE TRIGGER trg_services_updated_at BEFORE UPDATE ON services FOR EACH ROW EXECUTE FUNCTION set_updated_at();

UPDATE agents SET tools = '["leads.overview", "leads.pipeline", "lead.detail", "services.catalog"]'::jsonb WHERE key = 'sales-manager' AND tools = '["leads.overview", "leads.pipeline", "lead.detail"]'::jsonb;

UPDATE alembic_version SET version_num='0018' WHERE alembic_version.version_num = '0017';

-- Running upgrade 0018 -> 0019

CREATE SEQUENCE quotation_number_seq START 1;

CREATE TABLE quotations (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    number INTEGER DEFAULT nextval('quotation_number_seq') NOT NULL, 
    title VARCHAR(200) NOT NULL, 
    client_id UUID, 
    lead_id UUID, 
    customer_name VARCHAR(200) NOT NULL, 
    customer_contact VARCHAR(120), 
    customer_email VARCHAR(254), 
    customer_phone VARCHAR(16), 
    currency VARCHAR(3) NOT NULL, 
    language VARCHAR(2) DEFAULT 'ar' NOT NULL, 
    status VARCHAR(10) DEFAULT 'draft' NOT NULL, 
    issue_date DATE NOT NULL, 
    valid_until DATE NOT NULL, 
    discount_type VARCHAR(10) DEFAULT 'none' NOT NULL, 
    discount_value NUMERIC(14, 2) DEFAULT '0' NOT NULL, 
    tax_rate NUMERIC(5, 2) DEFAULT '0' NOT NULL, 
    tax_label VARCHAR(40), 
    subtotal NUMERIC(14, 2) DEFAULT '0' NOT NULL, 
    discount_amount NUMERIC(14, 2) DEFAULT '0' NOT NULL, 
    tax_amount NUMERIC(14, 2) DEFAULT '0' NOT NULL, 
    total NUMERIC(14, 2) DEFAULT '0' NOT NULL, 
    recurring_monthly NUMERIC(14, 2) DEFAULT '0' NOT NULL, 
    recurring_yearly NUMERIC(14, 2) DEFAULT '0' NOT NULL, 
    notes TEXT, 
    terms TEXT, 
    sent_at TIMESTAMP WITH TIME ZONE, 
    decided_at TIMESTAMP WITH TIME ZONE, 
    source_task_id UUID, 
    created_by_user_id UUID, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_quotations PRIMARY KEY (id), 
    CONSTRAINT ck_quotations_currency_valid CHECK (currency IN ('EGP', 'USD', 'EUR', 'SAR', 'AED', 'KWD', 'QAR', 'GBP')), 
    CONSTRAINT ck_quotations_discount_percent_range CHECK (discount_type <> 'percent' OR discount_value <= 100), 
    CONSTRAINT ck_quotations_discount_type_valid CHECK (discount_type IN ('none', 'percent', 'amount')), 
    CONSTRAINT ck_quotations_language_valid CHECK (language IN ('ar', 'en')), 
    CONSTRAINT ck_quotations_status_valid CHECK (status IN ('draft', 'sent', 'accepted', 'rejected', 'cancelled')), 
    CONSTRAINT ck_quotations_discount_not_negative CHECK (discount_value >= 0), 
    CONSTRAINT ck_quotations_title_not_blank CHECK (length(trim(title)) > 0), 
    CONSTRAINT ck_quotations_tax_rate_range CHECK (tax_rate >= 0 AND tax_rate <= 100), 
    CONSTRAINT ck_quotations_total_not_negative CHECK (total >= 0), 
    CONSTRAINT ck_quotations_valid_after_issue CHECK (valid_until >= issue_date), 
    CONSTRAINT fk_quotations_client_id_clients FOREIGN KEY(client_id) REFERENCES clients (id) ON DELETE SET NULL, 
    CONSTRAINT fk_quotations_created_by_user_id_users FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_quotations_lead_id_leads FOREIGN KEY(lead_id) REFERENCES leads (id) ON DELETE SET NULL, 
    CONSTRAINT fk_quotations_source_task_id_agent_tasks FOREIGN KEY(source_task_id) REFERENCES agent_tasks (id) ON DELETE SET NULL, 
    CONSTRAINT uq_quotations_number UNIQUE (number)
);

CREATE INDEX ix_quotations_client_id ON quotations (client_id);

CREATE INDEX ix_quotations_lead_id ON quotations (lead_id);

CREATE INDEX ix_quotations_status ON quotations (status);

CREATE INDEX ix_quotations_status_issue ON quotations (status, issue_date);

CREATE TABLE quotation_items (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    quotation_id UUID NOT NULL, 
    position INTEGER NOT NULL, 
    service_id UUID, 
    service_code VARCHAR(12), 
    name VARCHAR(200) NOT NULL, 
    description TEXT, 
    pricing VARCHAR(20) DEFAULT 'fixed' NOT NULL, 
    quantity NUMERIC(10, 2) DEFAULT '1' NOT NULL, 
    unit_price NUMERIC(14, 2) NOT NULL, 
    line_total NUMERIC(14, 2) NOT NULL, 
    CONSTRAINT pk_quotation_items PRIMARY KEY (id), 
    CONSTRAINT ck_quotation_items_pricing_valid CHECK (pricing IN ('fixed', 'starting_from', 'hourly', 'monthly', 'yearly')), 
    CONSTRAINT ck_quotation_items_name_not_blank CHECK (length(trim(name)) > 0), 
    CONSTRAINT ck_quotation_items_quantity_positive CHECK (quantity > 0), 
    CONSTRAINT ck_quotation_items_unit_price_not_negative CHECK (unit_price >= 0), 
    CONSTRAINT fk_quotation_items_quotation_id_quotations FOREIGN KEY(quotation_id) REFERENCES quotations (id) ON DELETE CASCADE, 
    CONSTRAINT fk_quotation_items_service_id_services FOREIGN KEY(service_id) REFERENCES services (id) ON DELETE SET NULL
);

CREATE INDEX ix_quotation_items_quotation_id ON quotation_items (quotation_id);

CREATE TRIGGER trg_quotations_updated_at BEFORE UPDATE ON quotations FOR EACH ROW EXECUTE FUNCTION set_updated_at();

UPDATE alembic_version SET version_num='0019' WHERE alembic_version.version_num = '0018';

-- Running upgrade 0019 -> 0020

CREATE SEQUENCE invoice_number_seq START 1;

CREATE TABLE invoices (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    number INTEGER DEFAULT nextval('invoice_number_seq') NOT NULL, 
    title VARCHAR(200) NOT NULL, 
    client_id UUID, 
    lead_id UUID, 
    customer_name VARCHAR(200) NOT NULL, 
    customer_contact VARCHAR(120), 
    customer_email VARCHAR(254), 
    customer_phone VARCHAR(16), 
    quotation_id UUID, 
    quotation_percent NUMERIC(5, 2), 
    currency VARCHAR(3) NOT NULL, 
    language VARCHAR(2) DEFAULT 'ar' NOT NULL, 
    status VARCHAR(10) DEFAULT 'draft' NOT NULL, 
    issue_date DATE NOT NULL, 
    due_date DATE NOT NULL, 
    discount_type VARCHAR(10) DEFAULT 'none' NOT NULL, 
    discount_value NUMERIC(14, 2) DEFAULT '0' NOT NULL, 
    tax_rate NUMERIC(5, 2) DEFAULT '0' NOT NULL, 
    tax_label VARCHAR(40), 
    subtotal NUMERIC(14, 2) DEFAULT '0' NOT NULL, 
    discount_amount NUMERIC(14, 2) DEFAULT '0' NOT NULL, 
    tax_amount NUMERIC(14, 2) DEFAULT '0' NOT NULL, 
    total NUMERIC(14, 2) DEFAULT '0' NOT NULL, 
    amount_paid NUMERIC(14, 2) DEFAULT '0' NOT NULL, 
    notes TEXT, 
    terms TEXT, 
    issued_at TIMESTAMP WITH TIME ZONE, 
    cancelled_at TIMESTAMP WITH TIME ZONE, 
    created_by_user_id UUID, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_invoices PRIMARY KEY (id), 
    CONSTRAINT ck_invoices_currency_valid CHECK (currency IN ('EGP', 'USD', 'EUR', 'SAR', 'AED', 'KWD', 'QAR', 'GBP')), 
    CONSTRAINT ck_invoices_discount_percent_range CHECK (discount_type <> 'percent' OR discount_value <= 100), 
    CONSTRAINT ck_invoices_discount_type_valid CHECK (discount_type IN ('none', 'percent', 'amount')), 
    CONSTRAINT ck_invoices_language_valid CHECK (language IN ('ar', 'en')), 
    CONSTRAINT ck_invoices_status_valid CHECK (status IN ('draft', 'issued', 'cancelled')), 
    CONSTRAINT ck_invoices_paid_within_total CHECK (amount_paid >= 0 AND amount_paid <= total), 
    CONSTRAINT ck_invoices_discount_not_negative CHECK (discount_value >= 0), 
    CONSTRAINT ck_invoices_due_after_issue CHECK (due_date >= issue_date), 
    CONSTRAINT ck_invoices_title_not_blank CHECK (length(trim(title)) > 0), 
    CONSTRAINT ck_invoices_quotation_percent_range CHECK (quotation_percent IS NULL OR (quotation_percent > 0 AND quotation_percent <= 100)), 
    CONSTRAINT ck_invoices_tax_rate_range CHECK (tax_rate >= 0 AND tax_rate <= 100), 
    CONSTRAINT ck_invoices_total_not_negative CHECK (total >= 0), 
    CONSTRAINT fk_invoices_client_id_clients FOREIGN KEY(client_id) REFERENCES clients (id) ON DELETE SET NULL, 
    CONSTRAINT fk_invoices_created_by_user_id_users FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_invoices_lead_id_leads FOREIGN KEY(lead_id) REFERENCES leads (id) ON DELETE SET NULL, 
    CONSTRAINT fk_invoices_quotation_id_quotations FOREIGN KEY(quotation_id) REFERENCES quotations (id) ON DELETE SET NULL, 
    CONSTRAINT uq_invoices_number UNIQUE (number)
);

CREATE INDEX ix_invoices_client_id ON invoices (client_id);

CREATE INDEX ix_invoices_lead_id ON invoices (lead_id);

CREATE INDEX ix_invoices_quotation_id ON invoices (quotation_id);

CREATE INDEX ix_invoices_status ON invoices (status);

CREATE INDEX ix_invoices_status_due ON invoices (status, due_date);

CREATE TABLE invoice_items (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    invoice_id UUID NOT NULL, 
    position INTEGER NOT NULL, 
    service_id UUID, 
    service_code VARCHAR(12), 
    name VARCHAR(200) NOT NULL, 
    description TEXT, 
    pricing VARCHAR(20) DEFAULT 'fixed' NOT NULL, 
    quantity NUMERIC(10, 2) DEFAULT '1' NOT NULL, 
    unit_price NUMERIC(14, 2) NOT NULL, 
    line_total NUMERIC(14, 2) NOT NULL, 
    CONSTRAINT pk_invoice_items PRIMARY KEY (id), 
    CONSTRAINT ck_invoice_items_pricing_valid CHECK (pricing IN ('fixed', 'starting_from', 'hourly', 'monthly', 'yearly')), 
    CONSTRAINT ck_invoice_items_name_not_blank CHECK (length(trim(name)) > 0), 
    CONSTRAINT ck_invoice_items_quantity_positive CHECK (quantity > 0), 
    CONSTRAINT ck_invoice_items_unit_price_not_negative CHECK (unit_price >= 0), 
    CONSTRAINT fk_invoice_items_invoice_id_invoices FOREIGN KEY(invoice_id) REFERENCES invoices (id) ON DELETE CASCADE, 
    CONSTRAINT fk_invoice_items_service_id_services FOREIGN KEY(service_id) REFERENCES services (id) ON DELETE SET NULL
);

CREATE INDEX ix_invoice_items_invoice_id ON invoice_items (invoice_id);

CREATE TABLE payments (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    invoice_id UUID NOT NULL, 
    amount NUMERIC(14, 2) NOT NULL, 
    paid_on DATE NOT NULL, 
    method VARCHAR(20) NOT NULL, 
    reference VARCHAR(120), 
    note VARCHAR(500), 
    recorded_by_user_id UUID, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_payments PRIMARY KEY (id), 
    CONSTRAINT ck_payments_method_valid CHECK (method IN ('bank_transfer', 'instapay', 'vodafone_cash', 'cash', 'card', 'paypal', 'cheque', 'other')), 
    CONSTRAINT ck_payments_amount_positive CHECK (amount > 0), 
    CONSTRAINT fk_payments_invoice_id_invoices FOREIGN KEY(invoice_id) REFERENCES invoices (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_payments_recorded_by_user_id_users FOREIGN KEY(recorded_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_payments_invoice_id ON payments (invoice_id);

CREATE INDEX ix_payments_paid_on ON payments (paid_on);

CREATE TRIGGER trg_invoices_updated_at BEFORE UPDATE ON invoices FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_payments_updated_at BEFORE UPDATE ON payments FOR EACH ROW EXECUTE FUNCTION set_updated_at();

UPDATE alembic_version SET version_num='0020' WHERE alembic_version.version_num = '0019';

-- Running upgrade 0020 -> 0021

ALTER TABLE invoices ADD COLUMN repeats_invoice_id UUID;

CREATE INDEX ix_invoices_repeats_invoice_id ON invoices (repeats_invoice_id);

ALTER TABLE invoices ADD CONSTRAINT fk_invoices_repeats_invoice_id_invoices FOREIGN KEY(repeats_invoice_id) REFERENCES invoices (id) ON DELETE SET NULL;

ALTER TABLE workflows ADD COLUMN trigger_monthday INTEGER;

ALTER TABLE workflows DROP CONSTRAINT ck_workflows_trigger_valid;

ALTER TABLE workflows ADD CONSTRAINT ck_workflows_trigger_valid CHECK (trigger IN ('manual', 'daily', 'weekly', 'monthly'));

ALTER TABLE workflows ADD CONSTRAINT ck_workflows_monthly_has_day CHECK (trigger <> 'monthly' OR (trigger_monthday BETWEEN 1 AND 28));

UPDATE alembic_version SET version_num='0021' WHERE alembic_version.version_num = '0020';

-- Running upgrade 0021 -> 0022

CREATE TABLE email_messages (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    to_address VARCHAR(254) NOT NULL, 
    subject VARCHAR(250) NOT NULL, 
    body_text TEXT NOT NULL, 
    body_html TEXT, 
    kind VARCHAR(20) NOT NULL, 
    status VARCHAR(10) DEFAULT 'queued' NOT NULL, 
    attempts INTEGER DEFAULT '0' NOT NULL, 
    next_attempt_at TIMESTAMP WITH TIME ZONE, 
    error_code VARCHAR(40), 
    error_message VARCHAR(500), 
    sent_at TIMESTAMP WITH TIME ZONE, 
    user_id UUID, 
    notification_id UUID, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_email_messages PRIMARY KEY (id), 
    CONSTRAINT ck_email_messages_kind_valid CHECK (kind IN ('test', 'notification')), 
    CONSTRAINT ck_email_messages_to_has_at CHECK (position('@' in to_address) > 1), 
    CONSTRAINT ck_email_messages_status_valid CHECK (status IN ('queued', 'sent', 'failed')), 
    CONSTRAINT ck_email_messages_attempts_not_negative CHECK (attempts >= 0), 
    CONSTRAINT fk_email_messages_notification_id_notifications FOREIGN KEY(notification_id) REFERENCES notifications (id) ON DELETE SET NULL, 
    CONSTRAINT fk_email_messages_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_email_messages_due ON email_messages (status, next_attempt_at);

CREATE INDEX ix_email_messages_status ON email_messages (status);

CREATE INDEX ix_email_messages_user_id ON email_messages (user_id);

ALTER TABLE users ADD COLUMN email_categories JSONB DEFAULT '[]'::jsonb NOT NULL;

ALTER TABLE users ADD COLUMN notification_email VARCHAR(254);

CREATE TRIGGER trg_email_messages_updated_at BEFORE UPDATE ON email_messages FOR EACH ROW EXECUTE FUNCTION set_updated_at();

UPDATE alembic_version SET version_num='0022' WHERE alembic_version.version_num = '0021';

-- Running upgrade 0022 -> 0023

ALTER TABLE email_messages ADD COLUMN cc VARCHAR(1000);

ALTER TABLE email_messages ADD COLUMN entity_type VARCHAR(20);

ALTER TABLE email_messages ADD COLUMN entity_id UUID;

CREATE INDEX ix_email_messages_entity ON email_messages (entity_type, entity_id);

ALTER TABLE email_messages DROP CONSTRAINT ck_email_messages_kind_valid;

ALTER TABLE email_messages ADD CONSTRAINT ck_email_messages_kind_valid CHECK (kind IN ('test', 'notification', 'quotation', 'invoice'));

UPDATE alembic_version SET version_num='0023' WHERE alembic_version.version_num = '0022';

-- Running upgrade 0023 -> 0024

CREATE TABLE push_subscriptions (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    user_id UUID NOT NULL, 
    endpoint TEXT NOT NULL, 
    p256dh VARCHAR(200) NOT NULL, 
    auth VARCHAR(100) NOT NULL, 
    device VARCHAR(120), 
    last_success_at TIMESTAMP WITH TIME ZONE, 
    failures INTEGER DEFAULT '0' NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_push_subscriptions PRIMARY KEY (id), 
    CONSTRAINT ck_push_subscriptions_endpoint_https CHECK (left(endpoint, 8) = 'https://'), 
    CONSTRAINT ck_push_subscriptions_failures_not_negative CHECK (failures >= 0), 
    CONSTRAINT fk_push_subscriptions_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    CONSTRAINT uq_push_subscriptions_endpoint UNIQUE (endpoint)
);

CREATE INDEX ix_push_subscriptions_user_id ON push_subscriptions (user_id);

ALTER TABLE users ADD COLUMN push_categories JSONB DEFAULT '[]'::jsonb NOT NULL;

CREATE TRIGGER trg_push_subscriptions_updated_at BEFORE UPDATE ON push_subscriptions FOR EACH ROW EXECUTE FUNCTION set_updated_at();

UPDATE alembic_version SET version_num='0024' WHERE alembic_version.version_num = '0023';

-- Running upgrade 0024 -> 0025

CREATE TABLE do_not_contact (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    kind VARCHAR(10) NOT NULL, 
    value VARCHAR(255) NOT NULL, 
    reason VARCHAR(300), 
    created_by_user_id UUID, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_do_not_contact PRIMARY KEY (id), 
    CONSTRAINT ck_do_not_contact_kind_valid CHECK (kind IN ('email', 'phone', 'domain')), 
    CONSTRAINT ck_do_not_contact_value_not_blank CHECK (length(trim(value)) > 0), 
    CONSTRAINT fk_do_not_contact_created_by_user_id_users FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT uq_do_not_contact_kind_value UNIQUE (kind, value)
);

CREATE TABLE lead_findings (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    lead_id UUID NOT NULL, 
    area VARCHAR(20) NOT NULL, 
    basis VARCHAR(20) NOT NULL, 
    statement TEXT NOT NULL, 
    source_url VARCHAR(500), 
    collected_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    agent_id UUID, 
    created_by_user_id UUID, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_lead_findings PRIMARY KEY (id), 
    CONSTRAINT ck_lead_findings_area_valid CHECK (area IN ('design', 'wordpress', 'speed', 'mobile', 'technical', 'ecommerce', 'conversion', 'maintenance', 'business', 'contact', 'other')), 
    CONSTRAINT ck_lead_findings_verified_has_source CHECK (basis <> 'verified' OR source_url IS NOT NULL), 
    CONSTRAINT ck_lead_findings_basis_valid CHECK (basis IN ('verified', 'ai_assessment', 'estimate', 'missing')), 
    CONSTRAINT ck_lead_findings_statement_not_blank CHECK (length(trim(statement)) > 0), 
    CONSTRAINT fk_lead_findings_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE SET NULL, 
    CONSTRAINT fk_lead_findings_created_by_user_id_users FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_lead_findings_lead_id_leads FOREIGN KEY(lead_id) REFERENCES leads (id) ON DELETE CASCADE
);

CREATE INDEX ix_lead_findings_lead_id ON lead_findings (lead_id);

ALTER TABLE leads ADD COLUMN industry VARCHAR(120);

ALTER TABLE leads ADD COLUMN domain VARCHAR(255);

ALTER TABLE leads ADD COLUMN priority VARCHAR(10) DEFAULT 'normal' NOT NULL;

ALTER TABLE leads ADD COLUMN score INTEGER;

ALTER TABLE leads ADD COLUMN score_reasons JSONB DEFAULT '[]'::jsonb NOT NULL;

ALTER TABLE leads ADD COLUMN scored_at TIMESTAMP WITH TIME ZONE;

ALTER TABLE leads ADD COLUMN scored_by VARCHAR(200);

ALTER TABLE leads ADD COLUMN found_url VARCHAR(500);

ALTER TABLE leads ADD COLUMN found_at TIMESTAMP WITH TIME ZONE;

ALTER TABLE leads ADD COLUMN assigned_agent_id UUID;

ALTER TABLE leads ADD COLUMN next_action VARCHAR(300);

CREATE INDEX ix_leads_assigned_agent_id ON leads (assigned_agent_id);

CREATE INDEX ix_leads_domain ON leads (domain);

CREATE INDEX ix_leads_industry ON leads (industry);

CREATE INDEX ix_leads_priority ON leads (priority);

CREATE INDEX ix_leads_score ON leads (score);

ALTER TABLE leads ADD CONSTRAINT fk_leads_assigned_agent_id_agents FOREIGN KEY(assigned_agent_id) REFERENCES agents (id) ON DELETE SET NULL;

ALTER TABLE leads DROP CONSTRAINT ck_leads_stage_valid;

ALTER TABLE leads ADD CONSTRAINT ck_leads_stage_valid CHECK (stage IN ('new', 'researching', 'qualified', 'contact_prepared', 'contacted', 'responded', 'proposal', 'negotiation', 'won', 'lost', 'not_relevant'));

ALTER TABLE leads ADD CONSTRAINT ck_leads_priority_valid CHECK (priority IN ('low', 'normal', 'high'));

ALTER TABLE leads ADD CONSTRAINT ck_leads_score_range CHECK (score IS NULL OR (score >= 0 AND score <= 100));

ALTER TABLE leads ADD CONSTRAINT ck_leads_score_has_date CHECK (score IS NULL OR scored_at IS NOT NULL);

UPDATE leads SET domain = NULLIF(regexp_replace(regexp_replace(lower(website), '^[a-z][a-z0-9+.-]*://', ''), '^www\.|[/:?#].*$', '', 'g'), '')
        WHERE website IS NOT NULL;

UPDATE leads SET domain = NULL WHERE domain IN ('facebook.com', 'instagram.com', 'linkedin.com', 'twitter.com', 'x.com',
            'tiktok.com', 'youtube.com', 'wa.me', 'whatsapp.com', 'linktr.ee', 'google.com', 'maps.google.com', 'goo.gl', 'bit.ly',
            't.me', 'salla.sa', 'zid.store', 'myshopify.com', 'wixsite.com', 'wordpress.com', 'blogspot.com', 'github.io');

CREATE TRIGGER trg_lead_findings_updated_at BEFORE UPDATE ON lead_findings FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_do_not_contact_updated_at BEFORE UPDATE ON do_not_contact FOR EACH ROW EXECUTE FUNCTION set_updated_at();

UPDATE alembic_version SET version_num='0025' WHERE alembic_version.version_num = '0024';

-- Running upgrade 0025 -> 0026

ALTER TABLE lead_findings ADD COLUMN check_key VARCHAR(80);

CREATE UNIQUE INDEX uq_lead_findings_lead_check ON lead_findings (lead_id, check_key) WHERE check_key IS NOT NULL;

ALTER TABLE leads ADD COLUMN analysis JSONB;

ALTER TABLE leads ADD COLUMN analyzed_at TIMESTAMP WITH TIME ZONE;

UPDATE alembic_version SET version_num='0026' WHERE alembic_version.version_num = '0025';

-- Running upgrade 0026 -> 0027

CREATE TABLE task_outputs (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    task_id UUID NOT NULL, 
    version INTEGER NOT NULL, 
    agent_id UUID, 
    agent_task_id UUID, 
    status VARCHAR(20) DEFAULT 'queued' NOT NULL, 
    instructions TEXT, 
    review_note TEXT, 
    requested_by_user_id UUID, 
    reviewed_by_user_id UUID, 
    reviewed_at TIMESTAMP WITH TIME ZONE, 
    started_at TIMESTAMP WITH TIME ZONE, 
    finished_at TIMESTAMP WITH TIME ZONE, 
    error_code VARCHAR(50), 
    error_message VARCHAR(500), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_task_outputs PRIMARY KEY (id), 
    CONSTRAINT ck_task_outputs_changes_have_note CHECK (status <> 'changes_requested' OR length(trim(coalesce(review_note, ''))) > 0), 
    CONSTRAINT ck_task_outputs_failure_has_code CHECK (status <> 'failed' OR error_code IS NOT NULL), 
    CONSTRAINT ck_task_outputs_status_valid CHECK (status IN ('queued', 'running', 'ready', 'failed', 'approved', 'changes_requested', 'rejected')), 
    CONSTRAINT ck_task_outputs_review_has_date CHECK (status NOT IN ('approved', 'changes_requested', 'rejected') OR reviewed_at IS NOT NULL), 
    CONSTRAINT ck_task_outputs_version_positive CHECK (version >= 1), 
    CONSTRAINT fk_task_outputs_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE SET NULL, 
    CONSTRAINT fk_task_outputs_agent_task_id_agent_tasks FOREIGN KEY(agent_task_id) REFERENCES agent_tasks (id) ON DELETE SET NULL, 
    CONSTRAINT fk_task_outputs_requested_by_user_id_users FOREIGN KEY(requested_by_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_task_outputs_reviewed_by_user_id_users FOREIGN KEY(reviewed_by_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_task_outputs_task_id_tasks FOREIGN KEY(task_id) REFERENCES tasks (id) ON DELETE CASCADE, 
    CONSTRAINT uq_task_outputs_task_version UNIQUE (task_id, version)
);

CREATE INDEX ix_task_outputs_agent_id ON task_outputs (agent_id);

CREATE INDEX ix_task_outputs_status ON task_outputs (status);

CREATE INDEX ix_task_outputs_task_id ON task_outputs (task_id);

CREATE UNIQUE INDEX uq_task_outputs_one_open ON task_outputs (task_id) WHERE status IN ('queued', 'running');

ALTER TABLE agent_tasks ADD COLUMN work_task_id UUID;

CREATE INDEX ix_agent_tasks_work_task_id ON agent_tasks (work_task_id);

ALTER TABLE agent_tasks ADD CONSTRAINT fk_agent_tasks_work_task_id_tasks FOREIGN KEY(work_task_id) REFERENCES tasks (id) ON DELETE SET NULL;

ALTER TABLE tasks ADD COLUMN assignee_agent_id UUID;

CREATE INDEX ix_tasks_assignee_agent_id ON tasks (assignee_agent_id);

ALTER TABLE tasks ADD CONSTRAINT fk_tasks_assignee_agent_id_agents FOREIGN KEY(assignee_agent_id) REFERENCES agents (id) ON DELETE SET NULL;

ALTER TABLE agent_tasks DROP CONSTRAINT ck_agent_tasks_kind_valid;

ALTER TABLE agent_tasks ADD CONSTRAINT ck_agent_tasks_kind_valid CHECK (kind IN ('daily_brief', 'weekly_report', 'question', 'project_review', 'project_plan', 'pipeline_review', 'lead_strategy', 'lead_research', 'site_audit', 'implementation_plan', 'work_task'));

CREATE TRIGGER trg_task_outputs_updated_at BEFORE UPDATE ON task_outputs FOR EACH ROW EXECUTE FUNCTION set_updated_at();

UPDATE alembic_version SET version_num='0027' WHERE alembic_version.version_num = '0026';

-- Running upgrade 0027 -> 0028

ALTER TABLE tasks ADD COLUMN milestone_id UUID;

CREATE INDEX ix_tasks_milestone_id ON tasks (milestone_id);

ALTER TABLE tasks ADD CONSTRAINT fk_tasks_milestone_id_project_milestones FOREIGN KEY(milestone_id) REFERENCES project_milestones (id) ON DELETE SET NULL;

UPDATE tasks t SET milestone_id = m.id FROM project_milestones m
        WHERE t.milestone_id IS NULL AND t.project_id = m.project_id AND t.description IS NOT NULL
          AND position(('Milestone: ' || m.title || ' · from ') in t.description) > 0;

UPDATE project_milestones m SET done = s.all_done, done_at = CASE WHEN s.all_done THEN coalesce(m.done_at, s.last_done, now()) END
        FROM (SELECT milestone_id, bool_and(status = 'done') AS all_done, max(completed_at) AS last_done
              FROM tasks WHERE milestone_id IS NOT NULL GROUP BY milestone_id) s
        WHERE m.id = s.milestone_id AND m.done <> s.all_done;

UPDATE alembic_version SET version_num='0028' WHERE alembic_version.version_num = '0027';

-- Running upgrade 0028 -> 0029

ALTER TABLE departments ADD COLUMN auto_assign BOOLEAN DEFAULT true NOT NULL;

ALTER TABLE departments ADD COLUMN auto_start BOOLEAN DEFAULT false NOT NULL;

UPDATE departments d SET head_agent_id = a.id
        FROM agents a, (VALUES ('executive', 'executive-assistant'), ('sales', 'sales-manager'),
                               ('operations', 'project-manager'), ('engineering', 'wordpress-developer')) AS v(dept, agent)
        WHERE d.key = v.dept AND a.key = v.agent AND a.department_id = d.id AND d.head_agent_id IS NULL;

UPDATE alembic_version SET version_num='0029' WHERE alembic_version.version_num = '0028';

-- Running upgrade 0029 -> 0030

CREATE TABLE task_stages (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    task_id UUID NOT NULL, 
    position INTEGER NOT NULL, 
    key VARCHAR(50) NOT NULL, 
    department_id UUID, 
    title VARCHAR(120) NOT NULL, 
    title_ar VARCHAR(120), 
    deliver TEXT, 
    agent_key VARCHAR(80), 
    agent_id UUID, 
    status VARCHAR(20) DEFAULT 'waiting' NOT NULL, 
    started_at TIMESTAMP WITH TIME ZONE, 
    finished_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_task_stages PRIMARY KEY (id), 
    CONSTRAINT ck_task_stages_active_has_start CHECK (status <> 'active' OR started_at IS NOT NULL), 
    CONSTRAINT ck_task_stages_status_valid CHECK (status IN ('waiting', 'active', 'done', 'skipped')), 
    CONSTRAINT ck_task_stages_finished_has_date CHECK (status NOT IN ('done', 'skipped') OR finished_at IS NOT NULL), 
    CONSTRAINT ck_task_stages_title_not_blank CHECK (length(trim(title)) > 0), 
    CONSTRAINT ck_task_stages_position_not_negative CHECK (position >= 0), 
    CONSTRAINT fk_task_stages_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE SET NULL, 
    CONSTRAINT fk_task_stages_department_id_departments FOREIGN KEY(department_id) REFERENCES departments (id) ON DELETE SET NULL, 
    CONSTRAINT fk_task_stages_task_id_tasks FOREIGN KEY(task_id) REFERENCES tasks (id) ON DELETE CASCADE, 
    CONSTRAINT uq_task_stages_task_position UNIQUE (task_id, position)
);

CREATE INDEX ix_task_stages_department_id ON task_stages (department_id);

CREATE INDEX ix_task_stages_task_id ON task_stages (task_id);

CREATE UNIQUE INDEX uq_task_stages_one_active ON task_stages (task_id) WHERE status = 'active';

ALTER TABLE task_outputs ADD COLUMN stage_id UUID;

CREATE INDEX ix_task_outputs_stage_id ON task_outputs (stage_id);

ALTER TABLE task_outputs ADD CONSTRAINT fk_task_outputs_stage_id_task_stages FOREIGN KEY(stage_id) REFERENCES task_stages (id) ON DELETE SET NULL;

ALTER TABLE tasks ADD COLUMN stage_template VARCHAR(50);

CREATE TRIGGER trg_task_stages_updated_at BEFORE UPDATE ON task_stages FOR EACH ROW EXECUTE FUNCTION set_updated_at();

UPDATE alembic_version SET version_num='0030' WHERE alembic_version.version_num = '0029';

-- Running upgrade 0030 -> 0031

CREATE SEQUENCE lead_campaign_number_seq START 1;

CREATE TABLE lead_campaigns (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    number INTEGER DEFAULT nextval('lead_campaign_number_seq') NOT NULL, 
    name VARCHAR(120) NOT NULL, 
    country VARCHAR(2) NOT NULL, 
    city VARCHAR(60) NOT NULL, 
    min_lon NUMERIC(9, 5) NOT NULL, 
    min_lat NUMERIC(9, 5) NOT NULL, 
    max_lon NUMERIC(9, 5) NOT NULL, 
    max_lat NUMERIC(9, 5) NOT NULL, 
    industries JSONB DEFAULT '[]'::jsonb NOT NULL, 
    goal VARCHAR(20) DEFAULT 'no_website' NOT NULL, 
    analyze_websites BOOLEAN DEFAULT true NOT NULL, 
    require_contact BOOLEAN DEFAULT true NOT NULL, 
    min_confidence NUMERIC(3, 2) DEFAULT 0.6 NOT NULL, 
    per_run_limit INTEGER DEFAULT 50 NOT NULL, 
    total_limit INTEGER DEFAULT 300 NOT NULL, 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    imported_count INTEGER DEFAULT 0 NOT NULL, 
    job VARCHAR(20) DEFAULT 'idle' NOT NULL, 
    job_error VARCHAR(500), 
    job_started_at TIMESTAMP WITH TIME ZONE, 
    release VARCHAR(40), 
    scan JSONB, 
    scanned_at TIMESTAMP WITH TIME ZONE, 
    preview JSONB, 
    previewed_at TIMESTAMP WITH TIME ZONE, 
    last_import JSONB, 
    last_import_at TIMESTAMP WITH TIME ZONE, 
    created_by_user_id UUID, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_lead_campaigns PRIMARY KEY (id), 
    CONSTRAINT ck_lead_campaigns_country_valid CHECK (country IN ('EG', 'SA')), 
    CONSTRAINT ck_lead_campaigns_failure_has_error CHECK (job <> 'failed' OR job_error IS NOT NULL), 
    CONSTRAINT ck_lead_campaigns_job_valid CHECK (job IN ('idle', 'scanning', 'previewing', 'importing', 'failed')), 
    CONSTRAINT ck_lead_campaigns_goal_valid CHECK (goal IN ('no_website', 'improve_website', 'partners')), 
    CONSTRAINT ck_lead_campaigns_name_not_blank CHECK (length(trim(name)) > 0), 
    CONSTRAINT ck_lead_campaigns_confidence_range CHECK (min_confidence >= 0 AND min_confidence <= 1), 
    CONSTRAINT ck_lead_campaigns_area_valid CHECK (min_lon < max_lon AND min_lat < max_lat), 
    CONSTRAINT ck_lead_campaigns_per_run_limit_range CHECK (per_run_limit BETWEEN 1 AND 200), 
    CONSTRAINT ck_lead_campaigns_total_limit_range CHECK (total_limit BETWEEN 1 AND 2000), 
    CONSTRAINT fk_lead_campaigns_created_by_user_id_users FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT uq_lead_campaigns_number UNIQUE (number)
);

ALTER TABLE leads ADD COLUMN campaign_id UUID;

ALTER TABLE leads ADD COLUMN external_ref VARCHAR(120);

CREATE INDEX ix_leads_campaign_id ON leads (campaign_id);

CREATE UNIQUE INDEX uq_leads_external_ref ON leads (external_ref) WHERE external_ref IS NOT NULL;

ALTER TABLE leads ADD CONSTRAINT fk_leads_campaign_id_lead_campaigns FOREIGN KEY(campaign_id) REFERENCES lead_campaigns (id) ON DELETE SET NULL;

CREATE TRIGGER trg_lead_campaigns_updated_at BEFORE UPDATE ON lead_campaigns FOR EACH ROW EXECUTE FUNCTION set_updated_at();

ALTER TABLE clients DROP CONSTRAINT ck_clients_source_valid;

ALTER TABLE clients ADD CONSTRAINT ck_clients_source_valid CHECK (source IN ('referral', 'website', 'social_media', 'freelance_platform', 'outreach', 'event', 'public_data', 'other'));

ALTER TABLE leads DROP CONSTRAINT ck_leads_source_valid;

ALTER TABLE leads ADD CONSTRAINT ck_leads_source_valid CHECK (source IN ('referral', 'website', 'social_media', 'freelance_platform', 'outreach', 'event', 'public_data', 'other'));

UPDATE alembic_version SET version_num='0031' WHERE alembic_version.version_num = '0030';

-- Running upgrade 0031 -> 0032

CREATE SEQUENCE outbound_message_number_seq START 1;

CREATE TABLE outbound_messages (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    number INTEGER DEFAULT nextval('outbound_message_number_seq') NOT NULL, 
    kind VARCHAR(20) NOT NULL, 
    status VARCHAR(20) DEFAULT 'queued' NOT NULL, 
    agent_id UUID, 
    lead_id UUID, 
    client_id UUID, 
    invoice_id UUID, 
    project_id UUID, 
    to_email VARCHAR(254) NOT NULL, 
    to_name VARCHAR(200), 
    language VARCHAR(2) DEFAULT 'ar' NOT NULL, 
    instructions TEXT, 
    subject VARCHAR(200), 
    body TEXT, 
    notes JSONB, 
    agent_task_id UUID, 
    approval_id UUID, 
    auto BOOLEAN DEFAULT false NOT NULL, 
    email_message_id UUID, 
    unsubscribe_token VARCHAR(64), 
    requested_by_user_id UUID, 
    decided_by_user_id UUID, 
    drafted_at TIMESTAMP WITH TIME ZONE, 
    sent_at TIMESTAMP WITH TIME ZONE, 
    error_code VARCHAR(50), 
    error_message VARCHAR(500), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_outbound_messages PRIMARY KEY (id), 
    CONSTRAINT ck_outbound_messages_kind_valid CHECK (kind IN ('outreach', 'follow_up', 'support_reply', 'payment_reminder', 'delivery')), 
    CONSTRAINT ck_outbound_messages_language_valid CHECK (language IN ('ar', 'en')), 
    CONSTRAINT ck_outbound_messages_to_has_at CHECK (position('@' in to_email) > 1), 
    CONSTRAINT ck_outbound_messages_sent_has_date CHECK (status <> 'sent' OR sent_at IS NOT NULL), 
    CONSTRAINT ck_outbound_messages_status_valid CHECK (status IN ('queued', 'drafting', 'draft_failed', 'pending_approval', 'sent', 'send_failed', 'rejected', 'cancelled', 'expired')), 
    CONSTRAINT ck_outbound_messages_failure_has_code CHECK (status NOT IN ('draft_failed', 'send_failed') OR error_code IS NOT NULL), 
    CONSTRAINT ck_outbound_messages_one_recipient_record CHECK (num_nonnulls(lead_id, client_id, invoice_id, project_id) = 1), 
    CONSTRAINT fk_outbound_messages_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE SET NULL, 
    CONSTRAINT fk_outbound_messages_agent_task_id_agent_tasks FOREIGN KEY(agent_task_id) REFERENCES agent_tasks (id) ON DELETE SET NULL, 
    CONSTRAINT fk_outbound_messages_approval_id_approval_requests FOREIGN KEY(approval_id) REFERENCES approval_requests (id) ON DELETE SET NULL, 
    CONSTRAINT fk_outbound_messages_client_id_clients FOREIGN KEY(client_id) REFERENCES clients (id) ON DELETE CASCADE, 
    CONSTRAINT fk_outbound_messages_decided_by_user_id_users FOREIGN KEY(decided_by_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_outbound_messages_email_message_id_email_messages FOREIGN KEY(email_message_id) REFERENCES email_messages (id) ON DELETE SET NULL, 
    CONSTRAINT fk_outbound_messages_invoice_id_invoices FOREIGN KEY(invoice_id) REFERENCES invoices (id) ON DELETE CASCADE, 
    CONSTRAINT fk_outbound_messages_lead_id_leads FOREIGN KEY(lead_id) REFERENCES leads (id) ON DELETE CASCADE, 
    CONSTRAINT fk_outbound_messages_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE, 
    CONSTRAINT fk_outbound_messages_requested_by_user_id_users FOREIGN KEY(requested_by_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT uq_outbound_messages_number UNIQUE (number), 
    CONSTRAINT uq_outbound_messages_unsubscribe_token UNIQUE (unsubscribe_token)
);

CREATE INDEX ix_outbound_messages_agent_id ON outbound_messages (agent_id);

CREATE INDEX ix_outbound_messages_agent_sent ON outbound_messages (agent_id, sent_at);

CREATE INDEX ix_outbound_messages_approval_id ON outbound_messages (approval_id);

CREATE INDEX ix_outbound_messages_client_id ON outbound_messages (client_id);

CREATE INDEX ix_outbound_messages_invoice_id ON outbound_messages (invoice_id);

CREATE INDEX ix_outbound_messages_lead_id ON outbound_messages (lead_id);

CREATE INDEX ix_outbound_messages_project_id ON outbound_messages (project_id);

CREATE INDEX ix_outbound_messages_status ON outbound_messages (status);

ALTER TABLE agents ADD COLUMN messaging JSONB;

CREATE TRIGGER trg_outbound_messages_updated_at BEFORE UPDATE ON outbound_messages FOR EACH ROW EXECUTE FUNCTION set_updated_at();

ALTER TABLE agent_tasks DROP CONSTRAINT ck_agent_tasks_kind_valid;

ALTER TABLE agent_tasks ADD CONSTRAINT ck_agent_tasks_kind_valid CHECK (kind IN ('daily_brief', 'weekly_report', 'question', 'project_review', 'project_plan', 'pipeline_review', 'lead_strategy', 'lead_research', 'site_audit', 'implementation_plan', 'work_task', 'message'));

ALTER TABLE email_messages DROP CONSTRAINT ck_email_messages_kind_valid;

ALTER TABLE email_messages ADD CONSTRAINT ck_email_messages_kind_valid CHECK (kind IN ('test', 'notification', 'quotation', 'invoice', 'message'));

ALTER TABLE approval_requests DROP CONSTRAINT ck_approval_requests_related_type_valid;

ALTER TABLE approval_requests ADD CONSTRAINT ck_approval_requests_related_type_valid CHECK (related_type IS NULL OR related_type IN ('lead', 'client', 'project', 'task', 'message'));

UPDATE alembic_version SET version_num='0032' WHERE alembic_version.version_num = '0031';

-- Running upgrade 0032 -> 0033

ALTER TABLE outbound_messages ADD COLUMN channel VARCHAR(10) DEFAULT 'email' NOT NULL;

ALTER TABLE outbound_messages ADD COLUMN to_phone VARCHAR(20);

ALTER TABLE outbound_messages ALTER COLUMN to_email DROP NOT NULL;

ALTER TABLE outbound_messages DROP CONSTRAINT ck_outbound_messages_to_has_at;

ALTER TABLE outbound_messages ADD CONSTRAINT ck_outbound_messages_channel_valid CHECK (channel IN ('email', 'whatsapp'));

ALTER TABLE outbound_messages ADD CONSTRAINT ck_outbound_messages_has_address CHECK ((channel = 'email' AND position('@' in coalesce(to_email, '')) > 1) OR (channel = 'whatsapp' AND to_phone IS NOT NULL));

ALTER TABLE outbound_messages ADD CONSTRAINT ck_outbound_messages_ready_is_whatsapp CHECK (status <> 'ready' OR channel = 'whatsapp');

ALTER TABLE outbound_messages DROP CONSTRAINT ck_outbound_messages_status_valid;

ALTER TABLE outbound_messages ADD CONSTRAINT ck_outbound_messages_status_valid CHECK (status IN ('queued', 'drafting', 'draft_failed', 'pending_approval', 'ready', 'sent', 'send_failed', 'rejected', 'cancelled', 'expired'));

UPDATE alembic_version SET version_num='0033' WHERE alembic_version.version_num = '0032';

-- Running upgrade 0033 -> 0034

CREATE TABLE inbound_emails (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    kind VARCHAR(20) NOT NULL, 
    imap_uidvalidity BIGINT NOT NULL, 
    imap_uid BIGINT NOT NULL, 
    message_id VARCHAR(255), 
    from_email VARCHAR(254) NOT NULL, 
    from_name VARCHAR(200), 
    subject VARCHAR(300), 
    body_text TEXT, 
    received_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    outbound_message_id UUID, 
    lead_id UUID, 
    client_id UUID, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_inbound_emails PRIMARY KEY (id), 
    CONSTRAINT ck_inbound_emails_kind_valid CHECK (kind IN ('reply', 'unsubscribe', 'auto_reply', 'bounce')), 
    CONSTRAINT fk_inbound_emails_client_id_clients FOREIGN KEY(client_id) REFERENCES clients (id) ON DELETE CASCADE, 
    CONSTRAINT fk_inbound_emails_lead_id_leads FOREIGN KEY(lead_id) REFERENCES leads (id) ON DELETE CASCADE, 
    CONSTRAINT fk_inbound_emails_outbound_message_id_outbound_messages FOREIGN KEY(outbound_message_id) REFERENCES outbound_messages (id) ON DELETE SET NULL, 
    CONSTRAINT imap_uid_unique UNIQUE (imap_uidvalidity, imap_uid)
);

CREATE INDEX ix_inbound_emails_client_id ON inbound_emails (client_id);

CREATE INDEX ix_inbound_emails_lead_id ON inbound_emails (lead_id);

CREATE INDEX ix_inbound_emails_message_id ON inbound_emails (message_id);

CREATE INDEX ix_inbound_emails_outbound_message_id ON inbound_emails (outbound_message_id);

CREATE INDEX ix_inbound_emails_received ON inbound_emails (received_at);

ALTER TABLE outbound_messages ADD COLUMN email_ref VARCHAR(255);

CREATE INDEX ix_outbound_messages_email_ref ON outbound_messages (email_ref);

ALTER TABLE system_controls ADD COLUMN inbox_uidvalidity BIGINT;

ALTER TABLE system_controls ADD COLUMN inbox_last_uid BIGINT;

ALTER TABLE system_controls ADD COLUMN inbox_checked_at TIMESTAMP WITH TIME ZONE;

ALTER TABLE system_controls ADD COLUMN inbox_error VARCHAR(300);

CREATE TRIGGER trg_inbound_emails_updated_at BEFORE UPDATE ON inbound_emails FOR EACH ROW EXECUTE FUNCTION set_updated_at();

UPDATE alembic_version SET version_num='0034' WHERE alembic_version.version_num = '0033';

-- Running upgrade 0034 -> 0035

ALTER TABLE outbound_messages ADD COLUMN scheduled BOOLEAN DEFAULT false NOT NULL;

UPDATE alembic_version SET version_num='0035' WHERE alembic_version.version_num = '0034';

COMMIT;

