# syntax=docker/dockerfile:1.7
ARG ALPINE_VERSION=3.25

FROM alpine:${ALPINE_VERSION} AS builder
WORKDIR /build

ARG PHOTOPEA_REPO=https://gitflic.ru/project/photopea-v2/photopea-v-2.git
ARG PHOTOPEA_REF=

RUN apk add --no-cache git python3 ca-certificates
RUN if [ -n "$PHOTOPEA_REF" ]; then \
      git clone --depth=1 --branch "$PHOTOPEA_REF" "$PHOTOPEA_REPO" photopea; \
    else \
      git clone --depth=1 "$PHOTOPEA_REPO" photopea; \
    fi

COPY filter_fonts.py /build/photopea/filter_fonts.py
COPY build-info.json /build/build-info.json
WORKDIR /build/photopea

# Prepare upstream web assets, then apply the font allow/exclude policy.
RUN python3 Updater.py --fonts \
    && python3 filter_fonts.py --apply --yes \
    && cp /build/build-info.json ./www.photopea.com/build-info.json \
    && git rev-parse HEAD > ./www.photopea.com/photopea-upstream-commit.txt

FROM alpine:${ALPINE_VERSION} AS runtime
WORKDIR /srv/photopea
RUN apk add --no-cache python3
COPY --from=builder /build/photopea/www.photopea.com ./www.photopea.com

ARG IMAGE_VERSION=dev
ARG VCS_REF=unknown
LABEL org.opencontainers.image.title="Photopea" \
      org.opencontainers.image.description="Self-hosted Photopea web assets with filtered fonts" \
      org.opencontainers.image.version="$IMAGE_VERSION" \
      org.opencontainers.image.revision="$VCS_REF"

ENV PORT=8887
EXPOSE 8887
ENTRYPOINT ["python3", "-m", "http.server", "--bind", "0.0.0.0", "--directory", "www.photopea.com", "8887"]
