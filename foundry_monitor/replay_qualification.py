"""QA-only responsiveness evidence and final decisions, never a runtime sampler."""
from __future__ import annotations

from collections import deque
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import inspect
import marshal
from pathlib import Path
import sys
import threading
import time
import weakref


# Only source-defined roles are eligible. Never derive a role from Qt text,
# objectName, a process name, a model cell, a path or a native address.
SYSTEM_ROLE_VIEWS = ('services', 'drivers', 'connections', 'adapters', 'sessions', 'users',
                     'autoruns', 'journal', 'system', 'updates', 'windows')
SYSTEM_ROLE_CONTROLS = (('refresh', 'refresh_btn'), ('cancel', 'cancel_btn'),
                        ('focus', 'focus_btn'), ('picker', 'picker_btn'))
PERFORMANCE_ROLE_TABLES = ('cores', 'disks', 'network', 'gpu', 'sensors', 'gpu_memory')
MAIN_ROLE_CONTROLS = (('inspect', 'inspect_button'), ('file', 'file_button'),
                      ('cancel', 'cancel_query'), ('record', 'record_button'),
                      ('export', 'export_button'), ('terminate', 'terminate_button'))
RECEIVER_ROLES = frozenset(
    [f'system.{view}.{role}' for view in SYSTEM_ROLE_VIEWS
     for role in ('refresh', 'cancel', 'focus', 'picker', 'table', 'viewport')]
    + [f'system.services.action.{action}' for action in ('start', 'stop', 'restart')]
    + [f'performance.{name}.{part}' for name in PERFORMANCE_ROLE_TABLES for part in ('table', 'viewport')]
    + ['main.' + role for role, _ in MAIN_ROLE_CONTROLS]
    + ['main.window', 'main.tabs', 'main.processes.table', 'main.processes.viewport',
       'main.process_worker.delivery', 'main.io_worker.delivery', 'main.replay_worker.delivery',
       'system.workspace', 'system.tabs', 'system.worker.delivery',
       'system.refresh_timer', 'system.age_timer', 'system.first_show_timer', 'qa.recovery.worker.delivery'])


def _file_hash(path):
    result = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def source_binding():
    """Bind the executable and loaded project functions before heartbeat timing.

    Code fingerprints contain hashes only, never locals, arguments or globals.
    Source files are additionally hashed for a source run. An executable hash
    identifies the complete packaged PYZ; the package verifier binds it to source.
    """
    packaged = bool(getattr(sys, 'frozen', False))
    root = Path(__file__).resolve().parents[1]
    result = {'captured_utc': datetime.now(timezone.utc).isoformat(), 'packaged': packaged,
              'executable_sha256': _file_hash(sys.executable), 'source_sha256': {},
              'loaded_code_sha256': {}, 'scope': 'Executable and loaded project code at gate entry, before heartbeat collection.'}
    for name, module in sorted(list(sys.modules.items())):
        if module is None or not (name == 'brand' or name == 'foundry_monitor' or name.startswith('foundry_monitor.')
                                  or name == 'final_zero' or name.startswith('final_zero.')):
            continue
        functions = {}
        for key, value in vars(module).items():
            if inspect.isfunction(value) and value.__module__ == name:
                functions[key] = value.__code__
            elif inspect.isclass(value) and value.__module__ == name:
                for method, operation in vars(value).items():
                    if isinstance(operation, (staticmethod, classmethod)):
                        operation = operation.__func__
                    if inspect.isfunction(operation):
                        functions[key + '.' + method] = operation.__code__
        digest = hashlib.sha256()
        for key, code in sorted(functions.items()):
            digest.update(key.encode('utf-8') + b'\0' + marshal.dumps(code))
        result['loaded_code_sha256'][name] = {'sha256': digest.hexdigest(), 'function_count': len(functions)}
        filename = getattr(module, '__file__', None)
        if not packaged and filename:
            path = Path(filename).resolve()
            if path.suffix == '.py' and path.is_relative_to(root):
                result['source_sha256'][path.relative_to(root).as_posix()] = _file_hash(path)
    return result


