from fastapi import APIRouter, Depends, Query

from app.api.dependencies import get_admin_dashboard_service, get_current_admin
from app.models.user import User
from app.schemas.admin_dashboard import AdminDashboardTrendsResponse
from app.services.admin_dashboard import AdminDashboardService

router = APIRouter(prefix="/admin/dashboard", tags=["Admin Dashboard"])


@router.get("/trends", response_model=AdminDashboardTrendsResponse)
async def get_admin_dashboard_trends(
    days: int = Query(default=60, ge=7, le=90),
    admin: User = Depends(get_current_admin),
    service: AdminDashboardService = Depends(get_admin_dashboard_service),
) -> AdminDashboardTrendsResponse:
    """Return daily WIB service activity trends for the Admin Dashboard."""
    return await service.get_activity_trends(days=days)
