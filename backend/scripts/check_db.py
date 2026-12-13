from __future__ import annotations

import argparse
import re
import sys
import threading
from queue import Queue
from pathlib import Path
from urllib.parse import quote

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]
ENV_PATH = BACKEND_DIR / ".env"
PROJECT_REF = "oypyibdriilcnoikfbkz"
HOSTS = (
    ("aws-1-ap-southeast-1.pooler.supabase.com", 5432, "pooler"),
    ("aws-0-ap-southeast-1.pooler.supabase.com", 5432, "pooler"),
    ("aws-1-ap-southeast-1.pooler.supabase.com", 6543, "pooler"),
    (f"db.{PROJECT_REF}.supabase.co", 5432, "direct"),
)
PLACEHOLDERS = ("REALHOST", "HOST_FROM_POPUP", "NEWPASSWORD", "YOURPASSWORD")


def _read_env_value(path: Path) -> tuple[str | None, int]:
    if not path.exists():
        return None, 0
    values: list[str] = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        match = re.match(r"^\s*(?:export\s+)?DATABASE_URL\s*=(.*)$", line)
        if match:
            values.append(match.group(1).strip())
    return (values[-1] if values else None), len(values)


def _mask_url(raw: str) -> str:
    try:
        parsed = make_url(raw)
        rendered = parsed.render_as_string(hide_password=True)
        return re.sub(
            r"(?i)([?&](?:password|passwd|pwd|secret|token|key)=)[^&]*",
            r"\1***",
            rendered,
        )
    except Exception:
        return "<invalid DATABASE_URL; value not displayed>"


def _safe_error(exc: BaseException, secret: str | None, raw_url: str | None) -> str:
    message = str(exc).splitlines()[-1] if str(exc).splitlines() else type(exc).__name__
    for value in (secret, quote(secret, safe="") if secret else None, raw_url):
        if value:
            message = message.replace(value, "***")
    message = re.sub(r"(?i)(password|passwd|pwd)(\s*[=:]\s*)[^\s,;]+", r"\1\2***", message)
    message = re.sub(r"(?i)(://[^:/\s]+:)[^@/\s]+(@)", r"\1***\2", message)
    return message[:500]


def _validate(raw: str, line_count: int) -> tuple[URL | None, str | None]:
    if line_count != 1:
        return None, "backend/.env must contain exactly one DATABASE_URL line"
    if not raw:
        return None, "DATABASE_URL is empty or missing from backend/.env"
    if any(char in raw for char in ("[", "]", " ", "\t", "'", '"')):
        return None, "DATABASE_URL contains a forbidden bracket, whitespace, or quote"
    if "database_url=" in raw.casefold():
        return None, "DATABASE_URL value contains a duplicated DATABASE_URL= assignment"
    if any(token in raw.upper() for token in PLACEHOLDERS):
        return None, "DATABASE_URL contains a known placeholder"
    try:
        parsed = make_url(raw)
    except Exception:
        return None, "DATABASE_URL is not a valid SQLAlchemy URL"
    if parsed.drivername not in {"postgresql+psycopg2", "sqlite"}:
        return None, f"unsupported DATABASE_URL scheme: {parsed.drivername}"
    if parsed.drivername.startswith("postgresql") and not (parsed.username and parsed.password and parsed.database):
        return None, "PostgreSQL DATABASE_URL must include username, password, and database"
    if parsed.drivername == "sqlite" and not parsed.database:
        return None, "SQLite DATABASE_URL must include a database path"
    return parsed, None


def _candidate_url(parsed: URL, host: str, port: int, kind: str, password: str) -> URL:
    username = f"postgres.{PROJECT_REF}" if kind == "pooler" else "postgres"
    return parsed.set(username=username, password=password, host=host, port=port)


def _connect_once(url: URL) -> None:
    engine = create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 3} if url.drivername.startswith("postgresql") else {})
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    finally:
        engine.dispose()


def _connect(url: URL, secret: str | None, original: str | None) -> tuple[bool, str | None]:
    result: Queue[BaseException | None] = Queue(maxsize=1)

    def attempt() -> None:
        try:
            _connect_once(url)
            result.put(None)
        except Exception as exc:
            result.put(exc)

    worker = threading.Thread(target=attempt, daemon=True)
    worker.start()
    worker.join(timeout=5)
    if worker.is_alive():
        return False, "connection timed out after 5 seconds"
    error = result.get_nowait()
    return (True, None) if error is None else (False, _safe_error(error, secret, original))


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate and test the configured database URL safely.")
    parser.add_argument("--sqlite-fallback", action="store_true", help="check sqlite:///./hr_demo.db without changing .env")
    args = parser.parse_args()
    raw, count = _read_env_value(ENV_PATH)
    if args.sqlite_fallback:
        raw, count = "sqlite:///./hr_demo.db", 1
    source = "backend/.env"
    print(f"DATABASE_URL source: {source if raw is not None else 'missing'}")
    print(f"DATABASE_URL (masked): {_mask_url(raw or '')}")

    parsed, validation_error = _validate(raw or "", count)
    if validation_error:
        print(f"Validation: ERROR: {validation_error}")
        upper_raw = (raw or "").upper()
        print("Connection: NOT ATTEMPTED (correct DATABASE_URL validation errors first)")
        return 2

    if parsed.drivername == "sqlite":
        print("Validation: OK")
        print("Trying configured SQLite database...")
        success, error = _connect(parsed, None, raw)
        if success:
            print("Connection: OK")
            return 0
        print(f"  ERROR: {error}")
        return 1

    password = parsed.password
    if not password:
        print("Validation: ERROR: URL has no password component")
        print("Connection: NOT ATTEMPTED (no password prompt is permitted)")
        return 2
    safe_base = parsed.set(password=password)
    return _try_supabase_hosts(safe_base, password or "", raw)


def _try_supabase_hosts(base_url: URL, password: str, original: str | None) -> int:
    for host, port, kind in HOSTS:
        print(f"Trying {host}:{port} ({kind})...")
        candidate = _candidate_url(base_url, host, port, kind, password)
        success, error = _connect(candidate, password, original)
        if success:
            print(f"Connected host: {host}:{port}")
            print(f"Connected URL (masked): {candidate.render_as_string(hide_password=True)}")
            print("Connection: OK")
            return 0
        print(f"  ERROR: {error}")
    print("Connection: FAILED for all requested hosts")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
