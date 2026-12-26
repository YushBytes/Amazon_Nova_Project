# NovaFlow frontend image (upgrade Phase 12, ADR 0018).
# NEXT_PUBLIC_* values are compiled into the browser bundle at build time, so
# they are build arguments - and never secrets (they are public by design).
FROM node:24-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
ARG NEXT_PUBLIC_API_URL
ARG NEXT_PUBLIC_UPLOAD_ORIGIN=""
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL \
    NEXT_PUBLIC_UPLOAD_ORIGIN=$NEXT_PUBLIC_UPLOAD_ORIGIN \
    NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM node:24-slim
WORKDIR /app
# next start re-reads next.config.ts, which validates the same public values.
ARG NEXT_PUBLIC_API_URL
ARG NEXT_PUBLIC_UPLOAD_ORIGIN=""
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1     NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL     NEXT_PUBLIC_UPLOAD_ORIGIN=$NEXT_PUBLIC_UPLOAD_ORIGIN
COPY --from=build /app/package.json /app/package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund && npm cache clean --force
COPY --from=build /app/.next ./.next
COPY --from=build /app/public ./public
COPY --from=build /app/next.config.ts ./next.config.ts
COPY --from=build /app/lib/config ./lib/config
USER node
EXPOSE 3000
CMD ["npx", "next", "start", "-p", "3000"]
