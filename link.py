"""Account service calls over kept-open connections: a new TLS handshake per call costs about 0.5 s.

A failed read is repeated once on a new connection. A payment is never sent twice: without an answer the
result is 0 and the caller checks the account instead.
"""
import http.client
import json
import time
from threading import Lock
from urllib.parse import urlsplit

IDLE_READ, IDLE_PAY = 90, 20  # seconds an open connection may have waited; a payment takes only a fresh one
LIMIT = 262144
idle, guard = {}, Lock()


def take(key, limit):
    with guard:
        free = idle.get(key, [])
        while free:
            connection, since = free.pop()
            if time.monotonic() - since < limit:
                return connection
            connection.close()
    return None


def keep(key, connection):
    with guard:
        free = idle.setdefault(key, [])
        if len(free) < 16:
            return free.append((connection, time.monotonic()))
    connection.close()


def request(url, body=None, bearer="", timeout=4.0):
    """(HTTP status, JSON) or (0, error) when there is no usable answer. Redirects are not followed."""
    parts = urlsplit(url)
    key = (parts.scheme, parts.netloc)
    headers, raw = {"Accept": "application/json", "User-Agent": "chat-server"}, None
    if bearer:
        headers["Authorization"] = "Bearer " + bearer
    if body is not None:
        raw = json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
        headers["Content-Type"] = "application/json"
    for attempt in range(2):
        connection = take(key, IDLE_READ if raw is None else IDLE_PAY) if attempt == 0 else None
        reused = connection is not None
        try:
            if not reused:
                kind = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
                connection = kind(parts.netloc, timeout=timeout)
            elif connection.sock:
                connection.sock.settimeout(timeout)
            connection.request("POST" if raw is not None else "GET", parts.path or "/", raw, headers)
            response = connection.getresponse()
            data = response.read(LIMIT + 1)
            if len(data) > LIMIT or response.will_close:
                connection.close()
            else:
                keep(key, connection)
            if len(data) > LIMIT:
                return 502, {"error": "oversize_reply"}
            try:
                return response.status, json.loads(data)
            except (ValueError, RecursionError):
                return (0 if response.status == 200 else response.status), {"error": "not_json"}
        except (OSError, ValueError, http.client.HTTPException) as error:
            if connection is not None:
                connection.close()
            if raw is not None or not reused or isinstance(error, TimeoutError):
                break
    return 0, {"error": "no_answer"}
