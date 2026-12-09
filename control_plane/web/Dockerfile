# The front end's runtime: Vite, the locked runtime packages and the sources; keep the tag in engines and CI's Node range.
FROM node:22.22.2-bookworm-slim
RUN mkdir /app && chown node:node /app
WORKDIR /app
USER node
COPY --chown=node:node package.json package-lock.json ./
RUN npm ci --omit=dev --ignore-scripts --no-audit --no-fund
COPY --chown=node:node . .
CMD ["node", "node_modules/vite/bin/vite.js"]
