"""python -m itp_engine            — режим для программы: JSON-строки через stdin/stdout
python -m itp_engine --http 8765  — режим разработки: интерфейс desktop/ui в браузере"""
from __future__ import annotations

import json
import sys

from .core import Engine


def stdio() -> None:
    engine = Engine()
    out = sys.stdout
    for raw in sys.stdin.buffer:
        line = raw.decode("utf-8").strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as exc:
            resp = {"id": None, "ok": False, "kind": "protocol", "error": f"не JSON: {exc}"}
        else:
            resp = engine.handle(req)
        out.write(json.dumps(resp, ensure_ascii=True) + "\n")
        out.flush()


def main() -> None:
    if len(sys.argv) >= 3 and sys.argv[1] == "--http":
        from .devserver import serve
        serve(int(sys.argv[2]))
    else:
        stdio()


if __name__ == "__main__":
    main()
