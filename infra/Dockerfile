FROM ubuntu:24.04

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
       ca-certificates curl dbus-x11 file fonts-dejavu-core gcc git \
       libasound2t64 libgbm1 libgtk-3-0t64 libnss3 libwebkit2gtk-4.1-0 libxss1 libxtst6 \
       make novnc openbox ovmf python3 qemu-block-extra qemu-system-gui qemu-system-x86 \
       qemu-utils unzip websockify x11-utils x11vnc xauth xvfb \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 qnx \
    && useradd --uid 10001 --gid qnx --home-dir /opt/qnx/home qnx

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends libc6-dev \
    && rm -rf /var/lib/apt/lists/* \
    && install -d -m 1777 /tmp/.X11-unix

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends less xterm \
    && rm -rf /var/lib/apt/lists/*

ENV HOME=/opt/qnx/home
WORKDIR /work
USER qnx
