# syntax=docker/dockerfile:1.7
ARG ALPINE_VERSION=3.25
# 运行时基础镜像：仅用于运行 serve.py（标准库 http.server），无需任何 Web 服务器配置。可固定到 digest。
ARG PYTHON_IMAGE=python:3-alpine

# ---------------------------------------------------------------------------
# 阶段 1 site：拉取上游脚本 → 从 photopea.com 下载站点文件（不含字体）→ 决定要保留哪些字体
# 静态资源与 CPU 架构无关，三个构建阶段都只在构建机原生架构上跑一次，无需 QEMU。
# ---------------------------------------------------------------------------
FROM --platform=$BUILDPLATFORM alpine:${ALPINE_VERSION} AS site
WORKDIR /build

ARG PHOTOPEA_REPO=https://gitflic.ru/project/photopea-v2/photopea-v-2.git
# 分支、标签或完整 commit SHA；留空则克隆上游默认分支。
ARG PHOTOPEA_REF=
# 期望的上游脚本仓库提交。由 CI 传入：它出现在下面的 RUN 里，值变化就让缓存失效；
# 克隆结果与它不一致（构建期间上游又提交了）则直接失败，保证标签和内容一致。
ARG UPSTREAM_REV=

RUN --mount=type=cache,target=/var/cache/apk,sharing=locked \
    apk add git python3 py3-pillow ca-certificates

RUN set -eu; \
    if [ -z "$PHOTOPEA_REF" ]; then \
      git clone --depth=1 --no-tags "$PHOTOPEA_REPO" photopea; \
    elif git clone --depth=1 --no-tags --branch "$PHOTOPEA_REF" "$PHOTOPEA_REPO" photopea 2>/dev/null; then \
      :; \
    else \
      git init photopea && cd photopea \
      && git remote add origin "$PHOTOPEA_REPO" \
      && git fetch --depth=1 --no-tags origin "$PHOTOPEA_REF" \
      && git checkout --detach FETCH_HEAD; \
    fi; \
    if [ -n "$UPSTREAM_REV" ] && [ "$(git -C photopea rev-parse HEAD)" != "$UPSTREAM_REV" ]; then \
      echo "上游提交与预期不符: 期望 $UPSTREAM_REV，实际 $(git -C photopea rev-parse HEAD)" >&2; exit 1; \
    fi

WORKDIR /build/photopea
# Updater.py 实际是从 photopea.com 现下载站点文件（pp.js、字体索引等），不是来自 git 仓库。
# SITE_REV 由 CI 根据 photopea.com 当前的文件版本号算出，站点更新时才会重新下载。
# 不带 --fonts：字体不在这里下载（Updater 会串行下载全部字体，再删掉大部分）。
ARG SITE_REV=
RUN : "site=$SITE_REV" && python3 Updater.py

COPY filter_fonts.py latin-fonts.txt zh-fonts.txt ./
# 只决定、不下载：干跑并输出需要保留的字体清单（JSON）。
# 过期的字体索引快照（上游仓库自带，字体地址已失效）会被自动忽略。
RUN python3 filter_fonts.py --manifest-out /build/photopea-fonts.json

# ---------------------------------------------------------------------------
# 阶段 2 fonts：只下载清单里的字体（并行、自动重试）。
# 缓存键是清单内容：站点更新了但保留的字体没变，这一步直接命中缓存。
# ---------------------------------------------------------------------------
FROM --platform=$BUILDPLATFORM alpine:${ALPINE_VERSION} AS fonts
WORKDIR /build
RUN --mount=type=cache,target=/var/cache/apk,sharing=locked \
    apk add python3 ca-certificates
COPY --from=site /build/photopea-fonts.json ./photopea-fonts.json
COPY download_fonts.py ./
ARG FONT_JOBS=24
RUN python3 download_fonts.py --manifest photopea-fonts.json --output /build/fonts --workers "${FONT_JOBS}"

# ---------------------------------------------------------------------------
# 阶段 3 builder：合并字体、改写字体索引和缩略图、预压缩、写入构建信息
# ---------------------------------------------------------------------------
FROM site AS builder
COPY --from=fonts /build/fonts/ www.photopea.com/rsrc/fonts/
# --no-backup: 不把 .bak 打进镜像。
# --drop-missing: 上游已删除的字体同时从索引里去掉。
# chmod: 保证运行时的非 root 用户能读取所有文件。
# 预压缩文本类资源，serve.py 遇到支持 gzip 的请求直接发送 .gz。
RUN python3 filter_fonts.py --apply --yes --no-backup --drop-missing \
    && git rev-parse HEAD > www.photopea.com/photopea-upstream-commit.txt \
    && chmod -R a+rX www.photopea.com \
    && find www.photopea.com -type f -size +1k \
         \( -name '*.js' -o -name '*.css' -o -name '*.html' -o -name '*.json' -o -name '*.svg' -o -name '*.wasm' \) \
         -exec gzip -9 -k -f {} +

# 放在最后，日期和版本变化不会让上面的重型层失效。
ARG IMAGE_VERSION=dev
ARG VCS_REF=unknown
ARG BUILD_DATE=unknown
RUN printf '{\n  "version": "%s",\n  "upstream_commit": "%s",\n  "source_commit": "%s",\n  "build_date_utc": "%s",\n  "platforms": ["linux/amd64", "linux/arm64"]\n}\n' \
      "$IMAGE_VERSION" "$(cat www.photopea.com/photopea-upstream-commit.txt)" "$VCS_REF" "$BUILD_DATE" \
      > www.photopea.com/build-info.json

# 该阶段没有 RUN：buildx 只拉取对应架构的基础镜像并复制层，无需 QEMU。
FROM ${PYTHON_IMAGE} AS runtime

ARG IMAGE_VERSION=dev
ARG VCS_REF=unknown
ARG BUILD_DATE=unknown
LABEL org.opencontainers.image.title="Photopea" \
      org.opencontainers.image.description="Self-hosted Photopea web assets with filtered fonts" \
      org.opencontainers.image.version="$IMAGE_VERSION" \
      org.opencontainers.image.revision="$VCS_REF" \
      org.opencontainers.image.created="$BUILD_DATE"

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ROOT=/srv/photopea PORT=8887
# 先用 WORKDIR 建目录：COPY --chmod 会连自动创建的父目录一起改权限，
# 目录变成 0644（无执行位）后，非 root 用户就进不去了。
WORKDIR /app
COPY --chmod=0644 serve.py ./serve.py
COPY --from=builder /build/photopea/www.photopea.com /srv/photopea

USER 10001:10001
EXPOSE 8887
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1:8887/ || exit 1
CMD ["python3", "/app/serve.py"]
