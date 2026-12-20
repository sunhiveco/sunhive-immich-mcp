"""Guard disposable integration scripts against accidental local invocation."""

import os


def require_blacksmith() -> None:
    if (
        os.getenv("GITHUB_ACTIONS") != "true"
        or os.getenv("RUNNER_ENVIRONMENT") != "self-hosted"
        or os.getenv("SUNHIVE_DISPOSABLE") != "blacksmith"
        or os.getenv("GITHUB_JOB") not in {"smoke", "packaged", "verify"}
    ):
        raise RuntimeError("Requires a disposable Blacksmith CI job")
