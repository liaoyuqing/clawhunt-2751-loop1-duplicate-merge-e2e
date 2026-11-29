"""`python -m backend` starts the stub on 127.0.0.1:8000 with the demo schema."""
from __future__ import annotations

import uvicorn

from backend.db import configure, create_all


def main() -> None:
    url = configure()
    create_all()
    print(f"serving on http://127.0.0.1:8000 (database: {url.split(':')[0]})")
    uvicorn.run("backend.app:app", host="127.0.0.1", port=8000, log_level="info")


if __name__ == "__main__":
    main()
