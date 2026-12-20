"""Exercise the Bedrock SDK contract and compare two local vector stores."""
import io
import json
import os
from urllib.request import Request, build_opener, ProxyHandler

import boto3
from botocore.response import StreamingBody
from botocore.stub import Stubber
import numpy as np
import psycopg
from workflow import BOOK, CASES, route, search, seed, vector

DIM = 256
MODEL = "amazon.titan-embed-text-v2:0"
NAMESPACE = "incident-parity"


def embed(client, text):
    payload = json.dumps(dict(inputText=text, dimensions=DIM, normalize=True))
    response = client.invoke_model(modelId=MODEL, body=payload, contentType="application/json",
                                   accept="application/json")
    v = np.asarray(json.load(response["body"])["embedding"],dtype=float)
    if v.shape != (DIM,) or not np.isfinite(v).all():
        raise ValueError("invalid embedding")
    return v.tolist()


def fixture(stub, text):
    # Intentionally feed identical lexical geometry to both indexes.
    raw = vector(text)
    padded = np.pad(raw, (0,DIM-len(raw)))
    body = json.dumps({"embedding":padded.tolist()}).encode()
    stub.add_response("invoke_model",
        {"body":StreamingBody(io.BytesIO(body),len(body)), "contentType":"application/json"},
        {"modelId":MODEL,"accept":"application/json","contentType":"application/json",
         "body":json.dumps({"inputText":text,"dimensions":256,"normalize":True})})


def post(path, payload):
    port = int(os.environ["PINECONE_LOCAL_PORT"])
    req = Request(f"http://127.0.0.1:{port}/{path}", data=json.dumps(payload).encode(),
                  headers={"Api-Key":"local","Content-Type":"application/json"})
    with build_opener(ProxyHandler({})).open(req,timeout=5) as response:
        return json.load(response)


def main():
    client = boto3.client("bedrock-runtime",region_name="us-east-1",
        endpoint_url="http://127.0.0.1:1",aws_access_key_id="local",aws_secret_access_key="local")
    with Stubber(client) as stub, psycopg.connect(host="127.0.0.1",user="postgres",
            port=int(os.environ["PG_LOCAL_PORT"]),dbname="postgres") as db:
        seed(db)
        def local_embedding(text):
            fixture(stub,text)
            return embed(client,text)

        rows = [{"id":key,"values":local_embedding(text)} for key,(text,_) in BOOK.items()]
        result = post("vectors/upsert",dict(namespace=NAMESPACE,vectors=rows))
        assert result["upsertedCount"] == len(rows)
        for issue,expected in CASES:
            pg = search(db,issue)
            v = local_embedding(issue)
            hits = post("query",dict(namespace=NAMESPACE,vector=v,topK=2))["matches"] if any(v) else []
            pine = [(h["id"],BOOK[h["id"]][1],h["score"]) for h in hits]
            assert route({"matches":pg}) == route({"matches":pine}) == ("suggest" if expected else "review")
            np.testing.assert_allclose([r[2] for r in pg],[r[2] for r in pine],atol=1e-5)
            if expected:
                assert pg[0][0]==pine[0][0]==expected
            print(json.dumps(dict(issue=issue,decision=route({"matches":pg}),match=expected,
                                  pg_scores=[r[2] for r in pg],pinecone_scores=[r[2] for r in pine])))
        stub.assert_no_pending_responses()


if __name__=="__main__":
    main()
