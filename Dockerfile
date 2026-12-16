# syntax=docker/dockerfile:1.7
ARG ALPINE_VERSION=3.25
# Runtime base: unprivileged nginx (runs as uid 101, no root needed).
# Pin by digest for full reproducibility, e.g. nginxinc/nginx-unprivileged:alpine@sha256:...
ARG NGINX_IMAGE=nginxinc/nginx-unprivileged:alpine

# Static web assets are architecture-independent, so build them once on the
# native build platform instead of emulating this stage for every target arch.
FROM --platform=$BUILDPLATFORM alpine:${ALPINE_VERSION} AS builder
WORKDIR /build

ARG PHOTOPEA_REPO=https://gitflic.ru/project/photopea-v2/photopea-v-2.git
# Branch, tag, or full commit SHA. Pin a SHA for reproducible builds;
# empty clones the upstream default branch HEAD.
ARG PHOTOPEA_REF=

RUN --mount=type=cache,target=/var/cache/apk,sharing=locked \
    apk add git python3 ca-certificates

RUN if [ -z "$PHOTOPEA_REF" ]; then \
      git clone --depth=1 --no-tags "$PHOTOPEA_REPO" photopea; \
    elif git clone --depth=1 --no-tags --branch "$PHOTOPEA_REF" "$PHOTOPEA_REPO" photopea 2>/dev/null; then \
      :; \
    else \
      git init photopea && cd photopea \
      && git remote add origin "$PHOTOPEA_REPO" \
      && git fetch --depth=1 --no-tags origin "$PHOTOPEA_REF" \
      && git checkout --detach FETCH_HEAD; \
    fi

COPY filter_fonts.py /build/photopea/filter_fonts.py
COPY build-info.json /build/build-info.json
WORKDIR /build/photopea

# Prepare upstream web assets, then apply the font allow/exclude policy.
# --no-backup: the .bak index copies must not ship in the image.
RUN python3 Updater.py --fonts \
    && python3 filter_fonts.py --apply --yes --no-backup \
    && cp /build/build-info.json ./www.photopea.com/build-info.json \
    && git rev-parse HEAD > ./www.photopea.com/photopea-upstream-commit.txt

# No RUN steps in this stage: buildx only pulls the per-arch base image and
# copies layers, so multi-arch builds need no QEMU emulation at all.
FROM ${NGINX_IMAGE} AS runtime

ARG IMAGE_VERSION=dev
ARG VCS_REF=unknown
LABEL org.opencontainers.image.title="Photopea" \
      org.opencontainers.image.description="Self-hosted Photopea web assets with filtered fonts" \
      org.opencontainers.image.version="$IMAGE_VERSION" \
      org.opencontainers.image.revision="$VCS_REF"

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /build/photopea/www.photopea.com /srv/photopea

EXPOSE 8887
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1:8887/ || exit 1
