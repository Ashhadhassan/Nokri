# Web image: the React SPA served by nginx, which also proxies /api/* to the API.
# Build from web/:  docker build -t matcher-web web
# Run:  docker run -p 8501:80 -e API_UPSTREAM=backend:8000 [-e API_KEY_FOR_PROXY=...] matcher-web

# ---------------------------------------------------------------- build
# Debian (glibc) rather than Alpine: the TypeScript 7, rolldown and lightningcss native
# binaries are most reliable on glibc.
FROM node:24-bookworm-slim AS build
WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY . .
# Optional build-time key baked into the bundle (prefer API_KEY_FOR_PROXY at run time).
ARG VITE_API_KEY=""
ENV VITE_API_KEY=${VITE_API_KEY}
RUN npm run build \
 && node nginx/security-headers.mjs dist/index.html /app/security-headers.conf

# ---------------------------------------------------------------- serve
FROM nginx:stable-alpine

ENV API_UPSTREAM=backend:8000 \
    API_KEY_FOR_PROXY="" \
    NGINX_ENVSUBST_FILTER="^API_UPSTREAM$"

COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY nginx/15-nokri-api-key.sh /docker-entrypoint.d/15-nokri-api-key.sh
COPY --from=build /app/security-headers.conf /etc/nginx/nokri/security-headers.conf
COPY --from=build /app/dist/ /usr/share/nginx/html/

# The stock default.conf is replaced by the rendered template (.gitattributes keeps the
# entrypoint script LF on Windows checkouts). `nginx -t` then checks the rendered config
# in both key modes, so a broken template fails the build instead of the container start.
RUN rm -f /etc/nginx/conf.d/default.conf \
 && chmod 755 /docker-entrypoint.d/15-nokri-api-key.sh \
 && API_UPSTREAM=127.0.0.1:8000 envsubst '${API_UPSTREAM}' \
      < /etc/nginx/templates/default.conf.template > /etc/nginx/conf.d/default.conf \
 && API_KEY_FOR_PROXY= /docker-entrypoint.d/15-nokri-api-key.sh && nginx -t \
 && API_KEY_FOR_PROXY=build-check-key /docker-entrypoint.d/15-nokri-api-key.sh && nginx -t \
 && rm /etc/nginx/conf.d/default.conf /etc/nginx/nokri/api-key.conf

EXPOSE 80
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=5 \
    CMD wget -q -O /dev/null http://127.0.0.1/healthz || exit 1
