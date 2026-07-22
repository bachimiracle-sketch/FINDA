import enum


class UserRole(enum.StrEnum):
    SUPER_ADMIN = "SUPER_ADMIN"
    NETWORK_ADMIN = "NETWORK_ADMIN"


class DeviceStatus(enum.StrEnum):
    PENDING = "PENDING"
    ONLINE = "ONLINE"
    DEGRADED = "DEGRADED"
    OFFLINE_SUSPECTED = "OFFLINE_SUSPECTED"
    OFFLINE = "OFFLINE"


class EnrollmentKeyStatus(enum.StrEnum):
    ACTIVE = "ACTIVE"
    USED = "USED"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


class PolicyScope(enum.StrEnum):
    TENANT = "TENANT"
    GROUP = "GROUP"
    DEVICE = "DEVICE"


class PolicyStatus(enum.StrEnum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"


class PolicyRuleMode(enum.StrEnum):
    ASSESS = "ASSESS"
    ENFORCE = "ENFORCE"


class ComplianceStatus(enum.StrEnum):
    COMPLIANT = "COMPLIANT"
    PARTIALLY_COMPLIANT = "PARTIALLY_COMPLIANT"
    NON_COMPLIANT = "NON_COMPLIANT"


class JobType(enum.StrEnum):
    SCAN = "SCAN"
    PATCH = "PATCH"
    VERIFY = "VERIFY"
    REMEDIATE = "REMEDIATE"


class JobStatus(enum.StrEnum):
    PENDING = "PENDING"
    CLAIMED = "CLAIMED"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    PENDING_REBOOT = "PENDING_REBOOT"


# Statuses a job can be pruned from once past the retention window — i.e.
# genuinely finished. PENDING_REBOOT is deliberately excluded: it means
# "still needs another action," not "done" — see ARCHITECTURE.md §11.
JOB_TERMINAL_STATUSES = (JobStatus.SUCCESS, JobStatus.FAILED)


class FindingType(enum.StrEnum):
    CVE = "CVE"
    EOL = "EOL"


class FindingSeverity(enum.StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class FindingState(enum.StrEnum):
    OPEN = "OPEN"
    RESOLVED = "RESOLVED"
    IGNORED = "IGNORED"
