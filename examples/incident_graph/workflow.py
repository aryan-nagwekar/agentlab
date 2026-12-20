"""Trace retrieval and triage as a LangGraph workflow in AgentLab."""
import json
import os
import re
from typing import TypedDict
from urllib.request import urlopen
import numpy as np
import psycopg
from pgvector.psycopg import register_vector
from agentlab import AgentLabClient, trace_agent
from langchain_core.tools import tool
from langgraph.graph import END, START, StateGraph

BOOK = {
    "pool": ("database connection pool timeout exhausted", "Inspect open sessions and pool limits."),
    "queue": ("queue backlog worker lag pending", "Check consumer throughput and retry rates."),
    "cert": ("certificate expired tls handshake", "Check certificate dates and the trust chain."),
}
VOCAB = sorted({term for text,_ in BOOK.values() for term in text.split()})


def vector(text):
    words = set(re.findall("[a-z]+",text.lower()))
    return np.array([float(term in words) for term in VOCAB],dtype=np.float32)


def seed(db):
    db.execute("CREATE EXTENSION IF NOT EXISTS vector")
    register_vector(db)
    db.execute(f"""CREATE TABLE IF NOT EXISTS demo_incidents
                   (id text PRIMARY KEY, advice text, embedding vector({len(VOCAB)}))""")
    for key,(text,advice) in BOOK.items():
        db.execute("""INSERT INTO demo_incidents VALUES (%s,%s,%s)
                      ON CONFLICT(id) DO UPDATE SET advice=excluded.advice,
                      embedding=excluded.embedding""",(key,advice,vector(text)))


class State(TypedDict, total=False):
    issue: str
    matches: list
    decision: str
    advice: str


def route(state):
    hits = state["matches"]
    if not hits or hits[0][2] < .7:
        return "review"
    if len(hits)>1 and hits[0][2]-hits[1][2] < .15:
        return "review"
    return "suggest"


def search(db,issue):
    v = vector(issue)
    if not v.any():
        return []
    return db.execute("""SELECT id, advice, 1-(embedding <=> %s) AS similarity
                         FROM demo_incidents ORDER BY similarity DESC,id LIMIT 2""",
                      (v,)).fetchall()

def graph(db):
    @tool
    def lookup(issue: str) -> list:
        """Find the two nearest incidents by cosine distance."""
        return search(db,issue)

    @trace_agent(name="Retrieve")
    def retrieve(state: State):
        return {"matches": lookup.invoke({"issue":state["issue"]})}

    @trace_agent(name="Suggest")
    def suggest(state: State):
        return {"decision":"suggest","advice":state["matches"][0][1]}

    @trace_agent(name="Review")
    def review(state: State):
        return {"decision":"review","advice":"Escalate for human triage."}

    flow = StateGraph(State)
    for name,node in [("retrieve",retrieve),("suggest",suggest),("review",review)]:
        flow.add_node(name,node)
    flow.add_edge(START,"retrieve")
    flow.add_conditional_edges("retrieve",route,["suggest","review"])
    for node in ("suggest","review"):
        flow.add_edge(node,END)
    return flow.compile()


CASES = [("database pool timeout","pool"),("worker queue backlog","queue"),
             ("TLS certificate expired","cert"),("printer offline",None),
             ("pool",None),("database connection pool timeout queue backlog worker lag",None)]


def main():
    endpoint = os.environ["AGENTLAB_ENDPOINT"]
    client = AgentLabClient(project_id="incident-demo",endpoint=endpoint)
    try:
        with psycopg.connect(os.environ["DATABASE_URL"],autocommit=True) as db:
            seed(db)
            flow = graph(db)
            for issue,key in CASES:
                with client.run(name=issue) as run:
                    result = flow.invoke({"issue":issue})
                    assert result["decision"] == ("suggest" if key else "review")
                    if key:
                        assert result["advice"] == BOOK[key][1]
                assert client.flush(timeout=10)
                with urlopen(f"{endpoint}/api/runs/{run.run_id}/events",timeout=10) as response:
                    events = json.load(response)
                completed = [e["source_agent_id"] for e in events if e["event_type"]=="agent.completed"]
                assert sorted(completed)==sorted(["retrieve",result["decision"]]), completed
                print(json.dumps(dict(issue=issue,decision=result["decision"],nodes=completed,
                                      run=run.run_id,events=len(events))))
    finally:
        client.close()


if __name__ == "__main__":
    main()
