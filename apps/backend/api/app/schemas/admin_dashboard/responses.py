from pydantic import BaseModel


class AdminDashboardTrendPointResponse(BaseModel):
    """Single WIB calendar day bucket for Admin Dashboard activity trend charts."""

    date: str
    label: str
    new_users: int = 0
    voice_sessions: int = 0
    consultations: int = 0
    verified_psychologists: int = 0


class AdminDashboardTrendsResponse(BaseModel):
    """Time-series service activity trends and totals for the Admin Dashboard."""

    days: int
    timezone: str = "Asia/Jakarta"
    start_date: str
    end_date: str
    total_users: int = 0
    series: list[AdminDashboardTrendPointResponse]
