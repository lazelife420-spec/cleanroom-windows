"""Truthful Home copy derived only from recorded actions and current custody."""
from pathlib import Path


def recent_action(snapshot):
    """Describe one latest record; timestamps do not establish a batch boundary."""
    actions = snapshot.get('actions') or []
    if not actions:
        return {'headline': 'No actions recorded yet',
                'detail': 'Start with a read-only scan. Files stay in place until you review and choose an action.',
                'next_label': 'Review files', 'next_page': 1}
    entry = actions[0]
    source = str(entry.get('src') or entry.get('path') or '')
    name = source.removeprefix('REGISTRY::') if source.startswith('REGISTRY::') else Path(source).name
    name = name or 'Recorded item'
    action = entry.get('action', '')
    title = {'archived': 'Archived', 'deleted': 'Permanently deleted',
             'trashed': 'Sent to Recycle Bin', 'restore': 'Restored',
             'prune': 'Archive copy deleted'}.get(action, 'Action recorded')
    when = str(entry.get('when') or entry.get('time') or '').replace('T', ' ')[:19]
    detail = {
        'deleted': 'No Final Zero recovery copy was kept. Permanent deletion cannot be undone here.',
        'trashed': 'Recovery is managed by Windows Recycle Bin. Final Zero kept no archive copy.',
        'restore': 'The restore was recorded as successful. This archive copy has been consumed.',
        'prune': 'This recovery copy was permanently removed. It can no longer be restored from Final Zero.',
    }.get(action, 'Inspect the action record. Recovery is not established for this entry.')
    next_label, next_page = 'View activity', 3
    if not entry.get('ok', True):
        title = 'Action reported unsuccessful'
        detail = 'No successful outcome is assumed. Inspect the recorded result before retrying.'
    elif action == 'archived':
        # Match this exact record, never an unrelated available archive copy.
        matching = [record for record in snapshot.get('records', [])
                    if (record.get('event_id') == entry['event_id'] if entry.get('event_id') else
                        all(record.get(key) == entry.get(key) for key in ('src', 'dest', 'when')))]
        if len(matching) == 1 and matching[0].get('restorable'):
            detail = 'A recovery copy is currently available. Review the archive to restore this item.'
            next_label, next_page = 'Review recovery copy', 2
        else:
            state = str(matching[0].get('state', 'Unavailable')) if len(matching) == 1 else 'Unavailable'
            detail = f'Recovery copy: {state.lower()}. Inspect the archive record before relying on recovery.'
            next_label, next_page = 'Inspect archive', 2
    return {'headline': f'{title} · {name}',
            'detail': (f'{when}\n' if when else '') + detail,
            'next_label': next_label, 'next_page': next_page}
