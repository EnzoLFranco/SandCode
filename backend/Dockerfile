FROM python:3.11-slim

# Apenas o CLI é necessário: o daemon é o Docker do host, acessado por
# /var/run/docker.sock. No Debian 13 (trixie) o comando `docker` saiu do
# pacote docker.io e passou a ser fornecido por docker-cli; instalar apenas
# docker.io deixa o CLI ausente e o runner falha com "docker não encontrado".
RUN apt-get update \
    && apt-get install -y --no-install-recommends docker-cli \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0"]
