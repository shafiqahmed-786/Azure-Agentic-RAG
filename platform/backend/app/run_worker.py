"""RQ worker entrypoint: python -m app.run_worker (requires Redis; see README)."""
from __future__ import annotations

import redis
from rq import Connection, Queue, Worker

from app.config import get_settings


def main() -> None:
    conn = redis.Redis.from_url(get_settings().REDIS_URL)
    with Connection(conn):
        Worker([Queue("ingestion")]).work()


if __name__ == "__main__":
    main()
