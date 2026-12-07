from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
import math
import re
import uuid

from sqlalchemy import func, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tz import get_wib_today
from app.models.coin import CoinTransaction
from app.models.conversation import Conversation
from app.models.coping_activity import UserActivityCompletion
from app.models.dass import DASSAssessment
from app.models.diary import DiaryEntry
from app.models.enums import CoinTransactionType, SafetyEventStatus
from app.models.safety import SafetyEvent
from app.models.user import User, UserDevice
from app.models.voice import VoiceSession

VOICE_SESSION_UUID_NAMESPACE = uuid.UUID("8f5f4f77-0c85-4c8f-8e7b-9c3d8c4d9c10")
_AI_CALL_SESSION_PATTERN = re.compile(r"ai_call_session=([^;\s]+)")

_DASS_SEVERITY_RANK: dict[str, int] = {
    "normal": 0,
    "mild": 1,
    "moderate": 2,
    "severe": 3,
    "extremely severe": 4,
    "extreme": 4,
}
_ACTIVE_SAFETY_STATUSES = {
    SafetyEventStatus.OPEN.value,
    SafetyEventStatus.ACKNOWLEDGED.value,
}


@dataclass(frozen=True)
class UserActivityMetrics:
    """Aggregated real activity, coin-usage, DASS-21, and safety telemetry per user."""

    last_active_at: datetime | None
    voice_sessions_count: int
    quest_streak_days: int
    total_voice_minutes_used: int
    last_dass_severity: str
    crisis_protocol_triggered: bool
    account_status: str


def canonical_voice_session_uuid(session_id: str) -> uuid.UUID:
    """Derive a deterministic UUID for VoiceSession from a call session_id string."""
    raw = str(session_id or "").strip()
    try:
        return uuid.UUID(raw)
    except ValueError:
        return uuid.uuid5(VOICE_SESSION_UUID_NAMESPACE, raw or "unknown-voice-session")


def parse_ai_call_session_id(admin_notes: str | None) -> str | None:
    """Extract ai_call_session identifier from CoinTransaction.admin_notes."""
    if not admin_notes:
        return None
    match = _AI_CALL_SESSION_PATTERN.search(admin_notes)
    return match.group(1) if match else None


def compute_wib_active_streak(completed_dates: Iterable[date], today_wib: date) -> int:
    """Compute consecutive-day active WIB streak ending today or yesterday."""
    unique_dates = set(completed_dates)
    if not unique_dates:
        return 0

    if today_wib in unique_dates:
        cursor = today_wib
    elif (today_wib - timedelta(days=1)) in unique_dates:
        cursor = today_wib - timedelta(days=1)
    else:
        return 0

    streak = 0
    while cursor in unique_dates:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def resolve_highest_dass_severity(
    depression_sev: str | None,
    anxiety_sev: str | None,
    stress_sev: str | None,
) -> str:
    """Return the highest DASS-21 clinical severity label among the three subscales."""
    candidates = [s.strip() for s in (depression_sev, anxiety_sev, stress_sev) if s and s.strip()]
    if not candidates:
        return "Normal"
    return max(candidates, key=lambda label: _DASS_SEVERITY_RANK.get(label.lower(), 0))


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _max_timestamp(current: datetime | None, candidate: datetime | None) -> datetime | None:
    norm_cand = _ensure_utc(candidate)
    if norm_cand is None:
        return current
    if current is None or norm_cand > current:
        return norm_cand
    return current


def _safe_rows(result: object) -> list:
    all_fn = getattr(result, "all", None)
    if not callable(all_fn):
        return []
    rows = all_fn()
    return list(rows) if isinstance(rows, (list, tuple)) else []


