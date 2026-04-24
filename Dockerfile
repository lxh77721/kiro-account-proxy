FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/home/app \
    KIRO_PROXY_HOME=/home/app/.kiro-proxy \
    KIRO_PROXY_TOKEN_DIR=/home/app/.kiro-proxy/tokens

WORKDIR /app

RUN adduser --disabled-password --gecos "" --home /home/app app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p /home/app/.kiro-proxy/tokens /home/app/.aws/sso/cache
RUN chown -R app:app /app /home/app

USER app

EXPOSE 8080

CMD ["python", "run.py", "--no-ui", "8080"]
