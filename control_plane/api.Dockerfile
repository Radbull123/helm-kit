# The API's runtime: Python, git, gitleaks and the locked control-pane packages; its code is the mounted harness/ release.
FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install --no-install-recommends --yes git && rm -rf /var/lib/apt/lists/*
# The memory's pre-commit hook refuses every commit without gitleaks; /usr/bin is on harness owner's fixed PATH.
COPY --from=ghcr.io/gitleaks/gitleaks:v8.30.1 /usr/bin/gitleaks /usr/bin/gitleaks
# The uv release.yml and checks.yml pin, inside pyproject.toml's required-version; whoever moves one moves the others.
COPY --from=ghcr.io/astral-sh/uv:0.13.8 /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
RUN --mount=type=bind,source=uv.lock,target=uv.lock --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-default-groups --group control-pane
ENV PATH=/opt/venv/bin:$PATH
