-- CountWellOne: every table, column, index and rule the app uses (PostgreSQL), version 2026-12-21w.
--
-- Safe on a database that already has data, and safe to run again:
--   * a missing table is created, a missing column is added (rows already there get its default, or stay empty);
--   * a text column shorter than the app needs is made longer, a whole number column too small is made bigger;
--   * missing indexes, unique rules and links between tables are added; one your data does not allow yet is
--     skipped with a NOTICE (nothing fails, nothing is changed in your rows);
--   * nothing is ever dropped, deleted, shortened or overwritten.
-- 83 tables, 897 columns. Back up the database first all the same.
--
-- Run it with:  python create_tables.py      (uses DATABASE_URL from .env, like the app)
--          or:  psql "$DATABASE_URL" -f create_tables.sql

BEGIN;

-- "Does this table already have a rule of this kind on exactly these columns?" (p primary, u unique, f link)
CREATE OR REPLACE FUNCTION pg_temp.cw_has(tbl text, kind "char", cols text[]) RETURNS boolean
LANGUAGE sql STABLE AS $$
    SELECT EXISTS (
        SELECT 1 FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid
        WHERE t.relname = tbl AND t.relnamespace = current_schema()::regnamespace AND c.contype = kind
          AND (SELECT array_agg(a.attname::text ORDER BY a.attname) FROM pg_attribute a
               WHERE a.attrelid = t.oid AND a.attnum = ANY (c.conkey))
              = (SELECT array_agg(x ORDER BY x) FROM unnest(cols) AS x))
$$;

-- =====================================================================  1. Tables (only those missing)

