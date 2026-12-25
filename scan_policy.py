"""One precompiled candidate policy for both scanner implementations."""
import time


class CandidatePolicy:
    def __init__(self, config):
        self.now = time.time()
        ages = config.get('age_days') or {}
        self.temp_cutoff = self.now - ages.get('temp', 7) * 86400
        self.installer_cutoff = self.now - ages.get('installers', 30) * 86400
        self.week_cutoff = self.now - 7 * 86400
        self.large_bytes = config.get('size_threshold_mb', 200) * 1024 * 1024
        self.extensions = {e.lower() for e in config.get('extensions_archive', [])}

    def reason(self, name, extension, size, modified):
        if size == 0 and modified < self.temp_cutoff:
            return 'zero-byte'
        if name.lower().endswith('.crdownload') and modified < self.week_cutoff:
            return 'partial-download'
        if extension.lower() in ('.tmp', '.temp') and modified < self.temp_cutoff:
            return 'temp'
        if extension.lower() in self.extensions and modified < self.installer_cutoff:
            return 'installer/archive'
        if size >= self.large_bytes and modified < self.week_cutoff:
            return 'large-file'
        return None
