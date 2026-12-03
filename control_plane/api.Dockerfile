# syntax=docker/dockerfile:1
# The API's runtime: Python, git for the memory reads, and the locked control-pane dependencies. The code itself is not here:
# harness/ is mounted read-only and found through PYTHONPATH, so it is always the release the project stands on.
FROM python:3.12-slim-bookworm

# The API only reads history (git log, merge-base, rev-parse); nothing here commits, so no gitleaks and no identity.
RUN apt-get update \
    && apt-get install --no-install-recommends --yes git \
    && rm -rf /var/lib/apt/lists/*

# Inside pyproject.toml's required-version (>=0.13.3,<0.14); move it whenever .github/workflows/release.yml's uv moves.
COPY --from=ghcr.io/astral-sh/uv:0.13.8 /uv /usr/local/bin/uv

ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
RUN --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-default-groups --group control-pane
ENV PATH=/opt/venv/bin:$PATH
