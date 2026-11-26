from typing import Optional

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.security import get_password_hash
from app.models.employee import Employee
from app.models.system_setting import SystemSetting

INTERVIEW_HOST_SETTING_KEY = "interview_default_host_id"
JOINING_FNF_HOST_SETTING_KEY = "joining_fnf_default_host_id"

DEFAULT_HOST_SPECS: dict[str, dict[str, str]] = {
    INTERVIEW_HOST_SETTING_KEY: {
        "name": "Manish Joshi",
        "email": "mmjoshi@arcgate.com",
        "phone": "9900000000",
        "department": "HR",
        "description": "Employee ID of the host automatically assigned for interview visitors",
    },
    JOINING_FNF_HOST_SETTING_KEY: {
        "name": "Daksh Bhatnagar",
        "email": "daksh@arcgate.com",
        "phone": "9900000002",
        "department": "ADMINISTRATOR",
        "description": "Employee ID of the host automatically assigned for Joining and FNF visitors",
    },
}


def resolve_or_create_default_employee(
    db: Session,
    spec: dict[str, str],
    create_if_missing: bool = True,
) -> Optional[Employee]:
    """Find a default host employee by email or name, optionally creating a fallback record."""
    host = (
        db.query(Employee)
        .filter(
            or_(
                Employee.email.ilike(spec["email"]),
                Employee.name.ilike(spec["name"]),
            )
        )
        .first()
    )
    if host or not create_if_missing:
        return host

    host = Employee(
        name=spec["name"],
        email=spec["email"],
        phone=spec["phone"],
        password_hash=get_password_hash("Arcgate@123"),
        role="employee",
        department=spec["department"],
    )
    db.add(host)
    db.flush()
    return host


def get_configured_default_host(
    db: Session,
    setting_key: str,
    create_fallback: bool = True,
) -> Optional[Employee]:
    """Return the configured host for `setting_key`, falling back to its default employee."""
    setting = db.query(SystemSetting).filter(SystemSetting.key == setting_key).first()
    if setting and setting.value and setting.value.isdigit():
        host = db.query(Employee).filter(Employee.id == int(setting.value)).first()
        if host:
            return host

    spec = DEFAULT_HOST_SPECS.get(setting_key)
    if not spec:
        return None
    return resolve_or_create_default_employee(db, spec, create_if_missing=create_fallback)


def set_configured_default_host(
    db: Session,
    setting_key: str,
    employee_id: int,
) -> Employee:
    """Persist a new default host employee ID for `setting_key` in system_settings."""
    emp = db.query(Employee).filter(Employee.id == employee_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")

    spec = DEFAULT_HOST_SPECS[setting_key]
    setting = db.query(SystemSetting).filter(SystemSetting.key == setting_key).first()
    if setting:
        setting.value = str(emp.id)
    else:
        setting = SystemSetting(
            key=setting_key,
            value=str(emp.id),
            description=spec["description"],
        )
        db.add(setting)

    db.commit()
    db.refresh(setting)
    return emp


def ensure_default_host_settings(db: Session) -> None:
    """Seed missing default host rows in system_settings."""
    changed = False
    for setting_key, spec in DEFAULT_HOST_SPECS.items():
        setting = db.query(SystemSetting).filter(SystemSetting.key == setting_key).first()
        if setting:
            continue
        host = resolve_or_create_default_employee(db, spec, create_if_missing=True)
        if host:
            db.add(
                SystemSetting(
                    key=setting_key,
                    value=str(host.id),
                    description=spec["description"],
                )
            )
            changed = True
    if changed:
        db.commit()

