# gunicorn settings for the quality app (used by the systemd service)
import multiprocessing
import os

bind = os.environ.get("APP_BIND", "0.0.0.0:8000")      # LAN + local Tailscale Funnel proxy
workers = int(os.environ.get("APP_WORKERS", min(4, multiprocessing.cpu_count() + 1)))
# threads: a visitor on a slow line keeps one thread busy, not a whole worker
worker_class = "gthread"
threads = int(os.environ.get("APP_THREADS", 4))
timeout = 120                 # PDF reports with photos can take a few seconds
graceful_timeout = 20
max_requests = 1000           # recycle workers now and then
max_requests_jitter = 100
accesslog = "-"               # -> journalctl
errorlog = "-"
# trust X-Forwarded-* only from the local Funnel proxy (in Docker: the nginx container)
forwarded_allow_ips = os.environ.get("APP_FORWARDED_ALLOW_IPS", "127.0.0.1")
limit_request_line = 8190


def post_worker_init(worker):
    """Readings of the server's resources every few minutes («موارد الجهاز», quality/monitor/): a thread in each
    worker; a file lock lets only one of them take the readings."""
    from quality import monitor
    monitor.start()
