# /// script
# requires-python = ">=3.10"
# dependencies = ["jsonschema>=4.18", "packaging>=24.2", "tomlkit"]
# ///
"""Check a reviewed uv lockstep upgrade without authorising or applying it."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import tomlkit
from jsonschema import Draft202012Validator
from packaging.utils import canonicalize_name
from packaging.version import Version
from uv_pins import pinned_project, within_limit

SCHEMAS = Path(__file__).resolve().parents[1] / 'schemas'


def distribution(value: object) -> str:
    """Validate and canonicalise a distribution name."""
    if not isinstance(value, str):
        raise ValueError('Expected a distribution name.')
    return canonicalize_name(value, validate=True)


def allowed_companions(project: dict[str, Any], name: str) -> set[str]:
    """Read and validate the directional companion rule for a package."""
    settings = project.get('tool', {}).get('python-update-clanker', {})
    rules = settings.get('preapproved-companions', {})
    if not isinstance(rules, dict):
        raise ValueError('Expected a preapproved-companions table.')
    allowed = {}
    for key, values in rules.items():
        target = distribution(key)
        if target in allowed or not isinstance(values, list) or not values:
            raise ValueError(f'Invalid or duplicate rule for {target}.')
        companions = {distribution(value) for value in values}
        if target in companions or len(companions) != len(values):
            raise ValueError(f'Self-reference or duplicate companion for {target}.')
        allowed[target] = companions
    if name not in allowed:
        raise ValueError(f'No pre-approved companions for {name}.')
    return allowed[name]


def unique_keys(items: list[tuple[str, Any]]) -> dict[str, Any]:
    """Reject duplicate keys while decoding a review."""
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('Duplicate key in the review JSON.')
        result[key] = value
    return result


def reviewed_versions(path: Path, name: str) -> tuple[dict[str, str], str, str]:
    """Validate the review and return the packages and shared version transition."""
    review = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique_keys)
    schema = json.loads((SCHEMAS / 'review-package-update.json').read_text(encoding='utf-8'))
    if not Draft202012Validator(schema).is_valid(review):
        raise ValueError('Invalid package review response.')
    if review['verdict'] != 'companion_changes_required':
        raise ValueError(f'Review verdict {review["verdict"]} is ineligible.')
    versions = review['packages']
    if review['package'] != name or name not in versions or len(versions) < 2 or review['removed_packages']:
        raise ValueError('Expected the requested target and companion upgrades only.')
    old, new = review['current_version'], versions[name]
    if not old or Version(new) <= Version(old) or set(versions.values()) != {new}:
        raise ValueError('The review must specify one newer version for all packages.')
    return versions, old, new


def read_lock(data: bytes) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """Separate lock settings from the unique package entries."""
    lock = tomlkit.parse(data.decode('utf-8')).unwrap()
    packages = lock.pop('package', None)
    if type(lock.get('version')) is not int or lock['version'] != 1 or not isinstance(packages, list):
        raise ValueError('Expected a uv.lock version 1 package list.')
    indexed = {}
    for package in packages:
        name = distribution(package['name'])
        if name in indexed:
            raise ValueError(f'Ambiguous lock entries for {name}.')
        if not isinstance(package.get('source'), dict) or not package['source']:
            raise ValueError(f'Missing source for {name}.')
        indexed[name] = package
    return lock, indexed


def fixed_fields(package: dict[str, Any]) -> tuple[dict[str, Any], set[str | tuple[str, str, int | None]]]:
    """Collect metadata and artifact origins that must survive an upgrade."""
    # Distribution filenames, hashes and sizes vary with the release. Preserve
    # registry identity and reject a switch to an unexpected artifact host.
    fields = package.copy()
    fields.pop('version')
    source = fields['source']
    if set(source) != {'registry'} or not isinstance(source['registry'], str) or not source['registry']:
        raise ValueError('Only registry upgrades are eligible.')
    files = fields.pop('wheels', [])
    if not isinstance(files, list):
        raise ValueError('Invalid wheel list.')
    files = files.copy()
    if 'sdist' in fields:
        files.append(fields.pop('sdist'))
    origins: set[str | tuple[str, str, int | None]] = set()
    for artifact in files:
        if not isinstance(artifact, dict) or ('url' in artifact) == ('path' in artifact):
            raise ValueError('Expected a single artifact location.')
        if 'url' in artifact:
            url = urlsplit(artifact['url'])
            if not url.hostname or url.username is not None or url.scheme not in ('http', 'https'):
                raise ValueError('Unexpected artifact URL.')
            origins.add((url.scheme, url.hostname, url.port))
        else:
            origins.add(str(Path(artifact['path']).parent))
    return fields, origins


def expect_root_pin(packages: dict[str, dict[str, Any]], name: str, old: str, new: str) -> None:
    """Adjust the in-memory baseline for uv's copy of the reviewed direct pin."""
    for package in packages.values():
        if package['source'] not in ({'virtual': '.'}, {'editable': '.'}):
            continue
        metadata = package.get('metadata', {})
        groups = [metadata.get('requires-dist', []), *metadata.get('requires-dev', {}).values()]
        for entries in groups:
            for entry in entries:
                if distribution(entry['name']) == name and entry.get('specifier') == f'=={old}':
                    entry['specifier'] = f'=={new}'


