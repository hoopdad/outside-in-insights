"""Outside-in Insights FastAPI backend service."""

from __future__ import annotations

import os

SERVICE_NAME = "outside-in-api"
APP_VERSION = os.environ.get("APP_VERSION", "0.1.0")
