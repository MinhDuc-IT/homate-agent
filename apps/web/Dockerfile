FROM node:22-alpine AS build
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
RUN npm run build
FROM nginx:alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY nginx.http.conf /etc/nginx/includes/http.conf
COPY nginx.routes.conf /etc/nginx/includes/routes.conf
COPY --from=build /app/dist /usr/share/nginx/html
