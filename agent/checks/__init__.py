# The 9 compliance checks land here, one module per check, ported
# near-verbatim from v1 (their PowerShell/registry mechanics are correct —
# see ARCHITECTURE.md §6): firewall, antivirus, auto_updates, blacklist,
# disk_encryption, rdp_disabled, password_policy, patch_management,
# screen_lock. CHECK_REGISTRY (flat dict[str, Callable]) lands alongside
# them.
