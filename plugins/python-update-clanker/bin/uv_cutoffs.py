"""Preview the release cutoffs uv serializes in a project's lockfile."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import tomlkit
from packaging.utils import canonicalize_name

# uv normalizes user-facing durations before writing them to uv.lock.
SPAN = re.compile(r'P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?')


def cutoff(value: object, now: datetime) -> datetime | None:
    """Resolve a lockfile timestamp, duration or explicit exemption in UTC."""
    if value is False:
        return None
    if isinstance(value, dict):
        # The timestamp beside a span may be a year-one compatibility sentinel.
        if 'span' in value:
            span = value['span']
            match = SPAN.fullmatch(span) if isinstance(span, str) else None
            if not match or not any(match.groups()):
                raise ValueError(f'Unsupported uv.lock exclude-newer span: {span!r}')
            weeks, days, hours, minutes, seconds = match.groups('0')
            return now - timedelta(
                weeks=int(weeks), days=int(days), hours=int(hours), minutes=int(minutes), seconds=float(seconds)
            )
        value = value.get('timestamp')
    if isinstance(value, str):
        # Python 3.10 accepts only three or six fractional digits.
        timestamp = re.sub(r'\.(\d+)', lambda match: '.' + match[1][:6].ljust(6, '0'), value)
        date = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
        if date.tzinfo is not None:
            return date.astimezone(timezone.utc)
    raise ValueError(f'Invalid uv.lock exclude-newer cutoff: {value!r}')


class Cutoffs:
    """Evaluate every package against one snapshot of uv's lock options."""

    def __init__(self, options: dict[str, Any], now: datetime) -> None:
        default = options.get('exclude-newer', False)
        if 'exclude-newer-span' in options:
            default = {'span': options['exclude-newer-span']}
        self.default = cutoff(default, now)
        overrides = options.get('exclude-newer-package', {})
        if not isinstance(overrides, dict):
            raise ValueError('Invalid uv.lock exclude-newer-package table.')
        self.packages = {canonicalize_name(name): cutoff(value, now) for name, value in overrides.items()}

    @classmethod
    def from_lock(cls) -> Cutoffs:
        """Load the settings recorded by uv for the current project."""
        lock = tomlkit.parse(Path('uv.lock').read_text(encoding='utf-8')).unwrap()
        return cls(lock.get('options', {}), datetime.now(timezone.utc))

    def for_package(self, name: str) -> datetime | None:
        """Prefer a package-specific cutoff or exemption over the global rule."""
        return self.packages.get(canonicalize_name(name), self.default)
