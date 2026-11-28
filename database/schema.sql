-- Data Intelligence Hub — metadata repository schema (SQLite)
--
-- One `assets` table holds every node that can appear in a lineage graph:
-- source databases, source tables, ETL/ELT processes, transformation jobs,
-- warehouse tables, data marts, target tables, reports, dashboards and
-- analytics applications. Everything else hangs off an asset.
--
-- Timestamps are UTC, stored as 'YYYY-MM-DD HH:MM:SS'; dates as 'YYYY-MM-DD'.

PRAGMA foreign_keys = ON;

CREATE TABLE meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- ---------------------------------------------------------------- people
CREATE TABLE owners (
    owner_id   TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    title      TEXT NOT NULL,
    department TEXT NOT NULL,
    email      TEXT NOT NULL,
    role       TEXT NOT NULL          -- Business Owner | Technical Owner | Data Steward | Audit
);

CREATE TABLE domains (
    domain_id   TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    description TEXT NOT NULL
);

-- ---------------------------------------------------------------- assets
CREATE TABLE assets (
    asset_id              TEXT PRIMARY KEY,
    name                  TEXT NOT NULL,   -- business name
    technical_name        TEXT NOT NULL,   -- fully-qualified physical name
    asset_type            TEXT NOT NULL,
    description           TEXT NOT NULL,
    platform              TEXT,            -- Oracle 19c, Snowflake, Power BI, dbt …
    database_name         TEXT,
    schema_name           TEXT,
    object_name           TEXT,
    source_system_id      TEXT REFERENCES assets(asset_id),
    domain_id             TEXT NOT NULL REFERENCES domains(domain_id),
    owner_id              TEXT REFERENCES owners(owner_id),            -- business owner
    steward_id            TEXT REFERENCES owners(owner_id),
    technical_owner_id    TEXT REFERENCES owners(owner_id),
    classification        TEXT NOT NULL,
    certification_status  TEXT NOT NULL,
    certified_on          TEXT,
    certified_by          TEXT REFERENCES owners(owner_id),
    certification_expires TEXT,
    criticality           TEXT NOT NULL,   -- Critical | High | Medium | Low
    refresh_frequency     TEXT,
    created_at            TEXT NOT NULL,
    updated_at            TEXT NOT NULL,
    last_refresh_at       TEXT,
    refresh_status        TEXT NOT NULL DEFAULT 'Succeeded',  -- Succeeded | Failed | Stale | Disabled
    is_stale              INTEGER NOT NULL DEFAULT 0,
    lineage_status        TEXT NOT NULL DEFAULT 'Complete',   -- Complete | Incomplete | Missing
    row_count             INTEGER,
    size_mb               REAL,
    -- pipeline-only attributes
    engine                TEXT,
    schedule              TEXT,
    run_duration_sec      INTEGER,
    sql_text              TEXT
);
CREATE INDEX idx_assets_type ON assets(asset_type);
CREATE INDEX idx_assets_domain ON assets(domain_id);

CREATE TABLE asset_tags (
    asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
    tag      TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (asset_id, tag)
);

CREATE TABLE columns (
    column_id      TEXT PRIMARY KEY,        -- '<asset_id>.<COLUMN_NAME>'
    asset_id       TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
    name           TEXT NOT NULL,
    ordinal        INTEGER NOT NULL,
    data_type      TEXT NOT NULL,
    description    TEXT NOT NULL,
    is_primary_key INTEGER NOT NULL DEFAULT 0,
    is_nullable    INTEGER NOT NULL DEFAULT 0,
    is_pii         INTEGER NOT NULL DEFAULT 0,
    classification TEXT NOT NULL
);
CREATE INDEX idx_columns_asset ON columns(asset_id);

-- What profiling found in each column (database/profiler.py). Personal data is masked: no range, masked samples.
CREATE TABLE column_profiles (
    column_id      TEXT PRIMARY KEY REFERENCES columns(column_id) ON DELETE CASCADE,
    kind           TEXT NOT NULL,           -- number | date | category | boolean | identifier | text
    row_count      INTEGER NOT NULL,
    null_count     INTEGER NOT NULL,
    distinct_count INTEGER NOT NULL,
    min_value      TEXT,                    -- formatted for display
    max_value      TEXT,
    mean           REAL,                    -- numbers only
    median         REAL,
    std_dev        REAL,
    min_length     INTEGER,                 -- text only
    max_length     INTEGER,
    avg_length     REAL,
    top_values     TEXT,                    -- JSON [[value, share 0-1], …], most frequent first
    sample_values  TEXT NOT NULL,           -- JSON [value, …]
    is_masked      INTEGER NOT NULL DEFAULT 0
);

