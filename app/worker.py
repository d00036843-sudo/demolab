"""Отдельный процесс разбора: падение на битой демке не роняет сервер."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .parser import DemoError, analyze


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: python -m app.worker <demo> <out.json>", file=sys.stderr)
        return 2
    demo = Path(sys.argv[1])
    out = Path(sys.argv[2])
    try:
        report = analyze(demo)
    except DemoError as exc:
        print(f"DEMO_ERROR:{exc}", file=sys.stderr)
        return 3
    except Exception as exc:  # noqa: BLE001
        print(f"DEMO_ERROR:внутренняя ошибка разбора: {exc}", file=sys.stderr)
        return 4
    out.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
