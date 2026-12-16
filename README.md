# SandCode

Plataforma local de prática de algoritmos e lógica de programação
inspirada no LeetCode, com editor integrado e execução segura de código
em containers Docker efêmeros.

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=flat&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat&logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-Vite-61DAFB?style=flat&logo=react&logoColor=black)
![Docker](https://img.shields.io/badge/Docker-Sandbox-2496ED?style=flat&logo=docker&logoColor=white)

## Visão Geral e Arquitetura

O projeto permite resolver problemas de programação em Python
diretamente pelo navegador, validando o código contra casos de teste
públicos e ocultos sem comprometer a máquina hospedeira.

``` mermaid
flowchart LR
    A[Frontend\nReact + Monaco Editor] -->|POST /problems/slug/submit| B[Backend\nFastAPI + SQLModel]
    B <--> C[(SQLite\nProblems / TestCases / Submissions)]
    B -->|docker run --rm| D[Sandbox Efêmero\nContainer Isolado]
```

## Principais Funcionalidades

-   **Editor estilo IDE:** Interface em três painéis (lista de
    problemas, enunciado/exemplos e editor Monaco com indicador de
    problemas resolvidos).
-   **Validação com casos ocultos:** Separação entre exemplos públicos
    (`is_public=True`) e casos de avaliação interna (`is_public=False`)
    para evitar respostas hardcoded.
-   **Execução isolada (Sandbox):** Cada submissão sobe um container
    Docker descartável (`--rm`) que é destruído imediatamente após a
    execução.

## Segurança da Sandbox

Para executar código não confiável com segurança, cada container aplica restrições estritas de recursos e privilégios:

| Restrição | Configuração | Objetivo |
|---|---|---|
| Rede | `--network none` | Bloqueia acesso à internet e à rede local |
| Memória | `--memory 128m` | Encerra o processo se ultrapassar 128 MB de RAM |
| CPU | `--cpus 0.5` | Limita o uso a 50% de um núcleo |
| Processos | `--pids-limit 64` | Previne ataques de fork bomb |
| Filesystem | `--read-only` + `--tmpfs /tmp` | Sistema de arquivos imutável com `/tmp` volátil |
| Privilégios | `--user 1000:1000` + `--cap-drop ALL` | Execução sem root e sem Linux capabilities |
| Tempo | `timeout -s KILL 5` | Interrompe loops infinitos após 5 segundos |

## Pré-requisitos

-   Python 3.10+
-   Node.js 18+ e npm
-   Docker instalado e em execução

**Nota para usuários Linux:** Certifique-se de que seu usuário pertence
ao grupo `docker` para executar containers sem `sudo`:

``` bash
sudo usermod -aG docker $USER
```

## Como Rodar Localmente

### Com Docker Compose

Com o Docker Desktop aberto, execute na raiz do projeto:

``` bash
docker compose up --build
```

O Compose inicia o backend e o frontend, cria a imagem usada pela sandbox,
cadastra os problemas iniciais (se o banco estiver vazio) e mantém o banco
SQLite no volume nomeado `backend-data`, montado em `/app/data` dentro do
container — fora do bind mount `./backend:/app`. Isso evita o erro
`SQLITE_READONLY_DBMOVED` causado pelo virtiofs do Docker Desktop. Acesse
http://localhost:5173; a API fica disponível em http://localhost:8000/docs.
Para encerrar, use `Ctrl+C` ou execute `docker compose down`. O banco
persiste entre execuções; `docker compose down -v` apaga o volume e o banco.

O backend usa o socket do Docker do host para iniciar os containers isolados de
execução. Como o acesso ao socket equivale a permissões administrativas sobre o
Docker, use esta configuração apenas em um ambiente de desenvolvimento confiável.

### 1. Clonar o repositório

``` bash
git clone https://github.com/EnzoLFranco/leetclone.git
cd leetclone
```

### 2. Configurar o Backend e a Sandbox

``` bash
cd backend

# Build da imagem isolada do executor (necessário apenas na primeira vez)
docker build -t plataforma-exercicios-sandbox ./sandbox

# Ambiente virtual e dependências
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

# Popular o banco SQLite com os problemas iniciais
python seed.py

# Iniciar a API
uvicorn main:app --reload
```

Fora do Compose, o banco fica em `backend/plataforma.db`. No Docker, o
`DATABASE_URL` aponta para o volume nomeado `backend-data` (`/app/data`).

Verifique se o ambiente e o Docker estão prontos:

``` bash
curl http://127.0.0.1:8000/health

# Resposta esperada: {"status": "ok", "sandbox": "pronto"}
```

### 3. Configurar o Frontend

Em um novo terminal:

``` bash
cd frontend
npm install
npm run dev
```

Acesse http://localhost:5173 no navegador.

## Endpoints da API

A documentação interativa (Swagger UI) fica disponível em
http://127.0.0.1:8000/docs.

| Método | Rota | Descrição |
|---|---|---|
| GET | `/health` | Verifica status da API e disponibilidade da imagem Docker |
| GET | `/problems` | Lista todos os problemas cadastrados |
| GET | `/problems/{slug}` | Retorna enunciado e casos de teste públicos |
| POST | `/problems/{slug}/submit` | Avalia o código contra todos os casos de teste e salva a submissão |
| POST | `/submit` | Executa código contra casos de teste enviados no payload (sem banco) |
| POST | `/execute` | Executa um snippet Python isolado e retorna stdout/stderr |

### Exemplo de Submissão via cURL

``` bash
curl -X POST http://127.0.0.1:8000/problems/soma-de-dois-numeros/submit \
  -H "Content-Type: application/json" \
  -d '{"code": "a, b = map(int, input().split()); print(a + b)"}'
```

## Adicionando Novos Problemas

O banco inicial (`seed.py`) inclui `soma-de-dois-numeros`, `palindromo`
e `fibonacci`. Para adicionar novos desafios, edite a lista
`problems_data` em `backend/seed.py` e execute `python seed.py`
novamente (o script é idempotente e não duplica registros existentes).

## Roadmap

-   [x] Execução isolada básica com timeout (`/execute`)
-   [x] Validação contra múltiplos casos de teste (`/submit`)
-   [x] Persistência com SQLite e SQLModel (`Problem`, `TestCase`,
    `Submission`)
-   [x] Interface web em React + Monaco Editor
-   [x] Isolamento de execução em containers Docker efêmeros
-   [ ] Métricas de execução (tempo de resposta e consumo de memória por
    submissão)
-   [ ] Suporte a múltiplas linguagens (Java, JavaScript/Node, C++)
-   [ ] Autenticação de usuários e ranking/histórico individual
-   [ ] Importação automatizada de desafios (ex.:
    exercism/problem-specifications)
