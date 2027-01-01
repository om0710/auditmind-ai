"""Role and permission catalogue. The migration seeds the database from this mapping."""

PERMISSIONS = {
    "users:manage": "Create and change users and their roles",
    "audit:read": "Read the audit log",
    "records:read": "Read business records",
    "records:write": "Create and import business records",
    "documents:upload": "Upload documents",
    "investigations:run": "Create and run investigations",
    "approvals:decide": "Decide investigation cases",
    "rules:manage": "Change detection rules",
}

ROLES: dict[str, set[str]] = {
    # Platform operator. Deliberately has no access to tenant data.
    "super_admin": set(),
    "org_admin": {"users:manage", "audit:read", "records:read", "records:write",
                  "documents:upload", "rules:manage"},
    "audit_manager": {"audit:read", "records:read", "records:write", "documents:upload",
                      "investigations:run", "approvals:decide"},
    "internal_auditor": {"records:read", "documents:upload", "investigations:run",
                         "approvals:decide"},
    "compliance_officer": {"records:read", "documents:upload", "rules:manage"},
    "read_only_reviewer": {"records:read"},
}

ASSIGNABLE_ROLES = sorted(set(ROLES) - {"super_admin"})
