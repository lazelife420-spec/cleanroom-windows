"""Receipt file type (.finalzero-receipt) and installer association."""
from datetime import datetime
from pathlib import Path

import receipts


def _entry(src='a', dest='b', size=100):
    return {'src': src, 'dest': dest, 'size': size, 'reason': 'temp'}


def test_new_receipt_uses_finalzero_extension(tmp_path):
    path = receipts.write_receipt([_entry()], receipt_dir=tmp_path)
    assert path.suffix == receipts.RECEIPT_EXT
    assert path.name.endswith('.finalzero-receipt')


def test_prune_receipt_uses_finalzero_extension(tmp_path):
    path = receipts.write_prune_receipt([_entry()], receipt_dir=tmp_path)
    assert path.suffix == receipts.RECEIPT_EXT


def test_legacy_txt_receipt_still_reads(tmp_path):
    legacy = tmp_path / 'receipt_20260101_120000.txt'
    legacy.write_text('legacy receipt body', encoding='utf-8')
    assert receipts.read_receipt(legacy) == 'legacy receipt body'
    assert receipts.is_receipt_path(legacy)


def test_latest_receipt_finds_finalzero_extension(tmp_path):
    legacy = tmp_path / 'receipt_20260101_120000.txt'
    legacy.write_text('old', encoding='utf-8')
    newer = receipts.write_receipt(
        [_entry()], receipt_dir=tmp_path, now=datetime(2026, 6, 2, 10, 0, 0))
    assert receipts.latest_receipt(tmp_path) == newer


def test_latest_receipt_finds_legacy_txt_when_only_txt(tmp_path):
    legacy = tmp_path / 'receipt_20260101_120000.txt'
    legacy.write_text('only legacy', encoding='utf-8')
    assert receipts.latest_receipt(tmp_path) == legacy


def test_is_receipt_path_rejects_random_txt(tmp_path):
    random_txt = tmp_path / 'notes.txt'
    random_txt.write_text('not a receipt', encoding='utf-8')
    assert not receipts.is_receipt_path(random_txt)


def test_installer_registers_finalzero_receipt_association():
    text = Path(__file__).resolve().parents[1] / 'installer.iss'
    content = text.read_text(encoding='utf-8')
    assert '.finalzero-receipt' in content
    assert 'FinalZeroReceipt' in content
    assert '--open-receipt' in content
    assert '%1' in content
    registry_section = content.split('[Registry]', 1)[1].split('[Code]', 1)[0]
    registry_entries = [line for line in registry_section.splitlines()
                        if line.strip() and not line.lstrip().startswith(';')]
    # The checked helper removes only this installation's associations. Inno's
    # unconditional flags could erase an association another install now owns.
    assert not any('uninsdelete' in line.casefold() for line in registry_entries)
    assert "if CurUninstallStep <> usUninstall then" in content
    assert "'--unregister-installation'" in content
    assert 'ewWaitUntilTerminated, ResultCode' in content
    assert 'if ResultCode <> 0 then\n    RaiseException(' in content


def test_legacy_uninstall_preserves_only_remaining_receipt_registration_keys():
    content = (Path(__file__).resolve().parents[1] / 'installer.iss').read_text(encoding='utf-8')
    hook = content.split('procedure CurUninstallStepChanged(', 1)[1]
    assert hook.index("'--unregister-installation'") < hook.index('PreserveHistoricalReceiptAssociations();')
    assert 'if CurUninstallStep = usPostUninstall then begin\n    RestoreHistoricalReceiptAssociations();' in hook
    preserve = content.split('procedure PreserveHistoricalReceiptAssociations();', 1)[1].split(
        'procedure RestoreHistoricalReceiptAssociations();', 1)[0]
    assert "ReceiptBackupKeys[0] := 'Software\\Classes\\.finalzero-receipt';" in preserve
    assert "ReceiptBackupKeys[1] := 'Software\\Classes\\FinalZeroReceipt';" in preserve
    assert "{localappdata}\\Final Zero\\uninstall-association-backups\\" in preserve
    assert "NewReceiptBackupId()" in preserve
    restore = content.split('procedure RestoreHistoricalReceiptAssociations();', 1)[1].split(
        'function LegacyProcessCheck()', 1)[0]
    assert "if not RegKeyExists(HKCU, ReceiptBackupKeys[Index]) then\n          RunReceiptRegistryCommand('import " in restore
    assert 'GetSHA256OfFile(VerificationFile) <> GetSHA256OfFile(ReceiptBackupFiles[Index])' in restore
    assert restore.index('RESTORE-FAILED.txt') < restore.index('DeleteFile(ReceiptBackupFiles[Index])')
    assert 'DelTree(' not in restore
