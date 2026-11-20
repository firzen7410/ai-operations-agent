import argparse

import httpx

from backend.app.config import Settings
from backend.app.db import build_engine
from backend.app.services.analytics import taipei_today
from backend.app.services.anomalies import run_anomaly_scan
from backend.app.services.jobs import retry_periods, run_job
from backend.app.services.llm import build_provider
from backend.app.services.reporting import generate_weekly_report, previous_week_start


def main() -> None:
    parser = argparse.ArgumentParser(description="Run due Taiwan-calendar operations jobs.")
    parser.add_argument("--kind", choices=("all", "anomalies", "reports"), default="all")
    args = parser.parse_args()
    settings = Settings()
    today = taipei_today()
    engine = build_engine(settings.database_url)
    statuses = []
    try:
        with httpx.Client() as client:
            provider = build_provider(settings, client)
            week = previous_week_start(today)
            jobs = [
                ("anomalies", today, run_anomaly_scan),
                ("reports", week, generate_weekly_report),
            ]
            for kind, period, work in jobs:
                if args.kind not in ("all", kind):
                    continue
                periods = [period]
                if kind == "reports":
                    periods.extend(retry_periods(engine, kind, period))
                for due in periods:
                    status = run_job(engine, kind, due, lambda session, claim: work(
                        session, claim, due, provider,
                    ))
                    statuses.append(status)
                    print(f"{kind} {due}: {status}")
    finally:
        engine.dispose()
    if any(status in ("retry", "failed") for status in statuses):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
