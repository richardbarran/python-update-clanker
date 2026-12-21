# /// script
# requires-python = ">=3.10"
# dependencies = ["markdown-it-py", "packaging>=26.4", "tomlkit"]
# ///
"""List direct dependency upgrades without resolving or installing dependencies."""

import argparse
import json
import re
import subprocess
from collections import defaultdict
from datetime import timezone
from http.client import HTTPException
from pathlib import Path

import tomlkit
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import Version
from review_package_update import (
    Cooldown,
    cooldown_hours,
    parsed_line,
    probe_environment,
    requirements_python,
    stable_upgrades,
    uv_output,
    without_comment,
)


def local(path):
    try:
        return path.resolve().relative_to(Path.cwd())
    except ValueError as error:
        raise ValueError(f'{path} is outside the project.') from error


def requirements(path, seen=None, constraint=False):
    """Follow requirements and constraints without treating constraints as dependencies."""
    if seen is None:
        seen = set()
    path = local(path)
    if (path, constraint) in seen:
        return
    seen.add((path, constraint))
    for raw in path.read_text(encoding='utf-8').replace('\\\n', ' ').splitlines():
        line = without_comment(raw)
        if not line:
            continue
        include = re.fullmatch(r'(-r|-c|--requirement|--constraint)(?:\s+|=|(?<=-[rc]))(\S+)', line)
        if include:
            child = path.parent / include[2]
            constrained = constraint or include[1] in ('-c', '--constraint')
            if not constrained and child.suffix == '.txt' and child.with_suffix('.in').is_file():
                # The compiled file also pins transitive packages. Only its input declares dependencies.
                yield from requirements(child.with_suffix('.in'), seen)
                constrained = True
            yield from requirements(child, seen, constrained)
        elif not line.startswith(('--index-url', '--extra-index-url', '--find-links', '--trusted-host')):
            egg = re.search(r'[#&]egg=([A-Za-z0-9._-]+)', line)
            if egg and '://' in line:
                yield f'{egg[1]} @ {line.split()[-1]}', constraint
            else:
                yield line.split(' --hash=', 1)[0], constraint


def project_inputs(inputs):
    if not inputs:
        inputs = sorted({*Path().glob('*.in'), *Path('requirements').glob('*.in')})
        if inputs and Path('uv.lock').exists():
            raise ValueError('Both uv and pip-tools inputs found. Select --uv or provide --requirements paths.')
    if not inputs:
        if not Path('uv.lock').is_file():
            raise ValueError('No uv.lock or conventional .in inputs found. Supply --requirements FILE.in.')
        return []
    paths = [local(path) for path in inputs]
    for path in paths:
        if path.suffix != '.in' or not path.is_file() or not path.with_suffix('.txt').is_file():
            raise ValueError(
                f'Expected a .in input and matching .txt file for {path}. Specify --requirements explicitly.'
            )
    return paths


def uv_files():
    project = tomlkit.parse(Path('pyproject.toml').read_text(encoding='utf-8')).unwrap()
    metadata = project.get('project', {})
    settings = project.get('tool', {}).get('uv', {})
    if 'workspace' in settings or 'dependencies' in metadata.get('dynamic', []):
        raise ValueError('Workspace or dynamic dependency discovery is unsupported.')
    groups = [metadata.get('dependencies', []), settings.get('dev-dependencies', [])]
    groups.extend(metadata.get('optional-dependencies', {}).values())
    groups.extend(project.get('dependency-groups', {}).values())
    declarations = [(line, False) for group in groups for line in group if isinstance(line, str)]
    declarations.extend((line, True) for line in settings.get('constraint-dependencies', []))
    exported = uv_output(
        'export',
        '--frozen',
        '--all-groups',
        '--all-extras',
        '--no-hashes',
        '--no-header',
        '--no-annotate',
        '--no-emit-project',
        '--format',
        'requirements-txt',
    )
    return declarations, exported.splitlines()


def discover(args):
    paths = [] if args.uv else project_inputs(args.requirements)
    files = {}
    if paths:
        python = requirements_python([path.with_suffix('.txt') for path in paths])
        for path in paths:
            lock = path.with_suffix('.txt')
            files[str(lock)] = list(requirements(path)), lock.read_text(encoding='utf-8').splitlines()
    else:
        python = uv_output('python', 'find', '--no-python-downloads')
        files['uv.lock'] = uv_files()
    environment = probe_environment(python)
    declarations = defaultdict(lambda: defaultdict(list))
    pins = defaultdict(dict)
    for source, (inputs, lines) in files.items():
        direct = set()
        active = defaultdict(list)
        for line, constraint in inputs:
            requirement = parsed_line(line)
            if not requirement:
                raise ValueError(f'Unsupported requirement or directive in the inputs for {source}.')
            if requirement.marker and not requirement.marker.evaluate(environment):
                continue
            name = canonicalize_name(requirement.name)
            active[name].append(requirement)
            if not constraint:
                direct.add(name)
        for name in direct:
            declarations[name][source] = active[name]
        for line in lines:
            pin = parsed_line(without_comment(line).split(' --hash=', 1)[0].removesuffix('\\').strip())
            if not pin or (pin.marker and not pin.marker.evaluate(environment)):
                continue
            name = canonicalize_name(pin.name)
            if name not in direct:
                continue
            version = None
            if len(pin.specifier) == 1:
                spec = next(iter(pin.specifier))
                if spec.operator == '==' and '*' not in spec.version:
                    version = Version(spec.version)
            if source in pins[name] and pins[name][source] != version:
                raise ValueError(f'Conflicting active pins for {name} in {source}.')
            pins[name][source] = version
        for name in direct:
            pins[name].setdefault(source, None)
    for name in sorted(pins):
        yield name, declarations[name], pins[name]


