from datetime import timedelta

from sqlalchemy import delete, insert, select

from rackledger.db.models import ArchivedEvent, Deployment, Event, now
from rackledger.service import TERMINAL, ServiceError, verify


def archive(db, days, batch=100):
    if days < 1 or not 1 <= batch <= 1000:
        raise ValueError("days must be positive and batch must be 1–1000")
    cutoff = now() - timedelta(days=days)
    with db.transaction(write=True) as session:
        rows = list(
            session.scalars(
                select(Deployment)
                .where(
                    Deployment.finished < cutoff,
                    Deployment.state.in_(TERMINAL),
                    Deployment.archived.is_(False),
                )
                .order_by(Deployment.finished, Deployment.id)
                .limit(batch)
                .with_for_update(skip_locked=True)
            )
        )
        columns = [column.name for column in Event.__table__.columns]
        for row in rows:
            if not verify(session, row):
                raise ServiceError(f"Cannot archive invalid chain {row.id}", 409)
            session.execute(
                insert(ArchivedEvent).from_select(
                    columns,
                    select(*(getattr(Event, name) for name in columns)).where(
                        Event.deployment_id == row.id
                    ),
                )
            )
            row.archived = True
            if not verify(session, row):
                raise ServiceError(f"Archived chain failed verification {row.id}", 409)
            session.execute(delete(Event).where(Event.deployment_id == row.id))
        return len(rows)
