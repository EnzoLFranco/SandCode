# Plataforma de exercícios (local)

MVP de uma plataforma estilo LeetCode, rodando 100% local, para praticar
lógica de programação em Python.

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
- [ ] Fase 5: melhorar isolamento de execução (hoje é só `subprocess`
      com timeout — suficiente para uso pessoal, mas não é um sandbox
      seguro de verdade).