# syntax=docker/dockerfile:1.7
FROM ghcr.io/astral-sh/uv:0.12.17@sha256:10787c682e4184e4f290de1171fd4703dc63de99221f10fe1c99002ce7fa9acc AS uv

FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b AS project
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /opt/bess/packages/bess-core
COPY --from=uv /uv /usr/local/bin/uv
COPY packages/bess-core/pyproject.toml packages/bess-core/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --group server --no-install-project
COPY packages/bess-core/src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --group server --no-editable

FROM project AS battery-project
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --group server --group battery --no-editable

FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b AS runtime-base
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1
WORKDIR /opt/bess
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libx11-6 libexpat1 \
    && rm -rf /var/lib/apt/lists/*

FROM runtime-base AS server-base
RUN apt-get update \
    && apt-get install -y --no-install-recommends poppler-utils tesseract-ocr tesseract-ocr-eng tesseract-ocr-spa \
    && rm -rf /var/lib/apt/lists/*

FROM runtime-base AS runtime
COPY fixtures ./fixtures
COPY SYSTEM_DESIGN.md ./
COPY docs ./docs
COPY simulation/simscape ./simulation/simscape
USER 65534:65534

FROM server-base AS server
COPY --from=runtime /opt/bess /opt/bess
USER 65534:65534
COPY --from=project /opt/venv /opt/venv

FROM runtime AS pybamm
USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends ngspice libngspice0 \
    && rm -rf /var/lib/apt/lists/*
USER 65534:65534
COPY --from=battery-project /opt/venv /opt/venv
COPY packages/bess-core/pyproject.toml packages/bess-core/uv.lock ./packages/bess-core/
COPY packages/bess-core/src/bess_core/pybamm_worker.py ./packages/bess-core/src/bess_core/

FROM opencfd/openfoam-default@sha256:33fb575aa9980d2bc42fd58c75ae698c489293ba30c991380fe3f899c622f319 AS foam
RUN rm /etc/apt/sources.list.d/openfoam.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends python3 libgl1 ngspice libngspice0 \
    && rm -rf /var/lib/apt/lists/*
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /opt/bess/packages/bess-core
COPY --from=uv /uv /usr/local/bin/uv
COPY packages/bess-core/pyproject.toml packages/bess-core/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --python /usr/bin/python3 --locked --no-dev --group server --group numerical --no-install-project
COPY packages/bess-core/src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --python /usr/bin/python3 --locked --no-dev --group server --group numerical --no-editable

FROM foam AS openfoam
WORKDIR /opt/bess
COPY fixtures ./fixtures
COPY simulation/openfoam/run.py ./simulation/openfoam/run.py
COPY simulation/openfoam/verify_module_heat.py ./simulation/openfoam/verify_module_heat.py
USER 65534:65534
ENTRYPOINT []
