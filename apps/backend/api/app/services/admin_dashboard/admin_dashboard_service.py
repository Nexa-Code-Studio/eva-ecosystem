from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tz import get_wib_day_range_utc, get_wib_today, to_wib
from app.models.coin import CoinTransaction
from app.models.counselor import ConsultationSession, PsychologistProfile
from app.models.enums import (
    CoinTransactionType,
    ConsultationSessionStatus,
    PsychologistVerificationStatus,
)
from app.models.user import User
from app.models.voice import VoiceSession
from app.schemas.admin_dashboard import (
    AdminDashboardTrendPointResponse,
    AdminDashboardTrendsResponse,
)
from app.services.coin.user_activity_metrics import (
    canonical_voice_session_uuid,
    parse_ai_call_session_id,
)

_ID_MONTH_SHORT = (
    "",
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "Mei",
    "Jun",
    "Jul",
    "Agu",
    "Sep",
    "Okt",
    "Nov",
    "Des",
)
_EXCLUDED_CONSULTATION_STATUSES = (
    ConsultationSessionStatus.CANCELLED.value,
    ConsultationSessionStatus.EXPIRED.value,
)


def format_wib_date_label(target_date: date) -> str:
    """Format a calendar date as concise Indonesian day-month label (e.g. '04 Des')."""
    return f"{target_date.day:02d} {_ID_MONTH_SHORT[target_date.month]}"


def _to_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _to_wib_date(dt: datetime | None) -> date | None:
    wib_dt = to_wib(dt)
    return wib_dt.date() if wib_dt is not None else None


def _safe_rows(result: object) -> list:
    all_fn = getattr(result, "all", None)
    if not callable(all_fn):
        return []
    rows = all_fn()
    return list(rows) if isinstance(rows, (list, tuple)) else []


class AdminDashboardService:
    """Domain service aggregating real WIB calendar service trends for Admin Dashboard."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_activity_trends(
        self,
        days: int = 60,
        today_wib: date | None = None,
    ) -> AdminDashboardTrendsResponse:
        """Compute daily WIB time-series counts over the trailing `days` window."""
        clamped_days = max(7, min(90, int(days)))
        end_date = today_wib or get_wib_today()
        start_date = end_date - timedelta(days=clamped_days - 1)
        start_utc, _ = get_wib_day_range_utc(start_date)
        _, end_utc = get_wib_day_range_utc(end_date)

        # Ordered daily buckets initialized to zero
        date_keys = [start_date + timedelta(days=offset) for offset in range(clamped_days)]
        buckets: dict[date, dict[str, int]] = {
            d: {
                "new_users": 0,
                "voice_sessions": 0,
                "consultations": 0,
                "verified_psychologists": 0,
            }
            for d in date_keys
        }

        # Total non-admin users for headline consistency
        total_users_res = await self.db.execute(
            select(func.count(User.id)).where(User.is_admin.is_(False))
        )
        raw_total = total_users_res.scalar_one_or_none()
        total_users = int(raw_total) if isinstance(raw_total, (int, float)) else 0

        # 1. New mobile users registered in window
        users_res = await self.db.execute(
            select(User.created_at).where(
                User.is_admin.is_(False),
                User.created_at >= start_utc,
                User.created_at <= end_utc,
            )
        )
        for (created_at,) in _safe_rows(users_res):
            d_wib = _to_wib_date(created_at)
            if d_wib in buckets:
                buckets[d_wib]["new_users"] += 1

        # 2. AI Voice Sessions (VoiceSession + historical AI_CALL_DEBIT deduplicated by canonical UUID)
        voice_earliest_by_session: dict[uuid.UUID, datetime] = {}
        unkeyed_voice_timestamps: list[datetime] = []

        vs_res = await self.db.execute(
            select(VoiceSession.id, VoiceSession.started_at).where(
                VoiceSession.started_at >= start_utc,
                VoiceSession.started_at <= end_utc,
            )
        )
        for row in _safe_rows(vs_res):
            try:
                vs_id, started_at = row
            except (TypeError, ValueError):
                continue
            ts = _to_utc(started_at)
            if ts is None:
                continue
            prev = voice_earliest_by_session.get(vs_id)
            if prev is None or ts < prev:
                voice_earliest_by_session[vs_id] = ts

        debit_res = await self.db.execute(
            select(CoinTransaction.admin_notes, CoinTransaction.created_at).where(
                CoinTransaction.transaction_type == CoinTransactionType.AI_CALL_DEBIT.value,
                CoinTransaction.created_at >= start_utc,
                CoinTransaction.created_at <= end_utc,
            )
        )
        for row in _safe_rows(debit_res):
            try:
                admin_notes, created_at = row
            except (TypeError, ValueError):
                continue
            ts = _to_utc(created_at)
            if ts is None:
                continue
            session_key = parse_ai_call_session_id(admin_notes)
            if session_key:
                canon_id = canonical_voice_session_uuid(session_key)
                prev = voice_earliest_by_session.get(canon_id)
                if prev is None or ts < prev:
                    voice_earliest_by_session[canon_id] = ts
            else:
                unkeyed_voice_timestamps.append(ts)

        for ts in list(voice_earliest_by_session.values()) + unkeyed_voice_timestamps:
            d_wib = _to_wib_date(ts)
            if d_wib in buckets:
                buckets[d_wib]["voice_sessions"] += 1

        # 3. Valid Teleconsultation Sessions (exclude cancelled & expired, bucketed by scheduled_start_time WIB)
        cons_res = await self.db.execute(
            select(ConsultationSession.scheduled_start_time).where(
                ConsultationSession.status.notin_(_EXCLUDED_CONSULTATION_STATUSES),
                ConsultationSession.scheduled_start_time >= start_utc,
                ConsultationSession.scheduled_start_time <= end_utc,
            )
        )
        for (scheduled_start,) in _safe_rows(cons_res):
            d_wib = _to_wib_date(scheduled_start)
            if d_wib in buckets:
                buckets[d_wib]["consultations"] += 1

        # 4. Verified Psychologists (using verified_at or created_at fallback)
        psy_res = await self.db.execute(
            select(PsychologistProfile.verified_at, PsychologistProfile.created_at).where(
                PsychologistProfile.verification_status
                == PsychologistVerificationStatus.VERIFIED.value
            )
        )
        for row in _safe_rows(psy_res):
            try:
                verified_at, created_at = row
            except (TypeError, ValueError):
                continue
            d_wib = _to_wib_date(verified_at or created_at)
            if d_wib in buckets:
                buckets[d_wib]["verified_psychologists"] += 1

        series = [
            AdminDashboardTrendPointResponse(
                date=d.isoformat(),
                label=format_wib_date_label(d),
                new_users=buckets[d]["new_users"],
                voice_sessions=buckets[d]["voice_sessions"],
                consultations=buckets[d]["consultations"],
                verified_psychologists=buckets[d]["verified_psychologists"],
            )
            for d in date_keys
        ]

        return AdminDashboardTrendsResponse(
            days=clamped_days,
            timezone="Asia/Jakarta",
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
            total_users=total_users,
            series=series,
        )
