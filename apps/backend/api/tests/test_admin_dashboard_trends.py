import ast
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
import unittest
from unittest.mock import AsyncMock, MagicMock
import uuid

from app.api.routes.admin_dashboard import router as admin_dashboard_router
from app.services.admin_dashboard import AdminDashboardService, format_wib_date_label
from app.services.coin.user_activity_metrics import canonical_voice_session_uuid


class _ScalarResult:
    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value


class _RowsResult:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class TestAdminDashboardTrends(unittest.IsolatedAsyncioTestCase):
    def test_wib_label_formatting(self):
        self.assertEqual(format_wib_date_label(date(2026, 12, 4)), "04 Des")
        self.assertEqual(format_wib_date_label(date(2026, 5, 19)), "19 Mei")
        self.assertEqual(format_wib_date_label(date(2026, 8, 9)), "09 Agu")

    async def test_get_activity_trends_buckets_wib_and_deduplicates_voice_sessions(self):
        today = date(2026, 12, 4)
        vs_uuid = canonical_voice_session_uuid("call-shared-1")

        db = MagicMock()
        db.execute = AsyncMock(
            side_effect=[
                # 1. total_users count
                _ScalarResult(12),
                # 2. User.created_at rows:
                # 2026-12-03T18:30Z = 2026-12-04 01:30 WIB -> Dec 4
                # 2026-12-03T15:00Z = 2026-12-03 22:00 WIB -> Dec 3
                _RowsResult(
                    [
                        (datetime(2026, 12, 3, 18, 30, tzinfo=UTC),),
                        (datetime(2026, 12, 3, 15, 0, tzinfo=UTC),),
                    ]
                ),
                # 3. VoiceSession rows
                _RowsResult(
                    [
                        (vs_uuid, datetime(2026, 12, 4, 3, 0, tzinfo=UTC)),
                    ]
                ),
                # 4. CoinTransaction AI_CALL_DEBIT rows (same call-shared-1 + legacy call)
                _RowsResult(
                    [
                        ("ai_call_session=call-shared-1;minute=1", datetime(2026, 12, 4, 3, 1, tzinfo=UTC)),
                        ("ai_call_session=call-shared-1;minute=2", datetime(2026, 12, 4, 3, 2, tzinfo=UTC)),
                        ("ai_call_session=call-legacy-9;minute=1", datetime(2026, 12, 2, 10, 0, tzinfo=UTC)),
                    ]
                ),
                # 5. Valid ConsultationSession rows
                _RowsResult(
                    [
                        (datetime(2026, 12, 4, 7, 0, tzinfo=UTC),),
                        (datetime(2026, 12, 4, 9, 0, tzinfo=UTC),),
                    ]
                ),
                # 6. Verified PsychologistProfile (verified_at, created_at)
                _RowsResult(
                    [
                        (datetime(2026, 12, 1, 4, 0, tzinfo=UTC), datetime(2026, 11, 20, 4, 0, tzinfo=UTC)),
                        (None, datetime(2026, 12, 4, 2, 0, tzinfo=UTC)),
                    ]
                ),
            ]
        )

        service = AdminDashboardService(db)
        res = await service.get_activity_trends(days=60, today_wib=today)

        self.assertEqual(res.days, 60)
        self.assertEqual(res.timezone, "Asia/Jakarta")
        self.assertEqual(res.total_users, 12)
        self.assertEqual(len(res.series), 60)
        self.assertEqual(res.start_date, (today - timedelta(days=59)).isoformat())
        self.assertEqual(res.end_date, "2026-12-04")

        by_date = {pt.date: pt for pt in res.series}
        self.assertEqual(by_date["2026-12-04"].new_users, 1)
        self.assertEqual(by_date["2026-12-03"].new_users, 1)
        # Deduplicated call-shared-1 -> 1 session on 2026-12-04, plus 1 legacy on 2026-12-02
        self.assertEqual(by_date["2026-12-04"].voice_sessions, 1)
        self.assertEqual(by_date["2026-12-02"].voice_sessions, 1)
        self.assertEqual(by_date["2026-12-04"].consultations, 2)
        self.assertEqual(by_date["2026-12-01"].verified_psychologists, 1)
        self.assertEqual(by_date["2026-12-04"].verified_psychologists, 1)

    def test_admin_dashboard_router_thin_controller(self):
        routes = [r for r in admin_dashboard_router.routes if getattr(r, "path", "").endswith("/trends")]
        self.assertEqual(len(routes), 1)
        route_file = Path(__file__).resolve().parent.parent / "app" / "api" / "routes" / "admin_dashboard.py"
        tree = ast.parse(route_file.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.assertLessEqual(node.end_lineno - node.lineno + 1, 15)