class EventDispatchProbe:
    """QA-only bounded timing envelopes, containing no receiver/event objects.

    Event costs are inclusive of nested dispatch. Dispatcher hook intervals
    include Python scheduling delay; neither measurement identifies a cause.
    """
    EVENT_LIMIT = 128
    AGGREGATE_LIMIT = 64
    EDGE_LIMIT = 128
    INTERVAL_LIMIT = 64
    ROLE_LIMIT = 256

    def __init__(self, trace):
        self.trace = trace
        self.main_ident = threading.get_ident()
        self.enabled = False
        self.attached = False
        self.error_kind = ''
        self.active_event = None
        self.last_dispatcher_edge = None
        self.slow_events = deque(maxlen=self.EVENT_LIMIT)
        self.dispatcher_edges = deque(maxlen=self.EDGE_LIMIT)
        self.slow_intervals = deque(maxlen=self.INTERVAL_LIMIT)
        self.aggregates = {}
        self.event_count = self.slow_count = self.edge_count = self.interval_count = 0
        self.aggregate_overflow = 0
        self.max_event_ms = 0.0
        self._app = self._dispatcher = None
        self._roles = {}
        self.role_registrations = self.role_dropped = self.role_invalidated = 0

    def register_role(self, receiver, role):
        """Keep a bounded weak identity mapping, not a QObject ownership chain."""
        from PySide6.QtCore import QObject
        from shiboken6 import isValid
        if threading.get_ident() != self.main_ident:
            raise RuntimeError('Receiver roles may only be registered on the GUI thread.')
        if role not in RECEIVER_ROLES or not isinstance(receiver, QObject) or not isValid(receiver):
            raise ValueError('A live QObject and an approved static receiver role are required.')
        key = id(receiver)  # Internal lookup only: never emitted in diagnostics.
        previous = self._roles.get(key)
        if previous is not None and previous[0]() is receiver:
            if previous[1] != role:
                raise ValueError('A receiver already has a different approved role.')
            return True
        if len(self._roles) >= self.ROLE_LIMIT:
            self.role_dropped += 1
            return False
        owner = weakref.ref(self)
        def expired(reference):
            probe = owner()
            if probe is not None and probe._roles.get(key, (None,))[0] is reference:
                del probe._roles[key]
                probe.role_invalidated += 1
        self._roles[key] = (weakref.ref(receiver, expired), role)
        self.role_registrations += 1
        return True

    def receiver_role(self, receiver):
        """Capture before dispatch; never inspect a receiver after DeferredDelete."""
        from shiboken6 import isValid
        entry = self._roles.get(id(receiver))
        if entry is None:
            return ''
        if entry[0]() is not receiver or not isValid(receiver):
            del self._roles[id(receiver)]
            self.role_invalidated += 1
            return ''
        return entry[1]

    def register_window_roles(self, window):
        """Visit only explicit source-owned attributes, never arbitrary children."""
        try:
            def optional(owner, attribute, role):
                receiver = getattr(owner, attribute, None)
                if receiver is not None:
                    self.register_role(receiver, role)
            def table(receiver, prefix):
                if receiver is not None:
                    self.register_role(receiver, prefix + '.table')
                    self.register_role(receiver.viewport(), prefix + '.viewport')
            self.register_role(window, 'main.window')
            optional(window, 'tabs', 'main.tabs')
            table(getattr(window, 'processes', None), 'main.processes')
            for role, attribute in MAIN_ROLE_CONTROLS:
                optional(window, attribute, 'main.' + role)
            for attribute, role in (('worker', 'process_worker'), ('io_worker', 'io_worker'),
                                    ('replay_worker', 'replay_worker')):
                optional(getattr(window, attribute, None), 'timer', 'main.' + role + '.delivery')
            system = getattr(window, 'system_workspace', None)
            if system is not None:
                self.register_role(system, 'system.workspace')
                optional(system, 'tabs', 'system.tabs')
                optional(system, 'timer', 'system.refresh_timer')
                optional(system, 'age_timer', 'system.age_timer')
                optional(system, '_show_timer', 'system.first_show_timer')
                optional(getattr(system, 'worker', None), 'timer', 'system.worker.delivery')
                for key in SYSTEM_ROLE_VIEWS:
                    page = system.pages.get(key)
                    if page is None:
                        continue
                    for role, attribute in SYSTEM_ROLE_CONTROLS:
                        optional(page, attribute, 'system.' + key + '.' + role)
                    table(getattr(page, 'table', None), 'system.' + key)
                    if key == 'services':
                        for action in ('start', 'stop', 'restart'):
                            receiver = getattr(page, 'service_buttons', {}).get(action)
                            if receiver is not None:
                                self.register_role(receiver, 'system.services.action.' + action)
            performance = getattr(window, 'performance_page', None)
            for name in PERFORMANCE_ROLE_TABLES:
                table(getattr(performance, name, None), 'performance.' + name)
        except Exception as error:
            self.failed(error)

    def failed(self, error):
        # Exception values can contain application data. Retain only its class.
        self.error_kind = self.error_kind or type(error).__name__[:80]
        self.enabled = False

    def attach(self, app):
        """Call on the GUI thread after trace construction, before window show."""
        try:
            from PySide6.QtCore import QAbstractEventDispatcher
            if not getattr(app, '_replay_notify_supported', False):
                raise RuntimeError('An instrumented QA application is required.')
            dispatcher = QAbstractEventDispatcher.instance()
            if dispatcher is None:
                raise RuntimeError('No GUI event dispatcher is available.')
            self._app, self._dispatcher = app, dispatcher
            dispatcher.awake.connect(self._awake)
            dispatcher.aboutToBlock.connect(self._about_to_block)
            app._replay_event_probe = self
            self.attached = self.enabled = True
        except Exception as error:
            self.failed(error)

    def detach(self):
        """Call after actual event-loop return; do not alter heartbeat evidence."""
        self.enabled = False
        if self._app is not None:
            self._app._replay_event_probe = None
        if self._dispatcher is not None:
            for name, callback in (('awake', self._awake), ('aboutToBlock', self._about_to_block)):
                try:
                    getattr(self._dispatcher, name).disconnect(callback)
                except (RuntimeError, TypeError) as error:
                    self.failed(error)
        self._app = self._dispatcher = None

    def dispatch(self, receiver, event, operation):
        """Preserve one base notify call, its return value and its exception."""
        if not self.enabled or threading.get_ident() != self.main_ident:
            return operation()
        token = None
        try:
            kind = event.type()
            self.event_count += 1
            previous = self.active_event
            # Capture class/type before dispatch: DeferredDelete may destroy both
            # wrappers. No Qt text, paths, object names, addresses or user data.
            current = (self.event_count, previous[0] if previous else None,
                       previous[2]+1 if previous else 0, self.trace.clock(),
                       self.trace.current_phase, type(receiver).__name__[:80],
                       int(kind.value), str(kind.name)[:80], self.receiver_role(receiver))
            token = current, previous
            self.active_event = current
        except Exception as error:
            self.failed(error)
        try:
            return operation()
        finally:
            if token is not None:
                try:
                    self._end_event(token)
                except Exception as error:
                    self.failed(error)
                    self.active_event = token[1]

    def _event_data(self, event):
        return {'event_id': event[0], 'parent_id': event[1], 'depth': event[2],
                'start_seconds': round(event[3]-self.trace.started, 6),
                'start_phase': event[4], 'receiver_class': event[5],
                'event_type': event[6], 'event_name': event[7], 'receiver_role': event[8]}

    def _end_event(self, token):
        event, previous = token
        now = self.trace.clock()
        self.active_event = previous
        cost = max(0.0, now-event[3])*1000
        self.max_event_ms = max(self.max_event_ms, cost)
        key = (event[5], event[6], event[8])
        if key in self.aggregates:
            item = self.aggregates[key]
            item['count'] += 1
            item['max_ms'] = max(item['max_ms'], cost)
        elif len(self.aggregates) < self.AGGREGATE_LIMIT:
            self.aggregates[key] = {'receiver_class': event[5], 'event_type': event[6],
                                    'event_name': event[7], 'receiver_role': event[8], 'count': 1, 'max_ms': cost}
        else:
            self.aggregate_overflow += 1
        phase = self.trace.current_phase
        threshold = 20 if 'resume_and_navigation' in (event[4], phase) else 50
        if cost >= threshold:
            self.slow_count += 1
            self.slow_events.append({**self._event_data(event),
                'end_seconds': round(now-self.trace.started, 6), 'end_phase': phase,
                'cost_ms': cost, 'duration_semantics': 'inclusive', 'threshold_ms': threshold})

    def _edge(self, kind):
        if not self.enabled or threading.get_ident() != self.main_ident:
            return
        try:
            now = self.trace.clock()
            active = self.active_event
            edge = (kind, now, self.trace.current_phase, active[0] if active else None)
            previous = self.last_dispatcher_edge
            self.last_dispatcher_edge = edge
            self.edge_count += 1
            self.dispatcher_edges.append(self._edge_data(edge))
            if previous is not None and now-previous[1] >= .05:
                self.interval_count += 1
                self.slow_intervals.append({'from': self._edge_data(previous), 'to': self._edge_data(edge),
                    'cost_ms': (now-previous[1])*1000,
                    'semantics': 'Elapsed between Python dispatcher hooks, including scheduling delay; not native sleep time.'})
        except Exception as error:
            self.failed(error)

    def _edge_data(self, edge):
        return {'hook': edge[0], 'elapsed_seconds': round(edge[1]-self.trace.started, 6),
                'phase': edge[2], 'active_event_id': edge[3]}

    def _awake(self):
        self._edge('awake')

    def _about_to_block(self):
        self._edge('aboutToBlock')

    def watchdog_snapshot(self, now):
        """Plain immutable metadata only; safe for the watchdog's Python thread."""
        active, edge = self.active_event, self.last_dispatcher_edge
        return {'active_event': ({**self._event_data(active), 'elapsed_ms': max(0.0, now-active[3])*1000}
                                 if active else None),
                'last_dispatcher_edge': self._edge_data(edge) if edge else None,
                'attached': self.attached, 'error_kind': self.error_kind}

    def snapshot(self):
        return {'schema': 'shadow-state/qt-event-diagnostics-v1', 'attached': self.attached,
                'enabled_at_snapshot': self.enabled,
                'error_kind': self.error_kind, 'clock': 'Same monotonic clock and origin as responsiveness trace.',
                'thresholds_ms': {'navigation': 20, 'other': 50, 'dispatcher_interval': 50},
                'capacity': {'slow_events': self.EVENT_LIMIT, 'aggregates': self.AGGREGATE_LIMIT,
                             'dispatcher_edges': self.EDGE_LIMIT, 'slow_intervals': self.INTERVAL_LIMIT},
                'notification_count': self.event_count, 'max_inclusive_event_ms': self.max_event_ms,
                'slow_events_observed': self.slow_count, 'slow_events': list(self.slow_events),
                'slow_events_dropped': max(0, self.slow_count-len(self.slow_events)),
                'aggregate_overflow_notifications': self.aggregate_overflow,
                'aggregates': [dict(item) for item in self.aggregates.values()],
                'dispatcher_edges_observed': self.edge_count, 'dispatcher_edges': list(self.dispatcher_edges),
                'dispatcher_edges_dropped': max(0, self.edge_count-len(self.dispatcher_edges)),
                'slow_intervals_observed': self.interval_count, 'slow_intervals': list(self.slow_intervals),
                'slow_intervals_dropped': max(0, self.interval_count-len(self.slow_intervals)),
                'role_registry': {'capacity': self.ROLE_LIMIT, 'registrations': self.role_registrations,
                    'entries': len(self._roles), 'dropped': self.role_dropped, 'invalidated': self.role_invalidated,
                    'scope': 'Weak Python-wrapper identities with live native-wrapper validation at lookup; '
                             'source-defined roles only. Empty role means unregistered, never inferred.'},
                'limitations': ['QA-only notify wrapping adds overhead and may affect scheduling.',
                    'Role lookup and registration add diagnostic overhead; registry entries do not own QObjects.',
                    'Nested dispatch durations are inclusive and must not be added together.',
                    'Receiver class/event type identifies a dispatch envelope, not a native function or cause.',
                    'Dispatcher intervals include delayed Python hook delivery; absence of an active event does not establish an OS cause.',
                    'Slow event records and aggregates are capped; dropped records are counted.']}


