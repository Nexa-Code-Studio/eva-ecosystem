from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

from app.models.enums import SafetyEventStatus, VoiceSessionStatus
from app.models.safety import SafetyEvent
from app.models.user import User
from app.models.voice import VoiceSession
from app.services.call.persistence import CallPersistenceService
from app.services.coin.coin_service import CoinService
from app.services.coin.user_activity_metrics import (
    canonical_voice_session_uuid,
    compute_wib_active_streak,
    load_user_activity_metrics,
    resolve_highest_dass_severity,
)


class _RowsResult:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class _ScalarsResult:
    def __init__(self, items):
        self._items = items

    def scalars(self):
        mock = MagicMock()
        mock.all.return_value = self._items
        mock.first.return_value = self._items[0] if self._items else None
        return mock

    def scalar_one_or_none(self):
        return self._items[0] if self._items else None


class TestUserActivityMetricsHelpers(unittest.TestCase):
    def test_compute_wib_active_streak(self):
        today = date(2026, 12, 4)
        self.assertEqual(compute_wib_active_streak([], today), 0)
        # Active today and two previous consecutive days
        self.assertEqual(
            compute_wib_active_streak(
                [date(2026, 12, 4), date(2026, 12, 4), date(2026, 12, 3), date(2026, 12, 2)],
                today,
            ),
            3,
        )
        # Not completed today yet, but completed yesterday and day before -> preserves streak
        self.assertEqual(
            compute_wib_active_streak([date(2026, 12, 3), date(2026, 12, 2)], today),
            2,
        )
        # Gap > 1 day resets streak to 0
        self.assertEqual(
            compute_wib_active_streak([date(2026, 12, 2), date(2026, 12, 1)], today),
            0,
        )

    def test_resolve_highest_dass_severity(self):
        self.assertEqual(resolve_highest_dass_severity(None, None, None), "Normal")
        self.assertEqual(
            resolve_highest_dass_severity("Mild", "Severe", "Moderate"),
            "Severe",
        )
        self.assertEqual(
            resolve_highest_dass_severity("Normal", "Mild", "Extremely Severe"),
            "Extremely Severe",
        )


class TestLoadUserActivityMetricsAndCoinService(unittest.IsolatedAsyncioTestCase):
    async def test_load_user_activity_metrics_deduplicates_sessions_and_flags_crisis(self):
        now = datetime(2026, 12, 4, 7, 0, tzinfo=UTC)
        u1 = User(
            id=uuid.uuid4(),
            email="u1@eva.id",
            display_name="User One",
            is_active=True,
            is_admin=False,
            coin_balance=20,
            created_at=now - timedelta(days=10),
        )
        u2 = User(
            id=uuid.uuid4(),
            email="u2@eva.id",
            display_name="User Two",
            is_active=False,
            is_admin=False,
            coin_balance=0,
            created_at=now - timedelta(days=5),
        )

        sess_1_key = "call-abc-123"
        vs_1_uuid = canonical_voice_session_uuid(sess_1_key)
        sess_hist_key = "call-legacy-999"

        latest_activity = now - timedelta(minutes=15)
        db = MagicMock()
        db.execute = AsyncMock(
            side_effect=[
                # 1. Users list in CoinService.list_admin_users
                _ScalarsResult([u1, u2]),
                # 2. VoiceSession rows (session 1 tracked here, 3m40s -> 4 min)
                _RowsResult(
                    [
                        (vs_1_uuid, u1.id, now - timedelta(hours=2), now - timedelta(hours=2) + timedelta(seconds=220)),
                    ]
                ),
                # 3. CoinTransaction AI_CALL_DEBIT rows (same session 1 debited 3 coins + legacy session 2 debited 5 coins)
                _RowsResult(
                    [
                        (u1.id, -2, f"ai_call_session={sess_1_key};minute=1", now - timedelta(hours=2)),
                        (u1.id, -1, f"ai_call_session={sess_1_key};minute=2", now - timedelta(hours=2)),
                        (u1.id, -5, f"ai_call_session={sess_hist_key};minute=1", now - timedelta(days=1)),
                    ]
                ),
                # 4. UserActivityCompletion rows (u1 active today WIB 2026-12-04 and yesterday)
                _RowsResult(
                    [
                        (u1.id, date(2026, 12, 4), latest_activity),
                        (u1.id, date(2026, 12, 3), now - timedelta(days=1)),
                    ]
                ),
                # 5. DASSAssessment rows (u1 has Moderate & Extremely Severe latest)
                _RowsResult(
                    [
                        (u1.id, date(2026, 12, 1), now - timedelta(days=3), "Mild", "Moderate", "Normal"),
                        (u1.id, date(2026, 12, 4), now - timedelta(hours=1), "Severe", "Extremely Severe", "Moderate"),
                    ]
                ),
                # 6. SafetyEvent rows (u1 OPEN, u2 RESOLVED)
                _RowsResult(
                    [
                        (u1.id, SafetyEventStatus.OPEN.value, now - timedelta(hours=1)),
                        (u2.id, SafetyEventStatus.RESOLVED.value, now - timedelta(days=2)),
                    ]
                ),
                # 7. Combined Conversation / DiaryEntry / UserDevice max timestamp rows
                _RowsResult([(u2.id, now - timedelta(hours=3))]),
            ]
        )

        service = CoinService(db)
        with patch("app.services.coin.user_activity_metrics.get_wib_today", return_value=date(2026, 12, 4)):
            summaries = await service.list_admin_users()

        self.assertEqual(len(summaries), 2)
        s1, s2 = summaries[0], summaries[1]
        # u1: 2 unique voice sessions (vs_1 + legacy), 4 + 5 = 9 minutes (not double-counted!)
        self.assertEqual(s1.voice_sessions_count, 2)
        self.assertEqual(s1.total_voice_minutes_used, 9)
        self.assertEqual(s1.quest_streak_days, 2)
        self.assertEqual(s1.last_dass_severity, "Extremely Severe")
        self.assertTrue(s1.crisis_protocol_triggered)
        self.assertEqual(s1.account_status, "flagged_crisis")
        self.assertEqual(s1.last_active_at, latest_activity)

        # u2: no voice/quest/dass, resolved safety event still marks crisis_protocol_triggered=True, inactive -> suspended
        self.assertEqual(s2.voice_sessions_count, 0)
        self.assertEqual(s2.quest_streak_days, 0)
        self.assertEqual(s2.total_voice_minutes_used, 0)
        self.assertEqual(s2.last_dass_severity, "Normal")
        self.assertTrue(s2.crisis_protocol_triggered)
        self.assertEqual(s2.account_status, "suspended")
        self.assertEqual(s2.last_active_at, now - timedelta(hours=3))


