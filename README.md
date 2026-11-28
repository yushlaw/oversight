# Data Intelligence Hub

A data catalogue, lineage explorer, data-quality monitor, governance workspace and audit-intelligence tool in one Streamlit application, built for an Internal Audit Analytics team in a bank.

It ships with a synthetic but internally consistent banking data estate — 104 assets, 375 columns, 290 column-level mappings, 34 quality rules, 6 audit engagements — so every screen is populated the first time it runs.

## Run it

Requires Python 3.11 or later.

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

The app opens at <http://localhost:8501>. On first start it creates `data/hub.db` (SQLite) and fills it with the sample estate; there is no separate setup step.

To rebuild the sample data at any time:

```bash
python -m database.seed --reset
```

The same action is available in the app under **Settings → Sample data**.

## What is in it

### The main page: one asset, one screen

Home is a workspace for one data asset. It is sized to the window, so nothing scrolls off: each card takes a share of the height and scrolls inside itself.

```
+--------------------------- dataset strip ---------------------------+
| Details     |                                       | Data Quality  |
|             |             Data lineage              |               |
|-------------|                                       |---------------|
| Columns     |---------------------------------------| Impact        |
|             | Usage | Top consumers | Activity      | Analysis      |
+-------------+---------------------------------------+---------------+
```

| Area | What you can do |
|---|---|
| **Data lineage** (centre) | Upstream / downstream / end-to-end, depth, three levels of detail (assets, pipelines, columns), pan, zoom, fit, find, expand and collapse, dependency highlighting, broken and stale dependencies, a detail panel for any node, column or broken link, and a larger or full-screen view from the two buttons at its top right. |
| **Details** | Description, location, owners, classification, certification, refresh, volume, source systems, glossary terms, tags and the audit engagements that use the asset. |
| **Columns** | Click a column to trace it: the graph switches to column level and shows the SQL that derives it. The two buttons at its top right open a larger or full-screen view with each column's profile: type, completeness, distinct values, range, statistics and sample values (personal data masked). Jobs show their SQL here instead; reports and sources show what they connect to. |
| **Data Quality** | Score, the six dimensions and every validation rule. A rule opens in a dialog with its check, result, linked issue, sample exceptions and SQL. |
| **Impact Analysis** | What a change to the asset — or to the traced column — would reach, by type of change. **Show on lineage** marks every affected asset on the graph. |
| **Usage, consumers, activity** | Six-month usage, who reads the asset most, its change history and related assets. |

The workspace opens on the asset you viewed last. The address bar carries the asset and any traced column, so a refresh or a shared link returns to the same view.

### The search tool is the catalogue

The search bar in the header expands when you click into it, start typing or press `Ctrl + K`, and shrinks again when you load a result, press `Esc` or click anywhere else.

- **Nothing typed:** the most popular data assets, and the ones you viewed recently. Popularity combines usage (60%), reach in distinct users (15%) and number of downstream assets (25%).
- **Two characters or more:** matching assets. Those whose name matches come first, then those that match on a column, tag, owner or description; within each group, most popular first.
- **Filters** with live counts: asset type, business domain, classification, certification, data quality, owner, source system, database and schema.
- **Tabs** for data assets, columns, glossary terms, people and audit engagements. **Sort** by best match, popularity, name, quality or last update.
- **Preview** of the highlighted result with its main attributes and columns. `↑` `↓` move, `Enter` loads.

Loading an asset puts it on the workspace; loading a column also traces it. Filtering and sorting happen in the browser, so they are instant.

### Other pages

