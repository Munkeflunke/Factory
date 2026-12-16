FROM python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS binary
COPY install.py /install.py
RUN python /install.py
RUN tar -tzf /codex.tgz && tar -xzf /codex.tgz && cp "$(find package -type f -name codex -print -quit)" /codex && chmod 755 /codex && /codex --version

FROM python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
# The containers have no network, so the browser must be part of the image.
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && pip install --no-cache-dir playwright==1.66.0 \
    && playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/*
COPY --from=binary /codex /usr/local/bin/codex
COPY bridge.py trace_files.py browser_check.py /
ENV HOME=/home/agent CODEX_HOME=/home/agent/codex-home PYTHONDONTWRITEBYTECODE=1
USER 65534:65534
WORKDIR /workspace
ENTRYPOINT ["python", "-I", "/bridge.py"]
