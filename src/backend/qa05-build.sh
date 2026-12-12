set -euo pipefail
cd "$(dirname "$0")"
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
git archive HEAD app migrations tests alembic.ini pyproject.toml uv.lock | tar -x -C "$stage"
docker build --label "qa05.source=$(git rev-parse HEAD)" -t qa05-run -f - "$stage" <<'EOF'
FROM itoh-wf05-smoke-worker:latest
USER root
WORKDIR /qa
ENV PATH="/qa/.venv/bin:$PATH"
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project
COPY . .
ENV PYTHONPATH=/qa:/qa/tests
USER 10001
EOF
