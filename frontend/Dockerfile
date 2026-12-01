# syntax=docker/dockerfile:1

# The web app's image. Keep the Node version equal to .nvmrc (a test checks).
# The build needs no settings: APP_ORIGIN and API_INTERNAL_URL are read while the server runs.

# ---- Stage 1: exactly the packages of the lockfile ------------------------------------------
FROM node:24.18.1-slim AS deps

WORKDIR /app
# Only these come first, so Docker reuses this (slow) layer until they change.
COPY package.json package-lock.json .npmrc ./
RUN npm ci --no-audit --no-fund

# ---- Stage 2: the production build ----------------------------------------------------------
FROM deps AS build

ENV NEXT_TELEMETRY_DISABLED=1 \
    NEXT_OUTPUT=standalone
COPY . .
RUN npm run build

# ---- Stage 3: the small runtime image -------------------------------------------------------
FROM node:24.18.1-slim

ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    HOSTNAME=0.0.0.0 \
    PORT=3000

WORKDIR /app
# The standalone folder holds a small server and only the packages it uses. It leaves out the
# static files (scripts and styles), which are copied next to it.
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static

# The unprivileged user that comes with the image. The files stay root's, so it cannot change them.
USER node

EXPOSE 3000

CMD ["node", "server.js"]
