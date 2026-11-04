# Compile server and verifier code
FROM python:3.12-slim AS builder

WORKDIR /build

COPY site/app.py site/lab.py ./
COPY student/ ./student/

RUN python -m compileall -b -q \
    app.py lab.py student/

# Student runtime image
FROM python:3.12-slim

WORKDIR /app

RUN pip install --no-cache-dir "Flask>=3.0,<4.0"