def qualified_application(arguments):
    """Construct the diagnostic QApplication only for the replay QA entrypoint."""
    from PySide6.QtWidgets import QApplication

    class QualifiedApplication(QApplication):
        _replay_notify_supported = True

        def notify(self, receiver, event):
            probe = getattr(self, '_replay_event_probe', None)
            if probe is None:
                return super().notify(receiver, event)
            return probe.dispatch(receiver, event,
                                  lambda: super(QualifiedApplication, self).notify(receiver, event))

    return QualifiedApplication(arguments)


class ResponsivenessTrace:
    """Observe completed and pending heartbeat intervals through event-loop exit."""
    def __init__(self, *, clock=time.monotonic, utc_clock=None):
        self.clock = clock
        self.utc_clock = utc_clock or (lambda: datetime.now(timezone.utc).isoformat())
        self.started = self.last_tick = clock()
        self.started_utc = self.utc_clock()
        self.max_gap = 0.0
        self.ticks = 0
        self.current_phase = 'event_loop_start'
        self.events = deque(maxlen=256)
        self.gaps = deque(maxlen=64)
        self.watchdog_events = deque(maxlen=32)
        self.event_count = self.gap_count = self.watchdog_count = 0
        self.operation_max_ms = {}
        self._stop = threading.Event()
        self._watchdog = None
        self._main_ident = threading.get_ident()
        self.event_probe = None
        self.worker_stage = None

    def _event(self, kind, name, **values):
        self.event_count += 1
        self.events.append({'kind': kind, 'name': name, 'at_utc': self.utc_clock(),
                            'elapsed_seconds': round(self.clock() - self.started, 6), **values})

    def phase(self, name):
        self.current_phase = str(name)
        self._event('phase', self.current_phase)

    def pending(self, source='pending'):
        now = self.clock()
        gap = max(0.0, now - self.last_tick)
        self.max_gap = max(self.max_gap, gap)
        if gap > .1:
            self.gap_count += 1
            self.gaps.append({'source': source, 'phase': self.current_phase,
                              'at_utc': self.utc_clock(), 'elapsed_seconds': round(now-self.started, 6),
                              'interval_start_seconds': round(self.last_tick-self.started, 6),
                              'gap_ms': round(gap*1000, 6)})
        return gap

    def tick(self):
        gap = self.pending('heartbeat')
        self.last_tick = self.clock()
        self.ticks += 1
        return gap

    @contextmanager
    def span(self, name, *, force=False):
        begin = self.clock()
        phase = self.current_phase
        if force:
            self._event('begin', name)
        try:
            yield
        finally:
            cost = (self.clock() - begin) * 1000
            self.operation_max_ms[name] = max(self.operation_max_ms.get(name, 0.0), cost)
            if force or cost > 20:
                self._event('end', name, start_seconds=round(begin-self.started, 6),
                            cost_ms=round(cost, 6), start_phase=phase)

    def start_watchdog(self):
        """Capped diagnostic stacks from this process's GUI thread only."""
        if self._watchdog is not None:
            return

        def watch():
            next_sample = 0.0
            while not self._stop.wait(.05):
                now = self.clock()
                gap = now - self.last_tick
                if gap <= .5 or now < next_sample:
                    continue
                next_sample = now + .5
                frame = sys._current_frames().get(self._main_ident)
                stack = []
                try:
                    while frame is not None and len(stack) < 16:
                        stack.append({'file': Path(frame.f_code.co_filename).name,
                                      'function': frame.f_code.co_name, 'line': frame.f_lineno})
                        frame = frame.f_back
                finally:
                    del frame
                self.watchdog_count += 1
                dispatch = self.event_probe.watchdog_snapshot(now) if self.event_probe is not None else None
                self.watchdog_events.append({'at_utc': self.utc_clock(),
                    'elapsed_seconds': round(now-self.started, 6), 'phase': self.current_phase,
                    'pending_gap_ms': round(gap*1000, 6), 'main_thread_stack': stack,
                    'qt_dispatch': dispatch, 'worker_stage': self.worker_stage_snapshot(now)})
        self._watchdog = threading.Thread(target=watch, name='Replay QA heartbeat watchdog', daemon=True)
        self._watchdog.start()

    def worker_stage_snapshot(self, now):
        stage = self.worker_stage
        return ({'name': stage[0], 'start_seconds': round(stage[1]-self.started, 6),
                 'elapsed_ms': max(0.0, now-stage[1])*1000} if stage is not None else None)

    def stop_watchdog(self):
        self._stop.set()
        if self._watchdog is not None:
            self._watchdog.join(.2)

    def snapshot(self, *, pending_interval_seconds=None):
        pending = (max(0.0, self.clock()-self.last_tick) if pending_interval_seconds is None
                   else pending_interval_seconds)
        return {'started_utc': self.started_utc, 'current_phase': self.current_phase,
                'heartbeat_ticks': self.ticks, 'max_gap_seconds': self.max_gap,
                'pending_interval_ms': pending*1000,
                'events': list(self.events), 'gui_gap_events': list(self.gaps),
                'watchdog_events': list(self.watchdog_events),
                'events_dropped': max(0, self.event_count-len(self.events)),
                'gaps_dropped': max(0, self.gap_count-len(self.gaps)),
                'watchdog_events_dropped': max(0, self.watchdog_count-len(self.watchdog_events)),
                'operation_max_ms': {key: round(value, 6) for key, value in self.operation_max_ms.items()},
                'watchdog_limitations': 'Function/line snapshots show the observed Python stack, not proof of the cause of scheduling or native-code delays.'}


