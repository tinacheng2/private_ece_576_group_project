FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN pip install --no-cache-dir flask==3.0.3
WORKDIR /app
COPY . .
CMD ["python", "app.py"]
