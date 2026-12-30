FROM node:22-alpine AS build
WORKDIR /app
ARG NPM_REGISTRY=""
COPY package.json package-lock.json ./
RUN if [ -n "$NPM_REGISTRY" ]; then npm ci --registry "$NPM_REGISTRY"; else npm ci; fi
COPY . .
ARG APP_VERSION=0.1.0
ENV APP_VERSION=${APP_VERSION}
RUN npm run build \
 && printf '{"service":"outside-in-web","version":"%s"}' "$APP_VERSION" > dist/version.json

FROM nginxinc/nginx-unprivileged:1.27-alpine
ENV API_UPSTREAM=outside-in-api:8000
ENV API_UPSTREAM_SCHEME=http
# Substitute only the API upstream settings; an env var such as `host` must not rewrite nginx's $host-style variables.
ENV NGINX_ENVSUBST_FILTER=^API_UPSTREAM(_SCHEME)?$
COPY --chown=101:101 docker/nginx.conf /etc/nginx/nginx.conf
COPY --chown=101:101 docker/api_token.js /etc/nginx/njs/api_token.js
COPY --chown=101:101 docker/default.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build --chown=101:101 /app/dist /usr/share/nginx/html
USER 101
EXPOSE 8080
HEALTHCHECK CMD wget -qO- http://127.0.0.1:8080/health || exit 1
