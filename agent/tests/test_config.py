from agent.config import FULL_SCAN_INTERVAL_SECONDS, HEARTBEAT_INTERVAL_SECONDS


def test_full_scan_runs_less_often_than_heartbeat() -> None:
    assert FULL_SCAN_INTERVAL_SECONDS > HEARTBEAT_INTERVAL_SECONDS
