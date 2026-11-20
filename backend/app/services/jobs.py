import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID, uuid4

from sqlalchemy import or_, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from backend.app.models import BackgroundJob, utc_now

MAX_ATTEMPTS = 3
LEASE = timedelta(minutes=10)
logger = logging.getLogger(__name__)


class RetryJob(Exception):
    """The job saved partial results and can retry the unfinished work."""


class LostClaim(Exception):
    pass


@dataclass(frozen=True)
class JobClaim:
    id: int
    token: UUID
    attempts: int

    def renew(self, session: Session) -> None:
        result = session.execute(
            update(BackgroundJob)
            .where(BackgroundJob.id == self.id, BackgroundJob.claim_token == self.token)
            .values(lease_until=utc_now() + LEASE)
        )
        if not result.rowcount:
            raise LostClaim


def claim_job(session: Session, kind: str, period: date) -> JobClaim | None:
    now, token = utc_now(), uuid4()
    insert = postgres_insert if session.get_bind().dialect.name == "postgresql" else sqlite_insert
    claim = {
        "status": "running", "claim_token": token, "lease_until": now + LEASE,
        "next_attempt_at": None, "error_message": None, "updated_at": now,
    }
    # A worker that exhausted its attempts and exited before finishing leaves an expired lease.
    session.execute(
        update(BackgroundJob)
        .where(
            BackgroundJob.kind == kind, BackgroundJob.period == period,
            BackgroundJob.status == "running", BackgroundJob.lease_until <= now,
            BackgroundJob.attempts >= MAX_ATTEMPTS,
        )
        .values(status="failed", claim_token=None, lease_until=None, updated_at=now,
                error_message="任務超過執行期限。")
    )
    row = session.execute(
        insert(BackgroundJob)
        .values(kind=kind, period=period, attempts=1, **claim)
        .on_conflict_do_update(
            index_elements=[BackgroundJob.kind, BackgroundJob.period],
            set_={**claim, "attempts": BackgroundJob.attempts + 1},
            where=(
                (BackgroundJob.attempts < MAX_ATTEMPTS)
                & or_(
                    (BackgroundJob.status == "running") & (BackgroundJob.lease_until <= now),
                    (BackgroundJob.status == "retry") & (BackgroundJob.next_attempt_at <= now),
                )
            ),
        )
        .returning(BackgroundJob.id, BackgroundJob.attempts)
    ).one_or_none()
    session.commit()
    return JobClaim(row.id, token, row.attempts) if row else None


def retry_periods(engine: Engine, kind: str, before: date) -> list[date]:
    now = utc_now()
    with Session(engine) as session:
        return list(session.scalars(
            select(BackgroundJob.period)
            .where(
                BackgroundJob.kind == kind, BackgroundJob.period < before,
                or_(
                    (BackgroundJob.status == "running") & (BackgroundJob.lease_until <= now),
                    (BackgroundJob.status == "retry") & (BackgroundJob.next_attempt_at <= now),
                ),
            )
            .order_by(BackgroundJob.period)
        ))


def run_job(engine: Engine, kind: str, period: date, work: Callable[[Session, JobClaim], None]) -> str:
    with Session(engine, expire_on_commit=False) as session:
        claim = claim_job(session, kind, period)
        if claim is None:
            return "skipped"

        status, next_attempt_at, error = "completed", None, None
        try:
            work(session, claim)
        except LostClaim:
            return "skipped"
        except Exception as exc:
            session.rollback()
            logger.warning("Scheduled %s job %s failed (%s)", kind, period, type(exc).__name__)
            error = str(exc) if isinstance(exc, RetryJob) else "背景任務執行失敗。"
            status = "failed" if claim.attempts >= MAX_ATTEMPTS else "retry"
            if status == "retry":
                next_attempt_at = utc_now() + timedelta(minutes=5 * 2 ** (claim.attempts - 1))

        result = session.execute(
            update(BackgroundJob)
            .where(BackgroundJob.id == claim.id, BackgroundJob.claim_token == claim.token)
            .values(
                status=status, error_message=error, next_attempt_at=next_attempt_at,
                updated_at=utc_now(), claim_token=None, lease_until=None,
            )
        )
        session.commit()
        return status if result.rowcount else "skipped"
