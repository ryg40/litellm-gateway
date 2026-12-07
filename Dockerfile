# Gateway image: the upstream LiteLLM image plus the hooks and routers of this repo.
# docs/image.md describes the paths, the targets and the build command.
# The final stage has no RUN step, so a multi-platform build needs no emulation.

# LiteLLM 1.112.2, index digest for linux/amd64 and linux/arm64.
# A CI system can give a mirror of the same digest.
ARG BASE_IMAGE=ghcr.io/berriai/litellm@sha256:3c608333c550304e7fbfa2bcfc0cb9d6a901bba99d9b797d0ea1e3dcb268ed6f
# python:3.13.18-slim-trixie, index digest. Used only to install pytest for the test target.
ARG PYTHON_IMAGE=docker.io/library/python@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

# Owner, mode and file times of the add-on files. This stage runs on the build
# platform, so the RUN step needs no emulation. Owner root, read-only for all.
# The file times become SOURCE_DATE_EPOCH: the layer then does not depend on
# the checkout time. rewrite-timestamp only lowers newer times.
# From LiteLLM 1.111.0 the base image runs as 65532; chown needs root. The final
# stage does not inherit this user.
FROM --platform=$BUILDPLATFORM ${BASE_IMAGE} AS addons
USER 0:0
ARG SOURCE_DATE_EPOCH=0
COPY image/hooks/ /out/image/hooks/
COPY image/routers/ /out/image/routers/
RUN --network=none chown -R 0:0 /out \
    && chmod -R a=rX /out \
    && find /out -exec touch -h -d "@${SOURCE_DATE_EPOCH}" {} +

FROM ${BASE_IMAGE} AS gateway
ARG BASE_IMAGE
ARG LITELLM_VERSION=1.112.2
ARG PORTABLE_VERSION=0
ARG REVISION=unknown
ARG CREATED=1970-01-01T00:00:00Z
ARG SOURCE_URL=
# BASE_NAME and BASE_DIGEST split BASE_IMAGE; docker-bake.hcl sets them.
ARG BASE_NAME=ghcr.io/berriai/litellm
ARG BASE_DIGEST=sha256:3c608333c550304e7fbfa2bcfc0cb9d6a901bba99d9b797d0ea1e3dcb268ed6f

# The layout under /opt/litellm-gateway mirrors the repo, so tests/conftest.py
# finds the hooks at <root>/image/hooks in the test target.
COPY --from=addons /out/ /opt/litellm-gateway/

# Python imports sitecustomize from the first PYTHONPATH entry at start.
# The hook directory is read-only, so Python cannot write bytecode there.
# The local model cost map and no telemetry: a start does not depend on the
# network or the day, also with docker run and without Compose.
# Offline mode: LiteLLM uses its bundled copies instead of the catalogs and
# checks that it fetches on its own, for example the Codex model catalog from
# GitHub (docs/image.md lists them).
ENV PYTHONPATH=/opt/litellm-gateway/image/hooks \
    PYTHONDONTWRITEBYTECODE=1 \
    LITELLM_LOCAL_MODEL_COST_MAP=True \
    LITELLM_TELEMETRY=False \
    LITELLM_TELEMETRY_DISABLED=true \
    LITELLM_OFFLINE_MODE=true

LABEL org.opencontainers.image.title="litellm-gateway" \
      org.opencontainers.image.description="LiteLLM with the hooks and routers of this repo" \
      org.opencontainers.image.source="${SOURCE_URL}" \
      org.opencontainers.image.revision="${REVISION}" \
      org.opencontainers.image.version="${LITELLM_VERSION}-p${PORTABLE_VERSION}" \
      org.opencontainers.image.created="${CREATED}" \
      org.opencontainers.image.base.name="${BASE_NAME}" \
      org.opencontainers.image.base.digest="${BASE_DIGEST}" \
      litellm.version="${LITELLM_VERSION}"

# nonroot user of the Wolfi base. Entry point and command stay from the base image.
USER 65532:65532

# Smoke step: start Python in the gateway image of the build host, with the
# hooks as at run time. The hooks stop an untested LiteLLM version, so the
# build fails here and not at run time. scripts/build.sh builds this stage
# before the targets gateway and release. It is not part of the gateway image.
FROM gateway AS smoke
RUN --network=none python -c pass

# pytest and its two dependencies that the base image lacks. The base image
# has packaging and pygments. --require-hashes pins each file.
FROM ${PYTHON_IMAGE} AS pytest
COPY <<EOF /tmp/requirements.txt
pytest==9.1.1 --hash=sha256:37a86b45efb9a47a61a36449063e8e18d0cab3161329fc099eb21783169c4f0c
pluggy==1.6.0 --hash=sha256:e920276dd6813095e9377c0bc5566d94c932c33b27a3e3945d8389c374dd4746
iniconfig==2.3.0 --hash=sha256:f631c04d2c48c52b84d0d0549c99ff3859c98df65b3101406327ecc7d53fbf12
EOF
# Package index: the public index, or a mirror (docs/ci.md). pip reads PIP_INDEX_URL.
ARG PIP_INDEX_URL=https://pypi.org/simple
# Optional CA bundle for a network with TLS inspection: the BuildKit secret pip-ca.
# Without the secret, pip uses its own CA bundle. The hashes are checked in both cases.
RUN --mount=type=secret,id=pip-ca,required=false \
    if [ -s /run/secrets/pip-ca ]; then export PIP_CERT=/run/secrets/pip-ca; fi \
    && pip install --no-cache-dir --no-deps --only-binary=:all: --require-hashes \
        --target /opt/pytest -r /tmp/requirements.txt

# Runs the repo tests with the hooks at their image paths. The build fails when a test fails.
FROM gateway AS test
COPY --from=pytest --chown=0:0 --chmod=a=rX /opt/pytest/ /opt/pytest/
COPY --chown=0:0 --chmod=a=rX tests/ /opt/litellm-gateway/tests/
COPY --chown=0:0 --chmod=a=rX config/ /opt/litellm-gateway/config/
COPY --chown=0:0 --chmod=a=rX scripts/ /opt/litellm-gateway/scripts/
# tests/test_host_separation.py reads the Compose files; tests/test_model_capability_ids.py reads the pin.
COPY --chown=0:0 --chmod=a=rX compose.yaml compose.codex.yaml compose.copilot.yaml Dockerfile /opt/litellm-gateway/
ENV PYTHONPATH=/opt/litellm-gateway/image/hooks:/opt/pytest \
    HOME=/tmp
WORKDIR /opt/litellm-gateway
RUN --network=none python -m pytest -p no:cacheprovider -q tests
