# Job executors land here: dispatcher.py, scan_executor.py, patch_executor.py,
# verify_executor.py — ported forward from v1 largely as-is (the patch
# executor's tiered winget/choco/installer/Windows-Update resolution
# worked), wired into the fixed job-status lifecycle (claim step,
# PENDING_REBOOT) — see ARCHITECTURE.md §6.
