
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

# Copy compiled Python files
COPY --from=builder /build/app.pyc ./app.pyc
COPY --from=builder /build/lab.pyc ./lab.pyc
COPY --from=builder /build/student/ ./student/

# Configure server
ENV PYTHONUNBUFFERED=1
ENV PORT=8080

EXPOSE 8080

# Start Flask server
CMD ["python3", "app.pyc"]
