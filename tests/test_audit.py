"""Unit tests for audit.py HTML export."""
import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import audit


def test_export_html_audit_contains_proof_sections(tmp_path):
    feed = [{'when': '2026-06-10T12:00:00', 'reason': 'large-file', 'src': 'C:\\a',
             'size': 1024, 'present': True, 'kind': 'file'}]
    custody = {'verified': 1, 'total': 1, 'missing': 0, 'bytes_in_custody': 1024, 'missing_items': []}
    summary = {'total_actions': 1, 'present': 1, 'missing': 0, 'bytes_moved': 1024,
               'reasons': Counter({'large-file': 1}), 'restore_events': 0}
    out = tmp_path / 'audit.html'
    audit.export_html_audit(feed, custody, summary, 100, out)
    html = out.read_text(encoding='utf-8')
    assert 'CUSTODY VERIFIED' in html
    assert 'Trust score' in html
    assert 'large-file' in html
    assert 'C:\\a' in html or 'C:&#92;a' in html or 'C:\\\\a' in html


def test_proof_pack_trust_score_caps_when_items_missing(tmp_path):
    feed = []
    custody = {
        'verified': 1181,
        'total': 1182,
        'missing': 1,
        'bytes_in_custody': 0,
        'missing_items': ['missing-item'],
    }
    summary = {
        'total_actions': 1182,
        'present': 1181,
        'missing': 1,
        'bytes_moved': 0,
        'reasons': Counter(),
        'restore_events': 0,
    }
    out = tmp_path / 'audit-gaps.html'
    audit.export_html_audit(feed, custody, summary, 100, out)
    html = out.read_text(encoding='utf-8')
    assert 'GAPS DETECTED' in html
    assert 'Missing from archive</span>' in html
    assert '>1</b><span>Missing from archive</span>' in html
    assert '1181/1182' in html
    assert 'Trust score: <strong>100/100</strong>' not in html
    assert 'Trust score: <strong>99/100</strong>' in html


def test_proof_pack_trust_score_perfect_when_nothing_missing(tmp_path):
    feed = []
    custody = {
        'verified': 1182,
        'total': 1182,
        'missing': 0,
        'bytes_in_custody': 0,
        'missing_items': [],
    }
    summary = {
        'total_actions': 1182,
        'present': 1182,
        'missing': 0,
        'bytes_moved': 0,
        'reasons': Counter(),
        'restore_events': 0,
    }
    out = tmp_path / 'audit-clean.html'
    audit.export_html_audit(feed, custody, summary, 100, out)
    html = out.read_text(encoding='utf-8')
    assert 'CUSTODY VERIFIED' in html
    assert 'Trust score: <strong>100/100</strong>' in html
    assert '1182/1182' in html

def _mk_audit(tmp_path, name, custody, feed=None, summary=None):
    """Minimal export helper for CP-0189 verification-semantics tests."""
    out = tmp_path / name
    audit.export_html_audit(
        feed or [], custody,
        summary or {
            'total_actions': custody.get('total', 0),
            'present': custody.get('verified', 0),
            'missing': custody.get('missing', 0),
            'bytes_moved': 0,
            'reasons': Counter(),
            'restore_events': 0,
        },
        100, out)
    return out.read_text(encoding='utf-8')


def test_no_verification_seal_in_any_state(tmp_path):
    """The legacy 'Verified proof receipt seal' is gone entirely — archived-file
    presence is not cryptographic proof, so no seal is earned by any state."""
    states = (
        {'verified': 0, 'total': 0, 'missing': 0},      # NO ACTIONS YET
        {'verified': 1, 'total': 2, 'missing': 1},      # GAPS DETECTED
        {'verified': 1, 'total': 1, 'missing': 0},      # CUSTODY VERIFIED (presence only)
    )
    for c in states:
        c.update(bytes_in_custody=0, missing_items=[])
        html = _mk_audit(tmp_path, 'seal.html', c)
        assert 'class="seal"' not in html
        assert 'Verified proof receipt seal' not in html


def test_status_labels_still_render(tmp_path):
    assert 'NO ACTIONS YET' in _mk_audit(tmp_path, 'e.html',
        {'verified': 0, 'total': 0, 'missing': 0, 'bytes_in_custody': 0, 'missing_items': []})
    assert 'GAPS DETECTED' in _mk_audit(tmp_path, 'g.html',
        {'verified': 1, 'total': 2, 'missing': 1, 'bytes_in_custody': 0, 'missing_items': ['x']})
    assert 'CUSTODY VERIFIED' in _mk_audit(tmp_path, 'o.html',
        {'verified': 1, 'total': 1, 'missing': 0, 'bytes_in_custody': 0, 'missing_items': []})


def test_publisher_mark_independent_of_custody_status(tmp_path):
    """The canonical PF publisher mark identifies the maker, not the verification
    result — it appears in every custody state (when the asset exists)."""
    if not Path('assets/brand/pf-mark-g-header.webp').exists():
        pytest.skip('canonical publisher mark asset not staged')
    for c in ({'verified': 0, 'total': 0, 'missing': 0},
              {'verified': 1, 'total': 2, 'missing': 1},
              {'verified': 1, 'total': 1, 'missing': 0}):
        c.update(bytes_in_custody=0, missing_items=[])
        assert 'class="pubmark"' in _mk_audit(tmp_path, 'p.html', c)


def test_missing_publisher_image_does_not_crash(tmp_path, monkeypatch):
    monkeypatch.setattr(audit.brand, 'PF_HEADER_WEBP_PATH', Path('nonexistent.webp'))
    html = _mk_audit(tmp_path, 'nomark.html',
        {'verified': 1, 'total': 1, 'missing': 0, 'bytes_in_custody': 0, 'missing_items': []})
    assert 'CUSTODY VERIFIED' in html


def test_report_states_custody_check_scope(tmp_path):
    html = _mk_audit(tmp_path, 'scope.html',
        {'verified': 1, 'total': 1, 'missing': 0, 'bytes_in_custody': 0, 'missing_items': []})
    assert 'does not' in html and 'cryptographically' in html


def test_report_self_contained_offline(tmp_path):
    html = _mk_audit(tmp_path, 'off.html',
        {'verified': 1, 'total': 1, 'missing': 0, 'bytes_in_custody': 0, 'missing_items': []})
    assert 'src="http' not in html and "src='http" not in html


def test_same_size_tamper_no_integrity_claim(tmp_path):
    """A same-size content change still counts 'present' under this check — the
    report must not imply cryptographic content verification."""
    html = _mk_audit(tmp_path, 'tamper.html',
        {'verified': 1, 'total': 1, 'missing': 0, 'bytes_in_custody': 0, 'missing_items': []})
    assert 'cryptographically' in html
    assert 'class="seal"' not in html
