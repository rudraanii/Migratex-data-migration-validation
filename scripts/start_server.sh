#!/usr/bin/env sh
set -eu

attempt=1
max_attempts="${MIGRATEX_MIGRATE_MAX_ATTEMPTS:-5}"
retry_delay="${MIGRATEX_MIGRATE_RETRY_DELAY:-2}"

until alembic upgrade head; do
  if [ "$attempt" -ge "$max_attempts" ]; then
    echo "alembic upgrade head failed after ${attempt} attempts" >&2
    exit 1
  fi
  echo "alembic upgrade head failed (attempt ${attempt}/${max_attempts}); retrying in ${retry_delay}s..." >&2
  attempt=$((attempt + 1))
  sleep "$retry_delay"
done

exec uvicorn src.api.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