def finalize_responsiveness(report, trace, *, steady_gap_seconds=None):
    """Recompute final booleans and native code after cleanup and app.exec return.

    Calling code must return this code as its actual process result. Any earlier
    optimistic responsiveness boolean is replaced, never allowed to mask a late gap.
    """
    trace.phase('final_assertions_after_event_loop')
    final_pending = trace.pending('final_decision_pending_interval')
    conditions = {'native_gui_responsive': trace.max_gap < .5}
    if steady_gap_seconds is not None:
        conditions['steady_live_overview_responsive'] = steady_gap_seconds < .250
    report['checks'] = [row for row in report.get('checks', []) if row['name'] not in conditions]
    report['checks'].extend({'name': name, 'passed': bool(passed)} for name, passed in conditions.items())
    report.setdefault('measurements', {})['gui_max_gap_ms'] = round(trace.max_gap*1000, 6)
    report['responsiveness_limits'] = {'full_ms': 500, 'steady_ms': 250, 'comparison': 'strictly less than',
        'scope': 'From gate heartbeat start through deferred window destruction and actual Qt event-loop return, including its final pending interval.'}
    # Bind the decision and its evidence to one observation. A second clock
    # reading while constructing the report would describe a later interval
    # that was never included in the decision's maximum.
    report['timing'] = trace.snapshot(pending_interval_seconds=final_pending)
    report['gui_gap_events'] = list(trace.gaps)
    failed = [name for name, passed in conditions.items() if not passed]
    if failed:
        report['error'] = '; '.join(filter(None, [report.get('error', ''), 'Final responsiveness limit failed: ' + ', '.join(failed)]))
    report['ok'] = not report.get('error') and all(row.get('passed') is True for row in report['checks'])
    report['native_exit'] = 0 if report['ok'] else 1
    return report['native_exit']
