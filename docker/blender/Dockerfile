# syntax=docker/dockerfile:1
# check=skip=FromPlatformFlagConstDisallowed
#
# The constant FROM --platform is deliberate: there is no arm64 build to select.
#
# Headless Blender 5.2.3 (5.2 LTS): the only Blender the pipeline runs. The Mac's own Blender.app
# (3.6.5) is left installed but unused.
#
# Blender publishes no Linux arm64 build for 5.2.x, so on Apple Silicon this image runs as
# linux/amd64 under Docker Desktop's Rosetta emulation.
#
#   docker build --platform linux/amd64 -t blender-llm-pipeline/blender:5.2.3 docker/blender

FROM --platform=linux/amd64 debian:bookworm-slim@sha256:99c0b25c46d0214d5a2091092e7908907dcaecd6a962cde0ac700acee222b6f3

ARG BLENDER_SERIES=5.2
ARG BLENDER_VERSION=5.2.3
# From download.blender.org/release/Blender5.2/blender-5.2.3.sha256. Committed, never fetched at
# build time, so a changed upstream file fails the build.
ARG BLENDER_SHA256=78486c018b4443efe5e75ab54c290ed8c15abafd249b862c2c9ce2530a918eec

# Runtime libraries the official Linux build links against, even in --background mode.
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl xz-utils \
        libx11-6 libxi6 libxxf86vm1 libxfixes3 libxrender1 libxkbcommon0 \
        libsm6 libice6 libgl1 libegl1 libglu1-mesa libgl1-mesa-dri \
    && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL -o /tmp/blender.tar.xz \
        "https://download.blender.org/release/Blender${BLENDER_SERIES}/blender-${BLENDER_VERSION}-linux-x64.tar.xz" \
    && echo "${BLENDER_SHA256}  /tmp/blender.tar.xz" | sha256sum -c - \
    && mkdir -p /opt/blender \
    && tar -xJf /tmp/blender.tar.xz -C /opt/blender --strip-components=1 \
    && rm /tmp/blender.tar.xz

ENV PATH=/opt/blender:$PATH
RUN useradd --create-home --uid 1000 render
USER render
ENTRYPOINT ["blender"]
