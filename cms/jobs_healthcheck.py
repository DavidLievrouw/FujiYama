"""Stdlib-only healthcheck for `jobs`: fresh heartbeat and no failed maintenance task (no Django import)."""

import json
import os
import sys
import time
from pathlib import Path

MAX_AGE_SECONDS = 180


def main() -> int:
    path = Path(os.environ.get("JOBS_STATE_DIR", "/tmp/fujiyama-jobs")) / "state.json"  # noqa: S108
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        age = time.time() - float(state["heartbeat"])
        tasks = state.get("tasks", {})
    except (OSError, ValueError, KeyError, TypeError):
        return 1
    if age > MAX_AGE_SECONDS:
        return 1
    return 0 if all(task.get("ok") for task in tasks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
