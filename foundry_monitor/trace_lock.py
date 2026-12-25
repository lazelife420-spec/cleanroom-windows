"""Trace Lock state controller pinning a specific process generation across live updates."""
from __future__ import annotations

from dataclasses import dataclass, replace
import ntpath
import os

from foundry_monitor.process_model import identity_key
from foundry_monitor.replay_diff import ProcessGenerationKey

TRACE_STANDBY = 'STANDBY'
TRACE_LOCKED = 'LOCKED'
TRACE_EXITED = 'EXITED'
TRACE_PID_REUSED = 'PID_REUSED'


def _normalize_executable(value: str | None) -> str:
    text = str(value or '').strip()
    if not text:
        return ''
    return os.path.normcase(ntpath.normpath(text))


def _normalize_name(value: str | None) -> str:
    return str(value or '').strip().casefold()


@dataclass(frozen=True)
class TraceLockTarget:
    """Immutable identity pinning the user's selected process generation."""

    pid: int
    name: str
    executable: str
    generation: ProcessGenerationKey
    identity_key: tuple
    locked_at: float | None = None
    frame_id: str | None = None


@dataclass
class TraceLockState:
    """Reconciled live status for a pinned Trace Lock target."""

    status: str = TRACE_STANDBY
    target: TraceLockTarget | None = None
    live_row: dict | None = None
    last_row: dict | None = None
    last_seen_at: float | None = None
    last_frame_id: str | None = None
    ended_at: float | None = None
    reused_by: dict | None = None
    note: str = ''


