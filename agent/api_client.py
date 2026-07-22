"""HTTP client for talking to the server: enroll, heartbeat, job poll/claim/
update, scan/verify reporting. Adds jittered exponential backoff on
connection failure, which v1 never had (bare try/except, fixed 5s poll) —
see ARCHITECTURE.md §6.

Enrollment/auth and the actual request methods land in Phase 2 alongside the
server-side agent enrollment handshake. This is a placeholder so
`agent_runner.py` has something concrete to import against.
"""


class ApiClient:
    def __init__(self, server_url: str) -> None:
        self.server_url = server_url
