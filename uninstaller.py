#!/usr/bin/env python3
"""Installed-program listing, uninstall and leftover cleanup (IObit-style).

Registry reading is Windows-only; the parsing/matching helpers are pure and
unit-testable on any platform. Leftover cleanup is archive-first: folders are
moved into the archive and logged to cleanup_log.json so the Restore tab can
bring them back.
"""
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import cleanup_log_io
import file_transactions

UNINSTALL_KEY_PATHS = [
    ('HKEY_LOCAL_MACHINE', r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'),
    ('HKEY_LOCAL_MACHINE', r'SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall'),
    ('HKEY_CURRENT_USER', r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'),
]


def normalize_entry(raw, hive_name='', key_path='', subkey=''):
    """Turn a raw registry value dict into a program entry, or None if it
    should be hidden (updates, system components, nameless keys)."""
    name = (raw.get('DisplayName') or '').strip()
    if not name:
        return None
    if raw.get('SystemComponent') in (1, '1'):
        return None
    if raw.get('ParentKeyName'):  # patches/updates attach to a parent product
        return None
    if (raw.get('ReleaseType') or '').lower() in ('security update', 'update rollup', 'hotfix'):
        return None
    if not raw.get('UninstallString') and not raw.get('QuietUninstallString'):
        return None

    install_date = ''
    rd = str(raw.get('InstallDate') or '')
    if re.fullmatch(r'\d{8}', rd):
        install_date = f'{rd[0:4]}-{rd[4:6]}-{rd[6:8]}'

    size_kb = 0
    try:
        size_kb = int(raw.get('EstimatedSize') or 0)
    except (TypeError, ValueError):
        size_kb = 0

    install_location = str(raw.get('InstallLocation') or raw.get('InstallSource') or '').strip()
    if install_location:
        install_location = str(Path(install_location))

    return {
        'name': name,
        'version': str(raw.get('DisplayVersion') or ''),
        'publisher': str(raw.get('Publisher') or ''),
        'install_date': install_date,
        'size_kb': size_kb,
        'install_location': install_location,
        'comments': str(raw.get('Comments') or raw.get('DisplayIcon') or '').strip(),
        'uninstall_string': str(raw.get('UninstallString') or ''),
        'quiet_uninstall_string': str(raw.get('QuietUninstallString') or ''),
        'hive': hive_name,
        'key': key_path,
        'subkey': subkey,
    }


def list_installed_programs():
    """Enumerate installed programs from the Uninstall registry keys."""
    try:
        import winreg
    except Exception:
        return []
    seen = set()
    programs = []
    for hive_name, key_path in UNINSTALL_KEY_PATHS:
        hive = getattr(winreg, hive_name, None)
        if hive is None:
            continue
        try:
            root = winreg.OpenKey(hive, key_path)
        except Exception:
            continue
        with root:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(root, i)
                except OSError:
                    break
                i += 1
                raw = {}
                try:
                    with winreg.OpenKey(root, sub) as k:
                        j = 0
                        while True:
                            try:
                                vname, value, _ = winreg.EnumValue(k, j)
                                raw[vname] = value
                                j += 1
                            except OSError:
                                break
                except Exception:
                    continue
                entry = normalize_entry(raw, hive_name, key_path, sub)
                if entry is None:
                    continue
                # Separate user/machine and architecture registrations may
                # share their name/version but have different uninstallers.
                dedup = (hive_name.casefold(), key_path.casefold(), sub.casefold())
                if dedup in seen:
                    continue
                seen.add(dedup)
                programs.append(entry)
    programs.sort(key=lambda e: e['name'].lower())
    return programs


def read_program_registration(entry):
    """Read one exact supported registration; only absence returns None.

    An unreadable registry value is not evidence that uninstall completed.
    """
    import winreg
    hive_name, key_path, subkey = (str(entry.get(name) or '') for name in ('hive', 'key', 'subkey'))
    permitted = {(hive.casefold(), key.casefold()) for hive, key in UNINSTALL_KEY_PATHS}
    if (hive_name.casefold(), key_path.casefold()) not in permitted or not subkey or '\\' in subkey:
        raise ValueError('The program registration is outside the supported installed-program keys.')
    hive = getattr(winreg, hive_name.upper())
    try:
        key = winreg.OpenKey(hive, key_path + '\\' + subkey, access=winreg.KEY_READ)
    except FileNotFoundError:
        return None
    raw = {}
    with key:
        index = 0
        while True:
            try:
                name, value, _ = winreg.EnumValue(key, index)
            except OSError as error:
                if getattr(error, 'winerror', None) == 259:
                    break
                raise
            raw[name] = value
            index += 1
    # An altered/hidden entry is still present; do not mistake it for removal.
    return normalize_entry(raw, hive_name, key_path, subkey) or dict(entry, _unreadable_registration=True)


FILTER_MODES = ('all', 'large', 'recent', 'old')


def filter_programs(entries, mode, now=None):
    """IObit-style smart filters over installed programs.

    all    everything
    large  EstimatedSize >= 1 GB
    recent installed within the last 30 days
    old    installed more than a year ago (unknown dates excluded)
    """
    from datetime import datetime, timedelta
    now = now or datetime.now()

    def installed(e):
        try:
            return datetime.strptime(e['install_date'], '%Y-%m-%d')
        except (KeyError, ValueError, TypeError):
            return None

    if mode == 'large':
        return [e for e in entries if e.get('size_kb', 0) >= 1024 * 1024]
    if mode == 'recent':
        cutoff = now - timedelta(days=30)
        return [e for e in entries if (d := installed(e)) and d >= cutoff]
    if mode == 'old':
        cutoff = now - timedelta(days=365)
        return [e for e in entries if (d := installed(e)) and d < cutoff]
    return list(entries)


def build_uninstall_command(entry, quiet=False):
    """Return the command line to launch the program's uninstaller."""
    if quiet and entry.get('quiet_uninstall_string'):
        return entry['quiet_uninstall_string']
    cmd = entry.get('uninstall_string') or entry.get('quiet_uninstall_string') or ''
    if quiet and cmd.lower().startswith('msiexec'):
        # msiexec accepts /qn for silent; /I (modify) must become /X (remove)
        cmd = re.sub(r'/I', '/X', cmd, count=1, flags=re.IGNORECASE)
        if '/qn' not in cmd.lower():
            cmd += ' /qn'
    return cmd


_SHELL_META = re.compile(r'[&|;<>`$]')


def run_uninstall(entry, quiet=False, timeout=1800):
    """Run the uninstaller and wait. Returns (exit_code, message).

    Compatibility entry point. The native Programs queue uses a durable
    Windows job to monitor bootstrap children. This wrapper also avoids the
    command shell and never kills a vendor uninstaller when its wait expires.
    """
    cmd = build_uninstall_command(entry, quiet)
    if not cmd:
        return 1, 'No uninstall command available.'
    if _SHELL_META.search(cmd):
        return 1, 'Uninstall string contains suspicious characters.'
    try:
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if quiet else 0
        process = subprocess.Popen(cmd, shell=False, creationflags=flags)
        code = process.wait(timeout=timeout)
        return code, f'Uninstaller exited with code {code}. Review Programs and leftovers to confirm the result.'
    except subprocess.TimeoutExpired:
        return 1, 'Stopped waiting. The vendor uninstaller was left running; inspect it before retrying.'
    except Exception as e:
        return 1, f'Failed to run uninstaller: {e}'


# ---------------------------------------------------------------------------
# Leftover scanning (archive-first)
# ---------------------------------------------------------------------------

# Legal / business words that are not product identifiers on their own.
_STOPWORDS = {'the', 'for', 'and', 'inc', 'llc', 'ltd', 'corporation', 'corp',
              'software', 'technologies', 'version', 'windows'}

# Product-type words that are too generic to be used as a sole match token.
# Tests must explain any additions.
_GENERIC_PRODUCT_WORDS = {
    'app', 'application', 'software', 'program', 'edition', 'player', 'editor',
    'launcher', 'tool', 'tools', 'utility', 'utilities', 'client', 'desktop',
    'package', 'component', 'service', 'pro', 'media',
}

# Architecture markers (removed from program names and stripped from the end
# of single-token candidate names).
_ARCHITECTURE_WORDS = {
    'x86', 'x64', 'amd64', 'arm64', '64', '32',
    '32-bit', '64-bit', '32bit', '64bit', '32 bit', '64 bit',
}

# Packaging / distribution markers (removed from program names and stripped
# from the end of single-token candidate names).
_PACKAGING_WORDS = {'setup', 'installer', 'update', 'updater'}

# Version-channel words allowed as separated suffixes and stripped from the
# end of a single-token candidate name.
_VERSION_CHANNEL_WORDS = {'esr', 'lts'}

# Known user-data subfolder descriptors allowed as separated suffixes.  These
# are documented as common product-data container words, not as new product
# names.
_TOLERATED_DESCRIPTORS = {'profiles', 'profile'}

# Words that may appear as extra tokens in a candidate folder name without
# creating a match on their own.
_ALLOWED_EXTRA_WORDS = (
    _STOPWORDS | _GENERIC_PRODUCT_WORDS | _ARCHITECTURE_WORDS |
    _PACKAGING_WORDS | _VERSION_CHANNEL_WORDS | _TOLERATED_DESCRIPTORS
)

# Suffixes that can be stripped from the end of a single candidate token.
_CONCATENATED_STRIP_SUFFIXES = (
    _ARCHITECTURE_WORDS | _PACKAGING_WORDS | _VERSION_CHANNEL_WORDS
)

_VERSION_RE = re.compile(
    r'\b(?:v?\d+(?:[._]?\d+)*(?:[._]?(?:alpha|beta|rc|esr|lts|preview|nightly|'
    r'build|rev)\w*)?|\d+(?:alpha|beta|rc|esr|lts|preview|nightly|build|rev)\w*)\b',
    re.IGNORECASE,
)

_ARCHITECTURE_RE = re.compile(
    r'\b(?:x86|x64|amd64|arm64|32-bit|64-bit|32bit|64bit|32 bit|64 bit)\b',
    re.IGNORECASE,
)

_CAMEL_SPLIT_RE = re.compile(r'([a-z])([A-Z])')

# Separators that may safely separate a product token from version / suffix
# tokens. Any other punctuation (e.g. '+', '&') makes the candidate ineligible.
_STANDARD_SEPARATORS = set(" -_.'()[]{}")


def _is_version_like(token):
    """Return True when a token is a version fragment, not a product token."""
    if not token:
        return True
    if token.replace('.', '').isdigit():
        return True
    if token.startswith('v') and token[1:].replace('.', '').isdigit():
        return True
    if re.fullmatch(
        r'\d+(?:alpha|beta|rc|esr|lts|preview|nightly|build|rev)\w*',
        token, re.IGNORECASE,
    ):
        return True
    return False


def _split_name(text):
    """Lower-level tokenization of a display name or candidate name.

    Returns significant tokens (length >= 3, not stopwords, not version-like,
    not pure numbers) after architecture / packaging / version removal and
    camel-case splitting.
    """
    text = _ARCHITECTURE_RE.sub(' ', text)
    for word in sorted(_PACKAGING_WORDS, key=len, reverse=True):
        text = re.sub(r'\b' + re.escape(word) + r'\b', ' ', text, flags=re.IGNORECASE)
    text = _VERSION_RE.sub(' ', text)
    text = _CAMEL_SPLIT_RE.sub(r'\1 \2', text)
    tokens = [t for t in re.split(r'[^a-z0-9]+', text.lower()) if t]
    return [t for t in tokens
            if len(t) >= 3
            and t not in _STOPWORDS
            and not _is_version_like(t)
            and not t.replace('.', '').isdigit()]


def _strip_leading_digits(tokens):
    """For tokens like '7zip' or '0beta', keep only the meaningful part."""
    result = []
    for t in tokens:
        m = re.match(r'^(\d+)([a-z].*)$', t)
        if m:
            rest = m.group(2)
            if len(rest) >= 3 and not _is_version_like(t):
                result.append(rest)
            continue
        result.append(t)
    return result


def _program_forms(program_name, publisher=''):
    """Return (product_tokens, matchable_forms, all_significant_tokens, vendor_tokens).

    product_tokens: strong tokens that may match a complete candidate token.
    matchable_forms: product tokens plus contiguous suffix compounds starting
        from the first product token (e.g. 'FooPlayer' for 'MegaCorp FooPlayer').
    all_significant_tokens: includes generic words for the compound.
    vendor_tokens: tokens from the publisher, excluded from product_tokens.
    """
    significant = _strip_leading_digits(_split_name(program_name))
    vendor = set(_strip_leading_digits(_split_name(publisher or '')))
    product = [t for t in significant
               if t not in _GENERIC_PRODUCT_WORDS and t not in vendor]

    matchable = set(product)
    if product:
        product_set = set(product)
        for start, t in enumerate(significant):
            if t not in product_set:
                continue
            for end in range(start + 1, len(significant) + 1):
                matchable.add(''.join(significant[start:end]))
    return product, matchable, significant, vendor


def name_tokens(program_name, publisher=''):
    """Conservative product tokens for matching leftover folder names.

    Generic product words and the publisher/vendor tokens are not returned.
    """
    return _program_forms(program_name, publisher=publisher)[0]


def _candidate_stems(word):
    """Yield possible product-name stems for a single lowercase candidate word."""
    word = word.lower()
    if len(word) < 3:
        return {word}
    forms = {word}
    # strip leading digits: 7zip -> zip, 7Plus -> plus
    m = re.match(r'^(\d+)([a-z].*)$', word)
    if m and len(m.group(2)) >= 3:
        forms.add(m.group(2))
    # strip trailing architecture / packaging / version-channel suffixes
    for suffix in _CONCATENATED_STRIP_SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            forms.add(word[:-len(suffix)])
    return forms


def _candidate_words(name):
    """Return (words, has_nonstandard_separator) for a candidate name.

    Leading / trailing standard separators are stripped. Non-standard
    punctuation (e.g. '++') makes the candidate ineligible.
    """
    tokens = re.findall(r'[a-z0-9]+|[^a-z0-9]+', name.lower())
    if not tokens:
        return [], False
    while tokens and all(c in _STANDARD_SEPARATORS for c in tokens[0]):
        tokens.pop(0)
    while tokens and all(c in _STANDARD_SEPARATORS for c in tokens[-1]):
        tokens.pop()
    words = [t for t in tokens if t.isalnum()]
    seps = [t for t in tokens if not t.isalnum()]
    nonstandard = any(any(c not in _STANDARD_SEPARATORS for c in s) for s in seps)
    return words, nonstandard


def _is_allowed_extra(word, vendor):
    """Return True when a candidate word is a tolerable non-product token."""
    if not word:
        return True
    if word.isdigit():
        return True
    if _is_version_like(word):
        return True
    if word in _ALLOWED_EXTRA_WORDS:
        return True
    if word in vendor:
        return True
    if len(word) < 3:
        return True  # one- or two-letter noise is ignored
    return False


def _explain_match(candidate, product, matchable, vendor, significant):
    """Return a dict describing whether and why a candidate matched."""
    words, nonstandard = _candidate_words(candidate)
    if nonstandard or not words:
        return {'candidate': candidate, 'matched': False, 'token': None, 'mode': 'none'}

    product_set = set(product)
    for i, word in enumerate(words):
        for stem in _candidate_stems(word):
            if stem in matchable:
                others = [w for j, w in enumerate(words) if j != i]
                if all(_is_allowed_extra(w, vendor) for w in others):
                    token = next((t for t in product if t == stem), None)
                    if token is None:
                        token = stem if stem in product_set else (significant[0] if significant else stem)
                    mode = 'exact' if stem in product_set else 'compound'
                    return {
                        'candidate': candidate,
                        'matched': True,
                        'token': token,
                        'mode': mode,
                    }
    return {'candidate': candidate, 'matched': False, 'token': None, 'mode': 'none'}


def leftover_match_explanations(program_name, candidate_names, publisher=''):
    """Return an explanation for every candidate match.

    Each result is a dict with keys:
        candidate: the original candidate name
        matched: bool
        token: the product token or matchable compound used
        mode: 'exact', 'compound', or 'none'
    """
    product, matchable, significant, vendor = _program_forms(program_name, publisher)
    return [_explain_match(c, product, matchable, vendor, significant)
            for c in candidate_names]


def match_leftover_dirs(program_name, candidate_names, publisher=''):
    """Return candidate folder names that are conservative leftovers of program.

    A folder matches only when a product token or the full product compound
    appears as a complete token in the candidate, and any surrounding tokens
    are allowed extras (versions, architecture, packaging, generic words,
    vendor words, tolerated descriptors).
    """
    return [e['candidate'] for e in leftover_match_explanations(
        program_name, candidate_names, publisher=publisher) if e['matched']]


def leftover_roots():
    roots = []
    for var in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA', 'APPDATA', 'PROGRAMDATA'):
        v = os.environ.get(var)
        if v and Path(v).exists():
            roots.append(Path(v))
    return roots


def find_leftovers(program_name, roots=None, publisher=''):
    """Scan the top level of common install/data roots for leftover folders.

    Only the immediate children of each root are considered. Nested discovery
    is intentionally out of scope for this safety patch.
    """
    results = []
    for root in (roots or leftover_roots()):
        try:
            children = [c for c in root.iterdir() if c.is_dir()]
        except Exception:
            continue
        names = [c.name for c in children]
        for matched in match_leftover_dirs(program_name, names, publisher=publisher):
            results.append(str(root / matched))
    return results


# ---------------------------------------------------------------------------
# Registry leftovers (archive-first: keys are exported to .reg, then deleted;
# a restore re-imports the .reg file)
# ---------------------------------------------------------------------------
REG_PREFIX = 'REGISTRY::'

SOFTWARE_ROOTS = [
    ('HKEY_CURRENT_USER', 'SOFTWARE'),
    ('HKEY_LOCAL_MACHINE', 'SOFTWARE'),
    ('HKEY_LOCAL_MACHINE', r'SOFTWARE\WOW6432Node'),
]

# Umbrella/vendor/system keys that must never be matched as "leftovers" —
# deleting them would take out far more than one program.
PROTECTED_KEY_NAMES = {
    'microsoft', 'windows', 'classes', 'policies', 'clients', 'wow6432node',
    'google', 'intel', 'amd', 'nvidia', 'apple', 'adobe', 'oracle', 'mozilla',
    'realtek', 'asus', 'dell', 'hp', 'lenovo', 'samsung', 'logitech',
}


def match_registry_keys(program_name, key_names, publisher=''):
    """Leftover-style match over registry key names, minus protected keys."""
    return [k for k in match_leftover_dirs(program_name, key_names, publisher=publisher)
            if k.lower() not in PROTECTED_KEY_NAMES]


def find_registry_leftovers(program_name, roots=None, publisher=''):
    """Scan top-level Software keys for leftovers of the program.
    Returns full key paths like 'HKEY_CURRENT_USER\\SOFTWARE\\FooPlayer'."""
    try:
        import winreg
    except Exception:
        return []
    results = []
    for hive_name, base in (roots or SOFTWARE_ROOTS):
        hive = getattr(winreg, hive_name, None)
        if hive is None:
            continue
        names = []
        try:
            with winreg.OpenKey(hive, base) as root:
                i = 0
                while True:
                    try:
                        names.append(winreg.EnumKey(root, i))
                        i += 1
                    except OSError:
                        break
        except Exception:
            continue
        for matched in match_registry_keys(program_name, names, publisher=publisher):
            results.append(f'{hive_name}\\{base}\\{matched}')
    return results


def export_registry_key(full_key, out_file):
    """reg export the key to a .reg file. Returns True on success."""
    try:
        result = subprocess.run(['reg', 'export', full_key, str(out_file), '/y'],
                                capture_output=True, timeout=60)
        return result.returncode == 0 and Path(out_file).exists()
    except Exception:
        return False


def delete_registry_key(full_key):
    try:
        result = subprocess.run(['reg', 'delete', full_key, '/f'],
                                capture_output=True, timeout=60)
        return result.returncode == 0
    except Exception:
        return False


def restore_registry_export(reg_file):
    """Re-import a .reg export and consume the file. Returns (ok, msg)."""
    if not Path(reg_file).exists():
        return False, f'missing registry export: {reg_file}'
    try:
        result = subprocess.run(['reg', 'import', str(reg_file)],
                                capture_output=True, timeout=60)
        if result.returncode != 0:
            err = (result.stderr or b'').decode(errors='replace').strip()
            return False, f'reg import failed: {err or result.returncode}'
        try:
            Path(reg_file).unlink()
        except Exception:
            pass
        return True, f'imported {reg_file} back into the registry'
    except Exception as e:
        return False, f'reg import failed: {e}'


def archive_registry_leftovers(keys, archive_dir, log_file,
                               export_fn=export_registry_key,
                               delete_fn=delete_registry_key):
    """Export each key into <archive>/uninstall_leftovers/registry, delete it,
    and log a restorable entry (src='REGISTRY::<key>', dest=<.reg file>)."""
    dest_root = Path(archive_dir) / 'uninstall_leftovers' / 'registry'
    dest_root.mkdir(parents=True, exist_ok=True)
    log_entries = []
    for full_key in keys:
        safe = re.sub(r'[^A-Za-z0-9_.-]+', '_', full_key)
        out = dest_root / f'{datetime.now().strftime("%Y%m%d%H%M%S")}_{safe}.reg'
        if not export_fn(full_key, out):
            continue
        if not delete_fn(full_key):
            try:
                out.unlink()
            except Exception:
                pass
            continue
        try:
            size = out.stat().st_size
        except Exception:
            size = 0
        log_entries.append({
            'src': REG_PREFIX + full_key,
            'dest': str(out),
            'reason': 'registry-leftover',
            'size': size,
            'when': datetime.now().isoformat(),
        })
    if log_entries:
        _append_log(log_file, log_entries)
    return log_entries


def uninstall_key_path(entry):
    """Full registry path of the program's Uninstall key."""
    return f"{entry['hive']}\\{entry['key']}\\{entry['subkey']}"


def remove_uninstall_entry(entry, archive_dir, log_file,
                           export_fn=export_registry_key,
                           delete_fn=delete_registry_key):
    """Forced removal of an orphaned Programs-list entry (broken uninstaller):
    export the Uninstall key to .reg in the archive, then delete it. Returns
    the log entry, or None when the export/delete failed."""
    if not entry.get('hive') or not entry.get('subkey'):
        return None
    entries = archive_registry_leftovers(
        [uninstall_key_path(entry)], archive_dir, log_file,
        export_fn=export_fn, delete_fn=delete_fn)
    return entries[0] if entries else None


def collect_force_remove_targets(entry, program_name=None):
    """Folders and registry keys to offer during force remove."""
    program_name = program_name or entry.get('name') or ''
    publisher = entry.get('publisher') or ''
    dirs = find_leftovers(program_name, publisher=publisher)
    seen = {str(Path(d)).lower() for d in dirs}
    loc = (entry.get('install_location') or '').strip()
    if loc:
        p = Path(loc)
        if p.is_dir() and str(p).lower() not in seen:
            dirs.append(str(p))
            seen.add(str(p).lower())
    keys = find_registry_leftovers(program_name, publisher=publisher)
    return dirs, keys


def force_remove(entry, archive_dir, log_file, *,
                 chosen_dirs=None, chosen_keys=None,
                 remove_list_entry=True,
                 export_fn=export_registry_key,
                 delete_fn=delete_registry_key):
    """Archive selected leftovers, then remove the Programs-list entry.

    Returns dict with keys: folders, registry, list_entry (log entry or None).
    """
    name = entry.get('name') or ''
    if chosen_dirs is None or chosen_keys is None:
        default_dirs, default_keys = collect_force_remove_targets(entry, name)
        chosen_dirs = default_dirs if chosen_dirs is None else chosen_dirs
        chosen_keys = default_keys if chosen_keys is None else chosen_keys

    folders = archive_leftovers(chosen_dirs, archive_dir, log_file) if chosen_dirs else []
    registry = archive_registry_leftovers(
        chosen_keys, archive_dir, log_file, export_fn=export_fn, delete_fn=delete_fn,
    ) if chosen_keys else []
    list_entry = None
    if remove_list_entry:
        list_entry = remove_uninstall_entry(
            entry, archive_dir, log_file, export_fn=export_fn, delete_fn=delete_fn)
    return {'folders': folders, 'registry': registry, 'list_entry': list_entry}


def entry_requires_admin(entry):
    """True when registry changes likely need elevation (HKLM uninstall key)."""
    hive = (entry.get('hive') or '').upper()
    return 'LOCAL_MACHINE' in hive


def _append_log(log_file, new_entries):
    _, warning = cleanup_log_io.append_entries(log_file, new_entries)
    if warning:
        print(f'Warning: {warning}', file=sys.stderr)


def dir_size(path):
    total = 0
    try:
        for p in Path(path).rglob('*'):
            if p.is_file():
                try:
                    total += p.stat().st_size
                except Exception:
                    pass
    except Exception:
        pass
    return total


def archive_leftovers(paths, archive_dir, log_file):
    """Move leftover folders into <archive>/uninstall_leftovers and log them
    to the cleanup log (same schema as the cleaner, so Restore works)."""
    paths = [Path(raw) for raw in paths if Path(raw).exists()]
    if not paths:
        return []
    dest_root = Path(archive_dir) / 'uninstall_leftovers'
    dest_root.mkdir(parents=True, exist_ok=True)
    log_entries = []
    with cleanup_log_io.ActionJournal(log_file) as journal:
        for src in paths:
            entry = {'src': str(src), 'reason': 'uninstall-leftover', 'action': 'archived',
                     'kind': 'directory' if src.is_dir() else 'file',
                     'size': dir_size(src) if src.is_dir() else src.stat().st_size,
                     'when': datetime.now().isoformat()}
            try:
                def before_move(dest, entry=entry):
                    entry['dest'] = str(dest)
                    journal.stage(entry)
                move = file_transactions.move_directory if src.is_dir() else file_transactions.move_file
                move(src, dest_root, before_move=before_move)
            except (OSError, ValueError):
                continue
            log_entries.append(entry)
        journal.commit(log_entries)
    return log_entries
