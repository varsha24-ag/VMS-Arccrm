from datetime import datetime, timedelta, timezone
from typing import Annotated, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.core.security import require_roles
from app.models.employee import Employee
from app.models.visit import Visit
from app.models.visitor import Visitor
from app.schemas.admin_dashboard import AdminDashboardSummary, AdminRecentVisitItem

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/dashboard/summary", response_model=AdminDashboardSummary)
def get_admin_dashboard_summary(
    db: Session = Depends(get_db),
    current_user: Annotated[Employee, Depends(require_roles("admin", "superadmin"))] = None,
):
    tz = ZoneInfo(settings.BUSINESS_TIMEZONE)
    now_local = datetime.now(tz)
    start_local = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    end_local = start_local + timedelta(days=1)

    start_utc = start_local.astimezone(timezone.utc)
    end_utc = end_local.astimezone(timezone.utc)

    visitors_today = (
        db.query(Visit)
        .filter(Visit.checkin_time.isnot(None))
        .filter(Visit.checkin_time >= start_utc, Visit.checkin_time < end_utc)
        .count()
    )
    checked_in_visitors = db.query(Visit).filter(Visit.status == "checked_in").count()
    checked_out_visitors = (
        db.query(Visit)
        .filter(Visit.checkout_time.isnot(None))
        .filter(Visit.checkout_time >= start_utc, Visit.checkout_time < end_utc)
        .count()
    )
    pending_approvals = db.query(Visit).filter(Visit.status == "pending", Visit.source != "attendance_log").count()

    recent_rows = (
        db.query(Visit, Visitor, Employee)
        .join(Visitor, Visitor.id == Visit.visitor_id)
        .outerjoin(Employee, Employee.id == Visit.host_employee_id)
        .order_by(Visit.id.desc())
        .limit(5)
        .all()
    )
    recent_visits = [
        AdminRecentVisitItem(
            visit_id=visit.id,
            visitor_name=visitor.name,
            photo_url=visitor.photo_url,
            host_name=host.name if host else None,
            purpose=visit.purpose,
            checkin_time=visit.checkin_time,
            checkout_time=visit.checkout_time,
            status=visit.status,
        )
        for visit, visitor, host in recent_rows
    ]

    return AdminDashboardSummary(
        visitors_today=visitors_today,
        checked_in_visitors=checked_in_visitors,
        checked_out_visitors=checked_out_visitors,
        pending_approvals=pending_approvals,
        recent_visits=recent_visits,
    )


@router.post("/assign-role/{employee_id}")
def assign_role(
    employee_id: int,
    role: str,
    db: Session = Depends(get_db),
    current_user: Annotated[Employee, Depends(require_roles("admin", "superadmin"))] = None,
):
    valid_roles = ["admin", "guard", "employee", "superadmin"]
    target_role = role.lower()
    
    if target_role not in valid_roles:
        raise HTTPException(status_code=400, detail=f"Invalid role. Must be one of: {', '.join(valid_roles)}")

    # Enforce hierarchy
    current_role = current_user.role.lower()
    if current_role == "admin":
        if target_role == "admin" or target_role == "superadmin":
            raise HTTPException(
                status_code=403, 
                detail="Administrative privilege mismatch: Admins cannot assign 'admin' or 'superadmin' roles."
            )

    emp = db.query(Employee).filter(Employee.id == employee_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")

    emp.role = target_role
    db.commit()
    return {"status": "success", "message": f"{emp.name} is now assigned the '{target_role}' role"}


class InterviewHostUpdate(BaseModel):
    employee_id: int


class InterviewHostOut(BaseModel):
    id: int
    name: str
    email: Optional[str] = None
    department: Optional[str] = None
    phone: Optional[str] = None
    role: Optional[str] = None


def _serialize_host_setting(host: Employee) -> InterviewHostOut:
    return InterviewHostOut(
        id=host.id,
        name=host.name,
        email=host.email,
        department=host.department,
        phone=host.phone,
        role=host.role,
    )


def _get_host_setting_response(db: Session, setting_key: str, not_found_detail: str) -> InterviewHostOut:
    from app.core.host_settings import get_configured_default_host

    host = get_configured_default_host(db, setting_key, create_fallback=False)
    if not host:
        raise HTTPException(status_code=404, detail=not_found_detail)
    return _serialize_host_setting(host)


def _update_host_setting_response(
    db: Session,
    setting_key: str,
    employee_id: int,
) -> InterviewHostOut:
    from app.core.host_settings import set_configured_default_host

    emp = set_configured_default_host(db, setting_key, employee_id)
    return _serialize_host_setting(emp)


@router.get("/settings/interview-host", response_model=InterviewHostOut)
def get_interview_host(
    db: Session = Depends(get_db),
    current_user: Annotated[Employee, Depends(require_roles("admin", "superadmin"))] = None,
):
    from app.core.host_settings import INTERVIEW_HOST_SETTING_KEY

    return _get_host_setting_response(db, INTERVIEW_HOST_SETTING_KEY, "Default interview host not found")


@router.put("/settings/interview-host", response_model=InterviewHostOut)
@router.post("/settings/interview-host", response_model=InterviewHostOut)
def update_interview_host(
    payload: InterviewHostUpdate,
    db: Session = Depends(get_db),
    current_user: Annotated[Employee, Depends(require_roles("admin", "superadmin"))] = None,
):
    from app.core.host_settings import INTERVIEW_HOST_SETTING_KEY

    return _update_host_setting_response(db, INTERVIEW_HOST_SETTING_KEY, payload.employee_id)


@router.get("/settings/joining-fnf-host", response_model=InterviewHostOut)
def get_joining_fnf_host(
    db: Session = Depends(get_db),
    current_user: Annotated[Employee, Depends(require_roles("admin", "superadmin"))] = None,
):
    from app.core.host_settings import JOINING_FNF_HOST_SETTING_KEY

    return _get_host_setting_response(db, JOINING_FNF_HOST_SETTING_KEY, "Default Joining/FNF host not found")


@router.put("/settings/joining-fnf-host", response_model=InterviewHostOut)
@router.post("/settings/joining-fnf-host", response_model=InterviewHostOut)
def update_joining_fnf_host(
    payload: InterviewHostUpdate,
    db: Session = Depends(get_db),
    current_user: Annotated[Employee, Depends(require_roles("admin", "superadmin"))] = None,
):
    from app.core.host_settings import JOINING_FNF_HOST_SETTING_KEY

    return _update_host_setting_response(db, JOINING_FNF_HOST_SETTING_KEY, payload.employee_id)
