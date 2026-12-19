FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt requirements-embed.txt get_embedder.py ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-embed.txt
RUN python get_embedder.py
COPY . .
RUN python -c "import retrieval; print(retrieval.kind())"
ENV PYTHONUTF8=1 AYLA_DB=/tmp/ayla.sqlite3
CMD ["python", "run.py"]
