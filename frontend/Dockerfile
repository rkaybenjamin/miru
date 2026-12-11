# Imagen de desarrollo: next dev con recarga automática.
# (La imagen de producción se define en la etapa 6.)
FROM node:22-alpine

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY . .

EXPOSE 3000
CMD ["npm", "run", "dev"]
