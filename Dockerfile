FROM mcr.microsoft.com/playwright/python:v1.50.0-noble
WORKDIR /opt/control-lab
COPY pyproject.toml README.md ./
COPY app ./app
COPY config ./config
RUN pip install --no-cache-dir .
ENV CONTROL_LAB_CONFIG=/opt/control-lab/config/sites.json
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
