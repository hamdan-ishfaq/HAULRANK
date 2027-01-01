"""Gunicorn settings. Concurrency comes from env vars so the free host needs no code change.

Requests in one worker run as threads (gthread), so two dispatchers can rank at once.
Each thread holds at most one DB connection (CONN_MAX_AGE is 0), so the peak is
WEB_CONCURRENCY * GUNICORN_THREADS: 2 * 4 = 8 by default, well under the free
Postgres limits (about 20 to 100). Keep that product under your plan's limit.
"""

import os

worker_class = "gthread"
workers = int(os.environ.get("WEB_CONCURRENCY", "2"))
threads = int(os.environ.get("GUNICORN_THREADS", "4"))
timeout = 60
