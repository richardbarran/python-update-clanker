"""Discover, review and apply Python dependency updates in a uv project."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from packaging.utils import canonicalize_name

from python_update_clanker import (
    check_companion_changes,
    library,
    list_candidates,
    review_package_update,
    update_dependencies,
)


def main(argv: Sequence[str] | None = None) -> int:
    """Parse a single command and return its exit status."""
    parser = argparse.ArgumentParser(prog='dependency-update', description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)

    listing = commands.add_parser('list', help='List available direct dependency upgrades.')
    listing.add_argument('--mode', choices=['bump', 'latest'], default='bump')
    listing.add_argument('--json', action='store_true', help='Emit JSON instead of Markdown')
    # Keep accepting --uv for existing callers.
    listing.add_argument('--uv', action='store_true', help=argparse.SUPPRESS)

    review = commands.add_parser('review', help='Review a package upgrade against the current lock.')
    review.add_argument('package', type=lambda name: canonicalize_name(name, validate=True))
    review.add_argument(
        'target',
        nargs='?',
        type=review_package_update.target_version,
        help="'bump', 'next-compatible', an exact newer version, or omit for the latest compatible release",
    )
    review.add_argument('--max-update', choices=('patch', 'minor'), help='Version ceiling for next-compatible')

    check = commands.add_parser('check-companions', help='Validate companion changes against a review.')
    check.add_argument('package')
    check.add_argument('--baseline', type=Path, required=True)
    check.add_argument('--proposed', type=Path, required=True)
    check.add_argument('--review', type=Path, required=True)
    check.add_argument('--json', action='store_true')

    commands.add_parser('baseline', help='Fingerprint the project files before a review.')
    batch = commands.add_parser('batch', help='Preview or approve a transitive refresh.')
    batch.add_argument('--baseline', required=True)
    batch.add_argument('--approve')
    batch.set_defaults(auto_accept=None)
    direct = commands.add_parser('direct', help='Preview or approve a direct upgrade.')
    direct.add_argument('package')
    direct.add_argument('target')
    direct.add_argument('--review', type=Path, required=True)
    direct.add_argument('--baseline', required=True)
    direct.add_argument('--allow-companions', action='store_true')
    consent = direct.add_mutually_exclusive_group()
    consent.add_argument('--approve')
    consent.add_argument('--auto-accept')

    library.configure(commands.add_parser('library', help='Inspect requirements for a published uv library.'))
    args = parser.parse_args(argv)
    if args.command == 'library':
        return library.execute(args)
    if args.command == 'list':
        return list_candidates.execute(args, listing)
    if args.command == 'review':
        if args.max_update and args.target != 'next-compatible':
            review.error('--max-update requires next-compatible')
        return review_package_update.execute(args)
    if args.command == 'check-companions':
        return check_companion_changes.execute(args)
    return update_dependencies.execute(args)
