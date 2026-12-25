from pathlib import Path

import pytest

from scripts.verify_monitor_package import verify_assets, verify_code


def test_integrity_checks_nested_code_against_current_source(tmp_path):
    source = tmp_path / 'module.py'
    source.write_text('def sample():\n    return 1\n', encoding='utf-8')
    packaged = compile(source.read_text(), 'packaged/module.py', 'exec')
    verify_code('sample', packaged, source)
    source.write_text('def sample():\n    return 2\n', encoding='utf-8')
    with pytest.raises(RuntimeError, match='does not match'):
        verify_code('sample', packaged, source)


@pytest.mark.parametrize('failure', ['missing', 'changed'])
def test_integrity_rejects_missing_or_modified_nested_artwork(tmp_path, failure):
    root, bundle = tmp_path / 'source', tmp_path / 'bundle'
    relative = Path('brand/nested/mark.png')
    source, shipped = root / 'assets' / relative, bundle / '_internal/assets' / relative
    source.parent.mkdir(parents=True)
    shipped.parent.mkdir(parents=True)
    source.write_bytes(b'example artwork')
    shipped.write_bytes(source.read_bytes())
    assert verify_assets(root, bundle) == {'brand': 1, 'materials': 0}
    if failure == 'missing':
        shipped.unlink()
    else:
        shipped.write_bytes(b'different artwork')
    with pytest.raises(RuntimeError, match='missing or differs'):
        verify_assets(root, bundle)
