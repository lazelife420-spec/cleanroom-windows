"""Adapters used ONLY by --smoke-test; never read or mutate Windows state."""
import json
from pathlib import Path

from final_zero.service import FinalZeroService
from task_scheduler import validate_settings


class IsolatedRegistry:
    def __init__(self):
        self.entries = {'broken-sample': {'type': 'startup-ref', 'hive': 'HKEY_CURRENT_USER',
            'key': r'Software\FinalZeroSmoke\Run', 'value_name': 'broken-sample',
            'display': 'broken-sample', 'detail': 'Missing verification-only sample.exe'},
            'Sample Program': {'hive': 'HKEY_CURRENT_USER', 'key': r'Software\FinalZeroSmoke\Uninstall\Sample',
                               'display': 'Sample Program'}}

    def scan(self, options, cancel=None):
        return [dict(e) for e in self.entries.values() if e.get('type') == 'startup-ref']

    def export(self, target, path):
        Path(path).write_text(json.dumps(target), encoding='utf-8')
        return True

    def delete(self, target):
        self.entries.pop(target['display'], None)
        return True

    def restore(self, path):
        target = json.loads(Path(path).read_text(encoding='utf-8'))
        self.entries[target['display']] = target
        Path(path).unlink()
        return True, 'Isolated verification export restored.'


class IsolatedScheduler:
    def __init__(self):
        self.state = {'exists': False, 'owned': True, 'enabled': False}
        self.runs = 0

    def status(self):
        return dict(self.state)

    def save(self, config, settings):
        self.state = dict(validate_settings(settings), exists=True, owned=True, enabled=True,
                          command='Isolated verification adapter', arguments='', next_run='Not registered with Windows')
        return self.status()

    def run_now(self):
        self.runs += 1
        return self.status()

    def remove(self):
        self.state = {'exists': False, 'owned': True, 'enabled': False}
        return self.status()


class SmokeService(FinalZeroService):
    """Enable the actual Qt tools against fake system adapters and real temp files."""
    def __init__(self, config, root):
        self.verification_root = Path(root).resolve()
        super().__init__(config, registry_gateway=IsolatedRegistry(), scheduler=IsolatedScheduler())
        self.program_folder = self.verification_root / 'SampleProgram'
        self.program_folder.mkdir()
        (self.program_folder / 'saved-data.txt').write_text('program data must round-trip', encoding='utf-8')
        self.program = {'name': 'Sample Program', 'publisher': 'Verification fixture', 'hive': 'HKEY_CURRENT_USER',
                        'key': r'Software\FinalZeroSmoke\Uninstall', 'subkey': 'Sample',
                        'install_location': str(self.program_folder), 'uninstall_string': 'missing-verification.exe'}

    def _check_scope(self, paths):
        for p in paths:
            if str(p).startswith('REGISTRY::'):
                continue
            if not Path(p).resolve().is_relative_to(self.verification_root):
                raise ValueError('Verification operations must stay inside the disposable workspace.')

    def programs(self):
        return [self.program] if 'Sample Program' in self.registry_gateway.entries else []

    def force_targets(self, program):
        return [str(self.program_folder)], []

    def startup(self):
        return []

    def set_startup_enabled(self, row, enabled):
        raise ValueError('Host startup changes are unavailable during verification.')

    def uninstall(self, row):
        raise ValueError('Host uninstallers are unavailable during verification.')

    def explorer_state(self):
        import shell_context_menu
        return {'config': shell_context_menu.default_config(), 'packaged': False, 'demo': True}

    def explorer_install(self, config):
        raise ValueError('Host Explorer registration is unavailable during verification.')

    def explorer_remove(self):
        raise ValueError('Host Explorer registration is unavailable during verification.')
