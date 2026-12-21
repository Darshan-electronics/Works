ALLOWED_CLIENT_HOSTS = {"127.0.0.1", "::1", "localhost"}
ALLOWED_HOST_HEADERS = {"127.0.0.1:8787", "localhost:8787"}
ALLOWED_ORIGINS = {"http://127.0.0.1:8787", "http://localhost:8787"}


def is_local_dashboard_request(client_host: str, host_header: str, origin_header: str = "") -> bool:
    """Validate the loopback dashboard bootstrap without requiring Origin on same-origin GETs.

    Browsers do not consistently attach an Origin header to same-origin GET requests.
    The service is loopback-bound, so the peer address and Host header are mandatory;
    when Origin is present, it must match the local dashboard origin.
    """
    peer = (client_host or "").removeprefix("::ffff:").lower()
    host = (host_header or "").strip().lower()
    origin = (origin_header or "").rstrip("/").lower()
    if peer not in ALLOWED_CLIENT_HOSTS or host not in ALLOWED_HOST_HEADERS:
        return False
    return not origin or origin in ALLOWED_ORIGINS
