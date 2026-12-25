"""离线导出标准 OpenAPI 3.1 规范文件 openapi.json。"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.main import app  # noqa: E402


def main() -> None:
    schema = app.openapi()
    targets = [
        ROOT / "openapi.json",
        ROOT.parent / "contracts" / "openapi.json",
    ]
    for path in targets:
        path.write_text(json.dumps(schema, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"已导出 OpenAPI 规范: {path}")


if __name__ == "__main__":
    main()
