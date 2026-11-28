"""Central configuration for the Data Intelligence Hub.

Everything that describes *what the product is* (navigation, asset-type
registry, classification levels, colour tokens) lives here so the UI layer,
the services and the custom components all read from one place.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "hub.db"
ASSETS_DIR = ROOT / "assets"
FRONTEND_DIR = ROOT / "components" / "frontend"

APP_NAME = "Data Intelligence Hub"
APP_TAGLINE = "Internal Audit Analytics"
APP_VERSION = "1.0.0"

# The signed-in analyst. A real deployment would resolve this from SSO.
CURRENT_USER_ID = "alex.morgan"

# --------------------------------------------------------------------------
# Navigation
# --------------------------------------------------------------------------
# Home is the workspace: one screen for one data asset, with its lineage in the
# centre and its details, columns, quality, impact and usage around it. The
# catalogue is the search tool in the header. (view id, label, icon)
NAV_ITEMS: list[tuple[str, str, str]] = [
    ("home", "Home", "home"),
    ("governance", "Governance", "landmark"),
    ("audit", "Audit Intelligence", "clipboard"),
    ("insights", "Insights", "bar-chart"),
]
NAV_PERSONAL: list[tuple[str, str, str]] = [
    ("favorites", "Favorites", "star"),
    ("recent", "Recent", "clock"),
    ("settings", "Settings", "settings"),
]
# The dataset detail page ("asset") and the assistant are views too, reached contextually.
VIEWS = {v for v, _, _ in NAV_ITEMS + NAV_PERSONAL} | {"asset", "assistant"}
# Pages that were folded into the workspace. Their ids still resolve, so saved links,
# a stored landing page and "view:<id>" targets keep working.
LEGACY_VIEWS = {"catalogue": "home", "lineage": "home", "quality": "home", "impact": "home", "search": "home"}
# Which sidebar item is highlighted for contextual views.
NAV_PARENT = {"asset": "home", "assistant": "assistant"}
# The asset a first session opens on when nothing has been viewed yet.
DEFAULT_ASSET = "fact_sales"

# --------------------------------------------------------------------------
# Colour tokens (mirrored in assets/styles.css as CSS custom properties)
# --------------------------------------------------------------------------
COLORS = {
    "primary": "#2563EB",
    "primary_soft": "#EEF4FF",
    "ink": "#0F172A",
    "ink_2": "#334155",
    "muted": "#64748B",
    "subtle": "#94A3B8",
    "border": "#E3E8F0",
    "grid": "#EDF0F5",
    "surface": "#FFFFFF",
    "page": "#F6F8FB",
    # status (reserved for state, never used as a chart series)
    "good": "#0E9F4F",
    "warning": "#D98A00",
    "serious": "#E0672B",
    "critical": "#DC3C3D",
}

# Categorical chart palette. Validated with the six-check palette validator
# (lightness band, chroma floor, CVD separation, normal-vision floor) against
# a white surface; hues are assigned in this fixed order and never cycled.
CHART_SERIES = ["#2563EB", "#F47230", "#00B894", "#F2A600", "#EE7FAC", "#008A17", "#6A4CE2", "#EC4647"]

# --------------------------------------------------------------------------
# Asset-type registry
# --------------------------------------------------------------------------
# group  : coarse family used for filters, KPIs and search categories
# stage  : left-to-right position in the canonical data flow
# icon   : icon name (components/icons.py)
# fg/bg  : subtle tint used for the node / icon tile
ASSET_TYPES: dict[str, dict] = {
    "Source Database":       {"group": "Source",   "stage": 0, "icon": "server",    "fg": "#475569", "bg": "#EEF2F7", "short": "Source DB"},
    "Source Table":          {"group": "Source",   "stage": 1, "icon": "table",     "fg": "#0E7490", "bg": "#E6F6FA", "short": "Source table"},
    "ETL Process":           {"group": "Pipeline", "stage": 2, "icon": "cog",       "fg": "#7C3AED", "bg": "#F1ECFE", "short": "ETL"},
    "Warehouse Table":       {"group": "Dataset",  "stage": 3, "icon": "database",  "fg": "#2563EB", "bg": "#E8F0FE", "short": "Warehouse"},
    "Transformation Job":    {"group": "Pipeline", "stage": 4, "icon": "shuffle",   "fg": "#9333EA", "bg": "#F5ECFE", "short": "Transform"},
    "Data Mart":             {"group": "Dataset",  "stage": 5, "icon": "box",       "fg": "#D9650B", "bg": "#FFF1E4", "short": "Data mart"},
    "Target Table":          {"group": "Dataset",  "stage": 5, "icon": "target",    "fg": "#0D8F84", "bg": "#E3F7F4", "short": "Target table"},
    "BI Report":             {"group": "Consumer", "stage": 6, "icon": "file-text", "fg": "#0369A1", "bg": "#E6F2FB", "short": "Report"},
    "Dashboard":             {"group": "Consumer", "stage": 6, "icon": "bar-chart", "fg": "#4F46E5", "bg": "#ECEDFE", "short": "Dashboard"},
    "Analytics Application": {"group": "Consumer", "stage": 6, "icon": "cpu",       "fg": "#BE185D", "bg": "#FCEAF2", "short": "Application"},
}
DATASET_TYPES = [t for t, m in ASSET_TYPES.items() if m["group"] == "Dataset"]
PIPELINE_TYPES = [t for t, m in ASSET_TYPES.items() if m["group"] == "Pipeline"]
CONSUMER_TYPES = [t for t, m in ASSET_TYPES.items() if m["group"] == "Consumer"]
SOURCE_TYPES = [t for t, m in ASSET_TYPES.items() if m["group"] == "Source"]
GROUP_LABELS = {"Dataset": "Datasets", "Source": "Sources", "Pipeline": "Pipelines", "Consumer": "Reports & apps"}

# --------------------------------------------------------------------------
# Governance vocabularies
# --------------------------------------------------------------------------
CLASSIFICATIONS: dict[str, dict] = {
    "Public": {
        "tone": "neutral", "rank": 0,
        "summary": "Approved for release outside the bank.",
        "handling": "No handling restrictions. May be published externally once approved by Communications.",
    },
    "Internal": {
        "tone": "info", "rank": 1,
        "summary": "For bank staff and contractors only.",
        "handling": "Share freely inside the bank. Do not disclose externally without owner approval.",
    },
    "Confidential": {
        "tone": "warning", "rank": 2,
        "summary": "Business-sensitive; disclosure would harm the bank or its clients.",
        "handling": "Access on a need-to-know basis. Encrypt in transit and at rest. Owner approval required for extracts.",
    },
    "Highly Confidential": {
        "tone": "serious", "rank": 3,
        "summary": "Personal data or material non-public information.",
        "handling": "Named-user access only, reviewed quarterly. Mask personal data in non-production. No removable media.",
    },
    "Restricted": {
        "tone": "critical", "rank": 4,
        "summary": "Regulated or legally privileged data with the tightest controls.",
        "handling": "Access by explicit approval of the data owner and Compliance. All access is logged and reviewed monthly.",
    },
}
SENSITIVE_LEVELS = ["Highly Confidential", "Restricted"]

CERTIFICATIONS: dict[str, dict] = {
    "Certified":             {"tone": "good",     "icon": "badge-check"},
    "Pending Certification": {"tone": "info",     "icon": "clock"},
    "Not Certified":         {"tone": "neutral",  "icon": "minus-circle"},
    "Certification Expired": {"tone": "critical", "icon": "alert"},
}

CRITICALITY_ORDER = ["Critical", "High", "Medium", "Low"]
CRITICALITY_TONE = {"Critical": "critical", "High": "serious", "Medium": "warning", "Low": "neutral"}

DQ_DIMENSIONS = ["Completeness", "Accuracy", "Consistency", "Timeliness", "Validity", "Uniqueness"]
DQ_DIMENSION_HELP = {
    "Completeness": "Required values are populated.",
    "Accuracy": "Values agree with the system of record.",
    "Consistency": "Values agree across related datasets.",
    "Timeliness": "Data arrives within its agreed service level.",
    "Validity": "Values conform to format, type and range rules.",
    "Uniqueness": "No unintended duplicate records.",
}
DQ_STATUS_TONE = {"Passing": "good", "Warning": "warning", "Failing": "critical", "Not monitored": "neutral"}
RULE_STATUS_TONE = {"Pass": "good", "Warning": "warning", "Fail": "critical"}
SEVERITY_TONE = {"Critical": "critical", "High": "serious", "Medium": "warning", "Low": "neutral"}

DOMAIN_COLORS = {
    "customer": "#2563EB", "retail": "#0E7490", "lending": "#D9650B", "risk": "#BE185D",
    "finance": "#7C3AED", "compliance": "#B45309", "treasury": "#0D8F84", "payments": "#4F46E5",
}
