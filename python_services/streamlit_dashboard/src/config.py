# streamlit_dashboard/config.py
import os

POSTGRES_HOST = os.getenv("POSTGRES_HOST", "localhost")
POSTGRES_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
POSTGRES_DB = os.getenv("POSTGRES_DB", "telemetry")
POSTGRES_USER = os.getenv("POSTGRES_USER", "pipeline_dashboard")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD")

DASHBOARD_REFRESH_SECONDS = max(10, int(os.getenv("DASHBOARD_REFRESH_SECONDS", "10")))

# Severity colour mapping
SEVERITY_COLOURS = {
    "CRITICAL": "#e74c3c",
    "WARNING": "#f39c12",
    "INFO": "#3498db",
}

STATUS_COLOURS = {
    "healthy": "#2ecc71",
    "unhealthy": "#e74c3c",
    "disconnected": "#95a5a6",
}

STATUS_ICONS = {
    "healthy": "✅",
    "unhealthy": "🔴",
    "disconnected": "⚫",
}
