"""Plan limits used by the core application."""
PLAN_LIMITS = {
    "free": {"factory_lines": 1, "daily_agent_runs": 10, "daily_api_calls": 200},
    "pro": {"factory_lines": 999, "daily_agent_runs": 1000, "daily_api_calls": 50000},
}


def get_plan_limits(plan: str) -> dict[str, int]:
    normalized = (plan or "free").strip().lower()
    return PLAN_LIMITS.get(normalized, PLAN_LIMITS["free"])


def normalize_plan(plan: str | None) -> str:
    normalized = (plan or "free").strip().lower()
    return normalized if normalized in PLAN_LIMITS else "free"
