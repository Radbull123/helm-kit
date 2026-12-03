# syntax=docker/dockerfile:1
# The front end: Vite's dev server and the app's sources, with the locked runtime packages built for this Linux. Keep the
# tag inside package.json's "engines" and inside CI's setup-node range.
FROM node:22.22.2-bookworm-slim
RUN mkdir /app && chown node:node /app
WORKDIR /app
USER node
COPY --chown=node:node package.json package-lock.json ./
RUN npm ci --omit=dev --ignore-scripts --no-audit --no-fund
COPY --chown=node:node . .
CMD ["node", "node_modules/vite/bin/vite.js"]