class TraceLockController:
    """Pin a process generation across sorting, filtering, exits, and PID reuse.

    When locked, the controller never retargets onto a different process that
    later inherits the same PID. Live UI telemetry remains bound to the pinned
    generation while surviving rows stay stable underneath.
    """

    def __init__(self) -> None:
        self._state = TraceLockState()

    @property
    def state(self) -> TraceLockState:
        return self._state

    @property
    def status(self) -> str:
        return self._state.status

    @property
    def is_locked(self) -> bool:
        return self._state.target is not None

    @property
    def target(self) -> TraceLockTarget | None:
        return self._state.target

    @property
    def active_row(self) -> dict | None:
        return self._state.live_row if self._state.status == TRACE_LOCKED else None

    @property
    def display_row(self) -> dict | None:
        return self._state.live_row or self._state.last_row

    def lock(
        self,
        row: dict,
        *,
        sampled_at: float | None = None,
        frame_id: str | None = None,
    ) -> TraceLockState:
        """Pin Trace Lock onto `row`'s process generation."""
        if not row or row.get('pid') is None:
            return self.unlock()
        effective_frame = frame_id or 'live'
        generation = ProcessGenerationKey.from_row(row, effective_frame)
        target = TraceLockTarget(
            pid=int(row['pid']),
            name=str(row.get('name') or 'Unknown'),
            executable=str(row.get('executable') or ''),
            generation=generation,
            identity_key=identity_key(row),
            locked_at=sampled_at,
            frame_id=effective_frame,
        )
        snapshot = dict(row)
        weak_note = '' if generation.is_known else 'Weak identity: start timestamp unavailable; matching by PID + executable.'
        self._state = TraceLockState(
            status=TRACE_LOCKED,
            target=target,
            live_row=snapshot,
            last_row=dict(snapshot),
            last_seen_at=sampled_at,
            last_frame_id=effective_frame,
            ended_at=None,
            reused_by=None,
            note=weak_note,
        )
        return self.snapshot()

    def unlock(self) -> TraceLockState:
        """Release any pinned process generation and return to STANDBY."""
        self._state = TraceLockState()
        return self.snapshot()

    def toggle(
        self,
        row: dict | None,
        *,
        sampled_at: float | None = None,
        frame_id: str | None = None,
    ) -> TraceLockState:
        """Toggle Trace Lock off if targeting the pinned row, otherwise pin `row`."""
        if row is None:
            return self.unlock()
        if self.is_same_target(row, frame_id=frame_id or 'live'):
            return self.unlock()
        return self.lock(row, sampled_at=sampled_at, frame_id=frame_id)

    def is_same_target(self, row: dict | None, *, frame_id: str = 'live') -> bool:
        """Return True iff `row` belongs to the currently pinned generation."""
        target = self._state.target
        if target is None or not row or row.get('pid') is None:
            return False
        if int(row['pid']) != target.pid:
            return False
        candidate_gen = ProcessGenerationKey.from_row(row, frame_id)
        if target.generation.is_known:
            if not candidate_gen.matches(target.generation):
                return False
            target_exe = _normalize_executable(target.executable)
            cand_exe = _normalize_executable(row.get('executable'))
            if target_exe and cand_exe and target_exe != cand_exe:
                return False
            return True
        if _normalize_name(row.get('name')) != _normalize_name(target.name):
            return False
        target_exe = _normalize_executable(target.executable)
        cand_exe = _normalize_executable(row.get('executable'))
        if target_exe and cand_exe and target_exe != cand_exe:
            return False
        return True

    def reconcile(
        self,
        rows: list[dict],
        *,
        sampled_at: float | None = None,
        frame_id: str | None = None,
        truncated: bool = False,
    ) -> TraceLockState:
        """Reconcile pinned target against a newly sampled process inventory."""
        target = self._state.target
        if target is None:
            return self.snapshot()

        effective_frame = frame_id or 'live'
        same_pid_rows = [row for row in rows if row.get('pid') is not None and int(row['pid']) == target.pid]
        matched = next((row for row in same_pid_rows if self.is_same_target(row, frame_id=effective_frame)), None)

        if matched is not None:
            # Allow metadata warming (empty executable or absent timestamp on initial lock)
            # to enrich the pinned target once confirmed for the same PID + image.
            updated_target = target
            matched_exe = str(matched.get('executable') or '')
            if not target.executable and matched_exe:
                updated_target = replace(updated_target, executable=matched_exe)
            if not target.generation.is_known:
                warmed_gen = ProcessGenerationKey.from_row(matched, effective_frame)
                if warmed_gen.is_known:
                    updated_target = replace(
                        updated_target,
                        generation=warmed_gen,
                        identity_key=identity_key(matched),
                    )
            snapshot = dict(matched)
            note = '' if updated_target.generation.is_known else 'Weak identity: start timestamp unavailable; matching by PID + executable.'
            self._state = TraceLockState(
                status=TRACE_LOCKED,
                target=updated_target,
                live_row=snapshot,
                last_row=dict(snapshot),
                last_seen_at=sampled_at if sampled_at is not None else self._state.last_seen_at,
                last_frame_id=effective_frame,
                ended_at=None,
                reused_by=None,
                note=note,
            )
            return self.snapshot()

        ended_at = self._state.ended_at if self._state.ended_at is not None else sampled_at
        if same_pid_rows:
            occupant = same_pid_rows[0]
            occupant_gen = ProcessGenerationKey.from_row(occupant, effective_frame)
            reused_by = {
                'pid': int(occupant['pid']),
                'name': str(occupant.get('name') or 'Unknown'),
                'executable': str(occupant.get('executable') or ''),
                'generation': occupant_gen.key,
            }
            note = (
                f"PID {target.pid} reused by {reused_by['name']}; "
                f"pinned generation {target.generation.key} kept isolated."
            )
            self._state = TraceLockState(
                status=TRACE_PID_REUSED,
                target=target,
                live_row=None,
                last_row=dict(self._state.last_row) if self._state.last_row else None,
                last_seen_at=self._state.last_seen_at,
                last_frame_id=self._state.last_frame_id,
                ended_at=ended_at,
                reused_by=reused_by,
                note=note,
            )
            return self.snapshot()

        note = (
            f'Process inventory truncated; {target.name} [PID {target.pid}] not present in slice.'
            if truncated
            else f'{target.name} [PID {target.pid}] exited.'
        )
        self._state = TraceLockState(
            status=TRACE_EXITED,
            target=target,
            live_row=None,
            last_row=dict(self._state.last_row) if self._state.last_row else None,
            last_seen_at=self._state.last_seen_at,
            last_frame_id=self._state.last_frame_id,
            ended_at=ended_at,
            reused_by=None,
            note=note,
        )
        return self.snapshot()

    def replay_lookup_spec(self) -> dict | None:
        """Return canonical lookup coordinates for Slice 4 Inspect in Replay jumps."""
        target = self._state.target
        if target is None:
            return None
        return {
            'pid': target.pid,
            'name': target.name,
            'executable': target.executable,
            'generation_key': target.generation.key,
            'identity_quality': target.generation.quality,
            'identity_key': target.identity_key,
            'status': self._state.status,
            'last_seen_at': self._state.last_seen_at,
            'last_frame_id': self._state.last_frame_id,
            'ended_at': self._state.ended_at,
        }

    def snapshot(self) -> TraceLockState:
        """Return an isolated copy of the current Trace Lock state."""
        s = self._state
        return TraceLockState(
            status=s.status,
            target=s.target,
            live_row=dict(s.live_row) if s.live_row is not None else None,
            last_row=dict(s.last_row) if s.last_row is not None else None,
            last_seen_at=s.last_seen_at,
            last_frame_id=s.last_frame_id,
            ended_at=s.ended_at,
            reused_by=dict(s.reused_by) if s.reused_by is not None else None,
            note=s.note,
        )
