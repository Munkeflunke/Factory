FROM python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS binary
COPY install.py /install.py
RUN python /install.py
# Newer models run every command through codex-code-mode-host, which must sit beside codex.
RUN tar -xzf /codex.tgz && mkdir /cli && cp package/vendor/*/bin/codex package/vendor/*/bin/codex-code-mode-host \
    package/vendor/*/codex-path/rg /cli/ && chmod 755 /cli/* && /cli/codex --version

FROM python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
# The containers have no network, so the browser must be part of the image.
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && pip install --no-cache-dir playwright==1.66.0 \
    && playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/*
COPY --from=binary /cli/ /usr/local/bin/
COPY bridge.py trace_files.py browser_check.py /
ENV HOME=/home/agent CODEX_HOME=/home/agent/codex-home PYTHONDONTWRITEBYTECODE=1
USER 65534:65534
WORKDIR /workspace
ENTRYPOINT ["python", "-I", "/bridge.py"]
