"""Forward the original script arguments to the unified CLI."""

import sys

from python_update_clanker.cli import main

if __name__ == '__main__':
    raise SystemExit(main(['check-companions', *sys.argv[1:]]))
