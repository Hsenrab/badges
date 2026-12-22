FROM docker.io/library/node:22-bookworm AS node
FROM mcr.microsoft.com/devcontainers/python:3.13-bookworm

COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx
RUN curl -fsSL https://github.com/Azure/bicep/releases/download/v0.49.2/bicep-linux-x64 -o /usr/local/bin/bicep \
    && echo "0ab9de90c2493f206f8281bae74f9ee2d5ed3605548dab1adf41fef185e1f7c5  /usr/local/bin/bicep" | sha256sum -c - \
    && chmod +x /usr/local/bin/bicep
