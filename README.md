# Plataforma de exercícios (local)

MVP de uma plataforma estilo LeetCode, rodando 100% local, para praticar
lógica de programação em Python.

## Fase 5 (atual)

Agora o código dos usuários roda dentro de um **container Docker efêmero**,
em vez de direto na sua máquina. Cada submissão sobe um container novo,
roda, e é destruído (`--rm`) — nada persiste entre execuções.

Restrições aplicadas a cada execução:

| Restrição | Efeito |
|---|---|
| `--network none` | sem acesso à internet nem à rede local |
| `--memory 128m` | derruba o processo se passar de 128MB de RAM |
| `--cpus 0.5` | limita a metade de um núcleo de CPU |
| `--pids-limit 64` | impede fork bomb (processo criando processos) |
| `--read-only` + `--tmpfs /tmp` | filesystem travado, só um `/tmp` pequeno e temporário |
| `--user 1000:1000` | roda sem privilégios, nunca como root |
| `--cap-drop ALL` | remove capacidades do Linux que permitiriam escalar privilégios |
| `timeout -s KILL 5` | mata o processo Python se passar de 5s |

### Configurando (só precisa fazer uma vez)

```bash
cd backend
docker build -t plataforma-exercicios-sandbox ./sandbox
```

Isso cria a imagem `plataforma-exercicios-sandbox` — enxuta, só com
Python puro, sem nenhuma biblioteca extra instalada.

### Rodando

O resto do fluxo não muda:

```bash
pip install -r requirements.txt
python seed.py            # se ainda não tiver rodado antes
uvicorn main:app --reload
```

Confira se está tudo pronto com:

```bash
curl http://127.0.0.1:8000/health
```

Resposta esperada: `{"status": "ok", "sandbox": "pronto"}`. Se aparecer
`"status": "degraded"`, a mensagem explica o que falta (Docker não
instalado, ou imagem ainda não buildada).

**Observação**: no Docker Desktop (Mac/Windows) certifique-se de que o
Docker está rodando antes de subir o backend. No Linux, seu usuário
precisa estar no grupo `docker` pra rodar `docker run` sem `sudo`
(`sudo usermod -aG docker $USER`, depois relogar).

## Fase 4 (atual)

Frontend em React + Vite, com o editor Monaco (o mesmo do VS Code).

Layout: lista de problemas à esquerda, enunciado + exemplos no centro,
editor de código e resultado dos testes à direita. Cada problema resolvido
fica marcado com um ponto verde na lista.

### Como rodar

Com o **backend já rodando** (veja Fase 3 abaixo), em outro terminal:

```bash
cd frontend
npm install
npm run dev
```

Abra `http://localhost:5173`. O frontend já está configurado para
conversar com a API em `http://127.0.0.1:8000` (arquivo `src/api.js`,
caso você mude a porta do backend).

## Fase 3

Banco de dados SQLite (via SQLModel) com três tabelas:

- **`Problem`** — enunciado, dificuldade, slug
- **`TestCase`** — casos de teste de cada problema (`is_public=True` aparece
  como exemplo no enunciado; `is_public=False` só é usado na validação,
  pra evitar que a pessoa apenas decore a resposta de um exemplo)
- **`Submission`** — histórico de cada tentativa de resolução

### Primeira vez rodando

```bash
cd backend
python3 -m venv venv
source venv/bin/activate        # no Windows: venv\Scripts\activate
pip install -r requirements.txt
python seed.py                  # popula o banco com 3 problemas iniciais
uvicorn main:app --reload
```

### Endpoints novos

```bash
# lista todos os problemas
curl http://127.0.0.1:8000/problems

# enunciado + exemplos públicos de um problema
curl http://127.0.0.1:8000/problems/soma-de-dois-numeros

# resolve um problema (roda contra TODOS os casos, públicos e ocultos)
curl -X POST http://127.0.0.1:8000/problems/soma-de-dois-numeros/submit \
  -H "Content-Type: application/json" \
  -d '{"code": "a, b = map(int, input().split()); print(a + b)"}'
```

Problemas já cadastrados no seed: `soma-de-dois-numeros`, `palindromo`,
`fibonacci`. Pra adicionar mais, edite a lista `problems_data` em
`seed.py` e rode de novo (ele não duplica se já houver dados).

## Fase 2

Endpoint `/submit`: roda o código contra uma lista de casos de teste
passados direto no request (sem usar o banco) — útil pra testar rápido
sem precisar cadastrar um problema.

```bash
curl -X POST http://127.0.0.1:8000/submit \
  -H "Content-Type: application/json" \
  -d '{
        "code": "a, b = map(int, input().split()); print(a + b)",
        "test_cases": [
          {"stdin": "2 3", "expected_output": "5"}
        ]
      }'
```

## Fase 1

Endpoint `/execute`: recebe um código Python, executa em um processo
isolado com timeout, e devolve o resultado — sem validar nada.

```bash
curl -X POST http://127.0.0.1:8000/execute \
  -H "Content-Type: application/json" \
  -d '{"code": "print(1 + 1)"}'
```

A API sobe em `http://127.0.0.1:8000`.
Docs interativas (Swagger) em `http://127.0.0.1:8000/docs`.

## Próximos passos (roadmap)

- [x] Fase 1: endpoint `/execute` com isolamento básico e timeout.
- [x] Fase 2: endpoint `/submit` com validação por casos de teste.
- [x] Fase 3: banco de dados com `problems`, `test_cases`, `submissions`.
- [x] Fase 4: frontend em React + Monaco Editor.
- [x] Fase 5: execução isolada em container Docker (sem rede, com
      limites de memória/CPU/processos, filesystem somente-leitura e
      usuário sem privilégios).

## Ideias pra continuar depois

- Autenticação simples (multi-usuário)
- Editor com mais de uma linguagem (hoje só roda Python)
- Estatísticas de submissões (tempo médio, taxa de acerto por problema)
- Importar problemas do [exercism/problem-specifications](https://github.com/exercism/problem-specifications)