-- ---------------------------------------------------------------- lineage
CREATE TABLE lineage_edges (
    edge_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    source_asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
    target_asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
    status          TEXT NOT NULL DEFAULT 'active',   -- active | broken | stale
    note            TEXT,
    UNIQUE (source_asset_id, target_asset_id)
);
CREATE INDEX idx_edges_source ON lineage_edges(source_asset_id);
CREATE INDEX idx_edges_target ON lineage_edges(target_asset_id);

CREATE TABLE column_lineage (
    mapping_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source_column_id    TEXT NOT NULL REFERENCES columns(column_id) ON DELETE CASCADE,
    target_column_id    TEXT NOT NULL REFERENCES columns(column_id) ON DELETE CASCADE,
    job_asset_id        TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
    transformation_type TEXT NOT NULL,   -- Direct | Cast | Derivation | Lookup | Aggregation | Conditional | Conversion
    sql_expression      TEXT NOT NULL,
    join_condition      TEXT,
    filter_condition    TEXT
);
CREATE INDEX idx_collin_source ON column_lineage(source_column_id);
CREATE INDEX idx_collin_target ON column_lineage(target_column_id);

-- Columns a job depends on without projecting them (join keys, filters).
CREATE TABLE job_column_refs (
    job_asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
    column_id    TEXT NOT NULL REFERENCES columns(column_id) ON DELETE CASCADE,
    usage        TEXT NOT NULL,          -- join | filter
    PRIMARY KEY (job_asset_id, column_id, usage)
);

-- ---------------------------------------------------------------- data quality
CREATE TABLE dq_rules (
    rule_id            TEXT PRIMARY KEY,
    name               TEXT NOT NULL,
    asset_id           TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
    column_name        TEXT,
    dimension          TEXT NOT NULL,
    description        TEXT NOT NULL,
    expected_condition TEXT NOT NULL,
    actual_result      TEXT NOT NULL,
    status             TEXT NOT NULL,    -- Pass | Warning | Fail
    severity           TEXT NOT NULL,
    pass_rate          REAL NOT NULL,
    threshold          REAL NOT NULL,
    records_checked    INTEGER NOT NULL,
    records_failed     INTEGER NOT NULL,
    last_executed      TEXT NOT NULL,
    owner_id           TEXT REFERENCES owners(owner_id),
    check_sql          TEXT NOT NULL
);
CREATE INDEX idx_rules_asset ON dq_rules(asset_id);

CREATE TABLE dq_exceptions (
    exception_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_id        TEXT NOT NULL REFERENCES dq_rules(rule_id) ON DELETE CASCADE,
    record_key     TEXT NOT NULL,
    observed_value TEXT NOT NULL,
    expected_value TEXT NOT NULL,
    detected_at    TEXT NOT NULL
);

CREATE TABLE dq_issues (
    issue_id    TEXT PRIMARY KEY,
    rule_id     TEXT REFERENCES dq_rules(rule_id) ON DELETE SET NULL,
    asset_id    TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    description TEXT NOT NULL,
    severity    TEXT NOT NULL,
    status      TEXT NOT NULL,           -- Open | In Progress | Resolved
    opened_at   TEXT NOT NULL,
    resolved_at TEXT,
    assignee_id TEXT REFERENCES owners(owner_id),
    resolution  TEXT
);

CREATE TABLE dq_scores (
    asset_id  TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
    dimension TEXT NOT NULL,
    score     REAL NOT NULL,
    PRIMARY KEY (asset_id, dimension)
);

-- Monthly history. asset_id = '*' is the enterprise-wide score.
CREATE TABLE dq_history (
    asset_id  TEXT NOT NULL,
    period    TEXT NOT NULL,             -- first day of month
    dimension TEXT NOT NULL,             -- a DQ dimension or 'Overall'
    score     REAL NOT NULL
);
-- Deliberately a plain index, not a primary key: sample periods are shifted
-- in bulk when the estate is re-based to the current date (database/db.py).
CREATE INDEX idx_dq_history ON dq_history(asset_id, dimension, period);

-- ---------------------------------------------------------------- governance
CREATE TABLE glossary_terms (
    term_id     TEXT PRIMARY KEY,
    term        TEXT NOT NULL,
    definition  TEXT NOT NULL,
    domain_id   TEXT NOT NULL REFERENCES domains(domain_id),
    synonyms    TEXT NOT NULL,           -- '; ' separated
    owner_id    TEXT REFERENCES owners(owner_id),
    status      TEXT NOT NULL,           -- Approved | Under Review | Draft
    approved_on TEXT
);

