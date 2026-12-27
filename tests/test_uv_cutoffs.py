"""Check normalized uv lock options independently of the host time zone."""

from datetime import datetime, timedelta, timezone

import pytest
from python_update_clanker.uv_cutoffs import Cutoffs

NOW = datetime(2026, 12, 25, tzinfo=timezone.utc)


def test_relative_cutoffs_take_precedence_over_sentinels():
    options = {
        'exclude-newer': '0001-01-01T00:00:00Z',
        'exclude-newer-span': 'P1W2DT1H2M3.5S',
        'exclude-newer-package': {
            'my-package': {'timestamp': '0001-01-01T00:00:00Z', 'span': 'PT72H'},
            'beta': False,
            'gamma': '2026-03-10T00:00:00.1Z',
        },
    }
    cutoffs = Cutoffs(options, NOW)
    assert cutoffs.for_package('alpha') == NOW - timedelta(days=9, hours=1, minutes=2, seconds=3.5)
    assert cutoffs.for_package('My_Package') == NOW - timedelta(hours=72)
    assert cutoffs.for_package('beta') is None
    assert cutoffs.for_package('gamma') == datetime(2026, 3, 10, microsecond=100000, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    'options',
    [
        {'exclude-newer-span': 'P1Y'},
        {'exclude-newer-package': {'beta': True}},
        {'exclude-newer-package': []},
        {'exclude-newer': '2026-03-10'},
    ],
)
def test_unrecognized_lock_options_fail_closed(options):
    with pytest.raises(ValueError, match='exclude-newer'):
        Cutoffs(options, NOW)
