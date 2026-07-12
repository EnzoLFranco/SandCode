# Imagem de desenvolvimento: sobe o servidor do Vite com hot-reload.
# Não é uma imagem de produção (que faria build estático + nginx) —
# o objetivo aqui é só facilitar rodar o front localmente.

FROM node:20-slim

WORKDIR /app

# Copia só os manifestos primeiro pra aproveitar cache do Docker:
# se você não mudar as dependências, `npm install` não roda de novo
# a cada build.
COPY package.json package-lock.json* ./
RUN npm install

COPY . .

EXPOSE 5173

CMD ["npm", "run", "dev"]