CREATE TABLE glossary_links (
    term_id     TEXT NOT NULL REFERENCES glossary_terms(term_id) ON DELETE CASCADE,
    asset_id    TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
    column_name TEXT NOT NULL DEFAULT '',   -- '' links the term to the dataset itself
    PRIMARY KEY (term_id, asset_id, column_name)
);

-- ---------------------------------------------------------------- audit
CREATE TABLE audit_engagements (
    engagement_id TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    objective     TEXT NOT NULL,
    status        TEXT NOT NULL,         -- Planning | Fieldwork | Reporting | Completed
    risk_rating   TEXT NOT NULL,         -- High | Medium | Low
    lead_id       TEXT REFERENCES owners(owner_id),
    domain_id     TEXT REFERENCES domains(domain_id),
    start_date    TEXT NOT NULL,
    end_date      TEXT NOT NULL,
    progress      INTEGER NOT NULL
);

CREATE TABLE engagement_assets (
    engagement_id TEXT NOT NULL REFERENCES audit_engagements(engagement_id) ON DELETE CASCADE,
    asset_id      TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
    usage_role    TEXT NOT NULL,         -- Required dataset | Analytics output | Analytics process
    purpose       TEXT NOT NULL,
    PRIMARY KEY (engagement_id, asset_id)
);

CREATE TABLE audit_evidence (
    evidence_id   TEXT PRIMARY KEY,
    engagement_id TEXT NOT NULL REFERENCES audit_engagements(engagement_id) ON DELETE CASCADE,
    asset_id      TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
    evidence_type TEXT NOT NULL,
    title         TEXT NOT NULL,
    status        TEXT NOT NULL,         -- Received | Under Review | Requested | Overdue
    provided_by   TEXT REFERENCES owners(owner_id),
    evidence_date TEXT NOT NULL
);

-- ---------------------------------------------------------------- usage
CREATE TABLE usage_daily (
    asset_id     TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
    usage_date   TEXT NOT NULL,
    views        INTEGER NOT NULL,
    queries      INTEGER NOT NULL,
    unique_users INTEGER NOT NULL
);
CREATE INDEX idx_usage_daily ON usage_daily(asset_id, usage_date);

CREATE TABLE usage_consumers (
    asset_id      TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
    consumer_name TEXT NOT NULL,
    consumer_type TEXT NOT NULL,
    consumer_asset_id TEXT REFERENCES assets(asset_id) ON DELETE SET NULL,
    share_pct     REAL NOT NULL,
    PRIMARY KEY (asset_id, consumer_name)
);

CREATE TABLE usage_applications (
    application TEXT PRIMARY KEY,
    category    TEXT NOT NULL,
    queries_30d INTEGER NOT NULL,
    users_30d   INTEGER NOT NULL,
    trend_pct   REAL NOT NULL
);

-- ---------------------------------------------------------------- activity
CREATE TABLE asset_history (
    history_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id    TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
    change_type TEXT NOT NULL,   -- Schema change | Transformation logic | Ownership | Certification | Documentation | Data quality | Refresh
    summary     TEXT NOT NULL,
    detail      TEXT,
    changed_by  TEXT REFERENCES owners(owner_id),
    changed_at  TEXT NOT NULL
);
CREATE INDEX idx_history_asset ON asset_history(asset_id);

CREATE TABLE comments (
    comment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id   TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
    author_id  TEXT NOT NULL REFERENCES owners(owner_id),
    body       TEXT NOT NULL,
    created_at TEXT NOT NULL,
    is_sample  INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE notifications (
    notification_id INTEGER PRIMARY KEY AUTOINCREMENT,
    title      TEXT NOT NULL,
    body       TEXT NOT NULL,
    severity   TEXT NOT NULL,            -- critical | warning | info
    target     TEXT NOT NULL,            -- router target, e.g. 'asset:fact_sales'
    created_at TEXT NOT NULL,
    is_read    INTEGER NOT NULL DEFAULT 0
);

-- ---------------------------------------------------------------- per-user state
CREATE TABLE user_favorites (
    asset_id TEXT PRIMARY KEY REFERENCES assets(asset_id) ON DELETE CASCADE,
    added_at TEXT NOT NULL
);

CREATE TABLE user_recent (
    asset_id    TEXT PRIMARY KEY REFERENCES assets(asset_id) ON DELETE CASCADE,
    accessed_at TEXT NOT NULL
);

CREATE TABLE user_settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

