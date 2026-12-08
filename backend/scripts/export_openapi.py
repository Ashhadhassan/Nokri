"""
Write the API's OpenAPI spec to web/openapi.json (the web app's typed client is generated from it).

    python -m backend.scripts.export_openapi          # write
    python -m backend.scripts.export_openapi --check  # exit 1 if web/openapi.json is stale (CI)

No models are loaded: the spec depends only on the route and Pydantic definitions.
"""

import argparse
import json
import sys

from backend.src.api.main import create_app
from backend.src.config import PROJECT_ROOT
from backend.src.engines import EngineRegistry

OUT = PROJECT_ROOT / "web" / "openapi.json"


def build_spec() -> str:
    app = create_app(EngineRegistry(engines={}, errors={}, default="tfidf"))
    return json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--check", action="store_true", help="Fail if the committed spec is out of date")
    args = ap.parse_args()
    spec = build_spec()
    if args.check:
        current = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if current.replace("\r\n", "\n") != spec:
            print(f"{OUT} is stale: run python -m backend.scripts.export_openapi", file=sys.stderr)
            return 1
        print("openapi.json is up to date")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(spec, encoding="utf-8", newline="\n")
    print(f"Wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
