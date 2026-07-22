"""Agent-side constants. Kept as plain constants, not a settings framework —
the agent has near-zero dependencies by design (see ARCHITECTURE.md §2/§6),
and these values are provisioned via the enrollment flow (Phase 2), not env
vars.
"""

# Two-tier cadence — see ARCHITECTURE.md §6. Lightweight heartbeat/job-check
# stays frequent; the full compliance scan (9 checks + inventory) runs
# hourly since it's the heavier work.
HEARTBEAT_INTERVAL_SECONDS = 600
FULL_SCAN_INTERVAL_SECONDS = 3600

# Offline-detection thresholds, recalibrated to the heartbeat tier above.
OFFLINE_AFTER_MISSED_HEARTBEATS = 2
OFFLINE_SUSPECTED_AFTER_MISSED_HEARTBEATS = 6

CONFIG_FILE = "agent_config.json"
