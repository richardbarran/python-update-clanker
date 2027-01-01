"""Review and apply narrowly scoped lower-bound edits for a uv library."""

from __future__ import annotations

import json
import re
from http.client import HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import tomlkit
from packaging.requirements import Requirement
from packaging.version import Version

from python_update_clanker import update_application_dependencies as updates
from python_update_clanker.library_project import Declaration
from python_update_clanker.library_resolver import Plan
from python_update_clanker.release_notes import release_notes
from python_update_clanker.review_dependency_update import published_releases
from python_update_clanker.uv_pins import direct_groups


def lower_bound(declaration: Declaration) -> Version | None:
    """Identify an existing lower bound without treating exclusions as minimums."""
    return max(
        (
            Version(spec.version.removesuffix('.*'))
            for spec in declaration.requirement.specifier
            if spec.operator in ('>=', '>', '~=', '==')
        ),
        default=None,
    )


def raise_bound(declaration: Declaration, target: Version) -> str:
    """Tighten a declaration while keeping its name, extras, marker and other restrictions."""
    old = lower_bound(declaration)
    if old is not None and old >= target:
        return declaration.text
    if target not in declaration.requirement.specifier:
        raise ValueError(f'{target} is outside {declaration.text}. Review conditional requirements.')
    head, separator, marker = declaration.text.partition(';')
    match = re.fullmatch(r'(\s*[\w.-]+(?:\s*\[[^]]*\])?)(.*)', head.rstrip())
    if not match:
        raise ValueError(f'Cannot safely edit {declaration.text}.')
    remaining = [str(spec) for spec in declaration.requirement.specifier if spec.operator != '>=']
    bounds = ','.join([f'>={target}', *sorted(remaining)])
    updated = match[1] + bounds + head[len(head.rstrip()) :] + separator + marker
    Requirement(updated)
    return updated


def changes(data: bytes, plan: Plan) -> tuple[bytes, list[dict[str, Any]]]:
    """Prepare a TOML change for the selected declarations only."""
    document = tomlkit.parse(data.decode())
    sections = dict(direct_groups(document))
    edits = []
    active = {(d.section, d.index): d for result in plan.minimum for d in result.row.active}
    for (section, index), d in active.items():
        # A marker may restrict this declaration to a later Django series.
        target, label = min((r.versions[d.name], r.row.label) for r in plan.minimum if d in r.row.active)
        reason = plan.reasons[d.name]
        if target != plan.floors[d.name]:
            reason = f'{label} resolved {target}, the earliest version for this declaration.'
        proposed = raise_bound(d, target)
        if proposed == d.text:
            continue
        if sections[section][index] != d.text:
            raise ValueError('Dependency declarations changed. Start a fresh review.')
        sections[section][index] = proposed
        old = lower_bound(d)
        edits.append(
            dict(
                package=d.name,
                section=section,
                index=index,
                before=d.text,
                after=proposed,
                previous=str(old) if old is not None else None,
                target=str(target),
                reason=reason,
            )
        )
    return (tomlkit.dumps(document).encode() if edits else data), edits


def evidence(edits: list[dict[str, Any]]) -> dict[str, Any]:
    """Collect release notes only when public package lookup was requested."""
    notes: dict[str, Any] = {}
    for edit in edits:
        name = edit['package']
        if not edit['previous']:
            notes[name] = {'status': 'manual_review', 'reason': 'No previous minimum. Check project usage.'}
            continue
        start, end = Version(edit['previous']), Version(edit['target'])
        try:
            versions = sorted(
                {end}
                | {v for v in published_releases(name) if start < v <= end and not v.is_prerelease and not v.local}
            )
            notes.setdefault(name, {}).update(release_notes(name, versions))
        except (ValueError, OSError, HTTPException, KeyError, TypeError) as error:
            notes[name] = {'status': 'lookup_failed', 'reason': str(error)}
    return notes


def proposal(before: updates.Files, plan: Plan, approval: str | None, notes: bool) -> dict[str, Any]:
    """Preview exact file changes and require a matching approval before writing."""
    project, lock = updates.PROJECT, updates.LOCK
    updated, edits = changes(before[project], plan)
    report = plan.report()
    report.update(changes=edits, status='unchanged', diff='')
    if not edits:
        return report
    if lock in before:
        with TemporaryDirectory(prefix='library-preview-', dir=Path.cwd().parent) as scratch:
            after = updates.resolve(Path(scratch), before, updated, [])
    else:
        after = {**before, project: updated}
    token = updates.fingerprint(
        updates.baseline(before).encode(), json.dumps(report, sort_keys=True).encode(), updated, after.get(lock, b'')
    )
    report.update(status='preview', approval=token, diff=updates.diff({lock: b'', **before}, {lock: b'', **after}))
    if notes:
        report['release_notes'] = evidence(edits)
    if before != updates.snapshot(optional_lock=True):
        raise ValueError('Project changed during preview. Review again.')
    if approval is not None:
        if approval != token:
            raise ValueError('Proposal changed. Review the new diff and obtain fresh approval.')
        if lock in before:
            updates.install(before, after)
        else:
            updates.replace_file(project, updated)
        report['status'] = 'applied'
    return report