def check(name: str, baseline: Path, proposed: Path, review: Path) -> list[dict[str, str]]:
    """Verify that the scratch lock contains exactly the reviewed changes."""
    project, limits = pinned_project()
    allowed = allowed_companions(project, name)
    versions, old, new = reviewed_versions(review, name)
    for package in versions:
        if not within_limit(Version(old), Version(new), limits.get(package)):
            raise ValueError(f'{package} {new} exceeds its allowed-updates limit.')
    if not (set(versions) - {name}) <= allowed:
        raise ValueError('The review includes an unapproved companion.')
    original = baseline.read_bytes()
    if Path('uv.lock').read_bytes() != original:
        raise ValueError('The working uv.lock differs from the review baseline.')
    before, previous = read_lock(original)
    after, following = read_lock(proposed.read_bytes())
    if before != after:
        raise ValueError('Lock settings or resolution markers changed.')
    if previous.keys() != following.keys():
        raise ValueError('Packages were added or removed.')
    expect_root_pin(previous, name, old, new)
    changed = {key for key in previous if previous[key] != following[key]}
    if changed != set(versions):
        raise ValueError('The proposed lock changes differ from the review.')
    changes = []
    for key in [name, *sorted(changed - {name})]:
        start, end = previous[key], following[key]
        if start.get('version') != old or end.get('version') != new:
            raise ValueError(f'{key} does not match the reviewed lockstep upgrade.')
        if fixed_fields(start) != fixed_fields(end):
            raise ValueError(f'Source, markers or dependency metadata changed for {key}.')
        changes.append({'package': key, 'from': old, 'to': new})
    return changes


def main() -> int:
    """Report companion eligibility without applying the upgrade."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package')
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--proposed', type=Path, required=True)
    parser.add_argument('--review', type=Path, required=True)
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args()
    name = args.package
    changes = []
    try:
        name = distribution(name)
        changes = check(name, args.baseline, args.proposed, args.review)
        reason = 'All reviewed changes satisfy the configured lockstep rule.'
    except (ValueError, OSError, tomlkit.exceptions.TOMLKitError) as error:
        reason = str(error)
    except (KeyError, TypeError, AttributeError):
        reason = 'Malformed project configuration or lockfile.'
    result = dict(schema_version='1.0', eligible=bool(changes), package=name, changes=changes, reason=reason)
    print(json.dumps(result, indent=2) if args.json else reason)
    return 0 if changes else 1


if __name__ == '__main__':
    raise SystemExit(main())
