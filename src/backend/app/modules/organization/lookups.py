from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.auth.models import Account
from app.modules.organization.models import Department, Team
from app.modules.organization.schemas import NamedPage, NamedView
from app.modules.tickets.assignment import TicketCommandRejected
from app.modules.tickets.categories import TicketCategory


def read_lookup(
    db: Session, account: Account, kind: str, page: int, page_size: int
) -> NamedPage:
    if kind == "asset_recipients":
        if account.role not in ("ADMIN", "IT_MANAGER"):
            raise TicketCommandRejected(403, "FORBIDDEN")
        recipient_statement = select(Account).where(Account.active.is_(True))
        total = (
            db.scalar(select(func.count()).select_from(recipient_statement.subquery()))
            or 0
        )
        rows = db.scalars(
            recipient_statement.order_by(Account.display_name, Account.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return NamedPage(
            items=[
                NamedView(
                    id=row.id,
                    name=row.display_name,
                    active=row.active,
                    version=row.version,
                )
                for row in rows
            ],
            total=total,
            page=page,
            page_size=page_size,
        )
    if kind == "automation_teams":
        from app.modules.organization.team_scope import effective_team_ids

        if account.role not in ("ADMIN", "IT_MANAGER"):
            raise TicketCommandRejected(403, "FORBIDDEN")
        statement = select(Team).where(Team.active.is_(True))
        if account.role != "ADMIN":
            statement = statement.where(Team.id.in_(effective_team_ids(db, account.id)))
        total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
        items = db.scalars(
            statement.order_by(Team.name_key, Team.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return NamedPage(
            items=[NamedView.model_validate(row) for row in items],
            total=total,
            page=page,
            page_size=page_size,
        )
    if kind == "intake_teams":
        intake = db.scalar(
            select(Team).where(Team.intake.is_(True), Team.active.is_(True))
        )
        return NamedPage(
            items=[NamedView.model_validate(intake)]
            if intake is not None and page == 1
            else [],
            page=page,
            page_size=page_size,
            total=int(intake is not None),
        )
    if kind == "ticket_categories":
        active_categories = select(TicketCategory).where(
            TicketCategory.active.is_(True)
        )
        total = (
            db.scalar(select(func.count()).select_from(active_categories.subquery()))
            or 0
        )
        items = db.scalars(
            active_categories.order_by(TicketCategory.name_key, TicketCategory.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return NamedPage(
            items=[NamedView.model_validate(category) for category in items],
            page=page,
            page_size=page_size,
            total=total,
        )
    row = db.get(Department, account.department_id) if account.department_id else None
    eligible = row is not None and row.active
    return NamedPage(
        items=[NamedView.model_validate(row)] if eligible and page == 1 else [],
        page=page,
        page_size=page_size,
        total=int(eligible),
    )
