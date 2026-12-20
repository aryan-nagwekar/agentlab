#!/bin/sh
set -eu
pg=
index=
cleanup() {
  if [ -n "$pg" ]; then docker stop -t 2 "$pg" >/dev/null || true; fi
  if [ -n "$index" ]; then docker stop -t 2 "$index" >/dev/null || true; fi
}
trap cleanup EXIT
export PGPASSWORD="$(openssl rand -hex 16)"
pg=$(docker run --rm -d -p 127.0.0.1::5432 -e POSTGRES_PASSWORD="$PGPASSWORD" pgvector/pgvector:pg16)
index=$(docker run --platform linux/amd64 --rm -d -p 127.0.0.1::5081 -e INDEX_TYPE=serverless \
  -e DIMENSION=256 -e METRIC=cosine -e PORT=5081 ghcr.io/pinecone-io/pinecone-index@sha256:d60708292452e1e1d0740da86f653706a73b3682f302e1f0c18908f59e7ec7e0)
export PG_LOCAL_PORT=$(docker port "$pg" 5432/tcp | cut -d: -f2)
export PINECONE_LOCAL_PORT=$(docker port "$index" 5081/tcp | cut -d: -f2)
for attempt in $(seq 1 45); do
  if docker exec "$pg" pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1 &&
     curl --noproxy '*' -fsS -H 'Api-Key: local' -H 'Content-Type: application/json' -d '{}' \
       "http://127.0.0.1:$PINECONE_LOCAL_PORT/describe_index_stats" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done
PYTHONPATH=examples/incident_graph .venv/bin/python examples/incident_graph/local_parity/compare.py
