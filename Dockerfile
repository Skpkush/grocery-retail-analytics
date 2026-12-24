FROM python:3.11-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
# Download the source data and build the warehouse into the image. Like the live app, this keeps the
# committed reports, so the promotion results are complete even when that 20.9M-row file is skipped.
# Pass --build-arg SKIP=promotions on machines with less than ~8 GB of RAM.
ARG SKIP=""
RUN RETAIL_SKIP_TABLES="$SKIP" python -c "import logging; logging.basicConfig(level='INFO'); from retail import pipeline; pipeline.build_warehouse()"

RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

EXPOSE 8501
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501"]
