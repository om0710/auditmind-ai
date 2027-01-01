FROM node:22-alpine AS build
WORKDIR /srv
ENV NEXT_TELEMETRY_DISABLED=1
# Next.js fixes rewrite targets at build time.
ARG API_URL=http://api:8000
ENV API_URL=$API_URL
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM node:22-alpine
WORKDIR /srv
ENV NODE_ENV=production HOSTNAME=0.0.0.0
COPY --from=build /srv/.next/standalone ./
COPY --from=build /srv/.next/static ./.next/static
USER node
EXPOSE 3000
CMD ["node", "server.js"]