| Page | What you can do |
|---|---|
| **Dataset detail** | **Full details** on the workspace, or any link to a specific tab. Nine tabs: Overview, Lineage, Columns, Data Quality, Usage, Related Assets, Governance, History, Comments. |
| **Governance** | Ownership register, classification levels with handling rules, business glossary, certification register. |
| **Audit Intelligence** | Six risk indicators, engagement-to-data mapping, dependencies traced through lineage, evidence coverage, and a lineage map per engagement. |
| **Insights** | Access trends, most used datasets, tables, reports and client applications, declining usage, candidates for retirement. |
| **AI Data Assistant** | Plain-language questions answered from the metadata repository. See [The assistant](#the-assistant). |
| **Favorites, Recent, Settings** | Your starred assets, what you opened lately, preferences and the backend dataframe. |

## The backend dataframe

The dataset detail page is rendered from one row of a single wide pandas DataFrame:

```python
from services import catalogue_service as cat

cat.dataset_page_frame()               # 27 rows × 90 columns — every dataset
cat.dataset_page_frame("fact_sales")   # the one row the Sales Fact Table page is built from
```

Each row carries identity, ownership, classification, certification, quality score by dimension, usage and popularity, lineage neighbours, top consumers, glossary terms and audit usage. List-valued attributes (upstream ids, monthly views, top consumers) are stored as Python lists in the cell.

You can inspect it and download it as CSV or JSON under **Settings → Backend data**.

## Project layout

```
app.py                      entry point: shell, routing, view dispatch
config.py                   navigation, asset-type registry, vocabularies, colour tokens
requirements.txt
.streamlit/config.toml      theme, fonts, static file serving
static/                     Inter font files, served locally (no CDN)
assets/styles.css           design system: tokens, Streamlit overrides, components

database/
  schema.sql                SQLite schema
  seed.py                   builds data/hub.db from the definitions below
  db.py                     the only module that talks to the database
  sample/                   the synthetic estate, as plain Python data
    assets.py               people, domains, source systems, datasets, reports
    columns.py              column definitions
    pipelines.py            ETL and transformation jobs with column mappings and SQL
    governance.py           quality rules, glossary, audit engagements, activity

services/                   business logic; no UI code
  repository.py             cached table access
  catalogue_service.py      the asset dataframe, filters, suggestions, detail queries
  lineage_service.py        graph, column lineage, impact analysis
  quality_service.py  governance_service.py  audit_service.py  usage_service.py
  search_service.py         the index behind the search tool; server-side search for the assistant
  assistant_service.py      assistant engine interface and the rule-based engine
  user_service.py           favourites, recently viewed, notifications, preferences

components/                 reusable UI
  ui.py                     HTML building blocks (badges, tables, cards, tabs …)
  icons.py                  icon set
  charts.py                 Plotly figure builders
  router.py                 turns navigation targets into session state
  bridge.py                 navigation bridge (see below)
  sidebar.py  header.py  lineage_graph.py
  frontend.py               registers the custom components
  frontend/                 their JavaScript and CSS (no build step)
    searchtool.js  topbar.js  topbar.css     the header and its search tool
    lineage.js  lineage.css                  the lineage graph
    common.js  base.css                      shared helpers and tokens

views/                      one module per page, each exposing render()
  home.py                   the workspace
  asset_detail.py  governance.py  audit_intelligence.py  insights.py
  favorites.py  recent.py  settings.py  assistant.py
  rule_dialog.py            a data quality rule, shown in a dialog over any page
```

Deliberate departures from a typical Streamlit layout:

- **`views/`, not `pages/`.** Streamlit turns any `pages/` directory into its own multipage navigation. The app uses custom navigation, so screens live in `views/`.
- **Navigation is HTML, not buttons.** Any element with a `data-goto` attribute is clickable. `components/bridge.py` is a small invisible component that catches those clicks and sends the target (`asset:fact_sales`, `col:fact_sales.SALE_AMOUNT`, `rule:DQ-010` …) to `components/router.py`, which updates session state. That travels over Streamlit's websocket, so moving around never reloads the browser page. The full list of targets is at the top of `router.py`.
- **The workspace is state, not layout code.** It is driven by `ws_asset`, `ws_column` and a few `ui_ws_*` values in session state. `asset:<id>` loads an asset, `col:<id.COLUMN>` starts or stops a column trace, `impact:<id>` loads an asset with the impact overlay on.
- **The page is sized in CSS.** `--ws-h` in `assets/styles.css` is the height left under the header; each card's height is a share of it, and the lineage graph receives its height as a CSS expression. Cards adapt to their own width with container queries, so the layout holds on a laptop as well as a wide monitor.
- **Old page ids still resolve.** Data Catalogue, Data Lineage, Data Quality and Impact Analysis used to be pages. Their ids are mapped in `config.LEGACY_VIEWS`, so links such as `?view=lineage&asset=fact_sales` land on the workspace and `view:catalogue` opens the search tool.

### Custom components

The lineage graph and the header, with its search tool, are written in plain JavaScript using Streamlit's v2 component API, which mounts them in the page rather than in an iframe. They have no build step and load nothing from a CDN, which matters on a restricted network. Sources are in `components/frontend/`; they are read when the app starts, so restart the server after editing one.

The lineage layout is computed in the browser: longest-path layering measured from the focus asset, barycentre ordering to reduce crossings, dummy nodes so long edges route between cards, then a vertical placement pass.

The search tool receives one index from `search_service.tool_index()` — every asset with the attributes it can filter, sort and preview, plus columns, glossary terms, people and engagements — and does the rest in the browser. Python is involved only when a result is loaded.

## Data model

One `assets` table holds every node that can appear in lineage: source databases, source tables, ETL processes, transformation jobs, warehouse tables, data marts, target tables, reports, dashboards and analytics applications. Everything else references it.

| Table | Holds |
|---|---|
| `assets`, `asset_tags`, `columns` | The catalogue |
| `column_profiles` | What profiling found in each column: nulls, distinct values, range, statistics, top and sample values |
| `lineage_edges` | Asset-to-asset flow, each `active`, `stale` or `broken` |
| `column_lineage`, `job_column_refs` | Column mappings with SQL expression, join and filter; columns a job joins or filters on |
| `dq_rules`, `dq_exceptions`, `dq_issues`, `dq_scores`, `dq_history` | Data quality |
| `glossary_terms`, `glossary_links` | Business glossary |
| `audit_engagements`, `engagement_assets`, `audit_evidence` | Audit intelligence |
| `usage_daily`, `usage_consumers`, `usage_applications` | Usage |
| `asset_history`, `comments`, `notifications` | Activity |
| `user_favorites`, `user_recent`, `user_settings` | Per-user state |

**The sample estate is consistent by construction.** Lineage edges, column lineage and the SQL shown in the UI are all derived from the same mapping definitions in `database/sample/pipelines.py`, and the seeder refuses to build if a mapping references a column that does not exist.

It also contains deliberate problems, so the risk features have something to show:

- `Collateral_ETL` fails because a source column was renamed. `COLLATERAL_REGISTER` is stale as a result, which produces implausible loan-to-value figures in `CREDIT_RISK_EXPOSURE` and a failing rule there.
- Duplicate payment ids in `PAYMENT_TRANSACTION`, whose certification has also expired.
- Missing KYC risk ratings; an audit sampling population that does not reconcile to its source; a legacy table that holds personal data, has no owner and is no longer used.

Sample timestamps are stored relative to the day the database was built and are moved forward on start-up, so "updated 2h ago" stays true on later days.

## Connecting real systems

| To replace | Change |
|---|---|
| The metadata store | `database/db.py` is the only module that executes SQL. Point `read_df` and `execute` at your metadata repository, or load the same tables from it in `services/repository.py`. Services and views are unaffected as long as the table shapes are kept. |
| Lineage | Populate `lineage_edges` and `column_lineage` from your lineage tool or from parsed SQL. The graph and impact analysis read only those tables. |
| Quality results | Write rule outcomes to `dq_rules` and `dq_exceptions` from your data-quality engine. |
| The signed-in user | `config.CURRENT_USER_ID` is a fixed demo profile. Resolve it from your identity provider and key the `user_*` tables by user. |
| The assistant | See below. |

## The assistant

The assistant does not call a language model. `services/assistant_service.py` defines an `AssistantEngine` interface with one method, `answer(question, context) -> Answer`, and ships `RuleBasedEngine`, which matches the question to one of a fixed set of intents and answers from the repository. The screen states this, and **Settings → About** shows which engine is active.

It handles: datasets holding personal or customer-identifying data; reports that depend on a table; datasets failing quality checks; the data an engagement uses; where a column originates; the impact of changing a table or column; owners, certification status, glossary definitions, stale assets and unused assets. Anything else falls back to catalogue search.

To connect a model, implement `AssistantEngine` — for example with tool calls that wrap the existing service functions — and return it from `get_engine()`. The view does not need to change.

## Known limits

- **One user.** Favourites, recently viewed and preferences are stored without a user key.
- **Read-mostly.** Comments, favourites, notification state and preferences are writable. Metadata itself is not editable in the UI.
- **Sample data only.** No connector to a real warehouse, catalogue or BI tool is included.
- **Reports have no column mappings.** Column-level lineage stops at datasets; reports are linked at table level.
- **Small screens.** Designed for 1080p and 1440p. The workspace fits without scrolling in windows from 1536 × 730 up to 2560 × 1300; in a window less than about 715 px tall it keeps a minimum height and the page scrolls, and below about 1500 px wide the side cards become narrow.
- **No estate-wide quality or lineage view.** Quality rules and lineage are shown for the asset on the workspace. To see which datasets are failing checks, filter the search tool by **Data quality → Failing**; estate-wide risk indicators are on Audit Intelligence.
- **Tested on** Windows with Edge, Python 3.12, Streamlit 1.67, pandas 3.1 and Plotly 7.2. The source avoids Python 3.12-only syntax, but it has not been run on 3.11.
