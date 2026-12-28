import os

from prometheus_client import multiprocess

bind = "0.0.0.0:8000"

# Threads, not sync workers: a streaming chat answer holds its thread for up to 90 s while the RAG service calls
# back into this same server for the safety check. With one request per worker, a handful of simultaneous chats
# occupies every worker, the safety checks time out and all of those questions are refused.
worker_class = "gthread"
workers = int(os.environ.get("WEB_CONCURRENCY", "3"))
# workers x threads = most database connections used. More than CHAT_STREAMS_PER_PROCESS, so that
# safety checks and ordinary pages always find a free thread.
threads = int(os.environ.get("WEB_THREADS", "32"))

timeout = 120
graceful_timeout = 30
max_requests = 20000  # recycle workers now and then, so a slow leak never matters
max_requests_jitter = 2000
worker_tmp_dir = "/dev/shm"
accesslog = "-"
# No query string (%(q)s): city searches and the like do not belong in logs.
access_log_format = '%(t)s "%(m)s %(U)s" %(s)s %(b)s %(M)sms'
errorlog = "-"


def child_exit(_server, worker):
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        multiprocess.mark_process_dead(worker.pid)