async def load_user_activity_metrics(
    db: AsyncSession,
    users: Sequence[User],
    today_wib: date | None = None,
) -> dict[uuid.UUID, UserActivityMetrics]:
    """Batch-load real voice, quest streak, DASS-21, crisis, and recency telemetry for users."""
    if not users:
        return {}

    ref_today_wib = today_wib or get_wib_today()
    user_ids = [u.id for u in users]
    user_map = {u.id: u for u in users}

    # Per-user accumulators
    last_active_map: dict[uuid.UUID, datetime | None] = {
        uid: _ensure_utc(getattr(u, "created_at", None)) for uid, u in user_map.items()
    }
    voice_session_minutes: dict[uuid.UUID, dict[uuid.UUID, int]] = {uid: {} for uid in user_ids}
    debit_session_coins: dict[uuid.UUID, dict[uuid.UUID, int]] = {uid: {} for uid in user_ids}
    unkeyed_debit_coins: dict[uuid.UUID, int] = {uid: 0 for uid in user_ids}
    quest_dates_map: dict[uuid.UUID, set[date]] = {uid: set() for uid in user_ids}
    latest_dass_map: dict[uuid.UUID, tuple[tuple[date, datetime], str]] = {}
    has_any_safety: dict[uuid.UUID, bool] = {uid: False for uid in user_ids}
    has_active_safety: dict[uuid.UUID, bool] = {uid: False for uid in user_ids}

    # 1. VoiceSession rows
    vs_res = await db.execute(
        select(
            VoiceSession.id,
            VoiceSession.user_id,
            VoiceSession.started_at,
            VoiceSession.ended_at,
        ).where(VoiceSession.user_id.in_(user_ids))
    )
    for row in _safe_rows(vs_res):
        try:
            vs_id, uid, started_at, ended_at = row
        except (TypeError, ValueError):
            continue
        if uid not in user_map:
            continue
        last_active_map[uid] = _max_timestamp(last_active_map[uid], ended_at or started_at)
        minutes = 0
        norm_start = _ensure_utc(started_at)
        norm_end = _ensure_utc(ended_at)
        if norm_start and norm_end and norm_end > norm_start:
            seconds = (norm_end - norm_start).total_seconds()
            minutes = max(1, int(math.ceil(seconds / 60.0)))
        voice_session_minutes[uid][vs_id] = max(voice_session_minutes[uid].get(vs_id, 0), minutes)

    # 2. CoinTransaction AI_CALL_DEBIT rows (historical/private billing & fallback duration)
    tx_res = await db.execute(
        select(
            CoinTransaction.user_id,
            CoinTransaction.coins_delta,
            CoinTransaction.admin_notes,
            CoinTransaction.created_at,
        ).where(
            CoinTransaction.user_id.in_(user_ids),
            CoinTransaction.transaction_type == CoinTransactionType.AI_CALL_DEBIT.value,
        )
    )
    for row in _safe_rows(tx_res):
        try:
            uid, coins_delta, admin_notes, created_at = row
        except (TypeError, ValueError):
            continue
        if uid not in user_map:
            continue
        last_active_map[uid] = _max_timestamp(last_active_map[uid], created_at)
        debited = abs(int(coins_delta or 0))
        raw_session_key = parse_ai_call_session_id(admin_notes)
        if raw_session_key:
            canon_id = canonical_voice_session_uuid(raw_session_key)
            debit_session_coins[uid][canon_id] = debit_session_coins[uid].get(canon_id, 0) + debited
        else:
            unkeyed_debit_coins[uid] += debited

    # 3. UserActivityCompletion (coping quests grouped per user & date)
    quest_res = await db.execute(
        select(
            UserActivityCompletion.user_id,
            UserActivityCompletion.completed_date,
            func.max(UserActivityCompletion.created_at),
        )
        .where(UserActivityCompletion.user_id.in_(user_ids))
        .group_by(UserActivityCompletion.user_id, UserActivityCompletion.completed_date)
    )
    for row in _safe_rows(quest_res):
        try:
            uid, completed_date, created_at = row
        except (TypeError, ValueError):
            continue
        if uid not in user_map:
            continue
        if completed_date is not None:
            quest_dates_map[uid].add(completed_date)
        last_active_map[uid] = _max_timestamp(last_active_map[uid], created_at)

    # 4. DASSAssessment (latest per user)
    dass_res = await db.execute(
        select(
            DASSAssessment.user_id,
            DASSAssessment.assessed_date,
            DASSAssessment.created_at,
            DASSAssessment.depression_severity,
            DASSAssessment.anxiety_severity,
            DASSAssessment.stress_severity,
        ).where(DASSAssessment.user_id.in_(user_ids))
    )
    for row in _safe_rows(dass_res):
        try:
            uid, assessed_date, created_at, dep_sev, anx_sev, str_sev = row
        except (TypeError, ValueError):
            continue
        if uid not in user_map:
            continue
        norm_created = _ensure_utc(created_at) or datetime.min.replace(tzinfo=UTC)
        last_active_map[uid] = _max_timestamp(last_active_map[uid], norm_created)
        sort_key = (assessed_date or date.min, norm_created)
        prev = latest_dass_map.get(uid)
        if prev is None or sort_key > prev[0]:
            latest_dass_map[uid] = (
                sort_key,
                resolve_highest_dass_severity(dep_sev, anx_sev, str_sev),
            )

    # 5. SafetyEvent (crisis tracking)
    safety_res = await db.execute(
        select(
            SafetyEvent.user_id,
            SafetyEvent.status,
            SafetyEvent.detected_at,
        ).where(SafetyEvent.user_id.in_(user_ids))
    )
    for row in _safe_rows(safety_res):
        try:
            uid, ev_status, detected_at = row
        except (TypeError, ValueError):
            continue
        if uid not in user_map:
            continue
        has_any_safety[uid] = True
        if str(ev_status or "").lower() in _ACTIVE_SAFETY_STATUSES:
            has_active_safety[uid] = True
        last_active_map[uid] = _max_timestamp(last_active_map[uid], detected_at)

    # 6. Combined max activity timestamp across Conversation, DiaryEntry, UserDevice
    activity_union = union_all(
        select(
            Conversation.user_id.label("user_id"),
            func.coalesce(Conversation.last_message_at, Conversation.started_at).label(
                "activity_at"
            ),
        ).where(Conversation.user_id.in_(user_ids)),
        select(
            DiaryEntry.user_id.label("user_id"),
            DiaryEntry.created_at.label("activity_at"),
        ).where(DiaryEntry.user_id.in_(user_ids)),
        select(
            UserDevice.user_id.label("user_id"),
            UserDevice.last_seen_at.label("activity_at"),
        ).where(
            UserDevice.user_id.in_(user_ids),
            UserDevice.last_seen_at.is_not(None),
        ),
    ).subquery("user_extra_activity")

    extra_activity_res = await db.execute(
        select(
            activity_union.c.user_id,
            func.max(activity_union.c.activity_at),
        ).group_by(activity_union.c.user_id)
    )
    for row in _safe_rows(extra_activity_res):
        try:
            uid, max_activity_at = row
        except (TypeError, ValueError):
            continue
        if uid in user_map:
            last_active_map[uid] = _max_timestamp(last_active_map[uid], max_activity_at)

    # Assemble metrics per user
    metrics: dict[uuid.UUID, UserActivityMetrics] = {}
    for uid, user in user_map.items():
        vs_mins = voice_session_minutes[uid]
        debit_mins = debit_session_coins[uid]
        all_session_keys = set(vs_mins.keys()) | set(debit_mins.keys())
        total_minutes = sum(
            max(vs_mins.get(k, 0), debit_mins.get(k, 0)) for k in all_session_keys
        ) + unkeyed_debit_coins[uid]

        sessions_count = len(all_session_keys)
        if sessions_count == 0 and unkeyed_debit_coins[uid] > 0:
            sessions_count = 1

        if not user.is_active:
            account_status = "suspended"
        elif has_active_safety[uid]:
            account_status = "flagged_crisis"
        else:
            account_status = "active"

        metrics[uid] = UserActivityMetrics(
            last_active_at=last_active_map[uid],
            voice_sessions_count=sessions_count,
            quest_streak_days=compute_wib_active_streak(quest_dates_map[uid], ref_today_wib),
            total_voice_minutes_used=total_minutes,
            last_dass_severity=latest_dass_map[uid][1] if uid in latest_dass_map else "Normal",
            crisis_protocol_triggered=has_any_safety[uid],
            account_status=account_status,
        )

    return metrics
