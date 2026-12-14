FROM qnx-pilot-toolchain:ubuntu24.04
USER root
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ffmpeg xterm \
    && rm -rf /var/lib/apt/lists/*
ENV HOME=/recordings
USER qnx