class TestCallPersistenceLifecycleAndSafety(unittest.IsolatedAsyncioTestCase):
    async def test_record_safety_event_respects_privacy_and_dedup(self):
        private_sess = SimpleNamespace(
            session_id="priv-1",
            privacy_mode="incognito",
            user_id=uuid.uuid4(),
            db_conversation_id=uuid.uuid4(),
            crisis_event_recorded=False,
        )
        ok_priv = await CallPersistenceService.record_safety_event(private_sess, risk_level="critical")
        self.assertFalse(ok_priv)

        added = []
        mock_db = MagicMock()
        mock_db.add = MagicMock(side_effect=lambda obj: added.append(obj))
        mock_db.commit = AsyncMock()
        ctx = MagicMock()
        ctx.__aenter__ = AsyncMock(return_value=mock_db)
        ctx.__aexit__ = AsyncMock(return_value=None)

        normal_sess = SimpleNamespace(
            session_id="norm-1",
            privacy_mode="standard",
            user_id=uuid.uuid4(),
            db_conversation_id=uuid.uuid4(),
            crisis_event_recorded=False,
        )
        with patch("app.services.call.persistence.AsyncSessionLocal", return_value=ctx):
            ok_first = await CallPersistenceService.record_safety_event(
                normal_sess,
                risk_level="critical",
                risk_type="self_harm",
                reasoning="Detected distress",
            )
            ok_dup = await CallPersistenceService.record_safety_event(
                normal_sess,
                risk_level="high",
            )

        self.assertTrue(ok_first)
        self.assertFalse(ok_dup)
        self.assertTrue(normal_sess.crisis_event_recorded)
        self.assertEqual(len(added), 1)
        self.assertIsInstance(added[0], SafetyEvent)
        self.assertEqual(added[0].status, SafetyEventStatus.OPEN.value)

    async def test_update_session_end_closes_open_voice_session(self):
        started = datetime.now(UTC) - timedelta(minutes=3)
        vs = VoiceSession(
            id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            conversation_id=uuid.uuid4(),
            status=VoiceSessionStatus.ACTIVE.value,
            started_at=started,
            ended_at=None,
        )
        mock_db = MagicMock()
        mock_db.execute = AsyncMock(side_effect=[_ScalarsResult([]), _ScalarsResult([vs])])
        mock_db.commit = AsyncMock()
        ctx = MagicMock()
        ctx.__aenter__ = AsyncMock(return_value=mock_db)
        ctx.__aexit__ = AsyncMock(return_value=None)

        with patch("app.services.call.persistence.AsyncSessionLocal", return_value=ctx):
            await CallPersistenceService.update_session_end(
                db_conversation_id=vs.conversation_id,
                duration_seconds=185,
                db_voice_session_id=vs.id,
            )

        self.assertEqual(vs.status, VoiceSessionStatus.COMPLETED.value)
        self.assertEqual(vs.ended_at, started + timedelta(seconds=185))
        mock_db.commit.assert_awaited_once()
