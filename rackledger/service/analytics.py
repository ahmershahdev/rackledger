from datetime import timedelta

from sqlalchemy import func, select

from rackledger.db.models import Deployment, Step, now


def period_timing(session, project, name, start, end):
    ranked = (
        select(
            Step.duration.label("duration"),
            func.row_number().over(order_by=(Step.duration, Step.id)).label("rank"),
            func.count().over().label("total"),
        )
        .join(Deployment, Deployment.id == Step.deployment_id)
        .where(
            Deployment.project == project,
            Step.name == name,
            Step.duration.is_not(None),
            Deployment.started >= start,
            Deployment.started < end,
        )
        .subquery()
    )
    count = ranked.c.total
    rank = ranked.c.rank
    lower = func.floor((count + 1) / 2)
    upper = func.floor((count + 2) / 2)
    p95 = func.ceil(count * 0.95)
    records = session.execute(
        select(ranked).where((rank == lower) | (rank == upper) | (rank == p95))
    ).all()
    if not records:
        return {"count": 0, "median_ms": None, "p95_ms": None}
    total = records[0].total
    values = {row.rank: row.duration for row in records}
    import math

    median = (values[(total + 1) // 2] + values[(total + 2) // 2]) / 2
    return {"count": total, "median_ms": median, "p95_ms": values[math.ceil(total * 0.95)]}


def timing(session, project, name, days):
    end = now()
    start = end - timedelta(days=days)
    current = period_timing(session, project, name, start, end)
    previous = period_timing(session, project, name, start - timedelta(days=days), start)
    change = None
    if current["median_ms"] is not None and previous["median_ms"] is not None:
        change = current["median_ms"] - previous["median_ms"]
    return {
        "step": name,
        "days": days,
        "current": current,
        "previous": previous,
        "median_change_ms": change,
    }
