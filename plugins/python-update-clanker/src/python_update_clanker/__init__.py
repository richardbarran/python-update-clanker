"""Dependency discovery, review and approved updates for uv projects."""

from pathlib import Path

# uv installs the local project in editable mode inside the plugin.
PLUGIN_ROOT = Path(__file__).resolve().parents[2]
