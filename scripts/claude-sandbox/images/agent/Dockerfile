# bllm-agent: the base agent image (spec §6.1). Built from a base image already on the host.
FROM debian:bookworm-slim

ARG NODE_VERSION=22.23.5
ARG NODE_ARCH=arm64                 # x64 on Intel/AMD hosts
ARG CLAUDE_CODE_VERSION=2.1.323

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl xz-utils \
 && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-${NODE_ARCH}.tar.xz" -o /tmp/node.tar.xz \
 && mkdir -p /opt/node && tar -xJf /tmp/node.tar.xz -C /opt/node --strip-components=1 && rm /tmp/node.tar.xz
ENV PATH="/opt/node/bin:${PATH}"

RUN npm install -g "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" && npm cache clean --force

RUN useradd --create-home --uid 10001 agent
USER agent
WORKDIR /out
LABEL bllm=sandbox
