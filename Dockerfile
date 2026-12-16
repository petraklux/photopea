FROM alpine:3.20 AS builder

WORKDIR /build

RUN apk add --no-cache git python3 \
    && git clone --depth=1 --progress --verbose https://gitflic.ru/project/photopea-v2/photopea-v-2.git photopea

COPY filter_fonts.py /build/photopea/filter_fonts.py

WORKDIR /build/photopea

RUN python3 Updater.py --fonts \
    && python3 filter_fonts.py


FROM alpine:3.20 AS runtime

WORKDIR /srv/photopea

RUN apk add --no-cache python3

COPY --from=builder /build/photopea/www.photopea.com ./www.photopea.com

EXPOSE 8887

ENTRYPOINT ["python3", "-m", "http.server", "--directory", "www.photopea.com", "8887"]
