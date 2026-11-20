from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import load_only

from backend.app.db import DbSession
from backend.app.models import WeeklyReport
from backend.app.schemas.common import Page
from backend.app.schemas.report import ReportFilters, ReportRead, ReportSummary
from backend.app.services.errors import NotFoundError
from backend.app.services.report_exports import export_pdf, export_xlsx, report_rows

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.get("", response_model=Page[ReportSummary])
def list_reports(filters: Annotated[ReportFilters, Query()], session: DbSession):
    query = select(WeeklyReport)
    if filters.status:
        query = query.where(WeeklyReport.status == filters.status)
    if filters.start:
        query = query.where(WeeklyReport.period_end > filters.start)
    if filters.end:
        query = query.where(WeeklyReport.period_start < filters.end)
    total = session.scalar(select(func.count()).select_from(query.with_only_columns(WeeklyReport.id).subquery()))
    items = session.scalars(query.options(load_only(
        WeeklyReport.id, WeeklyReport.report_type, WeeklyReport.status, WeeklyReport.period_start,
        WeeklyReport.period_end, WeeklyReport.created_at, WeeklyReport.generated_at,
    )).order_by(WeeklyReport.period_start.desc(), WeeklyReport.id.desc())
        .offset(filters.offset).limit(filters.limit)).all()
    return Page[ReportSummary](items=items, total=total, limit=filters.limit, offset=filters.offset)


@router.get("/{report_id}", response_model=ReportRead)
def read_report(report_id: UUID, session: DbSession):
    report = session.get(WeeklyReport, report_id)
    if report is None:
        raise NotFoundError("Weekly report not found")
    return report


@router.get("/{report_id}/export", response_class=Response, responses={
    200: {"content": {
        "application/pdf": {"schema": {"type": "string", "format": "binary"}},
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {
            "schema": {"type": "string", "format": "binary"},
        },
    }},
})
def download_report(report_id: UUID, session: DbSession, format: Literal["pdf", "xlsx"]):
    report = ReportRead.model_validate(read_report(report_id, session))
    rows = report_rows(report)
    content, media_type = (
        (export_pdf(rows), "application/pdf") if format == "pdf" else (
            export_xlsx(rows), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    )
    return Response(content, media_type=media_type, headers={
        "Content-Disposition": f'attachment; filename="weekly-report-{report.period_start}.{format}"',
        "X-Content-Type-Options": "nosniff",
    })
