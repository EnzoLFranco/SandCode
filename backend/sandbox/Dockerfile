# Imagem mínima usada para executar o código submetido pelos usuários.
# Propositalmente enxuta: sem pip, sem ferramentas de build, sem nada
# além do Python padrão — quanto menos coisa disponível dentro do
# container, menor a superfície de ataque.

FROM python:3.11-slim

# Usuário sem privilégios (nunca rodar código de terceiros como root)
RUN useradd --create-home --uid 1000 sandbox
WORKDIR /sandbox

# Wrapper de execução/coleta de métricas (somente stdlib), copiado na imagem
# para evitar novo bind mount em tempo de execução.
COPY wrapper.py /sandbox/wrapper.py

USER sandbox

# Evita escrever .pyc (o filesystem roda read-only em tempo de execução)
# e garante que stdout/stderr apareçam sem buffering.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
