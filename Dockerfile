FROM python:3.13-slim
RUN groupadd -g 10001 bridge && useradd -u 10001 -g bridge --no-create-home bridge \
    && mkdir -p /state /app && chown bridge:bridge /state
WORKDIR /app
COPY sync.py /app/sync.py
ENV SYNC_STATE=/state PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
ENTRYPOINT ["python3", "/app/sync.py"]
CMD ["run"]
