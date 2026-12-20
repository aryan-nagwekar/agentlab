# Incident triage in AgentLab

A LangGraph workflow uses a LangChain Core tool to retrieve two nearest operational runbooks from PostgreSQL with pgvector. An AgentLab SDK decorator records each graph node. Every run reads the collector’s event stream back and checks which two nodes actually completed.

~~~text
Issue → Retrieve → Suggest an existing runbook
                 ↘ Route to human review
~~~

For this local demo the embeddings are binary word-presence vectors built from a fixed synthetic vocabulary. SQL ranks by cosine similarity. The workflow sends unknown terms, similarity below 0.70 or a margin below 0.15 to review. These illustrative cutoffs have no production calibration. A suggestion returns the stored advice. Review returns a routing decision only. No automated remediation, paid LLM or human queue is connected.

## Recorded Kubernetes run

| Input | Result |
|---|---|
| database pool timeout | Pool runbook |
| worker queue backlog | Queue runbook |
| TLS certificate expired | Certificate runbook |
| printer offline | Review, no known terms |
| pool | Review, weak match |
| Mixed database and queue symptoms | Review, ambiguous match |

The Kubernetes Job passed all six scripted cases and checked 36 API events. The collector recorded six events per run, including two agent completions. [Recorded run IDs and decisions](results.jsonl). These are integration fixtures, so the pass count does not estimate real-world accuracy.

## Reproduce

From the repository root, with Docker, kind, kubectl and OpenSSL installed, run

~~~sh
sh examples/incident_graph/run.sh
export KUBECONFIG="$PWD/examples/incident_graph/.kubeconfig"
kubectl -n incident-demo get deploy,svc,jobs
kubectl -n incident-demo port-forward svc/collector 8000:8000
~~~

Open the local collector's /docs page and inspect GET /api/runs/{run_id}/events using an ID from your own Job. Stop the port forward with Ctrl+C.

The script builds the collector and workflow images, runs three unit tests during the workflow build, and deploys a single-node kind cluster with two Deployments, two internal Services and a batch Job. It uses an isolated kubeconfig and generates a database password. Repeat runs launch new Jobs. Use a dedicated cluster named agentlab-v2.

This is a disposable local deployment. The collector uses local development authentication, PostgreSQL uses the demo administrator role, storage is ephemeral and the frontend is outside this deployment. Do not expose these services publicly. To release resources and discard the demo database, run

~~~sh
kind delete cluster --name agentlab-v2 --kubeconfig "$PWD/examples/incident_graph/.kubeconfig"
~~~

## Local Bedrock contract and Pinecone comparison

[Comparison script](local_parity/compare.py) · [Six recorded cases](local_parity/results.jsonl)

I tested the Bedrock Runtime invoke_model request and response handling with boto3 and botocore Stubber. The stub receives three runbook and six incident requests and returns deterministic word-presence vectors padded to 256 dimensions. A loopback endpoint and dummy credentials keep this test offline. This does not establish Titan embedding quality or validate AWS account permissions.

A local Pinecone index emulator and PostgreSQL with pgvector ran in separate disposable containers. For five nonzero queries, the two highest cosine scores agreed within 0.00001. The unknown query produced a zero vector and bypassed retrieval on both paths. All six routing decisions matched. This exercises local retrieval and the existing routing function independently of the collector. It does not measure hosted performance.

From the repository root with Docker running, use Python 3.12 and the following commands.

~~~sh
python3.12 -m venv .venv
.venv/bin/pip install -r examples/incident_graph/requirements.txt ./packages/sdk-python boto3==1.42.30
.venv/bin/python -m unittest discover examples/incident_graph
sh examples/incident_graph/local_parity/run.sh
~~~

The script uses random loopback ports and cleans up its own containers on exit. The pinned Pinecone image uses linux/amd64, so Apple Silicon requires Docker's x86 emulation. No cloud keys are required.