def update_type(current, target):
    if current.epoch != target.epoch or current.major != target.major:
        return 'major'
    if current.minor != target.minor:
        return 'minor'
    return 'patch'


def select(row, current, constraints, mode, cooldown):
    name = row['package']
    versions = stable_upgrades(cooldown.published(name), current)
    if not versions:
        return row | {'status': 'up_to_date'}
    target = versions[0] if mode == 'bump' else versions[-1]
    if mode == 'latest' and cooldown.hours:
        for version in reversed(versions):
            if not cooldown.reason(name, version):
                target = version
                break
    reason = cooldown.reason(name, target) if cooldown.hours else None
    uploaded, complete = cooldown.first_upload(name, target)
    return row | {
        'status': 'cooldown' if reason else 'candidate',
        'reason': reason,
        'target': str(target),
        'target_uploaded_at': uploaded.astimezone(timezone.utc).isoformat() if complete else None,
        'update_type': update_type(current, target),
        'within_constraints': constraints.contains(target),
    }


def candidates(args, cooldown):
    for name, declarations, pins in discover(args):
        base = dict(
            package=name,
            current_version=None,
            target=None,
            target_uploaded_at=None,
            update_type=None,
            within_constraints=None,
            reason=None,
            sources=sorted(pins),
        )
        bounds = SpecifierSet(','.join(str(req.specifier) for group in declarations.values() for req in group))
        if bounds.is_unsatisfiable():
            detail = '; '.join(
                f'{source}: {req.specifier}' for source, group in sorted(declarations.items()) for req in group
            )
            yield base | {'status': 'conflict', 'reason': f'Conflicting declarations ({detail}).'}
            continue
        grouped = defaultdict(list)
        for source, version in sorted(pins.items()):
            if any(req.url for req in declarations.get(source, [])):
                version = None
            grouped[version].append(source)
        for current, sources in grouped.items():
            row = base | {'sources': sources}
            if current is None:
                yield row | {'status': 'unsupported', 'reason': 'No unique exact registry pin.'}
                continue
            row['current_version'] = str(current)
            try:
                yield select(row, current, bounds, args.mode, cooldown)
            except (ValueError, OSError, HTTPException, KeyError, TypeError) as error:
                yield row | {'status': 'technical_error', 'reason': str(error)}


def markdown(report):
    print(f'## Dependency updates ({report["mode"]})\n')
    print('| Package | Current | Target | Type | Within constraints | Uploaded | Status | Sources | Reason |')
    print('|---|---|---|---|---|---|---|---|---|')
    for row in report['results']:
        values = [
            row[key]
            for key in (
                'package',
                'current_version',
                'target',
                'update_type',
                'within_constraints',
                'target_uploaded_at',
                'status',
            )
        ]
        values.extend([', '.join(row['sources']), row['reason']])
        print(
            '| '
            + ' | '.join(
                '—' if value is None else str(value).replace('|', r'\|').replace('\n', ' ') for value in values
            )
            + ' |'
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=['bump', 'latest'], default='bump')
    parser.add_argument('--json', action='store_true', help='Emit JSON instead of Markdown')
    parser.add_argument('--cooldown-hours', type=int)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument('--requirements', type=Path, action='append')
    scope.add_argument('--uv', action='store_true')
    args = parser.parse_args()
    try:
        hours = args.cooldown_hours if args.cooldown_hours is not None else cooldown_hours()
        if hours is not None and hours <= 0:
            parser.error('--cooldown-hours must be positive')
        results = list(candidates(args, Cooldown(hours)))
    except (ValueError, OSError, subprocess.SubprocessError, tomlkit.exceptions.TOMLKitError) as error:
        parser.error(str(error))
    report = dict(schema_version='1.0', mode=args.mode, cooldown_hours=hours, results=results)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        markdown(report)
    return int(any(row['status'] in ('technical_error', 'conflict') for row in results))


if __name__ == '__main__':
    raise SystemExit(main())
