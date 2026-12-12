#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
id=qa05-$(cat /proc/sys/kernel/random/uuid)
tmp=$(mktemp -d)
trap 'docker ps -aq --filter "label=qa05=$id" | xargs -r docker rm -fv >/dev/null; docker network rm "$id" >/dev/null; rm -rf "$tmp"' EXIT
docker network create --internal "$id" >/dev/null
image=$(docker image inspect qa05-run -f '{{.Id}}')
echo "$image" "$(date -u -Iseconds)"
run() { docker run -d --label "qa05=$id" --network "$id" --network-alias "$1" --name "$id-$1" "${@:2}" >/dev/null; }
waitfor() { for i in {1..40}; do if "$@" 2>/dev/null; then return; fi; sleep 1; done; return 1; }
setup() {
  local pw
  pw=$(openssl rand -hex 24)
  run "$1" -e POSTGRES_PASSWORD="$pw" pgvector/pgvector:0.8.3-pg18-trixie
  waitfor docker exec "$id-$1" pg_isready -h 127.0.0.1 -U postgres
  run "$2" redis:8-alpine
  local dsn="postgresql+psycopg://postgres:$pw@$1/postgres"
  run "$3" -e ITOH_DATABASE_DSN="${dsn/+psycopg/}" -e ITOH_AUTH_ORIGINS=https://qa.invalid -e ITOH_TEST_DATABASE_URL="$dsn" -e ITOH_REDIS_URL="redis://$2:6379/0" -e ITOH_PRIVATE_ATTACHMENT_ROOT=/tmp/files "$image" sleep infinity
}
setup pg broker api
app=$id-api
execapp() { docker exec "$app" "$@"; }
execapp python -m app.migrate --artifact-sha "$(git rev-parse HEAD)"
execapp python -c 'import secrets,uuid,subprocess,pathlib,sys
p=secrets.token_hex(14)+"Z!9a\n"
pathlib.Path("/tmp/block").write_text("password")
ref=str(uuid.uuid4())
print("QA authorization",ref)
subprocess.run([sys.executable,"-m","app.modules.auth.bootstrap","--authorization",ref,"--email","admin@qa.invalid","--display-name","QA Admin","--blocklist","/tmp/block"],input=p+p,text=True,check=True)'
health() {
  execapp python -c 'import urllib.request
for k in ("live","ready"):
 print(k,urllib.request.urlopen("http://127.0.0.1:8000/api/v1/health/"+k,timeout=3).status)'
}
api() { docker exec -d "$app" python -m uvicorn app.main:app; waitfor health; }
workers() {
 docker exec -d "$app" celery -A app.workers.runtime worker -Q ai,sla,index -c 1 --loglevel=WARNING
 waitfor execapp celery -A app.workers.runtime inspect ping -t 2
 docker exec -d "$app" flock -n /tmp/beat.lock celery -A app.workers.runtime beat --pidfile= --schedule=/tmp/beat
 sleep 3
 execapp sh -c 'flock -n /tmp/beat.lock true; test "$?" -eq 1'
 echo 'second Beat lock denied'
}
execapp python -m pytest -q tests/test_release_migrations.py tests/test_automation_policies.py -k 'not installed_wheel' --tb=short
api
workers
health
echo "release verified $(date -u -Iseconds)"
