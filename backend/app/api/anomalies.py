from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import func, select, update

from backend.app.db import DbSession
from backend.app.models import AnomalyEvent
from backend.app.schemas.anomaly import AnomalyFilters, AnomalyRead, AnomalyReview
from backend.app.schemas.common import Page, PositiveId
from backend.app.services.errors import ConflictError, NotFoundError

router = APIRouter(prefix="/anomalies", tags=["Anomalies"])


@router.get("", response_model=Page[AnomalyRead])
def list_anomalies(filters: Annotated[AnomalyFilters, Query()], session: DbSession):
    query = select(AnomalyEvent)
    if filters.status:
        query = query.where(AnomalyEvent.status == filters.status)
    if filters.kind:
        query = query.where(AnomalyEvent.kind == filters.kind)
    if filters.start:
        query = query.where(AnomalyEvent.detected_at >= filters.start.replace(tzinfo=None))
    if filters.end:
        query = query.where(AnomalyEvent.detected_at < filters.end.replace(tzinfo=None))
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    items = session.scalars(query.order_by(AnomalyEvent.detected_at.desc(), AnomalyEvent.id.desc())
                            .offset(filters.offset).limit(filters.limit)).all()
    return Page[AnomalyRead](items=items, total=total, limit=filters.limit, offset=filters.offset)


@router.patch("/{event_id}", response_model=AnomalyRead)
def review_anomaly(event_id: PositiveId, payload: AnomalyReview, session: DbSession):
    event = session.scalar(
        update(AnomalyEvent)
        .where(AnomalyEvent.id == event_id, AnomalyEvent.resolved_at.is_(None))
        .values(status=payload.status)
        .returning(AnomalyEvent)
    )
    if event is None:
        if session.get(AnomalyEvent, event_id) is None:
            raise NotFoundError("Anomaly event not found")
        raise ConflictError("已結案的異常不能變更狀態。")
    session.commit()
    return event
