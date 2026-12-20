#!/bin/sh
# Run from repository root. Never target the operator's normal kubeconfig.
set -eu
dir=examples/incident_graph
export KUBECONFIG="$PWD/$dir/.kubeconfig"
cluster=agentlab-v2
if ! kind get clusters | grep -Fxq "$cluster"; then
  kind create cluster --name "$cluster" --kubeconfig "$KUBECONFIG" --wait 120s
fi
test "$(kubectl config current-context)" = "kind-$cluster"
k() { kubectl -n incident-demo "$@"; }
docker build --provenance=false -t agentlab-api:v2 apps/api
docker build --provenance=false -t incident-graph:v2 -f "$dir/Dockerfile" .
for image in agentlab-api:v2 incident-graph:v2; do
  kind load docker-image "$image" --name "$cluster"
done
kubectl get namespace incident-demo >/dev/null 2>&1 || kubectl create namespace incident-demo
if ! k get secret demo-db >/dev/null 2>&1; then
  openssl rand -hex 20 | tr -d '\n' | k create secret generic demo-db --from-file=password=/dev/stdin
fi
k apply -f "$dir/services.yaml"
k rollout status deploy/vector-db --timeout=180s
k rollout restart deploy/collector
k rollout status deploy/collector --timeout=120s
job=$(k create -f "$dir/job.yaml" -o name)
echo "$job"
if ! k wait --for=condition=complete "$job" --timeout=130s; then
  k logs "$job" || k describe "$job"
  exit 1
fi
k logs "$job"
