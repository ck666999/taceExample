FROM node:20-alpine AS build

RUN corepack enable
WORKDIR /app

# 先复制清单，利用依赖层缓存
COPY pnpm-workspace.yaml package.json pnpm-lock.yaml ./
COPY apps/teacher/package.json apps/teacher/
COPY packages/api-client/package.json packages/api-client/
RUN pnpm install --frozen-lockfile

COPY . .
RUN pnpm --filter @ejqw/teacher build

FROM nginx:1.27-alpine

# 单 SPA 直接 COPY 配置，按 APP_EDITION 命名（merged 默认 / tls 可选）
COPY deploy/nginx.conf /etc/nginx/nginx.merged.conf
COPY deploy/nginx.tls.conf /etc/nginx/nginx.tls.conf
COPY deploy/.htpasswd.metrics /etc/nginx/.htpasswd
COPY --from=build /app/apps/teacher/dist /usr/share/nginx/html

EXPOSE 80 443
