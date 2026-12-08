# Stage 1: Compile Python code
FROM python:3.12-slim AS builder

WORKDIR /build

COPY site/app.py site/lab.py ./
COPY student/ ./student/

RUN python -m compileall -b -q app.py lab.py student/

# Stage 2: Runtime image
FROM python:3.12-slim

WORKDIR /app

RUN pip install --no-cache-dir \
    "Flask>=3.0,<4.0" \
    cryptography \
    "requests>=2.31" \
    "python-dotenv>=1.0" \
    "PyJWT[crypto]>=2.10,<3.0"

# Only copy compiled server files
COPY --from=builder /build/app.pyc /app/app.pyc
COPY --from=builder /build/lab.pyc /app/lab.pyc

# Copy login HTML
COPY site/*.html /app/

# Only copy compiled verifiers
COPY --from=builder /build/student/*.pyc /student/

ENV PYTHONUNBUFFERED=1
ENV STUDENT_DIR=/student
ENV VERIFIER_SUFFIX=.pyc

EXPOSE 8080

CMD ["python3", "app.pyc"]