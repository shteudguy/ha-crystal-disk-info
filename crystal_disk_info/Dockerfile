ARG BUILD_FROM=ghcr.io/home-assistant/aarch64-base:3.20
FROM ${BUILD_FROM}

RUN apk add --no-cache python3 nvme-cli smartmontools lsblk util-linux

COPY app.py /app/app.py
COPY run.sh /run.sh
RUN chmod a+x /run.sh

CMD [ "/run.sh" ]
