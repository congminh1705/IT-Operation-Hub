#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
id=qa05-$(cat /proc/sys/kernel/random/uuid)
tmp=$(mktemp -d)
trap 'docker ps -aq --filter "label=qa05=$id" | xargs -r docker rm -fv >/dev/null; docker network rm "$id" >/dev/null; rm -rf "$tmp"' EXIT
docker network create --internal "$id" >/dev/null
image=$(docker image inspect qa05-run -f '{{.Id}}')
source_sha=$(docker image inspect "$image" -f '{{index .Config.Labels "qa05.source"}}')
test "$source_sha" = "$(git rev-parse HEAD)" || { echo "Rebuild with qa05-build.sh"; exit 1; }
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
if [[ ${1:-} == restore ]]; then
  probe() { docker exec -i "$app" python - "$1" <qa05-probe.py; }
  docker exec -e ITOH_TEST_REDIS_URL=redis://broker:6379/1 "$app" python -m pytest -q tests/test_notifications.py tests/test_notification_delivery.py tests/test_ticket_intake.py --tb=short
  probe seed
  point=$(date +%s%3N)
  docker exec "$id-pg" pg_dump -U postgres -Fc postgres >"$tmp/db"
  execapp tar cf - -C /tmp files state manifest >"$tmp/objects"
  (cd "$tmp"; sha256sum db objects >checks; cat checks)
  docker rm -fv "$app" "$id-pg" "$id-broker" >/dev/null
  incident=$(date +%s%3N)
  echo "source removed, declaring loss"
  declared=$(date +%s%3N)
  setup recovery fresh restored
  app=$id-restored
  probe guard
  test "$(docker exec "$id-fresh" redis-cli dbsize)" = 0
  (cd "$tmp"; sha256sum -c checks)
  docker exec -i "$id-recovery" pg_restore -U postgres -d postgres -1 --exit-on-error <"$tmp/db"
  docker exec -i "$app" tar xf - -C /tmp <"$tmp/objects"
  api
  probe verify
  workers
  drained() {
    local pending
    pending=$(docker exec "$id-recovery" psql -U postgres -Atc 'select count(*) from outbox_delivery where delivered_at is null')
    echo "pending deliveries=$pending"
    test "$pending" = 0
  }
  waitfor drained
  health
  probe final
  end=$(date +%s%3N)
  echo "UTC ms point=$point incident=$incident declared=$declared validated=$end RPO=$((incident-point)) RTO=$((end-declared))"
  exit 0
fi
execapp python -m pytest -q tests/test_release_migrations.py tests/test_automation_policies.py -k 'not installed_wheel' --tb=short
api
workers
health
echo "release verified $(date -u -Iseconds)"
