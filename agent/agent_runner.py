"""Agent entrypoint. Two-tier loop (heartbeat/job-check every
HEARTBEAT_INTERVAL_SECONDS, full compliance scan every
FULL_SCAN_INTERVAL_SECONDS) lands in Phase 2/3 alongside enrollment and the
check registry — see ARCHITECTURE.md §6/§9. Left as a stub for Phase 1.
"""


def run_agent() -> None:
    raise NotImplementedError("Agent loop lands in Phase 2 — see ARCHITECTURE.md §9")


if __name__ == "__main__":
    run_agent()
