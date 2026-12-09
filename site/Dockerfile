# Stage 1: Compile Python code
FROM python:3.12-slim AS builder

WORKDIR /build

COPY site/app.py site/lab.py site/portal_data.py site/stage_material.py ./
COPY student/ ./student/

RUN python -m compileall -b -q app.py lab.py portal_data.py stage_material.py student/

# Stage 2: Runtime image
FROM python:3.12-slim

WORKDIR /app

RUN pip install --no-cache-dir \
    "Flask>=3.0,<4.0" \
    cryptography \
    "requests>=2.31" \
    "python-dotenv>=1.0" \
    "PyJWT[crypto]>=2.10,<3.0" \
    "waitress>=3.0,<4.0"

# Only copy compiled server files
COPY --from=builder /build/app.pyc /app/app.pyc
COPY --from=builder /build/lab.pyc /app/lab.pyc
COPY --from=builder /build/portal_data.pyc /app/portal_data.pyc
COPY --from=builder /build/stage_material.pyc /app/stage_material.pyc

# Copy templates and static assets
COPY site/*.html /app/
COPY site/static /app/static

# Only copy compiled verifiers
COPY --from=builder /build/student/*.pyc /student/

ENV PYTHONUNBUFFERED=1
ENV STUDENT_DIR=/student
ENV VERIFIER_SUFFIX=.pyc
ENV HOST=0.0.0.0
ENV PORT=8080

EXPOSE 8080

# Waitress is a small production WSGI server and is plenty for a classroom.
CMD ["waitress-serve", "--host=0.0.0.0", "--port=8080", "--threads=4", "app:app"]