CREATE TABLE IF NOT EXISTS announcements (
	id SERIAL NOT NULL, 
	kind VARCHAR(12) NOT NULL, 
	title VARCHAR(100) NOT NULL, 
	body VARCHAR(600) NOT NULL, 
	title_fr VARCHAR(100), 
	body_fr VARCHAR(600), 
	starts_on DATE NOT NULL, 
	ends_on DATE, 
	stopped_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS blog_posts (
	id SERIAL NOT NULL, 
	slug VARCHAR(80) NOT NULL, 
	title VARCHAR(160) NOT NULL, 
	summary VARCHAR(300) NOT NULL, 
	body TEXT NOT NULL, 
	category VARCHAR(40) NOT NULL, 
	author_name VARCHAR(80) NOT NULL, 
	author_role VARCHAR(80), 
	business_name VARCHAR(120), 
	title_fr VARCHAR(160), 
	summary_fr VARCHAR(300), 
	body_fr TEXT, 
	notified_on DATE, 
	cover BYTEA, 
	cover_version INTEGER, 
	published_on DATE, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS businesses (
	id SERIAL NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	username VARCHAR(30) NOT NULL, 
	currency VARCHAR(3) NOT NULL, 
	currency_confirmed_at TIMESTAMP WITH TIME ZONE, 
	price_transport_pct FLOAT, 
	price_keep_pct FLOAT, 
	is_active BOOLEAN NOT NULL, 
	last_sale_number INTEGER, 
	monthly_fee BIGINT, 
	contact_phone VARCHAR(40), 
	contact_email VARCHAR(255), 
	contact_address VARCHAR(255), 
	tax_id VARCHAR(40), 
	country VARCHAR(2), 
	vat_registered BOOLEAN, 
	tax_added BOOLEAN, 
	receipt_footer VARCHAR(200), 
	timezone VARCHAR(64), 
	chat_mine VARCHAR(7), 
	chat_theirs VARCHAR(16), 
	chat_bg VARCHAR(16), 
	chat_photo BYTEA, 
	chat_photo_version INTEGER, 
	clock_in_required BOOLEAN, 
	manufacturing BOOLEAN, 
	credit_share INTEGER, 
	credit_most BIGINT, 
	on_site BOOLEAN, 
	bar_color VARCHAR(7), 
	color_primary VARCHAR(7), 
	color_second VARCHAR(7), 
	color_third VARCHAR(7), 
	share_text VARCHAR(200), 
	logo BYTEA, 
	logo_version INTEGER, 
	off_reason VARCHAR(20), 
	desktop_seats INTEGER, 
	offline_enabled BOOLEAN, 
	parent_id INTEGER, 
	branch_name VARCHAR(40), 
	branch_slug VARCHAR(20), 
	branch_limit INTEGER, 
	changed_ms BIGINT, 
	ai_terms_at TIMESTAMP WITHOUT TIME ZONE, 
	ai_terms_by VARCHAR(120), 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(parent_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS fx_rates (
	code VARCHAR(3) NOT NULL, 
	per_cad FLOAT NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (code)
);

CREATE TABLE IF NOT EXISTS insight_texts (
	id SERIAL NOT NULL, 
	owner VARCHAR(30) NOT NULL, 
	lang VARCHAR(5) NOT NULL, 
	signature VARCHAR(32) NOT NULL, 
	words TEXT NOT NULL, 
	made_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_insight_texts_owner_lang UNIQUE (owner, lang)
);

CREATE TABLE IF NOT EXISTS login_codes (
	id SERIAL NOT NULL, 
	token VARCHAR(64) NOT NULL, 
	kind VARCHAR(10) NOT NULL, 
	account_id INTEGER NOT NULL, 
	code_hash VARCHAR(64) NOT NULL, 
	next_url VARCHAR(500), 
	tries INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	sent_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	used_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS news_subscribers (
	id SERIAL NOT NULL, 
	email VARCHAR(255) NOT NULL, 
	lang VARCHAR(5) NOT NULL, 
	token VARCHAR(40) NOT NULL, 
	unsubscribed_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS personal_users (
	id SERIAL NOT NULL, 
	idle_out FLOAT, 
	name VARCHAR(120) NOT NULL, 
	email VARCHAR(255) NOT NULL, 
	password VARCHAR(255) NOT NULL, 
	username VARCHAR(40) NOT NULL, 
	timezone VARCHAR(64), 
	timezone_chosen VARCHAR(64), 
	heir_email VARCHAR(255), 
	heir_dial VARCHAR(6), 
	heir_phone VARCHAR(15), 
	last_active TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	inactivity_warned_at TIMESTAMP WITHOUT TIME ZONE, 
	heir_notified_at TIMESTAMP WITHOUT TIME ZONE, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	subscription_off BOOLEAN, 
	off_reason VARCHAR(20), 
	monthly_fee BIGINT, 
	ai_terms_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS platform_admins (
	id SERIAL NOT NULL, 
	email VARCHAR(255) NOT NULL, 
	full_name VARCHAR(120) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	failed_logins INTEGER NOT NULL, 
	locked_until TIMESTAMP WITH TIME ZONE, 
	idle_out FLOAT, 
	last_login_at TIMESTAMP WITH TIME ZONE, 
	photo BYTEA, 
	photo_version INTEGER, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS platform_notifications (
	id SERIAL NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	key VARCHAR(80) NOT NULL, 
	title VARCHAR(160) NOT NULL, 
	body VARCHAR(400), 
	link VARCHAR(200), 
	read_at TIMESTAMP WITH TIME ZONE, 
	deleted_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (key)
);

CREATE TABLE IF NOT EXISTS platform_settings (
	key VARCHAR(60) NOT NULL, 
	value TEXT NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE, 
	updated_by VARCHAR(255), 
	PRIMARY KEY (key)
);

CREATE TABLE IF NOT EXISTS rate_hits (
	key VARCHAR(80) NOT NULL, 
	slot INTEGER NOT NULL, 
	count INTEGER NOT NULL, 
	PRIMARY KEY (key, slot)
);

CREATE TABLE IF NOT EXISTS schema_marks (
	name VARCHAR(80) NOT NULL, 
	done_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (name)
);

CREATE TABLE IF NOT EXISTS submit_once (
	key VARCHAR(96) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (key)
);

CREATE TABLE IF NOT EXISTS business_feature_payments (
	id SERIAL NOT NULL, 
	business_id INTEGER NOT NULL, 
	feature VARCHAR(20) NOT NULL, 
	starts_on DATE NOT NULL, 
	ends_on DATE NOT NULL, 
	months INTEGER NOT NULL, 
	renew_day INTEGER NOT NULL, 
	amount BIGINT NOT NULL, 
	free BOOLEAN NOT NULL, 
	paid_on DATE, 
	method VARCHAR(40), 
	note VARCHAR(255), 
	recorded_by_name VARCHAR(255), 
	currency VARCHAR(3), 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS locations (
	id SERIAL NOT NULL, 
	name VARCHAR(60) NOT NULL, 
	is_bulk BOOLEAN NOT NULL, 
	business_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_locations_business_name UNIQUE (business_id, name), 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS partners (
	id SERIAL NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	kind VARCHAR(30) NOT NULL, 
	phone VARCHAR(40), 
	email VARCHAR(120), 
	address VARCHAR(200), 
	note VARCHAR(200), 
	business_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS personal_accounts (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	type VARCHAR(20) NOT NULL, 
	currency VARCHAR(3) NOT NULL, 
	opening BIGINT NOT NULL, 
	last_four VARCHAR(12) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES personal_users (id)
);

CREATE TABLE IF NOT EXISTS personal_feature_payments (
	id SERIAL NOT NULL, 
	personal_user_id INTEGER NOT NULL, 
	feature VARCHAR(20) NOT NULL, 
	starts_on DATE NOT NULL, 
	ends_on DATE NOT NULL, 
	months INTEGER NOT NULL, 
	renew_day INTEGER NOT NULL, 
	amount BIGINT NOT NULL, 
	free BOOLEAN NOT NULL, 
	paid_on DATE, 
	method VARCHAR(40), 
	note VARCHAR(255), 
	recorded_by_name VARCHAR(255), 
	currency VARCHAR(3), 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(personal_user_id) REFERENCES personal_users (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS personal_goals (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	amount BIGINT NOT NULL, 
	created_on DATE NOT NULL, 
	completed_on DATE, 
	cash_only BOOLEAN DEFAULT false NOT NULL, 
	target_date DATE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES personal_users (id)
);

CREATE TABLE IF NOT EXISTS personal_journal_entries (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	title VARCHAR(200) NOT NULL, 
	body TEXT NOT NULL, 
	mood VARCHAR(32) NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES personal_users (id)
);

CREATE TABLE IF NOT EXISTS personal_loans (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	person VARCHAR(120) NOT NULL, 
	direction VARCHAR(20) NOT NULL, 
	currency VARCHAR(3) NOT NULL, 
	principal BIGINT NOT NULL, 
	rate FLOAT, 
	start_date DATE NOT NULL, 
	due_date DATE NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	paid BIGINT, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES personal_users (id)
);

CREATE TABLE IF NOT EXISTS personal_notifications (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	kind VARCHAR(32) NOT NULL, 
	level VARCHAR(10) NOT NULL, 
	title VARCHAR(160) NOT NULL, 
	body VARCHAR(400) NOT NULL, 
	endpoint VARCHAR(60), 
	dedupe_key VARCHAR(120), 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	read_at TIMESTAMP WITHOUT TIME ZONE, 
	dismissed_at TIMESTAMP WITHOUT TIME ZONE, 
	emailed_at TIMESTAMP WITHOUT TIME ZONE, 
	business_id INTEGER, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_personal_notifications_user_key UNIQUE (user_id, dedupe_key), 
	FOREIGN KEY(user_id) REFERENCES personal_users (id)
);

CREATE TABLE IF NOT EXISTS personal_password_resets (
	id SERIAL NOT NULL, 
	email VARCHAR(255) NOT NULL, 
	user_id INTEGER, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	pw_tail VARCHAR(12) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES personal_users (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS personal_profile_photos (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	mime VARCHAR(20) NOT NULL, 
	data BYTEA NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES personal_users (id)
);

CREATE TABLE IF NOT EXISTS personal_properties (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	currency VARCHAR(3) NOT NULL, 
	purchase_value BIGINT NOT NULL, 
	current_value BIGINT NOT NULL, 
	location VARCHAR(160) NOT NULL, 
	acquired_on DATE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES personal_users (id)
);

CREATE TABLE IF NOT EXISTS personal_settings (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	base_currency VARCHAR(3) NOT NULL, 
	flag_mean_factor FLOAT DEFAULT '3.0' NOT NULL, 
	flag_month_share FLOAT DEFAULT '0.5' NOT NULL, 
	flag_pace_share FLOAT DEFAULT '0.5' NOT NULL, 
	flag_gap_share FLOAT DEFAULT '0.02' NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES personal_users (id)
);

CREATE TABLE IF NOT EXISTS personal_subscription_payments (
	id SERIAL NOT NULL, 
	personal_user_id INTEGER, 
	person_name VARCHAR(120), 
	person_email VARCHAR(255), 
	start_month VARCHAR(7) NOT NULL, 
	months INTEGER NOT NULL, 
	amount BIGINT NOT NULL, 
	paid_on DATE NOT NULL, 
	method VARCHAR(30) NOT NULL, 
	note VARCHAR(200), 
	recorded_by_id INTEGER, 
	recorded_by_name VARCHAR(255), 
	currency VARCHAR(3), 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(personal_user_id) REFERENCES personal_users (id) ON DELETE SET NULL, 
	FOREIGN KEY(recorded_by_id) REFERENCES platform_admins (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS personal_trackers (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	code VARCHAR(12) NOT NULL, 
	title VARCHAR(80) NOT NULL, 
	currency VARCHAR(3) NOT NULL, 
	data JSON NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES personal_users (id)
);

CREATE TABLE IF NOT EXISTS product_types (
	id SERIAL NOT NULL, 
	name VARCHAR(60) NOT NULL, 
	tax_exempt BOOLEAN NOT NULL, 
	note VARCHAR(160), 
	position INTEGER NOT NULL, 
	business_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (business_id, name), 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS quotes (
	id SERIAL NOT NULL, 
	text VARCHAR(400) NOT NULL, 
	author VARCHAR(120), 
	business_id INTEGER, 
	personal_user_id INTEGER, 
	created_by_name VARCHAR(160), 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE, 
	FOREIGN KEY(personal_user_id) REFERENCES personal_users (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS rental_items (
	id SERIAL NOT NULL, 
	kind VARCHAR(10), 
	name VARCHAR(120) NOT NULL, 
	quantity INTEGER NOT NULL, 
	rate BIGINT NOT NULL, 
	rate_unit VARCHAR(8) NOT NULL, 
	cost BIGINT NOT NULL, 
	acquired_on DATE NOT NULL, 
	note VARCHAR(200), 
	is_active BOOLEAN NOT NULL, 
	breakeven_on DATE, 
	useful_months INTEGER, 
	business_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_rental_item_name UNIQUE (business_id, name), 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS subscription_payments (
	id SERIAL NOT NULL, 
	business_id INTEGER NOT NULL, 
	start_month VARCHAR(7) NOT NULL, 
	months INTEGER NOT NULL, 
	amount BIGINT NOT NULL, 
	paid_on DATE NOT NULL, 
	method VARCHAR(30) NOT NULL, 
	note VARCHAR(200), 
	recorded_by_id INTEGER, 
	recorded_by_name VARCHAR(255), 
	currency VARCHAR(3), 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE, 
	FOREIGN KEY(recorded_by_id) REFERENCES platform_admins (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS surveys (
	id SERIAL NOT NULL, 
	title VARCHAR(120) NOT NULL, 
	intro VARCHAR(600), 
	token VARCHAR(16) NOT NULL, 
	is_open BOOLEAN NOT NULL, 
	draft BOOLEAN NOT NULL, 
	questions JSON NOT NULL, 
	created_by_name VARCHAR(160), 
	business_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS tax_rates (
	id SERIAL NOT NULL, 
	code VARCHAR(4) NOT NULL, 
	name VARCHAR(40) NOT NULL, 
	rate_bp INTEGER, 
	is_default BOOLEAN NOT NULL, 
	position INTEGER NOT NULL, 
	business_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS trackers (
	id SERIAL NOT NULL, 
	code VARCHAR(12) NOT NULL, 
	title VARCHAR(80) NOT NULL, 
	data JSON NOT NULL, 
	created_by_name VARCHAR(160), 
	business_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS txn_counters (
	id SERIAL NOT NULL, 
	prefix VARCHAR(5) NOT NULL, 
	last INTEGER NOT NULL, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_txn_counters_business_prefix UNIQUE (business_id, prefix), 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS users (
	id SERIAL NOT NULL, 
	username VARCHAR(64) NOT NULL, 
	full_name VARCHAR(120) NOT NULL, 
	email VARCHAR(255), 
	phone VARCHAR(40), 
	password_hash VARCHAR(255) NOT NULL, 
	role VARCHAR(20) NOT NULL, 
	must_change_password BOOLEAN NOT NULL, 
	is_active_account BOOLEAN NOT NULL, 
	failed_logins INTEGER NOT NULL, 
	locked_until TIMESTAMP WITH TIME ZONE, 
	last_login_at TIMESTAMP WITH TIME ZONE, 
	last_seen_at TIMESTAMP WITH TIME ZONE, 
	idle_out FLOAT, 
	last_device VARCHAR(10), 
	photo BYTEA, 
	photo_version INTEGER, 
	can_work_offline BOOLEAN, 
	person_id INTEGER, 
	session_key VARCHAR(32), 
	business_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_users_business_username UNIQUE (business_id, username), 
	FOREIGN KEY(person_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS weekly_reports (
	id SERIAL NOT NULL, 
	code VARCHAR(16) NOT NULL, 
	week_start DATE NOT NULL, 
	week_end DATE NOT NULL, 
	data TEXT NOT NULL, 
	made_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	reviewed_at TIMESTAMP WITH TIME ZONE, 
	reviewed_by_name VARCHAR(160), 
	shared_with TEXT, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_weekly_reports_business_week UNIQUE (business_id, week_end), 
	UNIQUE (code), 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS work_report_forms (
	id SERIAL NOT NULL, 
	code VARCHAR(16) NOT NULL, 
	title VARCHAR(120) NOT NULL, 
	frequency VARCHAR(10) NOT NULL, 
	days JSON NOT NULL, 
	questions JSON NOT NULL, 
	everyone BOOLEAN NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	draft VARCHAR(10), 
	created_by_name VARCHAR(160), 
	business_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS api_tokens (
	id SERIAL NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	user_id INTEGER NOT NULL, 
	business_id INTEGER NOT NULL, 
	device VARCHAR(80) NOT NULL, 
	password_mark VARCHAR(16) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	last_used_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	revoked_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS attendance (
	id SERIAL NOT NULL, 
	user_id INTEGER, 
	user_name VARCHAR(120) NOT NULL, 
	day DATE NOT NULL, 
	clock_in TIMESTAMP WITH TIME ZONE NOT NULL, 
	clock_out TIMESTAMP WITH TIME ZONE, 
	clock_out_by VARCHAR(120), 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS audit_logs (
	id SERIAL NOT NULL, 
	user_id INTEGER, 
	action VARCHAR(64) NOT NULL, 
	details TEXT, 
	ip_address VARCHAR(45), 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS business_audits (
	id SERIAL NOT NULL, 
	title VARCHAR(120) NOT NULL, 
	note VARCHAR(600), 
	token VARCHAR(16) NOT NULL, 
	status VARCHAR(10) NOT NULL, 
	blind BOOLEAN NOT NULL, 
	sections JSON NOT NULL, 
	expected JSON NOT NULL, 
	answers JSON NOT NULL, 
	created_by_name VARCHAR(160), 
	assigned_id INTEGER, 
	assigned_name VARCHAR(120), 
	auditor_id INTEGER, 
	started_at TIMESTAMP WITH TIME ZONE, 
	saved_at TIMESTAMP WITH TIME ZONE, 
	submitted_at TIMESTAMP WITH TIME ZONE, 
	auditor_name VARCHAR(120), 
	auditor_detail VARCHAR(160), 
	signature BYTEA, 
	applied_at TIMESTAMP WITH TIME ZONE, 
	applied_by_name VARCHAR(160), 
	reviewed_at TIMESTAMP WITH TIME ZONE, 
	reviewed_by_name VARCHAR(160), 
	business_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(assigned_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(auditor_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS business_goals (
	id SERIAL NOT NULL, 
	amount BIGINT NOT NULL, 
	target_date DATE NOT NULL, 
	started_on DATE NOT NULL, 
	completed_on DATE, 
	created_by_id INTEGER, 
	business_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(created_by_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS business_offline_sessions (
	id SERIAL NOT NULL, 
	code VARCHAR(24) NOT NULL, 
	business_id INTEGER NOT NULL, 
	user_id INTEGER, 
	user_name VARCHAR(120) NOT NULL, 
	status VARCHAR(10) NOT NULL, 
	started_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	ended_at TIMESTAMP WITH TIME ZONE, 
	ended_by_name VARCHAR(120), 
	sent INTEGER, 
	PRIMARY KEY (id), 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE, 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS download_codes (
	id SERIAL NOT NULL, 
	code_hash VARCHAR(64) NOT NULL, 
	last4 VARCHAR(4) NOT NULL, 
	label VARCHAR(120) NOT NULL, 
	business_id INTEGER, 
	user_id INTEGER, 
	shared_at TIMESTAMP WITH TIME ZONE, 
	shared_by VARCHAR(120), 
	max_uses INTEGER, 
	uses INTEGER NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE, 
	revoked_at TIMESTAMP WITH TIME ZONE, 
	last_used_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	created_by VARCHAR(120), 
	PRIMARY KEY (id), 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE SET NULL, 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS employees (
	id SERIAL NOT NULL, 
	user_id INTEGER, 
	first_name VARCHAR(60) NOT NULL, 
	last_name VARCHAR(60) NOT NULL, 
	email VARCHAR(255), 
	phone VARCHAR(40), 
	job_title VARCHAR(80) NOT NULL, 
	start_date DATE, 
	salary BIGINT NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	manager_id INTEGER, 
	business_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (user_id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(manager_id) REFERENCES employees (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS finance_settings (
	id SERIAL NOT NULL, 
	cash_on_hand BIGINT NOT NULL, 
	debts BIGINT NOT NULL, 
	cash_set_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	reserve_months INTEGER NOT NULL, 
	target_months INTEGER NOT NULL, 
	updated_by_id INTEGER, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_finance_settings_business UNIQUE (business_id), 
	FOREIGN KEY(updated_by_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS message_reads (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	peer_id INTEGER NOT NULL, 
	last_id INTEGER NOT NULL, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_message_reads_user_peer UNIQUE (user_id, peer_id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS messages (
	id SERIAL NOT NULL, 
	sender_id INTEGER, 
	sender_name VARCHAR(120) NOT NULL, 
	recipient_id INTEGER, 
	body TEXT NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	reply_to_id INTEGER, 
	deleted_at TIMESTAMP WITH TIME ZONE, 
	deleted_by_admin BOOLEAN, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(sender_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(recipient_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(reply_to_id) REFERENCES messages (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS notifications (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	key VARCHAR(80) NOT NULL, 
	title VARCHAR(160) NOT NULL, 
	body VARCHAR(400), 
	link VARCHAR(200), 
	read_at TIMESTAMP WITH TIME ZONE, 
	deleted_at TIMESTAMP WITH TIME ZONE, 
	business_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_notifications_user_key UNIQUE (user_id, key), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS personal_property_documents (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	property_id INTEGER NOT NULL, 
	filename VARCHAR(255) NOT NULL, 
	size INTEGER NOT NULL, 
	data BYTEA NOT NULL, 
	uploaded_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES personal_users (id), 
	FOREIGN KEY(property_id) REFERENCES personal_properties (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS personal_transactions (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	account_id INTEGER NOT NULL, 
	date DATE NOT NULL, 
	amount BIGINT NOT NULL, 
	type VARCHAR(20) NOT NULL, 
	category VARCHAR(120), 
	note VARCHAR(255) NOT NULL, 
	transfer_id INTEGER, 
	is_recurring BOOLEAN DEFAULT false NOT NULL, 
	recur_freq VARCHAR(20), 
	loan_id INTEGER, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES personal_users (id), 
	FOREIGN KEY(account_id) REFERENCES personal_accounts (id), 
	CONSTRAINT fk_personal_transactions_loan_id FOREIGN KEY(loan_id) REFERENCES personal_loans (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS products (
	id SERIAL NOT NULL, 
	sku VARCHAR(8) NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	unit VARCHAR(20) NOT NULL, 
	quantity INTEGER NOT NULL, 
	min_level INTEGER NOT NULL, 
	unit_cost BIGINT NOT NULL, 
	selling_price BIGINT NOT NULL, 
	stock_cost BIGINT NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	made BOOLEAN NOT NULL, 
	variant VARCHAR(60), 
	copy_of_id INTEGER, 
	description TEXT, 
	tax_rate_id INTEGER, 
	type_id INTEGER, 
	lead_days INTEGER, 
	business_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_products_business_name UNIQUE (business_id, name, made), 
	CONSTRAINT uq_products_business_sku UNIQUE (business_id, sku), 
	FOREIGN KEY(copy_of_id) REFERENCES products (id) ON DELETE SET NULL, 
	FOREIGN KEY(tax_rate_id) REFERENCES tax_rates (id) ON DELETE SET NULL, 
	FOREIGN KEY(type_id) REFERENCES product_types (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS proofs (
	id SERIAL NOT NULL, 
	kind VARCHAR(12) NOT NULL, 
	record_id INTEGER NOT NULL, 
	code VARCHAR(16) NOT NULL, 
	filename VARCHAR(255) NOT NULL, 
	mime VARCHAR(100) NOT NULL, 
	size INTEGER NOT NULL, 
	data BYTEA NOT NULL, 
	user_id INTEGER, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (code), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS record_events (
	id SERIAL NOT NULL, 
	kind VARCHAR(12) NOT NULL, 
	record_id INTEGER NOT NULL, 
	action VARCHAR(20) NOT NULL, 
	before VARCHAR(200), 
	after VARCHAR(200), 
	note VARCHAR(200), 
	user_id INTEGER, 
	at TIMESTAMP WITH TIME ZONE NOT NULL, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS sales (
	id SERIAL NOT NULL, 
	number INTEGER NOT NULL, 
	txn_no VARCHAR(12), 
	customer_name VARCHAR(120) NOT NULL, 
	sold_on DATE NOT NULL, 
	notes VARCHAR(255) NOT NULL, 
	total BIGINT NOT NULL, 
	paid_amount BIGINT NOT NULL, 
	created_by_id INTEGER, 
	partner_id INTEGER, 
	status VARCHAR(12), 
	status_at TIMESTAMP WITH TIME ZONE, 
	deliver_to VARCHAR(200), 
	business_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_sales_business_number UNIQUE (business_id, number), 
	FOREIGN KEY(created_by_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(partner_id) REFERENCES partners (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS seen_marks (
	id SERIAL NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	record_id INTEGER NOT NULL, 
	seen_by_id INTEGER, 
	seen_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_seen_marks_record UNIQUE (business_id, kind, record_id), 
	FOREIGN KEY(seen_by_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS survey_responses (
	id SERIAL NOT NULL, 
	survey_id INTEGER NOT NULL, 
	answers JSON NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(survey_id) REFERENCES surveys (id) ON DELETE CASCADE, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS transactions (
	id SERIAL NOT NULL, 
	kind VARCHAR(10) NOT NULL, 
	category VARCHAR(40) NOT NULL, 
	description VARCHAR(200) NOT NULL, 
	amount BIGINT NOT NULL, 
	party VARCHAR(120), 
	occurred_on DATE NOT NULL, 
	source VARCHAR(30), 
	source_id INTEGER, 
	txn_no VARCHAR(12), 
	useful_months INTEGER, 
	covers_from DATE, 
	created_by_id INTEGER, 
	business_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(created_by_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS work_report_form_people (
	form_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	PRIMARY KEY (form_id, user_id), 
	FOREIGN KEY(form_id) REFERENCES work_report_forms (id) ON DELETE CASCADE, 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS work_reports (
	id SERIAL NOT NULL, 
	code VARCHAR(16) NOT NULL, 
	form_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	user_name VARCHAR(160), 
	period VARCHAR(10) NOT NULL, 
	answers JSON NOT NULL, 
	sent_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_work_reports_period UNIQUE (form_id, user_id, period), 
	FOREIGN KEY(form_id) REFERENCES work_report_forms (id) ON DELETE CASCADE, 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS business_audit_photos (
	id SERIAL NOT NULL, 
	code VARCHAR(16) NOT NULL, 
	audit_id INTEGER NOT NULL, 
	target VARCHAR(40) NOT NULL, 
	caption VARCHAR(160), 
	size INTEGER NOT NULL, 
	data BYTEA NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(audit_id) REFERENCES business_audits (id) ON DELETE CASCADE, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS business_documents (
	id SERIAL NOT NULL, 
	title VARCHAR(120) NOT NULL, 
	note VARCHAR(300), 
	filename VARCHAR(255) NOT NULL, 
	mime VARCHAR(100) NOT NULL, 
	size INTEGER NOT NULL, 
	data BYTEA NOT NULL, 
	visibility VARCHAR(10) NOT NULL, 
	employee_id INTEGER, 
	uploaded_by_id INTEGER, 
	uploaded_by_name VARCHAR(160), 
	business_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(employee_id) REFERENCES employees (id) ON DELETE SET NULL, 
	FOREIGN KEY(uploaded_by_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS order_steps (
	id SERIAL NOT NULL, 
	sale_id INTEGER NOT NULL, 
	status VARCHAR(12) NOT NULL, 
	at TIMESTAMP WITH TIME ZONE NOT NULL, 
	user_id INTEGER, 
	emailed_to VARCHAR(120), 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(sale_id) REFERENCES sales (id) ON DELETE CASCADE, 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS owner_links (
	id SERIAL NOT NULL, 
	code VARCHAR(24) NOT NULL, 
	business_id INTEGER NOT NULL, 
	person_id INTEGER, 
	employee_id INTEGER, 
	account_id INTEGER, 
	status VARCHAR(10) NOT NULL, 
	person_name VARCHAR(120) NOT NULL, 
	person_email VARCHAR(255), 
	asked_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	decided_at TIMESTAMP WITH TIME ZONE, 
	decided_by_name VARCHAR(120), 
	ended_at TIMESTAMP WITH TIME ZONE, 
	ended_by VARCHAR(10), 
	PRIMARY KEY (id), 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE, 
	FOREIGN KEY(person_id) REFERENCES personal_users (id) ON DELETE CASCADE, 
	FOREIGN KEY(employee_id) REFERENCES employees (id) ON DELETE SET NULL, 
	FOREIGN KEY(account_id) REFERENCES personal_accounts (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS payment_details (
	id SERIAL NOT NULL, 
	employee_id INTEGER, 
	user_id INTEGER, 
	kind VARCHAR(40) NOT NULL, 
	number_secret TEXT NOT NULL, 
	shown VARCHAR(40) NOT NULL, 
	holder VARCHAR(120), 
	confirmed BOOLEAN NOT NULL, 
	created_by_id INTEGER, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(employee_id) REFERENCES employees (id) ON DELETE CASCADE, 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(created_by_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS product_locations (
	id SERIAL NOT NULL, 
	product_id INTEGER NOT NULL, 
	location_id INTEGER NOT NULL, 
	quantity INTEGER NOT NULL, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_product_locations_product_location UNIQUE (product_id, location_id), 
	FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE CASCADE, 
	FOREIGN KEY(location_id) REFERENCES locations (id) ON DELETE CASCADE, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS product_photos (
	id SERIAL NOT NULL, 
	product_id INTEGER NOT NULL, 
	code VARCHAR(16) NOT NULL, 
	size INTEGER NOT NULL, 
	data BYTEA NOT NULL, 
	user_id INTEGER, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE CASCADE, 
	UNIQUE (code), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS production_runs (
	id SERIAL NOT NULL, 
	txn_no VARCHAR(12), 
	product_id INTEGER NOT NULL, 
	batches INTEGER NOT NULL, 
	made INTEGER NOT NULL, 
	spoiled INTEGER NOT NULL, 
	inputs_cost BIGINT NOT NULL, 
	labour_cost BIGINT NOT NULL, 
	other_cost BIGINT NOT NULL, 
	other_note VARCHAR(120), 
	total_cost BIGINT NOT NULL, 
	unit_cost BIGINT NOT NULL, 
	occurred_on DATE NOT NULL, 
	note VARCHAR(200), 
	user_id INTEGER, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	cancelled_at TIMESTAMP WITH TIME ZONE, 
	cancelled_by_id INTEGER, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE CASCADE, 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(cancelled_by_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS recipes (
	id SERIAL NOT NULL, 
	product_id INTEGER NOT NULL, 
	makes INTEGER NOT NULL, 
	note VARCHAR(200), 
	business_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_recipes_business_product UNIQUE (business_id, product_id), 
	FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE CASCADE, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS salary_payments (
	id SERIAL NOT NULL, 
	employee_id INTEGER, 
	employee_name VARCHAR(120) NOT NULL, 
	period VARCHAR(7) NOT NULL, 
	basic BIGINT NOT NULL, 
	bonus BIGINT NOT NULL, 
	net BIGINT NOT NULL, 
	paid_on DATE NOT NULL, 
	txn_no VARCHAR(12), 
	transaction_id INTEGER, 
	created_by_id INTEGER, 
	business_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(employee_id) REFERENCES employees (id) ON DELETE SET NULL, 
	FOREIGN KEY(transaction_id) REFERENCES transactions (id) ON DELETE SET NULL, 
	FOREIGN KEY(created_by_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS sale_items (
	id SERIAL NOT NULL, 
	sale_id INTEGER NOT NULL, 
	product_id INTEGER, 
	product_name VARCHAR(120) NOT NULL, 
	quantity INTEGER NOT NULL, 
	unit_price BIGINT NOT NULL, 
	line_total BIGINT NOT NULL, 
	list_price BIGINT, 
	tax_code VARCHAR(4), 
	tax_name VARCHAR(40), 
	tax_rate_bp INTEGER, 
	tax_amount BIGINT, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(sale_id) REFERENCES sales (id) ON DELETE CASCADE, 
	FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS stock_transfers (
	id SERIAL NOT NULL, 
	product_id INTEGER NOT NULL, 
	quantity INTEGER NOT NULL, 
	from_name VARCHAR(60) NOT NULL, 
	to_name VARCHAR(60) NOT NULL, 
	refill BOOLEAN NOT NULL, 
	user_id INTEGER, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE CASCADE, 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS work_report_files (
	id SERIAL NOT NULL, 
	code VARCHAR(16) NOT NULL, 
	report_id INTEGER NOT NULL, 
	filename VARCHAR(255) NOT NULL, 
	mime VARCHAR(100) NOT NULL, 
	size INTEGER NOT NULL, 
	data BYTEA NOT NULL, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(report_id) REFERENCES work_reports (id) ON DELETE CASCADE, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS owner_transfers (
	id SERIAL NOT NULL, 
	code VARCHAR(24) NOT NULL, 
	link_id INTEGER NOT NULL, 
	business_id INTEGER NOT NULL, 
	person_id INTEGER, 
	direction VARCHAR(3) NOT NULL, 
	kind VARCHAR(10) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	note VARCHAR(200), 
	business_currency VARCHAR(3) NOT NULL, 
	business_amount BIGINT NOT NULL, 
	business_received BIGINT, 
	fee_payer VARCHAR(10), 
	person_account_id INTEGER, 
	person_currency VARCHAR(3), 
	person_amount BIGINT, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	created_by_name VARCHAR(120) NOT NULL, 
	decided_at TIMESTAMP WITH TIME ZONE, 
	decided_by_name VARCHAR(120), 
	happened_on DATE, 
	business_tx_id INTEGER, 
	business_fee_tx_id INTEGER, 
	person_transfer_id INTEGER, 
	person_fee_tx_id INTEGER, 
	undo_asked_by VARCHAR(10), 
	undo_asked_by_name VARCHAR(120), 
	undo_reason VARCHAR(200), 
	undo_asked_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(link_id) REFERENCES owner_links (id) ON DELETE CASCADE, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE, 
	FOREIGN KEY(person_id) REFERENCES personal_users (id) ON DELETE CASCADE, 
	FOREIGN KEY(person_account_id) REFERENCES personal_accounts (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_tx_id) REFERENCES transactions (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_fee_tx_id) REFERENCES transactions (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS production_drafts (
	id SERIAL NOT NULL, 
	recipe_id INTEGER NOT NULL, 
	user_id INTEGER, 
	done INTEGER NOT NULL, 
	batches INTEGER NOT NULL, 
	lines JSON NOT NULL, 
	costs JSON NOT NULL, 
	made INTEGER, 
	spoiled INTEGER, 
	occurred_on DATE, 
	price BIGINT, 
	profit_pct FLOAT, 
	business_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_production_drafts_recipe UNIQUE (business_id, recipe_id), 
	FOREIGN KEY(recipe_id) REFERENCES recipes (id) ON DELETE CASCADE, 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS production_uses (
	id SERIAL NOT NULL, 
	run_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	planned INTEGER NOT NULL, 
	quantity INTEGER NOT NULL, 
	cost BIGINT NOT NULL, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(run_id) REFERENCES production_runs (id) ON DELETE CASCADE, 
	FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE CASCADE, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS recipe_inputs (
	id SERIAL NOT NULL, 
	recipe_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	quantity INTEGER NOT NULL, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(recipe_id) REFERENCES recipes (id) ON DELETE CASCADE, 
	FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE CASCADE, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS stock_movements (
	id SERIAL NOT NULL, 
	product_id INTEGER NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	txn_no VARCHAR(12), 
	quantity INTEGER NOT NULL, 
	unit_cost BIGINT NOT NULL, 
	total_cost BIGINT NOT NULL, 
	occurred_on DATE NOT NULL, 
	note VARCHAR(255), 
	user_id INTEGER, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	location_id INTEGER, 
	production_id INTEGER, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE CASCADE, 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(location_id) REFERENCES locations (id) ON DELETE SET NULL, 
	FOREIGN KEY(production_id) REFERENCES production_runs (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS stock_returns (
	id SERIAL NOT NULL, 
	kind VARCHAR(10) NOT NULL, 
	txn_no VARCHAR(12), 
	sale_id INTEGER, 
	purchase_id INTEGER, 
	occurred_on DATE NOT NULL, 
	reason VARCHAR(200) NOT NULL, 
	refund BIGINT NOT NULL, 
	credited BIGINT, 
	user_id INTEGER, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(sale_id) REFERENCES sales (id) ON DELETE CASCADE, 
	FOREIGN KEY(purchase_id) REFERENCES stock_movements (id) ON DELETE CASCADE, 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS return_lines (
	id SERIAL NOT NULL, 
	return_id INTEGER NOT NULL, 
	sale_item_id INTEGER, 
	product_id INTEGER, 
	product_name VARCHAR(120) NOT NULL, 
	quantity INTEGER NOT NULL, 
	unit_price BIGINT NOT NULL, 
	cost BIGINT NOT NULL, 
	business_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(return_id) REFERENCES stock_returns (id) ON DELETE CASCADE, 
	FOREIGN KEY(sale_item_id) REFERENCES sale_items (id) ON DELETE CASCADE, 
	FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE SET NULL, 
	FOREIGN KEY(business_id) REFERENCES businesses (id) ON DELETE CASCADE
);

-- =====================================================================  2. Columns (only those missing)

ALTER TABLE announcements
    ADD COLUMN IF NOT EXISTS kind VARCHAR(12) DEFAULT 'news' NOT NULL,
    ADD COLUMN IF NOT EXISTS title VARCHAR(100),
    ADD COLUMN IF NOT EXISTS body VARCHAR(600) DEFAULT '' NOT NULL,
    ADD COLUMN IF NOT EXISTS title_fr VARCHAR(100),
    ADD COLUMN IF NOT EXISTS body_fr VARCHAR(600),
    ADD COLUMN IF NOT EXISTS starts_on DATE,
    ADD COLUMN IF NOT EXISTS ends_on DATE,
    ADD COLUMN IF NOT EXISTS stopped_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE blog_posts
    ADD COLUMN IF NOT EXISTS slug VARCHAR(80),
    ADD COLUMN IF NOT EXISTS title VARCHAR(160),
    ADD COLUMN IF NOT EXISTS summary VARCHAR(300) DEFAULT '' NOT NULL,
    ADD COLUMN IF NOT EXISTS body TEXT DEFAULT '' NOT NULL,
    ADD COLUMN IF NOT EXISTS category VARCHAR(40) DEFAULT 'Customer stories' NOT NULL,
    ADD COLUMN IF NOT EXISTS author_name VARCHAR(80) DEFAULT 'CountWellOne' NOT NULL,
    ADD COLUMN IF NOT EXISTS author_role VARCHAR(80),
    ADD COLUMN IF NOT EXISTS business_name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS title_fr VARCHAR(160),
    ADD COLUMN IF NOT EXISTS summary_fr VARCHAR(300),
    ADD COLUMN IF NOT EXISTS body_fr TEXT,
    ADD COLUMN IF NOT EXISTS notified_on DATE,
    ADD COLUMN IF NOT EXISTS cover BYTEA,
    ADD COLUMN IF NOT EXISTS cover_version INTEGER,
    ADD COLUMN IF NOT EXISTS published_on DATE,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE businesses
    ADD COLUMN IF NOT EXISTS name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS username VARCHAR(30),
    ADD COLUMN IF NOT EXISTS currency VARCHAR(3) DEFAULT 'RWF' NOT NULL,
    ADD COLUMN IF NOT EXISTS currency_confirmed_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS price_transport_pct FLOAT,
    ADD COLUMN IF NOT EXISTS price_keep_pct FLOAT,
    ADD COLUMN IF NOT EXISTS is_active BOOLEAN DEFAULT TRUE NOT NULL,
    ADD COLUMN IF NOT EXISTS last_sale_number INTEGER,
    ADD COLUMN IF NOT EXISTS monthly_fee BIGINT,
    ADD COLUMN IF NOT EXISTS contact_phone VARCHAR(40),
    ADD COLUMN IF NOT EXISTS contact_email VARCHAR(255),
    ADD COLUMN IF NOT EXISTS contact_address VARCHAR(255),
    ADD COLUMN IF NOT EXISTS tax_id VARCHAR(40),
    ADD COLUMN IF NOT EXISTS country VARCHAR(2),
    ADD COLUMN IF NOT EXISTS vat_registered BOOLEAN,
    ADD COLUMN IF NOT EXISTS tax_added BOOLEAN,
    ADD COLUMN IF NOT EXISTS receipt_footer VARCHAR(200),
    ADD COLUMN IF NOT EXISTS timezone VARCHAR(64),
    ADD COLUMN IF NOT EXISTS chat_mine VARCHAR(7),
    ADD COLUMN IF NOT EXISTS chat_theirs VARCHAR(16),
    ADD COLUMN IF NOT EXISTS chat_bg VARCHAR(16),
    ADD COLUMN IF NOT EXISTS chat_photo BYTEA,
    ADD COLUMN IF NOT EXISTS chat_photo_version INTEGER,
    ADD COLUMN IF NOT EXISTS clock_in_required BOOLEAN,
    ADD COLUMN IF NOT EXISTS manufacturing BOOLEAN,
    ADD COLUMN IF NOT EXISTS credit_share INTEGER,
    ADD COLUMN IF NOT EXISTS credit_most BIGINT,
    ADD COLUMN IF NOT EXISTS on_site BOOLEAN,
    ADD COLUMN IF NOT EXISTS bar_color VARCHAR(7),
    ADD COLUMN IF NOT EXISTS color_primary VARCHAR(7),
    ADD COLUMN IF NOT EXISTS color_second VARCHAR(7),
    ADD COLUMN IF NOT EXISTS color_third VARCHAR(7),
    ADD COLUMN IF NOT EXISTS share_text VARCHAR(200),
    ADD COLUMN IF NOT EXISTS logo BYTEA,
    ADD COLUMN IF NOT EXISTS logo_version INTEGER,
    ADD COLUMN IF NOT EXISTS off_reason VARCHAR(20),
    ADD COLUMN IF NOT EXISTS desktop_seats INTEGER,
    ADD COLUMN IF NOT EXISTS offline_enabled BOOLEAN,
    ADD COLUMN IF NOT EXISTS parent_id INTEGER,
    ADD COLUMN IF NOT EXISTS branch_name VARCHAR(40),
    ADD COLUMN IF NOT EXISTS branch_slug VARCHAR(20),
    ADD COLUMN IF NOT EXISTS branch_limit INTEGER,
    ADD COLUMN IF NOT EXISTS changed_ms BIGINT,
    ADD COLUMN IF NOT EXISTS ai_terms_at TIMESTAMP WITHOUT TIME ZONE,
    ADD COLUMN IF NOT EXISTS ai_terms_by VARCHAR(120),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE fx_rates
    ADD COLUMN IF NOT EXISTS per_cad FLOAT,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE insight_texts
    ADD COLUMN IF NOT EXISTS owner VARCHAR(30),
    ADD COLUMN IF NOT EXISTS lang VARCHAR(5),
    ADD COLUMN IF NOT EXISTS signature VARCHAR(32),
    ADD COLUMN IF NOT EXISTS words TEXT,
    ADD COLUMN IF NOT EXISTS made_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE login_codes
    ADD COLUMN IF NOT EXISTS token VARCHAR(64),
    ADD COLUMN IF NOT EXISTS kind VARCHAR(10),
    ADD COLUMN IF NOT EXISTS account_id INTEGER,
    ADD COLUMN IF NOT EXISTS code_hash VARCHAR(64),
    ADD COLUMN IF NOT EXISTS next_url VARCHAR(500),
    ADD COLUMN IF NOT EXISTS tries INTEGER DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS sent_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS expires_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS used_at TIMESTAMP WITH TIME ZONE;

ALTER TABLE news_subscribers
    ADD COLUMN IF NOT EXISTS email VARCHAR(255),
    ADD COLUMN IF NOT EXISTS lang VARCHAR(5) DEFAULT 'en' NOT NULL,
    ADD COLUMN IF NOT EXISTS token VARCHAR(40),
    ADD COLUMN IF NOT EXISTS unsubscribed_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE personal_users
    ADD COLUMN IF NOT EXISTS idle_out FLOAT,
    ADD COLUMN IF NOT EXISTS name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS email VARCHAR(255),
    ADD COLUMN IF NOT EXISTS password VARCHAR(255),
    ADD COLUMN IF NOT EXISTS username VARCHAR(40),
    ADD COLUMN IF NOT EXISTS timezone VARCHAR(64),
    ADD COLUMN IF NOT EXISTS timezone_chosen VARCHAR(64),
    ADD COLUMN IF NOT EXISTS heir_email VARCHAR(255),
    ADD COLUMN IF NOT EXISTS heir_dial VARCHAR(6),
    ADD COLUMN IF NOT EXISTS heir_phone VARCHAR(15),
    ADD COLUMN IF NOT EXISTS last_active TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS inactivity_warned_at TIMESTAMP WITHOUT TIME ZONE,
    ADD COLUMN IF NOT EXISTS heir_notified_at TIMESTAMP WITHOUT TIME ZONE,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS subscription_off BOOLEAN,
    ADD COLUMN IF NOT EXISTS off_reason VARCHAR(20),
    ADD COLUMN IF NOT EXISTS monthly_fee BIGINT,
    ADD COLUMN IF NOT EXISTS ai_terms_at TIMESTAMP WITHOUT TIME ZONE;

ALTER TABLE platform_admins
    ADD COLUMN IF NOT EXISTS email VARCHAR(255),
    ADD COLUMN IF NOT EXISTS full_name VARCHAR(120) DEFAULT 'Platform administrator' NOT NULL,
    ADD COLUMN IF NOT EXISTS password_hash VARCHAR(255),
    ADD COLUMN IF NOT EXISTS failed_logins INTEGER DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS locked_until TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS idle_out FLOAT,
    ADD COLUMN IF NOT EXISTS last_login_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS photo BYTEA,
    ADD COLUMN IF NOT EXISTS photo_version INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE platform_notifications
    ADD COLUMN IF NOT EXISTS kind VARCHAR(20) DEFAULT 'info' NOT NULL,
    ADD COLUMN IF NOT EXISTS key VARCHAR(80),
    ADD COLUMN IF NOT EXISTS title VARCHAR(160),
    ADD COLUMN IF NOT EXISTS body VARCHAR(400),
    ADD COLUMN IF NOT EXISTS link VARCHAR(200),
    ADD COLUMN IF NOT EXISTS read_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE platform_settings
    ADD COLUMN IF NOT EXISTS value TEXT DEFAULT '' NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now(),
    ADD COLUMN IF NOT EXISTS updated_by VARCHAR(255);

ALTER TABLE rate_hits
    ADD COLUMN IF NOT EXISTS count INTEGER DEFAULT 0 NOT NULL;

ALTER TABLE schema_marks
    ADD COLUMN IF NOT EXISTS done_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE submit_once
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE business_feature_payments
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS feature VARCHAR(20),
    ADD COLUMN IF NOT EXISTS starts_on DATE,
    ADD COLUMN IF NOT EXISTS ends_on DATE,
    ADD COLUMN IF NOT EXISTS months INTEGER,
    ADD COLUMN IF NOT EXISTS renew_day INTEGER,
    ADD COLUMN IF NOT EXISTS amount BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS free BOOLEAN DEFAULT FALSE NOT NULL,
    ADD COLUMN IF NOT EXISTS paid_on DATE,
    ADD COLUMN IF NOT EXISTS method VARCHAR(40),
    ADD COLUMN IF NOT EXISTS note VARCHAR(255),
    ADD COLUMN IF NOT EXISTS recorded_by_name VARCHAR(255),
    ADD COLUMN IF NOT EXISTS currency VARCHAR(3),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE locations
    ADD COLUMN IF NOT EXISTS name VARCHAR(60),
    ADD COLUMN IF NOT EXISTS is_bulk BOOLEAN DEFAULT FALSE NOT NULL,
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE partners
    ADD COLUMN IF NOT EXISTS name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS kind VARCHAR(30) DEFAULT 'Customer' NOT NULL,
    ADD COLUMN IF NOT EXISTS phone VARCHAR(40),
    ADD COLUMN IF NOT EXISTS email VARCHAR(120),
    ADD COLUMN IF NOT EXISTS address VARCHAR(200),
    ADD COLUMN IF NOT EXISTS note VARCHAR(200),
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE personal_accounts
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS type VARCHAR(20),
    ADD COLUMN IF NOT EXISTS currency VARCHAR(3),
    ADD COLUMN IF NOT EXISTS opening BIGINT DEFAULT 0.0 NOT NULL,
    ADD COLUMN IF NOT EXISTS last_four VARCHAR(12);

ALTER TABLE personal_feature_payments
    ADD COLUMN IF NOT EXISTS personal_user_id INTEGER,
    ADD COLUMN IF NOT EXISTS feature VARCHAR(20),
    ADD COLUMN IF NOT EXISTS starts_on DATE,
    ADD COLUMN IF NOT EXISTS ends_on DATE,
    ADD COLUMN IF NOT EXISTS months INTEGER,
    ADD COLUMN IF NOT EXISTS renew_day INTEGER,
    ADD COLUMN IF NOT EXISTS amount BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS free BOOLEAN DEFAULT FALSE NOT NULL,
    ADD COLUMN IF NOT EXISTS paid_on DATE,
    ADD COLUMN IF NOT EXISTS method VARCHAR(40),
    ADD COLUMN IF NOT EXISTS note VARCHAR(255),
    ADD COLUMN IF NOT EXISTS recorded_by_name VARCHAR(255),
    ADD COLUMN IF NOT EXISTS currency VARCHAR(3),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE personal_goals
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS amount BIGINT,
    ADD COLUMN IF NOT EXISTS created_on DATE,
    ADD COLUMN IF NOT EXISTS completed_on DATE,
    ADD COLUMN IF NOT EXISTS cash_only BOOLEAN DEFAULT false NOT NULL,
    ADD COLUMN IF NOT EXISTS target_date DATE;

ALTER TABLE personal_journal_entries
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS title VARCHAR(200),
    ADD COLUMN IF NOT EXISTS body TEXT,
    ADD COLUMN IF NOT EXISTS mood VARCHAR(32),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE personal_loans
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS person VARCHAR(120),
    ADD COLUMN IF NOT EXISTS direction VARCHAR(20),
    ADD COLUMN IF NOT EXISTS currency VARCHAR(3),
    ADD COLUMN IF NOT EXISTS principal BIGINT,
    ADD COLUMN IF NOT EXISTS rate FLOAT DEFAULT 0.0,
    ADD COLUMN IF NOT EXISTS start_date DATE,
    ADD COLUMN IF NOT EXISTS due_date DATE,
    ADD COLUMN IF NOT EXISTS status VARCHAR(20) DEFAULT 'active' NOT NULL,
    ADD COLUMN IF NOT EXISTS paid BIGINT;

ALTER TABLE personal_notifications
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS kind VARCHAR(32),
    ADD COLUMN IF NOT EXISTS level VARCHAR(10) DEFAULT 'info' NOT NULL,
    ADD COLUMN IF NOT EXISTS title VARCHAR(160),
    ADD COLUMN IF NOT EXISTS body VARCHAR(400) DEFAULT '' NOT NULL,
    ADD COLUMN IF NOT EXISTS endpoint VARCHAR(60),
    ADD COLUMN IF NOT EXISTS dedupe_key VARCHAR(120),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS read_at TIMESTAMP WITHOUT TIME ZONE,
    ADD COLUMN IF NOT EXISTS dismissed_at TIMESTAMP WITHOUT TIME ZONE,
    ADD COLUMN IF NOT EXISTS emailed_at TIMESTAMP WITHOUT TIME ZONE,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE personal_password_resets
    ADD COLUMN IF NOT EXISTS email VARCHAR(255),
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS pw_tail VARCHAR(12) DEFAULT '' NOT NULL;

ALTER TABLE personal_profile_photos
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS mime VARCHAR(20),
    ADD COLUMN IF NOT EXISTS data BYTEA,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE personal_properties
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS kind VARCHAR(20),
    ADD COLUMN IF NOT EXISTS currency VARCHAR(3),
    ADD COLUMN IF NOT EXISTS purchase_value BIGINT,
    ADD COLUMN IF NOT EXISTS current_value BIGINT,
    ADD COLUMN IF NOT EXISTS location VARCHAR(160),
    ADD COLUMN IF NOT EXISTS acquired_on DATE;

ALTER TABLE personal_settings
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS base_currency VARCHAR(3),
    ADD COLUMN IF NOT EXISTS flag_mean_factor FLOAT DEFAULT '3.0' NOT NULL,
    ADD COLUMN IF NOT EXISTS flag_month_share FLOAT DEFAULT '0.5' NOT NULL,
    ADD COLUMN IF NOT EXISTS flag_pace_share FLOAT DEFAULT '0.5' NOT NULL,
    ADD COLUMN IF NOT EXISTS flag_gap_share FLOAT DEFAULT '0.02' NOT NULL;

ALTER TABLE personal_subscription_payments
    ADD COLUMN IF NOT EXISTS personal_user_id INTEGER,
    ADD COLUMN IF NOT EXISTS person_name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS person_email VARCHAR(255),
    ADD COLUMN IF NOT EXISTS start_month VARCHAR(7),
    ADD COLUMN IF NOT EXISTS months INTEGER DEFAULT 1 NOT NULL,
    ADD COLUMN IF NOT EXISTS amount BIGINT,
    ADD COLUMN IF NOT EXISTS paid_on DATE,
    ADD COLUMN IF NOT EXISTS method VARCHAR(30) DEFAULT 'Cash' NOT NULL,
    ADD COLUMN IF NOT EXISTS note VARCHAR(200),
    ADD COLUMN IF NOT EXISTS recorded_by_id INTEGER,
    ADD COLUMN IF NOT EXISTS recorded_by_name VARCHAR(255),
    ADD COLUMN IF NOT EXISTS currency VARCHAR(3),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE personal_trackers
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS code VARCHAR(12),
    ADD COLUMN IF NOT EXISTS title VARCHAR(80),
    ADD COLUMN IF NOT EXISTS currency VARCHAR(3),
    ADD COLUMN IF NOT EXISTS data JSON DEFAULT '{}' NOT NULL,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE product_types
    ADD COLUMN IF NOT EXISTS name VARCHAR(60),
    ADD COLUMN IF NOT EXISTS tax_exempt BOOLEAN DEFAULT FALSE NOT NULL,
    ADD COLUMN IF NOT EXISTS note VARCHAR(160),
    ADD COLUMN IF NOT EXISTS position INTEGER DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE quotes
    ADD COLUMN IF NOT EXISTS text VARCHAR(400),
    ADD COLUMN IF NOT EXISTS author VARCHAR(120),
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS personal_user_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_by_name VARCHAR(160),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE rental_items
    ADD COLUMN IF NOT EXISTS kind VARCHAR(10) DEFAULT 'rental',
    ADD COLUMN IF NOT EXISTS name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS quantity INTEGER DEFAULT 1 NOT NULL,
    ADD COLUMN IF NOT EXISTS rate BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS rate_unit VARCHAR(8) DEFAULT 'day' NOT NULL,
    ADD COLUMN IF NOT EXISTS cost BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS acquired_on DATE,
    ADD COLUMN IF NOT EXISTS note VARCHAR(200),
    ADD COLUMN IF NOT EXISTS is_active BOOLEAN DEFAULT TRUE NOT NULL,
    ADD COLUMN IF NOT EXISTS breakeven_on DATE,
    ADD COLUMN IF NOT EXISTS useful_months INTEGER,
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE subscription_payments
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS start_month VARCHAR(7),
    ADD COLUMN IF NOT EXISTS months INTEGER DEFAULT 1 NOT NULL,
    ADD COLUMN IF NOT EXISTS amount BIGINT,
    ADD COLUMN IF NOT EXISTS paid_on DATE,
    ADD COLUMN IF NOT EXISTS method VARCHAR(30) DEFAULT 'Cash' NOT NULL,
    ADD COLUMN IF NOT EXISTS note VARCHAR(200),
    ADD COLUMN IF NOT EXISTS recorded_by_id INTEGER,
    ADD COLUMN IF NOT EXISTS recorded_by_name VARCHAR(255),
    ADD COLUMN IF NOT EXISTS currency VARCHAR(3),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE surveys
    ADD COLUMN IF NOT EXISTS title VARCHAR(120),
    ADD COLUMN IF NOT EXISTS intro VARCHAR(600),
    ADD COLUMN IF NOT EXISTS token VARCHAR(16),
    ADD COLUMN IF NOT EXISTS is_open BOOLEAN DEFAULT TRUE NOT NULL,
    ADD COLUMN IF NOT EXISTS draft BOOLEAN DEFAULT FALSE NOT NULL,
    ADD COLUMN IF NOT EXISTS questions JSON DEFAULT '[]' NOT NULL,
    ADD COLUMN IF NOT EXISTS created_by_name VARCHAR(160),
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE tax_rates
    ADD COLUMN IF NOT EXISTS code VARCHAR(4) DEFAULT '' NOT NULL,
    ADD COLUMN IF NOT EXISTS name VARCHAR(40),
    ADD COLUMN IF NOT EXISTS rate_bp INTEGER,
    ADD COLUMN IF NOT EXISTS is_default BOOLEAN DEFAULT FALSE NOT NULL,
    ADD COLUMN IF NOT EXISTS position INTEGER DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE trackers
    ADD COLUMN IF NOT EXISTS code VARCHAR(12),
    ADD COLUMN IF NOT EXISTS title VARCHAR(80),
    ADD COLUMN IF NOT EXISTS data JSON DEFAULT '{}' NOT NULL,
    ADD COLUMN IF NOT EXISTS created_by_name VARCHAR(160),
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE txn_counters
    ADD COLUMN IF NOT EXISTS prefix VARCHAR(5),
    ADD COLUMN IF NOT EXISTS last INTEGER DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE users
    ADD COLUMN IF NOT EXISTS username VARCHAR(64),
    ADD COLUMN IF NOT EXISTS full_name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS email VARCHAR(255),
    ADD COLUMN IF NOT EXISTS phone VARCHAR(40),
    ADD COLUMN IF NOT EXISTS password_hash VARCHAR(255),
    ADD COLUMN IF NOT EXISTS role VARCHAR(20) DEFAULT 'staff' NOT NULL,
    ADD COLUMN IF NOT EXISTS must_change_password BOOLEAN DEFAULT TRUE NOT NULL,
    ADD COLUMN IF NOT EXISTS is_active_account BOOLEAN DEFAULT TRUE NOT NULL,
    ADD COLUMN IF NOT EXISTS failed_logins INTEGER DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS locked_until TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS last_login_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS idle_out FLOAT,
    ADD COLUMN IF NOT EXISTS last_device VARCHAR(10),
    ADD COLUMN IF NOT EXISTS photo BYTEA,
    ADD COLUMN IF NOT EXISTS photo_version INTEGER,
    ADD COLUMN IF NOT EXISTS can_work_offline BOOLEAN,
    ADD COLUMN IF NOT EXISTS person_id INTEGER,
    ADD COLUMN IF NOT EXISTS session_key VARCHAR(32),
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE weekly_reports
    ADD COLUMN IF NOT EXISTS code VARCHAR(16),
    ADD COLUMN IF NOT EXISTS week_start DATE,
    ADD COLUMN IF NOT EXISTS week_end DATE,
    ADD COLUMN IF NOT EXISTS data TEXT,
    ADD COLUMN IF NOT EXISTS made_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS reviewed_by_name VARCHAR(160),
    ADD COLUMN IF NOT EXISTS shared_with TEXT,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE work_report_forms
    ADD COLUMN IF NOT EXISTS code VARCHAR(16),
    ADD COLUMN IF NOT EXISTS title VARCHAR(120),
    ADD COLUMN IF NOT EXISTS frequency VARCHAR(10) DEFAULT 'daily' NOT NULL,
    ADD COLUMN IF NOT EXISTS days JSON DEFAULT '[]' NOT NULL,
    ADD COLUMN IF NOT EXISTS questions JSON DEFAULT '[]' NOT NULL,
    ADD COLUMN IF NOT EXISTS everyone BOOLEAN DEFAULT TRUE NOT NULL,
    ADD COLUMN IF NOT EXISTS is_active BOOLEAN DEFAULT TRUE NOT NULL,
    ADD COLUMN IF NOT EXISTS draft VARCHAR(10),
    ADD COLUMN IF NOT EXISTS created_by_name VARCHAR(160),
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE api_tokens
    ADD COLUMN IF NOT EXISTS token_hash VARCHAR(64),
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS device VARCHAR(80) DEFAULT '' NOT NULL,
    ADD COLUMN IF NOT EXISTS password_mark VARCHAR(16),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS last_used_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS expires_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS revoked_at TIMESTAMP WITH TIME ZONE;

ALTER TABLE attendance
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS user_name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS day DATE,
    ADD COLUMN IF NOT EXISTS clock_in TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS clock_out TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS clock_out_by VARCHAR(120),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE audit_logs
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS action VARCHAR(64),
    ADD COLUMN IF NOT EXISTS details TEXT DEFAULT '',
    ADD COLUMN IF NOT EXISTS ip_address VARCHAR(45),
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE business_audits
    ADD COLUMN IF NOT EXISTS title VARCHAR(120),
    ADD COLUMN IF NOT EXISTS note VARCHAR(600),
    ADD COLUMN IF NOT EXISTS token VARCHAR(16),
    ADD COLUMN IF NOT EXISTS status VARCHAR(10) DEFAULT 'open' NOT NULL,
    ADD COLUMN IF NOT EXISTS blind BOOLEAN DEFAULT TRUE NOT NULL,
    ADD COLUMN IF NOT EXISTS sections JSON DEFAULT '[]' NOT NULL,
    ADD COLUMN IF NOT EXISTS expected JSON DEFAULT '{}' NOT NULL,
    ADD COLUMN IF NOT EXISTS answers JSON DEFAULT '{}' NOT NULL,
    ADD COLUMN IF NOT EXISTS created_by_name VARCHAR(160),
    ADD COLUMN IF NOT EXISTS assigned_id INTEGER,
    ADD COLUMN IF NOT EXISTS assigned_name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS auditor_id INTEGER,
    ADD COLUMN IF NOT EXISTS started_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS saved_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS submitted_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS auditor_name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS auditor_detail VARCHAR(160),
    ADD COLUMN IF NOT EXISTS signature BYTEA,
    ADD COLUMN IF NOT EXISTS applied_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS applied_by_name VARCHAR(160),
    ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS reviewed_by_name VARCHAR(160),
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE business_goals
    ADD COLUMN IF NOT EXISTS amount BIGINT,
    ADD COLUMN IF NOT EXISTS target_date DATE,
    ADD COLUMN IF NOT EXISTS started_on DATE,
    ADD COLUMN IF NOT EXISTS completed_on DATE,
    ADD COLUMN IF NOT EXISTS created_by_id INTEGER,
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE business_offline_sessions
    ADD COLUMN IF NOT EXISTS code VARCHAR(24),
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS user_name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS status VARCHAR(10) DEFAULT 'active' NOT NULL,
    ADD COLUMN IF NOT EXISTS started_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS ended_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS ended_by_name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS sent INTEGER;

ALTER TABLE download_codes
    ADD COLUMN IF NOT EXISTS code_hash VARCHAR(64),
    ADD COLUMN IF NOT EXISTS last4 VARCHAR(4),
    ADD COLUMN IF NOT EXISTS label VARCHAR(120),
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS shared_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS shared_by VARCHAR(120),
    ADD COLUMN IF NOT EXISTS max_uses INTEGER,
    ADD COLUMN IF NOT EXISTS uses INTEGER DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS expires_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS revoked_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS last_used_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS created_by VARCHAR(120);

ALTER TABLE employees
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS first_name VARCHAR(60),
    ADD COLUMN IF NOT EXISTS last_name VARCHAR(60),
    ADD COLUMN IF NOT EXISTS email VARCHAR(255),
    ADD COLUMN IF NOT EXISTS phone VARCHAR(40),
    ADD COLUMN IF NOT EXISTS job_title VARCHAR(80),
    ADD COLUMN IF NOT EXISTS start_date DATE,
    ADD COLUMN IF NOT EXISTS salary BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS status VARCHAR(20) DEFAULT 'active' NOT NULL,
    ADD COLUMN IF NOT EXISTS manager_id INTEGER,
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE finance_settings
    ADD COLUMN IF NOT EXISTS cash_on_hand BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS debts BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS cash_set_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS reserve_months INTEGER DEFAULT 3 NOT NULL,
    ADD COLUMN IF NOT EXISTS target_months INTEGER DEFAULT 12 NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_by_id INTEGER,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE message_reads
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS peer_id INTEGER DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS last_id INTEGER DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE messages
    ADD COLUMN IF NOT EXISTS sender_id INTEGER,
    ADD COLUMN IF NOT EXISTS sender_name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS recipient_id INTEGER,
    ADD COLUMN IF NOT EXISTS body TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS reply_to_id INTEGER,
    ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS deleted_by_admin BOOLEAN,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE notifications
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS kind VARCHAR(20) DEFAULT 'info' NOT NULL,
    ADD COLUMN IF NOT EXISTS key VARCHAR(80),
    ADD COLUMN IF NOT EXISTS title VARCHAR(160),
    ADD COLUMN IF NOT EXISTS body VARCHAR(400),
    ADD COLUMN IF NOT EXISTS link VARCHAR(200),
    ADD COLUMN IF NOT EXISTS read_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE personal_property_documents
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS property_id INTEGER,
    ADD COLUMN IF NOT EXISTS filename VARCHAR(255),
    ADD COLUMN IF NOT EXISTS size INTEGER,
    ADD COLUMN IF NOT EXISTS data BYTEA,
    ADD COLUMN IF NOT EXISTS uploaded_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE personal_transactions
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS account_id INTEGER,
    ADD COLUMN IF NOT EXISTS date DATE,
    ADD COLUMN IF NOT EXISTS amount BIGINT,
    ADD COLUMN IF NOT EXISTS type VARCHAR(20),
    ADD COLUMN IF NOT EXISTS category VARCHAR(120),
    ADD COLUMN IF NOT EXISTS note VARCHAR(255),
    ADD COLUMN IF NOT EXISTS transfer_id INTEGER,
    ADD COLUMN IF NOT EXISTS is_recurring BOOLEAN DEFAULT false NOT NULL,
    ADD COLUMN IF NOT EXISTS recur_freq VARCHAR(20),
    ADD COLUMN IF NOT EXISTS loan_id INTEGER;

ALTER TABLE products
    ADD COLUMN IF NOT EXISTS sku VARCHAR(8),
    ADD COLUMN IF NOT EXISTS name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS unit VARCHAR(20) DEFAULT 'QoP' NOT NULL,
    ADD COLUMN IF NOT EXISTS quantity INTEGER DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS min_level INTEGER DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS unit_cost BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS selling_price BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS stock_cost BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS is_active BOOLEAN DEFAULT TRUE NOT NULL,
    ADD COLUMN IF NOT EXISTS made BOOLEAN DEFAULT FALSE NOT NULL,
    ADD COLUMN IF NOT EXISTS variant VARCHAR(60),
    ADD COLUMN IF NOT EXISTS copy_of_id INTEGER,
    ADD COLUMN IF NOT EXISTS description TEXT,
    ADD COLUMN IF NOT EXISTS tax_rate_id INTEGER,
    ADD COLUMN IF NOT EXISTS type_id INTEGER,
    ADD COLUMN IF NOT EXISTS lead_days INTEGER,
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE proofs
    ADD COLUMN IF NOT EXISTS kind VARCHAR(12),
    ADD COLUMN IF NOT EXISTS record_id INTEGER,
    ADD COLUMN IF NOT EXISTS code VARCHAR(16),
    ADD COLUMN IF NOT EXISTS filename VARCHAR(255),
    ADD COLUMN IF NOT EXISTS mime VARCHAR(100),
    ADD COLUMN IF NOT EXISTS size INTEGER DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS data BYTEA,
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE record_events
    ADD COLUMN IF NOT EXISTS kind VARCHAR(12),
    ADD COLUMN IF NOT EXISTS record_id INTEGER,
    ADD COLUMN IF NOT EXISTS action VARCHAR(20),
    ADD COLUMN IF NOT EXISTS before VARCHAR(200),
    ADD COLUMN IF NOT EXISTS after VARCHAR(200),
    ADD COLUMN IF NOT EXISTS note VARCHAR(200),
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE sales
    ADD COLUMN IF NOT EXISTS number INTEGER,
    ADD COLUMN IF NOT EXISTS txn_no VARCHAR(12),
    ADD COLUMN IF NOT EXISTS customer_name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS sold_on DATE,
    ADD COLUMN IF NOT EXISTS notes VARCHAR(255) DEFAULT '' NOT NULL,
    ADD COLUMN IF NOT EXISTS total BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS paid_amount BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS created_by_id INTEGER,
    ADD COLUMN IF NOT EXISTS partner_id INTEGER,
    ADD COLUMN IF NOT EXISTS status VARCHAR(12),
    ADD COLUMN IF NOT EXISTS status_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS deliver_to VARCHAR(200),
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE seen_marks
    ADD COLUMN IF NOT EXISTS kind VARCHAR(20),
    ADD COLUMN IF NOT EXISTS record_id INTEGER,
    ADD COLUMN IF NOT EXISTS seen_by_id INTEGER,
    ADD COLUMN IF NOT EXISTS seen_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE survey_responses
    ADD COLUMN IF NOT EXISTS survey_id INTEGER,
    ADD COLUMN IF NOT EXISTS answers JSON DEFAULT '{}' NOT NULL,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE transactions
    ADD COLUMN IF NOT EXISTS kind VARCHAR(10),
    ADD COLUMN IF NOT EXISTS category VARCHAR(40),
    ADD COLUMN IF NOT EXISTS description VARCHAR(200),
    ADD COLUMN IF NOT EXISTS amount BIGINT,
    ADD COLUMN IF NOT EXISTS party VARCHAR(120),
    ADD COLUMN IF NOT EXISTS occurred_on DATE,
    ADD COLUMN IF NOT EXISTS source VARCHAR(30),
    ADD COLUMN IF NOT EXISTS source_id INTEGER,
    ADD COLUMN IF NOT EXISTS txn_no VARCHAR(12),
    ADD COLUMN IF NOT EXISTS useful_months INTEGER,
    ADD COLUMN IF NOT EXISTS covers_from DATE,
    ADD COLUMN IF NOT EXISTS created_by_id INTEGER,
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE work_reports
    ADD COLUMN IF NOT EXISTS code VARCHAR(16),
    ADD COLUMN IF NOT EXISTS form_id INTEGER,
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS user_name VARCHAR(160),
    ADD COLUMN IF NOT EXISTS period VARCHAR(10),
    ADD COLUMN IF NOT EXISTS answers JSON DEFAULT '{}' NOT NULL,
    ADD COLUMN IF NOT EXISTS sent_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE business_audit_photos
    ADD COLUMN IF NOT EXISTS code VARCHAR(16),
    ADD COLUMN IF NOT EXISTS audit_id INTEGER,
    ADD COLUMN IF NOT EXISTS target VARCHAR(40) DEFAULT 'general' NOT NULL,
    ADD COLUMN IF NOT EXISTS caption VARCHAR(160),
    ADD COLUMN IF NOT EXISTS size INTEGER,
    ADD COLUMN IF NOT EXISTS data BYTEA,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE business_documents
    ADD COLUMN IF NOT EXISTS title VARCHAR(120),
    ADD COLUMN IF NOT EXISTS note VARCHAR(300),
    ADD COLUMN IF NOT EXISTS filename VARCHAR(255),
    ADD COLUMN IF NOT EXISTS mime VARCHAR(100),
    ADD COLUMN IF NOT EXISTS size INTEGER,
    ADD COLUMN IF NOT EXISTS data BYTEA,
    ADD COLUMN IF NOT EXISTS visibility VARCHAR(10) DEFAULT 'all' NOT NULL,
    ADD COLUMN IF NOT EXISTS employee_id INTEGER,
    ADD COLUMN IF NOT EXISTS uploaded_by_id INTEGER,
    ADD COLUMN IF NOT EXISTS uploaded_by_name VARCHAR(160),
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE order_steps
    ADD COLUMN IF NOT EXISTS sale_id INTEGER,
    ADD COLUMN IF NOT EXISTS status VARCHAR(12),
    ADD COLUMN IF NOT EXISTS at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS emailed_to VARCHAR(120),
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE owner_links
    ADD COLUMN IF NOT EXISTS code VARCHAR(24),
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS person_id INTEGER,
    ADD COLUMN IF NOT EXISTS employee_id INTEGER,
    ADD COLUMN IF NOT EXISTS account_id INTEGER,
    ADD COLUMN IF NOT EXISTS status VARCHAR(10) DEFAULT 'asked' NOT NULL,
    ADD COLUMN IF NOT EXISTS person_name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS person_email VARCHAR(255),
    ADD COLUMN IF NOT EXISTS asked_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS decided_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS decided_by_name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS ended_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS ended_by VARCHAR(10);

ALTER TABLE payment_details
    ADD COLUMN IF NOT EXISTS employee_id INTEGER,
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS kind VARCHAR(40),
    ADD COLUMN IF NOT EXISTS number_secret TEXT,
    ADD COLUMN IF NOT EXISTS shown VARCHAR(40),
    ADD COLUMN IF NOT EXISTS holder VARCHAR(120),
    ADD COLUMN IF NOT EXISTS confirmed BOOLEAN DEFAULT FALSE NOT NULL,
    ADD COLUMN IF NOT EXISTS created_by_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE product_locations
    ADD COLUMN IF NOT EXISTS product_id INTEGER,
    ADD COLUMN IF NOT EXISTS location_id INTEGER,
    ADD COLUMN IF NOT EXISTS quantity INTEGER DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE product_photos
    ADD COLUMN IF NOT EXISTS product_id INTEGER,
    ADD COLUMN IF NOT EXISTS code VARCHAR(16),
    ADD COLUMN IF NOT EXISTS size INTEGER DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS data BYTEA,
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE production_runs
    ADD COLUMN IF NOT EXISTS txn_no VARCHAR(12),
    ADD COLUMN IF NOT EXISTS product_id INTEGER,
    ADD COLUMN IF NOT EXISTS batches INTEGER DEFAULT 1 NOT NULL,
    ADD COLUMN IF NOT EXISTS made INTEGER,
    ADD COLUMN IF NOT EXISTS spoiled INTEGER DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS inputs_cost BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS labour_cost BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS other_cost BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS other_note VARCHAR(120),
    ADD COLUMN IF NOT EXISTS total_cost BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS unit_cost BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS occurred_on DATE,
    ADD COLUMN IF NOT EXISTS note VARCHAR(200),
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS cancelled_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS cancelled_by_id INTEGER,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE recipes
    ADD COLUMN IF NOT EXISTS product_id INTEGER,
    ADD COLUMN IF NOT EXISTS makes INTEGER DEFAULT 1 NOT NULL,
    ADD COLUMN IF NOT EXISTS note VARCHAR(200),
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE salary_payments
    ADD COLUMN IF NOT EXISTS employee_id INTEGER,
    ADD COLUMN IF NOT EXISTS employee_name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS period VARCHAR(7),
    ADD COLUMN IF NOT EXISTS basic BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS bonus BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS net BIGINT,
    ADD COLUMN IF NOT EXISTS paid_on DATE,
    ADD COLUMN IF NOT EXISTS txn_no VARCHAR(12),
    ADD COLUMN IF NOT EXISTS transaction_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_by_id INTEGER,
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE sale_items
    ADD COLUMN IF NOT EXISTS sale_id INTEGER,
    ADD COLUMN IF NOT EXISTS product_id INTEGER,
    ADD COLUMN IF NOT EXISTS product_name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS quantity INTEGER,
    ADD COLUMN IF NOT EXISTS unit_price BIGINT,
    ADD COLUMN IF NOT EXISTS line_total BIGINT,
    ADD COLUMN IF NOT EXISTS list_price BIGINT,
    ADD COLUMN IF NOT EXISTS tax_code VARCHAR(4),
    ADD COLUMN IF NOT EXISTS tax_name VARCHAR(40),
    ADD COLUMN IF NOT EXISTS tax_rate_bp INTEGER,
    ADD COLUMN IF NOT EXISTS tax_amount BIGINT,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE stock_transfers
    ADD COLUMN IF NOT EXISTS product_id INTEGER,
    ADD COLUMN IF NOT EXISTS quantity INTEGER,
    ADD COLUMN IF NOT EXISTS from_name VARCHAR(60),
    ADD COLUMN IF NOT EXISTS to_name VARCHAR(60),
    ADD COLUMN IF NOT EXISTS refill BOOLEAN DEFAULT FALSE NOT NULL,
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE work_report_files
    ADD COLUMN IF NOT EXISTS code VARCHAR(16),
    ADD COLUMN IF NOT EXISTS report_id INTEGER,
    ADD COLUMN IF NOT EXISTS filename VARCHAR(255),
    ADD COLUMN IF NOT EXISTS mime VARCHAR(100),
    ADD COLUMN IF NOT EXISTS size INTEGER,
    ADD COLUMN IF NOT EXISTS data BYTEA,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE owner_transfers
    ADD COLUMN IF NOT EXISTS code VARCHAR(24),
    ADD COLUMN IF NOT EXISTS link_id INTEGER,
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS person_id INTEGER,
    ADD COLUMN IF NOT EXISTS direction VARCHAR(3),
    ADD COLUMN IF NOT EXISTS kind VARCHAR(10),
    ADD COLUMN IF NOT EXISTS status VARCHAR(20),
    ADD COLUMN IF NOT EXISTS note VARCHAR(200),
    ADD COLUMN IF NOT EXISTS business_currency VARCHAR(3),
    ADD COLUMN IF NOT EXISTS business_amount BIGINT,
    ADD COLUMN IF NOT EXISTS business_received BIGINT,
    ADD COLUMN IF NOT EXISTS fee_payer VARCHAR(10),
    ADD COLUMN IF NOT EXISTS person_account_id INTEGER,
    ADD COLUMN IF NOT EXISTS person_currency VARCHAR(3),
    ADD COLUMN IF NOT EXISTS person_amount BIGINT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS created_by_name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS decided_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS decided_by_name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS happened_on DATE,
    ADD COLUMN IF NOT EXISTS business_tx_id INTEGER,
    ADD COLUMN IF NOT EXISTS business_fee_tx_id INTEGER,
    ADD COLUMN IF NOT EXISTS person_transfer_id INTEGER,
    ADD COLUMN IF NOT EXISTS person_fee_tx_id INTEGER,
    ADD COLUMN IF NOT EXISTS undo_asked_by VARCHAR(10),
    ADD COLUMN IF NOT EXISTS undo_asked_by_name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS undo_reason VARCHAR(200),
    ADD COLUMN IF NOT EXISTS undo_asked_at TIMESTAMP WITH TIME ZONE;

ALTER TABLE production_drafts
    ADD COLUMN IF NOT EXISTS recipe_id INTEGER,
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS done INTEGER DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS batches INTEGER DEFAULT 1 NOT NULL,
    ADD COLUMN IF NOT EXISTS lines JSON DEFAULT '[]' NOT NULL,
    ADD COLUMN IF NOT EXISTS costs JSON DEFAULT '[]' NOT NULL,
    ADD COLUMN IF NOT EXISTS made INTEGER,
    ADD COLUMN IF NOT EXISTS spoiled INTEGER,
    ADD COLUMN IF NOT EXISTS occurred_on DATE,
    ADD COLUMN IF NOT EXISTS price BIGINT,
    ADD COLUMN IF NOT EXISTS profit_pct FLOAT,
    ADD COLUMN IF NOT EXISTS business_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;

ALTER TABLE production_uses
    ADD COLUMN IF NOT EXISTS run_id INTEGER,
    ADD COLUMN IF NOT EXISTS product_id INTEGER,
    ADD COLUMN IF NOT EXISTS planned INTEGER DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS quantity INTEGER,
    ADD COLUMN IF NOT EXISTS cost BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE recipe_inputs
    ADD COLUMN IF NOT EXISTS recipe_id INTEGER,
    ADD COLUMN IF NOT EXISTS product_id INTEGER,
    ADD COLUMN IF NOT EXISTS quantity INTEGER,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE stock_movements
    ADD COLUMN IF NOT EXISTS product_id INTEGER,
    ADD COLUMN IF NOT EXISTS kind VARCHAR(20),
    ADD COLUMN IF NOT EXISTS txn_no VARCHAR(12),
    ADD COLUMN IF NOT EXISTS quantity INTEGER,
    ADD COLUMN IF NOT EXISTS unit_cost BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS total_cost BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS occurred_on DATE,
    ADD COLUMN IF NOT EXISTS note VARCHAR(255),
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS location_id INTEGER,
    ADD COLUMN IF NOT EXISTS production_id INTEGER,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE stock_returns
    ADD COLUMN IF NOT EXISTS kind VARCHAR(10),
    ADD COLUMN IF NOT EXISTS txn_no VARCHAR(12),
    ADD COLUMN IF NOT EXISTS sale_id INTEGER,
    ADD COLUMN IF NOT EXISTS purchase_id INTEGER,
    ADD COLUMN IF NOT EXISTS occurred_on DATE,
    ADD COLUMN IF NOT EXISTS reason VARCHAR(200) DEFAULT '' NOT NULL,
    ADD COLUMN IF NOT EXISTS refund BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS credited BIGINT,
    ADD COLUMN IF NOT EXISTS user_id INTEGER,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

ALTER TABLE return_lines
    ADD COLUMN IF NOT EXISTS return_id INTEGER,
    ADD COLUMN IF NOT EXISTS sale_item_id INTEGER,
    ADD COLUMN IF NOT EXISTS product_id INTEGER,
    ADD COLUMN IF NOT EXISTS product_name VARCHAR(120),
    ADD COLUMN IF NOT EXISTS quantity INTEGER,
    ADD COLUMN IF NOT EXISTS unit_price BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS cost BIGINT DEFAULT 0 NOT NULL,
    ADD COLUMN IF NOT EXISTS business_id INTEGER;

-- Added without NOT NULL when missing (the app always fills them; rows already there have nothing to put):
-- announcements.title, announcements.starts_on, blog_posts.slug, blog_posts.title, businesses.name, businesses.username, fx_rates.per_cad, insight_texts.owner, insight_texts.lang, insight_texts.signature, insight_texts.words, login_codes.token, login_codes.kind, login_codes.account_id, login_codes.code_hash, login_codes.expires_at, news_subscribers.email, news_subscribers.token, personal_users.name, personal_users.email, personal_users.password, personal_users.username, platform_admins.email, platform_admins.password_hash, platform_notifications.key, platform_notifications.title, business_feature_payments.business_id, business_feature_payments.feature, business_feature_payments.starts_on, business_feature_payments.ends_on, business_feature_payments.months, business_feature_payments.renew_day, locations.name, locations.business_id, partners.name, partners.business_id, personal_accounts.user_id, personal_accounts.name, personal_accounts.type, personal_accounts.currency, personal_accounts.last_four, personal_feature_payments.personal_user_id, personal_feature_payments.feature, personal_feature_payments.starts_on, personal_feature_payments.ends_on, personal_feature_payments.months, personal_feature_payments.renew_day, personal_goals.user_id, personal_goals.amount, personal_goals.created_on, personal_journal_entries.user_id, personal_journal_entries.title, personal_journal_entries.body, personal_journal_entries.mood, personal_loans.user_id, personal_loans.person, personal_loans.direction, personal_loans.currency, personal_loans.principal, personal_loans.start_date, personal_loans.due_date, personal_notifications.user_id, personal_notifications.kind, personal_notifications.title, personal_password_resets.email, personal_profile_photos.user_id, personal_profile_photos.mime, personal_profile_photos.data, personal_properties.user_id, personal_properties.kind, personal_properties.currency, personal_properties.purchase_value, personal_properties.current_value, personal_properties.location, personal_properties.acquired_on, personal_settings.user_id, personal_settings.base_currency, personal_subscription_payments.start_month, personal_subscription_payments.amount, personal_subscription_payments.paid_on, personal_trackers.user_id, personal_trackers.code, personal_trackers.title, personal_trackers.currency, product_types.name, product_types.business_id, quotes.text, rental_items.name, rental_items.acquired_on, rental_items.business_id, subscription_payments.business_id, subscription_payments.start_month, subscription_payments.amount, subscription_payments.paid_on, surveys.title, surveys.token, surveys.business_id, tax_rates.name, tax_rates.business_id, trackers.code, trackers.title, trackers.business_id, txn_counters.prefix, txn_counters.business_id, users.username, users.full_name, users.password_hash, users.business_id, weekly_reports.code, weekly_reports.week_start, weekly_reports.week_end, weekly_reports.data, weekly_reports.business_id, work_report_forms.code, work_report_forms.title, work_report_forms.business_id, api_tokens.token_hash, api_tokens.user_id, api_tokens.business_id, api_tokens.password_mark, api_tokens.expires_at, attendance.user_name, attendance.day, attendance.business_id, audit_logs.action, audit_logs.business_id, business_audits.title, business_audits.token, business_audits.business_id, business_goals.amount, business_goals.target_date, business_goals.started_on, business_goals.business_id, business_offline_sessions.code, business_offline_sessions.business_id, business_offline_sessions.user_name, download_codes.code_hash, download_codes.last4, download_codes.label, employees.first_name, employees.last_name, employees.job_title, employees.business_id, finance_settings.cash_set_at, finance_settings.business_id, message_reads.user_id, message_reads.business_id, messages.sender_name, messages.body, messages.business_id, notifications.user_id, notifications.key, notifications.title, notifications.business_id, personal_property_documents.user_id, personal_property_documents.property_id, personal_property_documents.filename, personal_property_documents.size, personal_property_documents.data, personal_transactions.user_id, personal_transactions.account_id, personal_transactions.date, personal_transactions.amount, personal_transactions.type, personal_transactions.note, products.sku, products.name, products.business_id, proofs.kind, proofs.record_id, proofs.code, proofs.filename, proofs.mime, proofs.data, proofs.business_id, record_events.kind, record_events.record_id, record_events.action, record_events.business_id, sales.number, sales.customer_name, sales.sold_on, sales.business_id, seen_marks.kind, seen_marks.record_id, seen_marks.business_id, survey_responses.survey_id, survey_responses.business_id, transactions.kind, transactions.category, transactions.description, transactions.amount, transactions.occurred_on, transactions.business_id, work_reports.code, work_reports.form_id, work_reports.user_id, work_reports.period, work_reports.business_id, business_audit_photos.code, business_audit_photos.audit_id, business_audit_photos.size, business_audit_photos.data, business_audit_photos.business_id, business_documents.title, business_documents.filename, business_documents.mime, business_documents.size, business_documents.data, business_documents.business_id, order_steps.sale_id, order_steps.status, order_steps.at, order_steps.business_id, owner_links.code, owner_links.business_id, owner_links.person_name, payment_details.kind, payment_details.number_secret, payment_details.shown, payment_details.business_id, product_locations.product_id, product_locations.location_id, product_locations.business_id, product_photos.product_id, product_photos.code, product_photos.data, product_photos.business_id, production_runs.product_id, production_runs.made, production_runs.occurred_on, production_runs.business_id, recipes.product_id, recipes.business_id, salary_payments.employee_name, salary_payments.period, salary_payments.net, salary_payments.paid_on, salary_payments.business_id, sale_items.sale_id, sale_items.product_name, sale_items.quantity, sale_items.unit_price, sale_items.line_total, sale_items.business_id, stock_transfers.product_id, stock_transfers.quantity, stock_transfers.from_name, stock_transfers.to_name, stock_transfers.business_id, work_report_files.code, work_report_files.report_id, work_report_files.filename, work_report_files.mime, work_report_files.size, work_report_files.data, work_report_files.business_id, owner_transfers.code, owner_transfers.link_id, owner_transfers.business_id, owner_transfers.direction, owner_transfers.kind, owner_transfers.status, owner_transfers.business_currency, owner_transfers.business_amount, owner_transfers.created_by_name, production_drafts.recipe_id, production_drafts.business_id, production_uses.run_id, production_uses.product_id, production_uses.quantity, production_uses.business_id, recipe_inputs.recipe_id, recipe_inputs.product_id, recipe_inputs.quantity, recipe_inputs.business_id, stock_movements.product_id, stock_movements.kind, stock_movements.quantity, stock_movements.occurred_on, stock_movements.business_id, stock_returns.kind, stock_returns.occurred_on, stock_returns.business_id, return_lines.return_id, return_lines.product_name, return_lines.quantity, return_lines.business_id

-- =====================================================================  3. Columns made long enough

DO $$
DECLARE r record;
BEGIN
    FOR r IN
        SELECT i.table_name, i.column_name, w.len, i.character_maximum_length AS now_len
        FROM (VALUES
            ('announcements', 'kind', 12),
            ('announcements', 'title', 100),
            ('announcements', 'body', 600),
            ('announcements', 'title_fr', 100),
            ('announcements', 'body_fr', 600),
            ('blog_posts', 'slug', 80),
            ('blog_posts', 'title', 160),
            ('blog_posts', 'summary', 300),
            ('blog_posts', 'category', 40),
            ('blog_posts', 'author_name', 80),
            ('blog_posts', 'author_role', 80),
            ('blog_posts', 'business_name', 120),
            ('blog_posts', 'title_fr', 160),
            ('blog_posts', 'summary_fr', 300),
            ('businesses', 'name', 120),
            ('businesses', 'username', 30),
            ('businesses', 'currency', 3),
            ('businesses', 'contact_phone', 40),
            ('businesses', 'contact_email', 255),
            ('businesses', 'contact_address', 255),
            ('businesses', 'tax_id', 40),
            ('businesses', 'country', 2),
            ('businesses', 'receipt_footer', 200),
            ('businesses', 'timezone', 64),
            ('businesses', 'chat_mine', 7),
            ('businesses', 'chat_theirs', 16),
            ('businesses', 'chat_bg', 16),
            ('businesses', 'bar_color', 7),
            ('businesses', 'color_primary', 7),
            ('businesses', 'color_second', 7),
            ('businesses', 'color_third', 7),
            ('businesses', 'share_text', 200),
            ('businesses', 'off_reason', 20),
            ('businesses', 'branch_name', 40),
            ('businesses', 'branch_slug', 20),
            ('businesses', 'ai_terms_by', 120),
            ('fx_rates', 'code', 3),
            ('insight_texts', 'owner', 30),
            ('insight_texts', 'lang', 5),
            ('insight_texts', 'signature', 32),
            ('login_codes', 'token', 64),
            ('login_codes', 'kind', 10),
            ('login_codes', 'code_hash', 64),
            ('login_codes', 'next_url', 500),
            ('news_subscribers', 'email', 255),
            ('news_subscribers', 'lang', 5),
            ('news_subscribers', 'token', 40),
            ('personal_users', 'name', 120),
            ('personal_users', 'email', 255),
            ('personal_users', 'password', 255),
            ('personal_users', 'username', 40),
            ('personal_users', 'timezone', 64),
            ('personal_users', 'timezone_chosen', 64),
            ('personal_users', 'heir_email', 255),
            ('personal_users', 'heir_dial', 6),
            ('personal_users', 'heir_phone', 15),
            ('personal_users', 'off_reason', 20),
            ('platform_admins', 'email', 255),
            ('platform_admins', 'full_name', 120),
            ('platform_admins', 'password_hash', 255),
            ('platform_notifications', 'kind', 20),
            ('platform_notifications', 'key', 80),
            ('platform_notifications', 'title', 160),
            ('platform_notifications', 'body', 400),
            ('platform_notifications', 'link', 200),
            ('platform_settings', 'key', 60),
            ('platform_settings', 'updated_by', 255),
            ('rate_hits', 'key', 80),
            ('schema_marks', 'name', 80),
            ('submit_once', 'key', 96),
            ('business_feature_payments', 'feature', 20),
            ('business_feature_payments', 'method', 40),
            ('business_feature_payments', 'note', 255),
            ('business_feature_payments', 'recorded_by_name', 255),
            ('business_feature_payments', 'currency', 3),
            ('locations', 'name', 60),
            ('partners', 'name', 120),
            ('partners', 'kind', 30),
            ('partners', 'phone', 40),
            ('partners', 'email', 120),
            ('partners', 'address', 200),
            ('partners', 'note', 200),
            ('personal_accounts', 'name', 120),
            ('personal_accounts', 'type', 20),
            ('personal_accounts', 'currency', 3),
            ('personal_accounts', 'last_four', 12),
            ('personal_feature_payments', 'feature', 20),
            ('personal_feature_payments', 'method', 40),
            ('personal_feature_payments', 'note', 255),
            ('personal_feature_payments', 'recorded_by_name', 255),
            ('personal_feature_payments', 'currency', 3),
            ('personal_journal_entries', 'title', 200),
            ('personal_journal_entries', 'mood', 32),
            ('personal_loans', 'person', 120),
            ('personal_loans', 'direction', 20),
            ('personal_loans', 'currency', 3),
            ('personal_loans', 'status', 20),
            ('personal_notifications', 'kind', 32),
            ('personal_notifications', 'level', 10),
            ('personal_notifications', 'title', 160),
            ('personal_notifications', 'body', 400),
            ('personal_notifications', 'endpoint', 60),
            ('personal_notifications', 'dedupe_key', 120),
            ('personal_password_resets', 'email', 255),
            ('personal_password_resets', 'pw_tail', 12),
            ('personal_profile_photos', 'mime', 20),
            ('personal_properties', 'kind', 20),
            ('personal_properties', 'currency', 3),
            ('personal_properties', 'location', 160),
            ('personal_settings', 'base_currency', 3),
            ('personal_subscription_payments', 'person_name', 120),
            ('personal_subscription_payments', 'person_email', 255),
            ('personal_subscription_payments', 'start_month', 7),
            ('personal_subscription_payments', 'method', 30),
            ('personal_subscription_payments', 'note', 200),
            ('personal_subscription_payments', 'recorded_by_name', 255),
            ('personal_subscription_payments', 'currency', 3),
            ('personal_trackers', 'code', 12),
            ('personal_trackers', 'title', 80),
            ('personal_trackers', 'currency', 3),
            ('product_types', 'name', 60),
            ('product_types', 'note', 160),
            ('quotes', 'text', 400),
            ('quotes', 'author', 120),
            ('quotes', 'created_by_name', 160),
            ('rental_items', 'kind', 10),
            ('rental_items', 'name', 120),
            ('rental_items', 'rate_unit', 8),
            ('rental_items', 'note', 200),
            ('subscription_payments', 'start_month', 7),
            ('subscription_payments', 'method', 30),
            ('subscription_payments', 'note', 200),
            ('subscription_payments', 'recorded_by_name', 255),
            ('subscription_payments', 'currency', 3),
            ('surveys', 'title', 120),
            ('surveys', 'intro', 600),
            ('surveys', 'token', 16),
            ('surveys', 'created_by_name', 160),
            ('tax_rates', 'code', 4),
            ('tax_rates', 'name', 40),
            ('trackers', 'code', 12),
            ('trackers', 'title', 80),
            ('trackers', 'created_by_name', 160),
            ('txn_counters', 'prefix', 5),
            ('users', 'username', 64),
            ('users', 'full_name', 120),
            ('users', 'email', 255),
            ('users', 'phone', 40),
            ('users', 'password_hash', 255),
            ('users', 'role', 20),
            ('users', 'last_device', 10),
            ('users', 'session_key', 32),
            ('weekly_reports', 'code', 16),
            ('weekly_reports', 'reviewed_by_name', 160),
            ('work_report_forms', 'code', 16),
            ('work_report_forms', 'title', 120),
            ('work_report_forms', 'frequency', 10),
            ('work_report_forms', 'draft', 10),
            ('work_report_forms', 'created_by_name', 160),
            ('api_tokens', 'token_hash', 64),
            ('api_tokens', 'device', 80),
            ('api_tokens', 'password_mark', 16),
            ('attendance', 'user_name', 120),
            ('attendance', 'clock_out_by', 120),
            ('audit_logs', 'action', 64),
            ('audit_logs', 'ip_address', 45),
            ('business_audits', 'title', 120),
            ('business_audits', 'note', 600),
            ('business_audits', 'token', 16),
            ('business_audits', 'status', 10),
            ('business_audits', 'created_by_name', 160),
            ('business_audits', 'assigned_name', 120),
            ('business_audits', 'auditor_name', 120),
            ('business_audits', 'auditor_detail', 160),
            ('business_audits', 'applied_by_name', 160),
            ('business_audits', 'reviewed_by_name', 160),
            ('business_offline_sessions', 'code', 24),
            ('business_offline_sessions', 'user_name', 120),
            ('business_offline_sessions', 'status', 10),
            ('business_offline_sessions', 'ended_by_name', 120),
            ('download_codes', 'code_hash', 64),
            ('download_codes', 'last4', 4),
            ('download_codes', 'label', 120),
            ('download_codes', 'shared_by', 120),
            ('download_codes', 'created_by', 120),
            ('employees', 'first_name', 60),
            ('employees', 'last_name', 60),
            ('employees', 'email', 255),
            ('employees', 'phone', 40),
            ('employees', 'job_title', 80),
            ('employees', 'status', 20),
            ('messages', 'sender_name', 120),
            ('notifications', 'kind', 20),
            ('notifications', 'key', 80),
            ('notifications', 'title', 160),
            ('notifications', 'body', 400),
            ('notifications', 'link', 200),
            ('personal_property_documents', 'filename', 255),
            ('personal_transactions', 'type', 20),
            ('personal_transactions', 'category', 120),
            ('personal_transactions', 'note', 255),
            ('personal_transactions', 'recur_freq', 20),
            ('products', 'sku', 8),
            ('products', 'name', 120),
            ('products', 'unit', 20),
            ('products', 'variant', 60),
            ('proofs', 'kind', 12),
            ('proofs', 'code', 16),
            ('proofs', 'filename', 255),
            ('proofs', 'mime', 100),
            ('record_events', 'kind', 12),
            ('record_events', 'action', 20),
            ('record_events', 'before', 200),
            ('record_events', 'after', 200),
            ('record_events', 'note', 200),
            ('sales', 'txn_no', 12),
            ('sales', 'customer_name', 120),
            ('sales', 'notes', 255),
            ('sales', 'status', 12),
            ('sales', 'deliver_to', 200),
            ('seen_marks', 'kind', 20),
            ('transactions', 'kind', 10),
            ('transactions', 'category', 40),
            ('transactions', 'description', 200),
            ('transactions', 'party', 120),
            ('transactions', 'source', 30),
            ('transactions', 'txn_no', 12),
            ('work_reports', 'code', 16),
            ('work_reports', 'user_name', 160),
            ('work_reports', 'period', 10),
            ('business_audit_photos', 'code', 16),
            ('business_audit_photos', 'target', 40),
            ('business_audit_photos', 'caption', 160),
            ('business_documents', 'title', 120),
            ('business_documents', 'note', 300),
            ('business_documents', 'filename', 255),
            ('business_documents', 'mime', 100),
            ('business_documents', 'visibility', 10),
            ('business_documents', 'uploaded_by_name', 160),
            ('order_steps', 'status', 12),
            ('order_steps', 'emailed_to', 120),
            ('owner_links', 'code', 24),
            ('owner_links', 'status', 10),
            ('owner_links', 'person_name', 120),
            ('owner_links', 'person_email', 255),
            ('owner_links', 'decided_by_name', 120),
            ('owner_links', 'ended_by', 10),
            ('payment_details', 'kind', 40),
            ('payment_details', 'shown', 40),
            ('payment_details', 'holder', 120),
            ('product_photos', 'code', 16),
            ('production_runs', 'txn_no', 12),
            ('production_runs', 'other_note', 120),
            ('production_runs', 'note', 200),
            ('recipes', 'note', 200),
            ('salary_payments', 'employee_name', 120),
            ('salary_payments', 'period', 7),
            ('salary_payments', 'txn_no', 12),
            ('sale_items', 'product_name', 120),
            ('sale_items', 'tax_code', 4),
            ('sale_items', 'tax_name', 40),
            ('stock_transfers', 'from_name', 60),
            ('stock_transfers', 'to_name', 60),
            ('work_report_files', 'code', 16),
            ('work_report_files', 'filename', 255),
            ('work_report_files', 'mime', 100),
            ('owner_transfers', 'code', 24),
            ('owner_transfers', 'direction', 3),
            ('owner_transfers', 'kind', 10),
            ('owner_transfers', 'status', 20),
            ('owner_transfers', 'note', 200),
            ('owner_transfers', 'business_currency', 3),
            ('owner_transfers', 'fee_payer', 10),
            ('owner_transfers', 'person_currency', 3),
            ('owner_transfers', 'created_by_name', 120),
            ('owner_transfers', 'decided_by_name', 120),
            ('owner_transfers', 'undo_asked_by', 10),
            ('owner_transfers', 'undo_asked_by_name', 120),
            ('owner_transfers', 'undo_reason', 200),
            ('stock_movements', 'kind', 20),
            ('stock_movements', 'txn_no', 12),
            ('stock_movements', 'note', 255),
            ('stock_returns', 'kind', 10),
            ('stock_returns', 'txn_no', 12),
            ('stock_returns', 'reason', 200),
            ('return_lines', 'product_name', 120)
        ) AS w(tbl, col, len)
        JOIN information_schema.columns i
          ON i.table_schema = current_schema() AND i.table_name = w.tbl AND i.column_name = w.col
        WHERE i.data_type = 'character varying' AND i.character_maximum_length < w.len
    LOOP
        EXECUTE format('ALTER TABLE %I ALTER COLUMN %I TYPE varchar(%s)', r.table_name, r.column_name, r.len);
        RAISE NOTICE 'Made longer: %.% (% -> % characters)', r.table_name, r.column_name, r.now_len, r.len;
    END LOOP;
    FOR r IN
        SELECT i.table_name, i.column_name
        FROM (VALUES
            ('blog_posts', 'body'),
            ('blog_posts', 'body_fr'),
            ('insight_texts', 'words'),
            ('platform_settings', 'value'),
            ('personal_journal_entries', 'body'),
            ('weekly_reports', 'data'),
            ('weekly_reports', 'shared_with'),
            ('audit_logs', 'details'),
            ('messages', 'body'),
            ('products', 'description'),
            ('payment_details', 'number_secret')
        ) AS w(tbl, col)
        JOIN information_schema.columns i
          ON i.table_schema = current_schema() AND i.table_name = w.tbl AND i.column_name = w.col
        WHERE i.data_type = 'character varying'
    LOOP
        EXECUTE format('ALTER TABLE %I ALTER COLUMN %I TYPE text', r.table_name, r.column_name);
        RAISE NOTICE 'Made unlimited: %.%', r.table_name, r.column_name;
    END LOOP;
    FOR r IN
        SELECT i.table_name, i.column_name
        FROM (VALUES
            ('businesses', 'monthly_fee'),
            ('businesses', 'credit_most'),
            ('businesses', 'changed_ms'),
            ('personal_users', 'monthly_fee'),
            ('business_feature_payments', 'amount'),
            ('personal_feature_payments', 'amount'),
            ('personal_subscription_payments', 'amount'),
            ('rental_items', 'rate'),
            ('rental_items', 'cost'),
            ('subscription_payments', 'amount'),
            ('business_goals', 'amount'),
            ('employees', 'salary'),
            ('finance_settings', 'cash_on_hand'),
            ('finance_settings', 'debts'),
            ('products', 'unit_cost'),
            ('products', 'selling_price'),
            ('products', 'stock_cost'),
            ('sales', 'total'),
            ('sales', 'paid_amount'),
            ('transactions', 'amount'),
            ('production_runs', 'inputs_cost'),
            ('production_runs', 'labour_cost'),
            ('production_runs', 'other_cost'),
            ('production_runs', 'total_cost'),
            ('production_runs', 'unit_cost'),
            ('salary_payments', 'basic'),
            ('salary_payments', 'bonus'),
            ('salary_payments', 'net'),
            ('sale_items', 'unit_price'),
            ('sale_items', 'line_total'),
            ('sale_items', 'list_price'),
            ('sale_items', 'tax_amount'),
            ('owner_transfers', 'business_amount'),
            ('owner_transfers', 'business_received'),
            ('production_drafts', 'price'),
            ('production_uses', 'cost'),
            ('stock_movements', 'unit_cost'),
            ('stock_movements', 'total_cost'),
            ('stock_returns', 'refund'),
            ('stock_returns', 'credited'),
            ('return_lines', 'unit_price'),
            ('return_lines', 'cost')
        ) AS w(tbl, col)
        JOIN information_schema.columns i
          ON i.table_schema = current_schema() AND i.table_name = w.tbl AND i.column_name = w.col
        WHERE i.data_type IN ('integer', 'smallint')
    LOOP
        EXECUTE format('ALTER TABLE %I ALTER COLUMN %I TYPE bigint', r.table_name, r.column_name);
        RAISE NOTICE 'Made bigger: %.% (bigint)', r.table_name, r.column_name;
    END LOOP;
END $$;

-- =====================================================================  4. Unique rules and links between tables

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('businesses', 'f', ARRAY['parent_id']::text[]) THEN
        ALTER TABLE businesses ADD FOREIGN KEY (parent_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link businesses(parent_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('insight_texts', 'u', ARRAY['owner', 'lang']::text[]) THEN
        ALTER TABLE insight_texts ADD CONSTRAINT uq_insight_texts_owner_lang UNIQUE (owner, lang);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on insight_texts(owner, lang): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('platform_notifications', 'u', ARRAY['key']::text[]) THEN
        ALTER TABLE platform_notifications ADD UNIQUE (key);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on platform_notifications(key): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('business_feature_payments', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE business_feature_payments ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link business_feature_payments(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('locations', 'u', ARRAY['business_id', 'name']::text[]) THEN
        ALTER TABLE locations ADD CONSTRAINT uq_locations_business_name UNIQUE (business_id, name);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on locations(business_id, name): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('locations', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE locations ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link locations(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('partners', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE partners ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link partners(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('personal_accounts', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE personal_accounts ADD FOREIGN KEY (user_id) REFERENCES personal_users (id);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link personal_accounts(user_id) -> personal_users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('personal_feature_payments', 'f', ARRAY['personal_user_id']::text[]) THEN
        ALTER TABLE personal_feature_payments ADD FOREIGN KEY (personal_user_id) REFERENCES personal_users (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link personal_feature_payments(personal_user_id) -> personal_users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('personal_goals', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE personal_goals ADD FOREIGN KEY (user_id) REFERENCES personal_users (id);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link personal_goals(user_id) -> personal_users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('personal_journal_entries', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE personal_journal_entries ADD FOREIGN KEY (user_id) REFERENCES personal_users (id);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link personal_journal_entries(user_id) -> personal_users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('personal_loans', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE personal_loans ADD FOREIGN KEY (user_id) REFERENCES personal_users (id);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link personal_loans(user_id) -> personal_users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('personal_notifications', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE personal_notifications ADD FOREIGN KEY (user_id) REFERENCES personal_users (id);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link personal_notifications(user_id) -> personal_users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('personal_notifications', 'u', ARRAY['user_id', 'dedupe_key']::text[]) THEN
        ALTER TABLE personal_notifications ADD CONSTRAINT uq_personal_notifications_user_key UNIQUE (user_id, dedupe_key);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on personal_notifications(user_id, dedupe_key): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('personal_password_resets', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE personal_password_resets ADD FOREIGN KEY (user_id) REFERENCES personal_users (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link personal_password_resets(user_id) -> personal_users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('personal_profile_photos', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE personal_profile_photos ADD FOREIGN KEY (user_id) REFERENCES personal_users (id);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link personal_profile_photos(user_id) -> personal_users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('personal_properties', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE personal_properties ADD FOREIGN KEY (user_id) REFERENCES personal_users (id);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link personal_properties(user_id) -> personal_users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('personal_settings', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE personal_settings ADD FOREIGN KEY (user_id) REFERENCES personal_users (id);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link personal_settings(user_id) -> personal_users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('personal_subscription_payments', 'f', ARRAY['recorded_by_id']::text[]) THEN
        ALTER TABLE personal_subscription_payments ADD FOREIGN KEY (recorded_by_id) REFERENCES platform_admins (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link personal_subscription_payments(recorded_by_id) -> platform_admins: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('personal_subscription_payments', 'f', ARRAY['personal_user_id']::text[]) THEN
        ALTER TABLE personal_subscription_payments ADD FOREIGN KEY (personal_user_id) REFERENCES personal_users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link personal_subscription_payments(personal_user_id) -> personal_users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('personal_trackers', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE personal_trackers ADD FOREIGN KEY (user_id) REFERENCES personal_users (id);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link personal_trackers(user_id) -> personal_users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('product_types', 'u', ARRAY['business_id', 'name']::text[]) THEN
        ALTER TABLE product_types ADD UNIQUE (business_id, name);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on product_types(business_id, name): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('product_types', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE product_types ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link product_types(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('quotes', 'f', ARRAY['personal_user_id']::text[]) THEN
        ALTER TABLE quotes ADD FOREIGN KEY (personal_user_id) REFERENCES personal_users (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link quotes(personal_user_id) -> personal_users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('quotes', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE quotes ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link quotes(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('rental_items', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE rental_items ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link rental_items(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('rental_items', 'u', ARRAY['business_id', 'name']::text[]) THEN
        ALTER TABLE rental_items ADD CONSTRAINT uq_rental_item_name UNIQUE (business_id, name);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on rental_items(business_id, name): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('subscription_payments', 'f', ARRAY['recorded_by_id']::text[]) THEN
        ALTER TABLE subscription_payments ADD FOREIGN KEY (recorded_by_id) REFERENCES platform_admins (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link subscription_payments(recorded_by_id) -> platform_admins: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('subscription_payments', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE subscription_payments ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link subscription_payments(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('surveys', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE surveys ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link surveys(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('tax_rates', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE tax_rates ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link tax_rates(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('trackers', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE trackers ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link trackers(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('txn_counters', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE txn_counters ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link txn_counters(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('txn_counters', 'u', ARRAY['business_id', 'prefix']::text[]) THEN
        ALTER TABLE txn_counters ADD CONSTRAINT uq_txn_counters_business_prefix UNIQUE (business_id, prefix);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on txn_counters(business_id, prefix): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('users', 'f', ARRAY['person_id']::text[]) THEN
        ALTER TABLE users ADD FOREIGN KEY (person_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link users(person_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('users', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE users ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link users(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('users', 'u', ARRAY['business_id', 'username']::text[]) THEN
        ALTER TABLE users ADD CONSTRAINT uq_users_business_username UNIQUE (business_id, username);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on users(business_id, username): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('weekly_reports', 'u', ARRAY['business_id', 'week_end']::text[]) THEN
        ALTER TABLE weekly_reports ADD CONSTRAINT uq_weekly_reports_business_week UNIQUE (business_id, week_end);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on weekly_reports(business_id, week_end): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('weekly_reports', 'u', ARRAY['code']::text[]) THEN
        ALTER TABLE weekly_reports ADD UNIQUE (code);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on weekly_reports(code): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('weekly_reports', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE weekly_reports ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link weekly_reports(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('work_report_forms', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE work_report_forms ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link work_report_forms(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('api_tokens', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE api_tokens ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link api_tokens(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('api_tokens', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE api_tokens ADD FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link api_tokens(user_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('attendance', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE attendance ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link attendance(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('attendance', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE attendance ADD FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link attendance(user_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('audit_logs', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE audit_logs ADD FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link audit_logs(user_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('audit_logs', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE audit_logs ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link audit_logs(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('business_audits', 'f', ARRAY['auditor_id']::text[]) THEN
        ALTER TABLE business_audits ADD FOREIGN KEY (auditor_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link business_audits(auditor_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('business_audits', 'f', ARRAY['assigned_id']::text[]) THEN
        ALTER TABLE business_audits ADD FOREIGN KEY (assigned_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link business_audits(assigned_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('business_audits', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE business_audits ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link business_audits(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('business_goals', 'f', ARRAY['created_by_id']::text[]) THEN
        ALTER TABLE business_goals ADD FOREIGN KEY (created_by_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link business_goals(created_by_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('business_goals', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE business_goals ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link business_goals(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('business_offline_sessions', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE business_offline_sessions ADD FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link business_offline_sessions(user_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('business_offline_sessions', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE business_offline_sessions ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link business_offline_sessions(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('download_codes', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE download_codes ADD FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link download_codes(user_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('download_codes', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE download_codes ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link download_codes(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('employees', 'f', ARRAY['manager_id']::text[]) THEN
        ALTER TABLE employees ADD FOREIGN KEY (manager_id) REFERENCES employees (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link employees(manager_id) -> employees: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('employees', 'u', ARRAY['user_id']::text[]) THEN
        ALTER TABLE employees ADD UNIQUE (user_id);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on employees(user_id): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('employees', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE employees ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link employees(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('employees', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE employees ADD FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link employees(user_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('finance_settings', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE finance_settings ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link finance_settings(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('finance_settings', 'f', ARRAY['updated_by_id']::text[]) THEN
        ALTER TABLE finance_settings ADD FOREIGN KEY (updated_by_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link finance_settings(updated_by_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('finance_settings', 'u', ARRAY['business_id']::text[]) THEN
        ALTER TABLE finance_settings ADD CONSTRAINT uq_finance_settings_business UNIQUE (business_id);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on finance_settings(business_id): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('message_reads', 'u', ARRAY['user_id', 'peer_id']::text[]) THEN
        ALTER TABLE message_reads ADD CONSTRAINT uq_message_reads_user_peer UNIQUE (user_id, peer_id);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on message_reads(user_id, peer_id): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('message_reads', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE message_reads ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link message_reads(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('message_reads', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE message_reads ADD FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link message_reads(user_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('messages', 'f', ARRAY['reply_to_id']::text[]) THEN
        ALTER TABLE messages ADD FOREIGN KEY (reply_to_id) REFERENCES messages (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link messages(reply_to_id) -> messages: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('messages', 'f', ARRAY['sender_id']::text[]) THEN
        ALTER TABLE messages ADD FOREIGN KEY (sender_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link messages(sender_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('messages', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE messages ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link messages(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('messages', 'f', ARRAY['recipient_id']::text[]) THEN
        ALTER TABLE messages ADD FOREIGN KEY (recipient_id) REFERENCES users (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link messages(recipient_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('notifications', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE notifications ADD FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link notifications(user_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('notifications', 'u', ARRAY['user_id', 'key']::text[]) THEN
        ALTER TABLE notifications ADD CONSTRAINT uq_notifications_user_key UNIQUE (user_id, key);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on notifications(user_id, key): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('notifications', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE notifications ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link notifications(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('personal_property_documents', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE personal_property_documents ADD FOREIGN KEY (user_id) REFERENCES personal_users (id);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link personal_property_documents(user_id) -> personal_users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('personal_property_documents', 'f', ARRAY['property_id']::text[]) THEN
        ALTER TABLE personal_property_documents ADD FOREIGN KEY (property_id) REFERENCES personal_properties (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link personal_property_documents(property_id) -> personal_properties: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('personal_transactions', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE personal_transactions ADD FOREIGN KEY (user_id) REFERENCES personal_users (id);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link personal_transactions(user_id) -> personal_users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('personal_transactions', 'f', ARRAY['loan_id']::text[]) THEN
        ALTER TABLE personal_transactions ADD CONSTRAINT fk_personal_transactions_loan_id FOREIGN KEY (loan_id) REFERENCES personal_loans (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link personal_transactions(loan_id) -> personal_loans: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('personal_transactions', 'f', ARRAY['account_id']::text[]) THEN
        ALTER TABLE personal_transactions ADD FOREIGN KEY (account_id) REFERENCES personal_accounts (id);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link personal_transactions(account_id) -> personal_accounts: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('products', 'u', ARRAY['business_id', 'sku']::text[]) THEN
        ALTER TABLE products ADD CONSTRAINT uq_products_business_sku UNIQUE (business_id, sku);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on products(business_id, sku): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('products', 'f', ARRAY['type_id']::text[]) THEN
        ALTER TABLE products ADD FOREIGN KEY (type_id) REFERENCES product_types (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link products(type_id) -> product_types: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('products', 'f', ARRAY['copy_of_id']::text[]) THEN
        ALTER TABLE products ADD FOREIGN KEY (copy_of_id) REFERENCES products (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link products(copy_of_id) -> products: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('products', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE products ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link products(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('products', 'f', ARRAY['tax_rate_id']::text[]) THEN
        ALTER TABLE products ADD FOREIGN KEY (tax_rate_id) REFERENCES tax_rates (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link products(tax_rate_id) -> tax_rates: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('products', 'u', ARRAY['business_id', 'name', 'made']::text[]) THEN
        ALTER TABLE products ADD CONSTRAINT uq_products_business_name UNIQUE (business_id, name, made);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on products(business_id, name, made): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('proofs', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE proofs ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link proofs(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('proofs', 'u', ARRAY['code']::text[]) THEN
        ALTER TABLE proofs ADD UNIQUE (code);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on proofs(code): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('proofs', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE proofs ADD FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link proofs(user_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('record_events', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE record_events ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link record_events(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('record_events', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE record_events ADD FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link record_events(user_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('sales', 'u', ARRAY['business_id', 'number']::text[]) THEN
        ALTER TABLE sales ADD CONSTRAINT uq_sales_business_number UNIQUE (business_id, number);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on sales(business_id, number): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('sales', 'f', ARRAY['created_by_id']::text[]) THEN
        ALTER TABLE sales ADD FOREIGN KEY (created_by_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link sales(created_by_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('sales', 'f', ARRAY['partner_id']::text[]) THEN
        ALTER TABLE sales ADD FOREIGN KEY (partner_id) REFERENCES partners (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link sales(partner_id) -> partners: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('sales', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE sales ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link sales(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('seen_marks', 'u', ARRAY['business_id', 'kind', 'record_id']::text[]) THEN
        ALTER TABLE seen_marks ADD CONSTRAINT uq_seen_marks_record UNIQUE (business_id, kind, record_id);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on seen_marks(business_id, kind, record_id): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('seen_marks', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE seen_marks ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link seen_marks(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('seen_marks', 'f', ARRAY['seen_by_id']::text[]) THEN
        ALTER TABLE seen_marks ADD FOREIGN KEY (seen_by_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link seen_marks(seen_by_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('survey_responses', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE survey_responses ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link survey_responses(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('survey_responses', 'f', ARRAY['survey_id']::text[]) THEN
        ALTER TABLE survey_responses ADD FOREIGN KEY (survey_id) REFERENCES surveys (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link survey_responses(survey_id) -> surveys: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('transactions', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE transactions ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link transactions(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('transactions', 'f', ARRAY['created_by_id']::text[]) THEN
        ALTER TABLE transactions ADD FOREIGN KEY (created_by_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link transactions(created_by_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('work_report_form_people', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE work_report_form_people ADD FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link work_report_form_people(user_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('work_report_form_people', 'f', ARRAY['form_id']::text[]) THEN
        ALTER TABLE work_report_form_people ADD FOREIGN KEY (form_id) REFERENCES work_report_forms (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link work_report_form_people(form_id) -> work_report_forms: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('work_reports', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE work_reports ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link work_reports(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('work_reports', 'f', ARRAY['form_id']::text[]) THEN
        ALTER TABLE work_reports ADD FOREIGN KEY (form_id) REFERENCES work_report_forms (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link work_reports(form_id) -> work_report_forms: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('work_reports', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE work_reports ADD FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link work_reports(user_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('work_reports', 'u', ARRAY['form_id', 'user_id', 'period']::text[]) THEN
        ALTER TABLE work_reports ADD CONSTRAINT uq_work_reports_period UNIQUE (form_id, user_id, period);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on work_reports(form_id, user_id, period): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('business_audit_photos', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE business_audit_photos ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link business_audit_photos(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('business_audit_photos', 'f', ARRAY['audit_id']::text[]) THEN
        ALTER TABLE business_audit_photos ADD FOREIGN KEY (audit_id) REFERENCES business_audits (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link business_audit_photos(audit_id) -> business_audits: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('business_documents', 'f', ARRAY['uploaded_by_id']::text[]) THEN
        ALTER TABLE business_documents ADD FOREIGN KEY (uploaded_by_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link business_documents(uploaded_by_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('business_documents', 'f', ARRAY['employee_id']::text[]) THEN
        ALTER TABLE business_documents ADD FOREIGN KEY (employee_id) REFERENCES employees (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link business_documents(employee_id) -> employees: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('business_documents', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE business_documents ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link business_documents(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('order_steps', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE order_steps ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link order_steps(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('order_steps', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE order_steps ADD FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link order_steps(user_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('order_steps', 'f', ARRAY['sale_id']::text[]) THEN
        ALTER TABLE order_steps ADD FOREIGN KEY (sale_id) REFERENCES sales (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link order_steps(sale_id) -> sales: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('owner_links', 'f', ARRAY['account_id']::text[]) THEN
        ALTER TABLE owner_links ADD FOREIGN KEY (account_id) REFERENCES personal_accounts (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link owner_links(account_id) -> personal_accounts: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('owner_links', 'f', ARRAY['person_id']::text[]) THEN
        ALTER TABLE owner_links ADD FOREIGN KEY (person_id) REFERENCES personal_users (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link owner_links(person_id) -> personal_users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('owner_links', 'f', ARRAY['employee_id']::text[]) THEN
        ALTER TABLE owner_links ADD FOREIGN KEY (employee_id) REFERENCES employees (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link owner_links(employee_id) -> employees: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('owner_links', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE owner_links ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link owner_links(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('payment_details', 'f', ARRAY['created_by_id']::text[]) THEN
        ALTER TABLE payment_details ADD FOREIGN KEY (created_by_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link payment_details(created_by_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('payment_details', 'f', ARRAY['employee_id']::text[]) THEN
        ALTER TABLE payment_details ADD FOREIGN KEY (employee_id) REFERENCES employees (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link payment_details(employee_id) -> employees: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('payment_details', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE payment_details ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link payment_details(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('payment_details', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE payment_details ADD FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link payment_details(user_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('product_locations', 'u', ARRAY['product_id', 'location_id']::text[]) THEN
        ALTER TABLE product_locations ADD CONSTRAINT uq_product_locations_product_location UNIQUE (product_id, location_id);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on product_locations(product_id, location_id): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('product_locations', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE product_locations ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link product_locations(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('product_locations', 'f', ARRAY['product_id']::text[]) THEN
        ALTER TABLE product_locations ADD FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link product_locations(product_id) -> products: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('product_locations', 'f', ARRAY['location_id']::text[]) THEN
        ALTER TABLE product_locations ADD FOREIGN KEY (location_id) REFERENCES locations (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link product_locations(location_id) -> locations: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('product_photos', 'u', ARRAY['code']::text[]) THEN
        ALTER TABLE product_photos ADD UNIQUE (code);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on product_photos(code): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('product_photos', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE product_photos ADD FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link product_photos(user_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('product_photos', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE product_photos ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link product_photos(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('product_photos', 'f', ARRAY['product_id']::text[]) THEN
        ALTER TABLE product_photos ADD FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link product_photos(product_id) -> products: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('production_runs', 'f', ARRAY['cancelled_by_id']::text[]) THEN
        ALTER TABLE production_runs ADD FOREIGN KEY (cancelled_by_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link production_runs(cancelled_by_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('production_runs', 'f', ARRAY['product_id']::text[]) THEN
        ALTER TABLE production_runs ADD FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link production_runs(product_id) -> products: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('production_runs', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE production_runs ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link production_runs(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('production_runs', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE production_runs ADD FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link production_runs(user_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('recipes', 'u', ARRAY['business_id', 'product_id']::text[]) THEN
        ALTER TABLE recipes ADD CONSTRAINT uq_recipes_business_product UNIQUE (business_id, product_id);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on recipes(business_id, product_id): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('recipes', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE recipes ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link recipes(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('recipes', 'f', ARRAY['product_id']::text[]) THEN
        ALTER TABLE recipes ADD FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link recipes(product_id) -> products: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('salary_payments', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE salary_payments ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link salary_payments(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('salary_payments', 'f', ARRAY['transaction_id']::text[]) THEN
        ALTER TABLE salary_payments ADD FOREIGN KEY (transaction_id) REFERENCES transactions (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link salary_payments(transaction_id) -> transactions: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('salary_payments', 'f', ARRAY['created_by_id']::text[]) THEN
        ALTER TABLE salary_payments ADD FOREIGN KEY (created_by_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link salary_payments(created_by_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('salary_payments', 'f', ARRAY['employee_id']::text[]) THEN
        ALTER TABLE salary_payments ADD FOREIGN KEY (employee_id) REFERENCES employees (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link salary_payments(employee_id) -> employees: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('sale_items', 'f', ARRAY['sale_id']::text[]) THEN
        ALTER TABLE sale_items ADD FOREIGN KEY (sale_id) REFERENCES sales (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link sale_items(sale_id) -> sales: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('sale_items', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE sale_items ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link sale_items(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('sale_items', 'f', ARRAY['product_id']::text[]) THEN
        ALTER TABLE sale_items ADD FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link sale_items(product_id) -> products: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('stock_transfers', 'f', ARRAY['product_id']::text[]) THEN
        ALTER TABLE stock_transfers ADD FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link stock_transfers(product_id) -> products: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('stock_transfers', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE stock_transfers ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link stock_transfers(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('stock_transfers', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE stock_transfers ADD FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link stock_transfers(user_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('work_report_files', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE work_report_files ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link work_report_files(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('work_report_files', 'f', ARRAY['report_id']::text[]) THEN
        ALTER TABLE work_report_files ADD FOREIGN KEY (report_id) REFERENCES work_reports (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link work_report_files(report_id) -> work_reports: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('owner_transfers', 'f', ARRAY['business_tx_id']::text[]) THEN
        ALTER TABLE owner_transfers ADD FOREIGN KEY (business_tx_id) REFERENCES transactions (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link owner_transfers(business_tx_id) -> transactions: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('owner_transfers', 'f', ARRAY['person_id']::text[]) THEN
        ALTER TABLE owner_transfers ADD FOREIGN KEY (person_id) REFERENCES personal_users (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link owner_transfers(person_id) -> personal_users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('owner_transfers', 'f', ARRAY['link_id']::text[]) THEN
        ALTER TABLE owner_transfers ADD FOREIGN KEY (link_id) REFERENCES owner_links (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link owner_transfers(link_id) -> owner_links: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('owner_transfers', 'f', ARRAY['business_fee_tx_id']::text[]) THEN
        ALTER TABLE owner_transfers ADD FOREIGN KEY (business_fee_tx_id) REFERENCES transactions (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link owner_transfers(business_fee_tx_id) -> transactions: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('owner_transfers', 'f', ARRAY['person_account_id']::text[]) THEN
        ALTER TABLE owner_transfers ADD FOREIGN KEY (person_account_id) REFERENCES personal_accounts (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link owner_transfers(person_account_id) -> personal_accounts: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('owner_transfers', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE owner_transfers ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link owner_transfers(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('production_drafts', 'u', ARRAY['business_id', 'recipe_id']::text[]) THEN
        ALTER TABLE production_drafts ADD CONSTRAINT uq_production_drafts_recipe UNIQUE (business_id, recipe_id);
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique rule on production_drafts(business_id, recipe_id): % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('production_drafts', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE production_drafts ADD FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link production_drafts(user_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('production_drafts', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE production_drafts ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link production_drafts(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('production_drafts', 'f', ARRAY['recipe_id']::text[]) THEN
        ALTER TABLE production_drafts ADD FOREIGN KEY (recipe_id) REFERENCES recipes (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link production_drafts(recipe_id) -> recipes: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('production_uses', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE production_uses ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link production_uses(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('production_uses', 'f', ARRAY['product_id']::text[]) THEN
        ALTER TABLE production_uses ADD FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link production_uses(product_id) -> products: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('production_uses', 'f', ARRAY['run_id']::text[]) THEN
        ALTER TABLE production_uses ADD FOREIGN KEY (run_id) REFERENCES production_runs (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link production_uses(run_id) -> production_runs: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('recipe_inputs', 'f', ARRAY['recipe_id']::text[]) THEN
        ALTER TABLE recipe_inputs ADD FOREIGN KEY (recipe_id) REFERENCES recipes (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link recipe_inputs(recipe_id) -> recipes: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('recipe_inputs', 'f', ARRAY['product_id']::text[]) THEN
        ALTER TABLE recipe_inputs ADD FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link recipe_inputs(product_id) -> products: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('recipe_inputs', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE recipe_inputs ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link recipe_inputs(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('stock_movements', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE stock_movements ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link stock_movements(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('stock_movements', 'f', ARRAY['location_id']::text[]) THEN
        ALTER TABLE stock_movements ADD FOREIGN KEY (location_id) REFERENCES locations (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link stock_movements(location_id) -> locations: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('stock_movements', 'f', ARRAY['product_id']::text[]) THEN
        ALTER TABLE stock_movements ADD FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link stock_movements(product_id) -> products: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('stock_movements', 'f', ARRAY['production_id']::text[]) THEN
        ALTER TABLE stock_movements ADD FOREIGN KEY (production_id) REFERENCES production_runs (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link stock_movements(production_id) -> production_runs: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('stock_movements', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE stock_movements ADD FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link stock_movements(user_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('stock_returns', 'f', ARRAY['user_id']::text[]) THEN
        ALTER TABLE stock_returns ADD FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link stock_returns(user_id) -> users: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('stock_returns', 'f', ARRAY['sale_id']::text[]) THEN
        ALTER TABLE stock_returns ADD FOREIGN KEY (sale_id) REFERENCES sales (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link stock_returns(sale_id) -> sales: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('stock_returns', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE stock_returns ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link stock_returns(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('stock_returns', 'f', ARRAY['purchase_id']::text[]) THEN
        ALTER TABLE stock_returns ADD FOREIGN KEY (purchase_id) REFERENCES stock_movements (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link stock_returns(purchase_id) -> stock_movements: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('return_lines', 'f', ARRAY['business_id']::text[]) THEN
        ALTER TABLE return_lines ADD FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link return_lines(business_id) -> businesses: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('return_lines', 'f', ARRAY['sale_item_id']::text[]) THEN
        ALTER TABLE return_lines ADD FOREIGN KEY (sale_item_id) REFERENCES sale_items (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link return_lines(sale_item_id) -> sale_items: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('return_lines', 'f', ARRAY['product_id']::text[]) THEN
        ALTER TABLE return_lines ADD FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE SET NULL;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link return_lines(product_id) -> products: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    IF NOT pg_temp.cw_has('return_lines', 'f', ARRAY['return_id']::text[]) THEN
        ALTER TABLE return_lines ADD FOREIGN KEY (return_id) REFERENCES stock_returns (id) ON DELETE CASCADE;
    END IF;
EXCEPTION WHEN unique_violation OR foreign_key_violation OR not_null_violation OR invalid_table_definition OR duplicate_object THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped link return_lines(return_id) -> stock_returns: % %', SQLERRM, coalesce(why, '');
END $$;

-- =====================================================================  5. Indexes (only those missing)

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_blog_posts_slug ON blog_posts (slug);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_blog_posts_slug: % %', SQLERRM, coalesce(why, '');
END $$;

CREATE INDEX IF NOT EXISTS ix_businesses_parent_id ON businesses (parent_id);

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_businesses_username ON businesses (username);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_businesses_username: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_login_codes_token ON login_codes (token);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_login_codes_token: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_news_subscribers_email ON news_subscribers (email);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_news_subscribers_email: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_news_subscribers_token ON news_subscribers (token);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_news_subscribers_token: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_personal_users_email ON personal_users (email);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_personal_users_email: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_personal_users_username ON personal_users (username);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_personal_users_username: % %', SQLERRM, coalesce(why, '');
END $$;

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_platform_admins_email ON platform_admins (email);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_platform_admins_email: % %', SQLERRM, coalesce(why, '');
END $$;

CREATE INDEX IF NOT EXISTS ix_submit_once_created_at ON submit_once (created_at);

CREATE INDEX IF NOT EXISTS ix_business_feature_payments_business_id ON business_feature_payments (business_id);

CREATE INDEX IF NOT EXISTS ix_locations_business_id ON locations (business_id);

CREATE INDEX IF NOT EXISTS ix_partners_business_id ON partners (business_id);

CREATE INDEX IF NOT EXISTS ix_personal_accounts_user_id ON personal_accounts (user_id);

CREATE INDEX IF NOT EXISTS ix_personal_feature_payments_personal_user_id ON personal_feature_payments (personal_user_id);

CREATE INDEX IF NOT EXISTS ix_personal_goals_user_id ON personal_goals (user_id);

CREATE INDEX IF NOT EXISTS ix_personal_journal_entries_user_id ON personal_journal_entries (user_id);

CREATE INDEX IF NOT EXISTS ix_personal_loans_user_id ON personal_loans (user_id);

CREATE INDEX IF NOT EXISTS ix_personal_notifications_user_created ON personal_notifications (user_id, created_at);

CREATE INDEX IF NOT EXISTS ix_personal_notifications_user_id ON personal_notifications (user_id);

CREATE INDEX IF NOT EXISTS ix_personal_password_resets_created_at ON personal_password_resets (created_at);

CREATE INDEX IF NOT EXISTS ix_personal_password_resets_email ON personal_password_resets (email);

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_personal_profile_photos_user_id ON personal_profile_photos (user_id);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_personal_profile_photos_user_id: % %', SQLERRM, coalesce(why, '');
END $$;

CREATE INDEX IF NOT EXISTS ix_personal_properties_user_id ON personal_properties (user_id);

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_personal_settings_user_id ON personal_settings (user_id);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_personal_settings_user_id: % %', SQLERRM, coalesce(why, '');
END $$;

CREATE INDEX IF NOT EXISTS ix_personal_subscription_payments_personal_user_id ON personal_subscription_payments (personal_user_id);

CREATE INDEX IF NOT EXISTS ix_personal_subscription_payments_start_month ON personal_subscription_payments (start_month);

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_personal_trackers_code ON personal_trackers (code);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_personal_trackers_code: % %', SQLERRM, coalesce(why, '');
END $$;

CREATE INDEX IF NOT EXISTS ix_personal_trackers_user_id ON personal_trackers (user_id);

CREATE INDEX IF NOT EXISTS ix_product_types_business_id ON product_types (business_id);

CREATE INDEX IF NOT EXISTS ix_quotes_business_id ON quotes (business_id);

CREATE INDEX IF NOT EXISTS ix_quotes_personal_user_id ON quotes (personal_user_id);

CREATE INDEX IF NOT EXISTS ix_rental_items_business_id ON rental_items (business_id);

CREATE INDEX IF NOT EXISTS ix_subscription_payments_business_id ON subscription_payments (business_id);

CREATE INDEX IF NOT EXISTS ix_subscription_payments_start_month ON subscription_payments (start_month);

CREATE INDEX IF NOT EXISTS ix_surveys_business_id ON surveys (business_id);

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_surveys_token ON surveys (token);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_surveys_token: % %', SQLERRM, coalesce(why, '');
END $$;

CREATE INDEX IF NOT EXISTS ix_tax_rates_business_id ON tax_rates (business_id);

CREATE INDEX IF NOT EXISTS ix_trackers_business_id ON trackers (business_id);

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_trackers_code ON trackers (code);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_trackers_code: % %', SQLERRM, coalesce(why, '');
END $$;

CREATE INDEX IF NOT EXISTS ix_txn_counters_business_id ON txn_counters (business_id);

CREATE INDEX IF NOT EXISTS ix_users_business_id ON users (business_id);

CREATE INDEX IF NOT EXISTS ix_users_person_id ON users (person_id);

CREATE INDEX IF NOT EXISTS ix_weekly_reports_business_id ON weekly_reports (business_id);

CREATE INDEX IF NOT EXISTS ix_weekly_reports_week_end ON weekly_reports (week_end);

CREATE INDEX IF NOT EXISTS ix_work_report_forms_business_id ON work_report_forms (business_id);

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_work_report_forms_code ON work_report_forms (code);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_work_report_forms_code: % %', SQLERRM, coalesce(why, '');
END $$;

CREATE INDEX IF NOT EXISTS ix_api_tokens_business_id ON api_tokens (business_id);

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_api_tokens_token_hash ON api_tokens (token_hash);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_api_tokens_token_hash: % %', SQLERRM, coalesce(why, '');
END $$;

CREATE INDEX IF NOT EXISTS ix_api_tokens_user_id ON api_tokens (user_id);

CREATE INDEX IF NOT EXISTS ix_attendance_business_id ON attendance (business_id);

CREATE INDEX IF NOT EXISTS ix_attendance_day ON attendance (day);

CREATE INDEX IF NOT EXISTS ix_attendance_user_id ON attendance (user_id);

CREATE INDEX IF NOT EXISTS ix_audit_logs_business_id ON audit_logs (business_id);

CREATE INDEX IF NOT EXISTS ix_audit_logs_created_at ON audit_logs (created_at);

CREATE INDEX IF NOT EXISTS ix_audit_logs_user_id ON audit_logs (user_id);

CREATE INDEX IF NOT EXISTS ix_business_audits_assigned_id ON business_audits (assigned_id);

CREATE INDEX IF NOT EXISTS ix_business_audits_auditor_id ON business_audits (auditor_id);

CREATE INDEX IF NOT EXISTS ix_business_audits_business_id ON business_audits (business_id);

CREATE INDEX IF NOT EXISTS ix_business_audits_status ON business_audits (status);

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_business_audits_token ON business_audits (token);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_business_audits_token: % %', SQLERRM, coalesce(why, '');
END $$;

CREATE INDEX IF NOT EXISTS ix_business_goals_business_id ON business_goals (business_id);

CREATE INDEX IF NOT EXISTS ix_business_offline_sessions_business_id ON business_offline_sessions (business_id);

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_business_offline_sessions_code ON business_offline_sessions (code);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_business_offline_sessions_code: % %', SQLERRM, coalesce(why, '');
END $$;

CREATE INDEX IF NOT EXISTS ix_business_offline_sessions_status ON business_offline_sessions (status);

CREATE INDEX IF NOT EXISTS ix_business_offline_sessions_user_id ON business_offline_sessions (user_id);

CREATE INDEX IF NOT EXISTS ix_download_codes_business_id ON download_codes (business_id);

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_download_codes_code_hash ON download_codes (code_hash);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_download_codes_code_hash: % %', SQLERRM, coalesce(why, '');
END $$;

CREATE INDEX IF NOT EXISTS ix_download_codes_user_id ON download_codes (user_id);

CREATE INDEX IF NOT EXISTS ix_employees_business_id ON employees (business_id);

CREATE INDEX IF NOT EXISTS ix_employees_manager_id ON employees (manager_id);

CREATE INDEX IF NOT EXISTS ix_finance_settings_business_id ON finance_settings (business_id);

CREATE INDEX IF NOT EXISTS ix_message_reads_business_id ON message_reads (business_id);

CREATE INDEX IF NOT EXISTS ix_message_reads_user_id ON message_reads (user_id);

CREATE INDEX IF NOT EXISTS ix_messages_business_id ON messages (business_id);

CREATE INDEX IF NOT EXISTS ix_messages_business_recipient ON messages (business_id, recipient_id, id);

CREATE INDEX IF NOT EXISTS ix_messages_created_at ON messages (created_at);

CREATE INDEX IF NOT EXISTS ix_messages_recipient_id ON messages (recipient_id);

CREATE INDEX IF NOT EXISTS ix_messages_sender_id ON messages (sender_id);

CREATE INDEX IF NOT EXISTS ix_notifications_business_id ON notifications (business_id);

CREATE INDEX IF NOT EXISTS ix_notifications_deleted_at ON notifications (deleted_at);

CREATE INDEX IF NOT EXISTS ix_notifications_read_at ON notifications (read_at);

CREATE INDEX IF NOT EXISTS ix_notifications_user_id ON notifications (user_id);

CREATE INDEX IF NOT EXISTS ix_personal_property_documents_property_id ON personal_property_documents (property_id);

CREATE INDEX IF NOT EXISTS ix_personal_property_documents_user_id ON personal_property_documents (user_id);

CREATE INDEX IF NOT EXISTS ix_personal_transactions_account_id ON personal_transactions (account_id);

CREATE INDEX IF NOT EXISTS ix_personal_transactions_loan_id ON personal_transactions (loan_id);

CREATE INDEX IF NOT EXISTS ix_personal_transactions_transfer_id ON personal_transactions (transfer_id);

CREATE INDEX IF NOT EXISTS ix_personal_transactions_user_date ON personal_transactions (user_id, date);

CREATE INDEX IF NOT EXISTS ix_personal_transactions_user_id ON personal_transactions (user_id);

CREATE INDEX IF NOT EXISTS ix_products_business_id ON products (business_id);

CREATE INDEX IF NOT EXISTS ix_products_copy_of_id ON products (copy_of_id);

CREATE INDEX IF NOT EXISTS ix_products_type_id ON products (type_id);

CREATE INDEX IF NOT EXISTS ix_proofs_business_id ON proofs (business_id);

CREATE INDEX IF NOT EXISTS ix_proofs_record ON proofs (business_id, kind, record_id);

CREATE INDEX IF NOT EXISTS ix_record_events_business_id ON record_events (business_id);

CREATE INDEX IF NOT EXISTS ix_record_events_record ON record_events (business_id, kind, record_id);

CREATE INDEX IF NOT EXISTS ix_sales_business_id ON sales (business_id);

CREATE INDEX IF NOT EXISTS ix_sales_business_sold_on ON sales (business_id, sold_on);

CREATE INDEX IF NOT EXISTS ix_sales_customer_name ON sales (customer_name);

CREATE INDEX IF NOT EXISTS ix_sales_partner_id ON sales (partner_id);

CREATE INDEX IF NOT EXISTS ix_sales_sold_on ON sales (sold_on);

CREATE INDEX IF NOT EXISTS ix_sales_txn_no ON sales (txn_no);

CREATE INDEX IF NOT EXISTS ix_seen_marks_business_id ON seen_marks (business_id);

CREATE INDEX IF NOT EXISTS ix_seen_marks_record_id ON seen_marks (record_id);

CREATE INDEX IF NOT EXISTS ix_survey_responses_business_id ON survey_responses (business_id);

CREATE INDEX IF NOT EXISTS ix_survey_responses_created_at ON survey_responses (created_at);

CREATE INDEX IF NOT EXISTS ix_survey_responses_survey_id ON survey_responses (survey_id);

CREATE INDEX IF NOT EXISTS ix_transactions_business_date ON transactions (business_id, occurred_on);

CREATE INDEX IF NOT EXISTS ix_transactions_business_id ON transactions (business_id);

CREATE INDEX IF NOT EXISTS ix_transactions_kind ON transactions (kind);

CREATE INDEX IF NOT EXISTS ix_transactions_occurred_on ON transactions (occurred_on);

CREATE INDEX IF NOT EXISTS ix_transactions_source ON transactions (source, source_id);

CREATE INDEX IF NOT EXISTS ix_transactions_txn_no ON transactions (txn_no);

CREATE INDEX IF NOT EXISTS ix_work_reports_business_id ON work_reports (business_id);

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_work_reports_code ON work_reports (code);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_work_reports_code: % %', SQLERRM, coalesce(why, '');
END $$;

CREATE INDEX IF NOT EXISTS ix_work_reports_form_id ON work_reports (form_id);

CREATE INDEX IF NOT EXISTS ix_work_reports_period ON work_reports (period);

CREATE INDEX IF NOT EXISTS ix_work_reports_sent_at ON work_reports (sent_at);

CREATE INDEX IF NOT EXISTS ix_work_reports_user_id ON work_reports (user_id);

CREATE INDEX IF NOT EXISTS ix_business_audit_photos_audit_id ON business_audit_photos (audit_id);

CREATE INDEX IF NOT EXISTS ix_business_audit_photos_business_id ON business_audit_photos (business_id);

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_business_audit_photos_code ON business_audit_photos (code);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_business_audit_photos_code: % %', SQLERRM, coalesce(why, '');
END $$;

CREATE INDEX IF NOT EXISTS ix_business_documents_business_id ON business_documents (business_id);

CREATE INDEX IF NOT EXISTS ix_business_documents_employee_id ON business_documents (employee_id);

CREATE INDEX IF NOT EXISTS ix_business_documents_visibility ON business_documents (visibility);

CREATE INDEX IF NOT EXISTS ix_order_steps_business_id ON order_steps (business_id);

CREATE INDEX IF NOT EXISTS ix_order_steps_sale_id ON order_steps (sale_id);

CREATE INDEX IF NOT EXISTS ix_owner_links_business_id ON owner_links (business_id);

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_owner_links_code ON owner_links (code);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_owner_links_code: % %', SQLERRM, coalesce(why, '');
END $$;

CREATE INDEX IF NOT EXISTS ix_owner_links_employee_id ON owner_links (employee_id);

CREATE INDEX IF NOT EXISTS ix_owner_links_person_id ON owner_links (person_id);

CREATE INDEX IF NOT EXISTS ix_owner_links_status ON owner_links (status);

CREATE INDEX IF NOT EXISTS ix_payment_details_business_id ON payment_details (business_id);

CREATE INDEX IF NOT EXISTS ix_payment_details_employee_id ON payment_details (employee_id);

CREATE INDEX IF NOT EXISTS ix_payment_details_user_id ON payment_details (user_id);

CREATE INDEX IF NOT EXISTS ix_product_locations_business_id ON product_locations (business_id);

CREATE INDEX IF NOT EXISTS ix_product_locations_location_id ON product_locations (location_id);

CREATE INDEX IF NOT EXISTS ix_product_locations_product_id ON product_locations (product_id);

CREATE INDEX IF NOT EXISTS ix_product_photos_business_id ON product_photos (business_id);

CREATE INDEX IF NOT EXISTS ix_product_photos_product_id ON product_photos (product_id);

CREATE INDEX IF NOT EXISTS ix_production_runs_business_id ON production_runs (business_id);

CREATE INDEX IF NOT EXISTS ix_production_runs_created_at ON production_runs (created_at);

CREATE INDEX IF NOT EXISTS ix_production_runs_product_id ON production_runs (product_id);

CREATE INDEX IF NOT EXISTS ix_production_runs_txn_no ON production_runs (txn_no);

CREATE INDEX IF NOT EXISTS ix_recipes_business_id ON recipes (business_id);

CREATE INDEX IF NOT EXISTS ix_recipes_product_id ON recipes (product_id);

CREATE INDEX IF NOT EXISTS ix_salary_payments_business_id ON salary_payments (business_id);

CREATE INDEX IF NOT EXISTS ix_salary_payments_employee_id ON salary_payments (employee_id);

CREATE INDEX IF NOT EXISTS ix_salary_payments_period ON salary_payments (period);

CREATE INDEX IF NOT EXISTS ix_salary_payments_txn_no ON salary_payments (txn_no);

CREATE INDEX IF NOT EXISTS ix_sale_items_business_id ON sale_items (business_id);

CREATE INDEX IF NOT EXISTS ix_sale_items_product_id ON sale_items (product_id);

CREATE INDEX IF NOT EXISTS ix_sale_items_sale_id ON sale_items (sale_id);

CREATE INDEX IF NOT EXISTS ix_stock_transfers_business_id ON stock_transfers (business_id);

CREATE INDEX IF NOT EXISTS ix_stock_transfers_created_at ON stock_transfers (created_at);

CREATE INDEX IF NOT EXISTS ix_stock_transfers_product_id ON stock_transfers (product_id);

CREATE INDEX IF NOT EXISTS ix_work_report_files_business_id ON work_report_files (business_id);

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_work_report_files_code ON work_report_files (code);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_work_report_files_code: % %', SQLERRM, coalesce(why, '');
END $$;

CREATE INDEX IF NOT EXISTS ix_work_report_files_report_id ON work_report_files (report_id);

CREATE INDEX IF NOT EXISTS ix_owner_transfers_business_id ON owner_transfers (business_id);

DO $$ DECLARE why text; BEGIN
    CREATE UNIQUE INDEX IF NOT EXISTS ix_owner_transfers_code ON owner_transfers (code);
EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS why = PG_EXCEPTION_DETAIL;
    RAISE NOTICE 'Skipped unique index ix_owner_transfers_code: % %', SQLERRM, coalesce(why, '');
END $$;

CREATE INDEX IF NOT EXISTS ix_owner_transfers_link_id ON owner_transfers (link_id);

CREATE INDEX IF NOT EXISTS ix_owner_transfers_person_id ON owner_transfers (person_id);

CREATE INDEX IF NOT EXISTS ix_owner_transfers_status ON owner_transfers (status);

CREATE INDEX IF NOT EXISTS ix_production_drafts_business_id ON production_drafts (business_id);

CREATE INDEX IF NOT EXISTS ix_production_drafts_recipe_id ON production_drafts (recipe_id);

CREATE INDEX IF NOT EXISTS ix_production_uses_business_id ON production_uses (business_id);

CREATE INDEX IF NOT EXISTS ix_production_uses_product_id ON production_uses (product_id);

CREATE INDEX IF NOT EXISTS ix_production_uses_run_id ON production_uses (run_id);

CREATE INDEX IF NOT EXISTS ix_recipe_inputs_business_id ON recipe_inputs (business_id);

CREATE INDEX IF NOT EXISTS ix_recipe_inputs_product_id ON recipe_inputs (product_id);

CREATE INDEX IF NOT EXISTS ix_recipe_inputs_recipe_id ON recipe_inputs (recipe_id);

CREATE INDEX IF NOT EXISTS ix_stock_movements_business_id ON stock_movements (business_id);

CREATE INDEX IF NOT EXISTS ix_stock_movements_business_kind_date ON stock_movements (business_id, kind, occurred_on);

CREATE INDEX IF NOT EXISTS ix_stock_movements_created_at ON stock_movements (created_at);

CREATE INDEX IF NOT EXISTS ix_stock_movements_product_date ON stock_movements (product_id, occurred_on, id);

CREATE INDEX IF NOT EXISTS ix_stock_movements_product_id ON stock_movements (product_id);

CREATE INDEX IF NOT EXISTS ix_stock_movements_production_id ON stock_movements (production_id);

CREATE INDEX IF NOT EXISTS ix_stock_movements_txn_no ON stock_movements (txn_no);

CREATE INDEX IF NOT EXISTS ix_stock_returns_business_id ON stock_returns (business_id);

CREATE INDEX IF NOT EXISTS ix_stock_returns_purchase_id ON stock_returns (purchase_id);

CREATE INDEX IF NOT EXISTS ix_stock_returns_sale_id ON stock_returns (sale_id);

CREATE INDEX IF NOT EXISTS ix_stock_returns_txn_no ON stock_returns (txn_no);

CREATE INDEX IF NOT EXISTS ix_return_lines_business_id ON return_lines (business_id);

CREATE INDEX IF NOT EXISTS ix_return_lines_product_id ON return_lines (product_id);

CREATE INDEX IF NOT EXISTS ix_return_lines_return_id ON return_lines (return_id);

CREATE INDEX IF NOT EXISTS ix_return_lines_sale_item_id ON return_lines (sale_item_id);

-- =====================================================================  6. Done
-- So the app knows the tables are up to date (it would otherwise check on its next visit).
INSERT INTO schema_marks (name, done_at) VALUES ('schema:2026-12-21w', now()) ON CONFLICT (name) DO NOTHING;

COMMIT;
