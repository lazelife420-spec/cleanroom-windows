"""Safety characterization tests for Force Remove leftover targeting.

These tests encode the conservative matching rules decided in the
leftover-matching safety audit. False positives must not match; safe
positives must match; uncertain cases should be rejected (false negative
is preferable to false positive).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

import uninstaller


# ---------------------------------------------------------------------------
# Tokenization
# ---------------------------------------------------------------------------
@pytest.mark.parametrize('program, expected', [
    ('Notepad', ['notepad']),
    ('Notepad++', ['notepad']),  # ++ is non-alphanumeric and dropped
    ('Mozilla Firefox', ['mozilla', 'firefox']),  # mozilla treated as vendor in match tests
    ('VLC media player', ['vlc']),  # media and player are generic
    ('Game Launcher', ['game']),  # launcher is generic
    ('Photo editor PRO', ['photo']),  # editor and pro are generic
    ('MegaCorp FooPlayer', ['mega', 'foo']),  # corp is a stopword, player is generic
    ('FooPlayer', ['foo']),  # player is generic
    ('MegaCorp Foo Player', ['mega', 'foo']),  # corp is a stopword, player is generic
    ('My 2.0 App', []),  # 'my' is too short; 'app' is a generic-only token
    ('7-Zip', ['zip']),
    ('7Plus', ['plus']),
    ('App 1.0beta', []),  # 'app' is generic-only after version removal
    ('Foo v10.5', ['foo']),
    ('My 0esr Build', ['build']),
    ('Library 2.0rc1', ['library']),
    ('x64 Emulator', ['emulator']),
    ('64-bit Def', ['def']),  # '64-bit' is an architecture marker and removed
    ('x86 Tool', []),  # 'tool' is generic-only
    ('32-bit App', []),  # 'app' is generic-only
    ('Defender x64', ['defender']),
    ('Notepad (x86 Edition)', ['notepad']),
    ('My App Setup', []),  # 'app' generic, 'setup' packaging, 'my' too short
    ('App Updater', []),  # 'app' generic-only, 'updater' packaging
    ('Foo\'s Bar', ['foo', 'bar']),
    ('Photo  editor  PRO', ['photo']),  # repeated separators; editor/pro generic
    ('   The App   ', []),  # the is a stopword, app is generic-only
    ('', []),
    ('   ', []),
    ('1.0', []),
    ('x64', []),
    ('32-bit', []),
    ('7+ 1.0', []),
    ('The Software Edition', []),
])
def test_name_tokens_normalization(program, expected):
    assert uninstaller.name_tokens(program) == expected


def test_name_tokens_preserves_original():
    original = 'FooPlayer 3.1 (x64 Edition)'
    uninstaller.name_tokens(original)
    assert original == 'FooPlayer 3.1 (x64 Edition)'


def test_name_tokens_publisher_can_suppress_vendor():
    # Without publisher, 'mozilla' is treated as a product token.
    assert 'mozilla' in uninstaller.name_tokens('Mozilla Firefox')
    # With publisher, 'mozilla' is treated as a vendor token.
    assert uninstaller.name_tokens('Mozilla Firefox', publisher='Mozilla') == ['firefox']


# ---------------------------------------------------------------------------
# Conservative directory matching
# ---------------------------------------------------------------------------
MATCH_CASES = [
    # (program, publisher, candidates, expected_matches)
    # False positives that must NOT match
    ('Notepad', '', ['NotepadPlusPlus', 'MyNotepad', '++Notepad', 'Notepad-Plus-Plus'], []),
    ('Unity', '', ['Disunity', 'UnityHub', 'MyUnityProject'], []),
    ('Firefox', '', ['FireFoxNightly', 'FireFox Nightly'], []),
    ('Mozilla Firefox', 'Mozilla', ['Mozilla', 'MozillaThunderbird', 'Thunderbird'], []),
    ('App', '', ['Application', 'MyApp', 'AnyAppHere'], []),
    ('VLC media player', '', ['MyVLCStuff', 'VideoLAN', 'VLCPlayer'], []),
    ('Photo editor PRO', '', ['EditorTools', 'MyEditor'], []),
    ('Game Launcher', '', ['SteamLauncher', 'MyLauncher'], []),
    ('64-bit Def', '', ['BitDefender', 'Rabbit'], []),

    # Safe positives
    ('Notepad', '', ['Notepad'], ['Notepad']),
    ('Notepad', '', ['notepad'], ['notepad']),
    ('Firefox', '', ['Firefox'], ['Firefox']),
    ('Firefox', '', ['Firefox-Profiles'], ['Firefox-Profiles']),
    ('Firefox', '', ['FireFox-ESR'], ['FireFox-ESR']),
    ('Mozilla Firefox', 'Mozilla', ['Firefox'], ['Firefox']),
    ('Mozilla Firefox', 'Mozilla', ['Firefox-Profiles'], ['Firefox-Profiles']),
    ('VLC media player', '', ['VLC'], ['VLC']),
    ('VLC media player', '', ['vlc-3.0.18'], ['vlc-3.0.18']),
    ('Game Launcher', '', ['Game'], ['Game']),
    ('Game Launcher', '', ['Game Launcher'], ['Game Launcher']),
    ('Photo editor PRO', '', ['Photo'], ['Photo']),
    ('MegaCorp FooPlayer', 'MegaCorp', ['Foo'], ['Foo']),
    ('MegaCorp FooPlayer', 'MegaCorp', ['FooPlayer'], ['FooPlayer']),
    ('MegaCorp FooPlayer', 'MegaCorp', ['Foo Player'], ['Foo Player']),

    # Architecture / packaging suffixes
    ('FooPlayer', '', ['FooPlayerx64'], ['FooPlayerx64']),
    ('FooPlayer', '', ['FooPlayer-Setup'], ['FooPlayer-Setup']),
    ('FooPlayer', '', ['FooPlayerInstaller'], ['FooPlayerInstaller']),

    # Version suffixes
    ('FooPlayer', '', ['FooPlayer-4.0'], ['FooPlayer-4.0']),
    ('Firefox', '', ['Firefox-115'], ['Firefox-115']),
]


@pytest.mark.parametrize('program, publisher, candidates, expected', MATCH_CASES)
def test_match_leftover_dirs(program, publisher, candidates, expected):
    matched = uninstaller.match_leftover_dirs(program, candidates, publisher=publisher)
    assert sorted(matched) == sorted(expected)


def test_match_leftover_dirs_uses_boundary_aware_explanation():
    """A match must be explainable by a complete product token."""
    explanations = uninstaller.leftover_match_explanations('Notepad', ['Notepad', 'MyNotepad'])
    by_candidate = {e['candidate']: e for e in explanations}
    assert by_candidate['Notepad']['matched'] is True
    assert by_candidate['Notepad']['token'] == 'notepad'
    assert by_candidate['MyNotepad']['matched'] is False


# ---------------------------------------------------------------------------
# find_leftovers stays top-level-only
# ---------------------------------------------------------------------------
def test_find_leftovers_top_level_only(tmp_path):
    root = tmp_path / 'Program Files'
    (root / 'FooPlayer').mkdir(parents=True)
    (root / 'FooPlayer' / 'cache').mkdir()
    (root / 'BarTool').mkdir()
    found = uninstaller.find_leftovers('FooPlayer 2.0', roots=[root])
    assert sorted(Path(p).name for p in found) == ['FooPlayer']


def test_find_leftovers_no_recursion_into_vendor_subfolder(tmp_path):
    root = tmp_path / 'AppData'
    vendor = root / 'FooCorp'
    vendor.mkdir(parents=True)
    (vendor / 'FooPlayer').mkdir()
    (vendor / 'BarTool').mkdir()
    found = uninstaller.find_leftovers('FooPlayer 2.0', roots=[root])
    # FooCorp is a vendor folder; without product-level evidence at the top
    # level it must not be proposed.
    assert 'FooCorp' not in {Path(p).name for p in found}
    assert 'FooPlayer' not in {Path(p).name for p in found}


# ---------------------------------------------------------------------------
# Registry matching inherits the same conservative rules
# ---------------------------------------------------------------------------
def test_match_registry_keys_uses_conservative_matching():
    matched = uninstaller.match_registry_keys(
        'Mozilla Firefox', ['Firefox', 'Mozilla', 'Mozilla Thunderbird'],
        publisher='Mozilla')
    assert 'Firefox' in matched
    assert 'Mozilla' not in matched
    assert 'Mozilla Thunderbird' not in matched


# ---------------------------------------------------------------------------
# No-token programs are handled safely
# ---------------------------------------------------------------------------
@pytest.mark.parametrize('program', [
    '7+ 1.0',
    'The Software Edition',
    '1.0',
    'x64',
    '!!!',
    '   ',
    '',
])
def test_match_leftover_dirs_no_tokens_returns_empty(program):
    assert uninstaller.match_leftover_dirs(program, ['anything', 'Something']) == []


# ---------------------------------------------------------------------------
# Determinism and deduplication
# ---------------------------------------------------------------------------
def test_match_leftover_dirs_deterministic_and_unique():
    candidates = ['FooPlayer', 'fooPlayer', 'FOOPLAYER', 'FooPlayer-4.0']
    matched = uninstaller.match_leftover_dirs('FooPlayer', candidates)
    assert matched == ['FooPlayer', 'fooPlayer', 'FOOPLAYER', 'FooPlayer-4.0']
