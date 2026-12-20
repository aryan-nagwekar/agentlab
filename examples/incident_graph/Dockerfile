FROM python:3.12-slim
WORKDIR /demo
COPY examples/incident_graph/requirements.txt .
COPY packages/sdk-python ./sdk
RUN pip install --no-cache-dir ./sdk -r requirements.txt
COPY examples/incident_graph/*.py ./
USER 10001
RUN python -m unittest -v
CMD ["python","-u","workflow.py"]
