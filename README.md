<p align="center">
  <img src="docs/assets/cover.png" alt="LegacyBridge — ponte estaiada sobre o rio de dados" width="100%">
</p>

<p align="center">
  <img alt="versão" src="https://img.shields.io/badge/vers%C3%A3o-1.1.0-0d6e5f?style=for-the-badge">
  <img alt="GnuCOBOL" src="https://img.shields.io/badge/GnuCOBOL-3.x-orange?style=for-the-badge">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.12-yellow?style=for-the-badge&logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-OpenAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white">
  <img alt="testes" src="https://img.shields.io/badge/testes-122%20passando-brightgreen?style=for-the-badge">
  <img alt="Docker" src="https://img.shields.io/badge/Docker-ready-2496ED?style=for-the-badge&logo=docker&logoColor=white">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-green?style=for-the-badge">
</p>

<p align="center"><b>Uma camada de integração que transforma rotinas COBOL em endpoints REST — sem reescrever uma linha do legado.</b></p>

---

## 💡 O problema

Bancos, seguradoras, varejo e governo ainda rodam regras de negócio críticas em **COBOL**. Elas funcionam, são
auditadas e ninguém quer mexer — mas **aplicações web e mobile não sabem conversar com elas**, e os arquivos
legados falam outra língua: registros de largura fixa, sinal *overpunch*, decimal empacotado (`COMP-3`).

## 🌉 A solução

**LegacyBridge** coloca uma API moderna na frente das rotinas COBOL:

1. recebe um **JSON** autenticado;
2. monta o **registro de largura fixa** exigido pelo programa (a partir do próprio *copybook*);
3. executa o **binário GnuCOBOL** (timeout, fila de concorrência, `flock` nas escritas);
4. converte o registro devolvido em **JSON** — com erros padronizados, logs e métricas.

<p align="center"><img src="docs/assets/architecture.png" alt="Arquitetura" width="100%"></p>

## ✨ Funcionalidades

| | Recurso | Como funciona |
|---|---|---|
| 🔌 | **COBOL ⇄ aplicações web** | 5 rotinas viram endpoints REST; CORS configurável para SPAs |
| 🔄 | **Registro COBOL → JSON** | Conversor que lê o `.cpy` real: `PIC X/9/S9V9`, `SIGN SEPARATE` (inclusive no grupo), overpunch e **`COMP-3`/`PACKED-DECIMAL`** |
| 🧭 | **Inspeção de layout e lote** | `POST /convert/layout` mostra campo a campo (offset/tamanho/uso); `/convert/decode-batch` converte até 1000 registros isolando erros |
| 🔎 | **Consulta por documento** | `GET /customers/by-document/{cpf|cnpj}` (rotina `CUSTDOC`) pela chave natural, sem conhecer o ID interno |
| 🔐 | **Autenticação** | OAuth2 + **JWT** com escopos, **API Key** servidor-a-servidor, anti força bruta com memória limitada |
| 📖 | **Swagger / OpenAPI** | `/docs` e `/redoc` com exemplos, escopos e todos os erros documentados |
| 🧾 | **Registro de erros** | Logs JSON rotativos (`legacybridge.log` + `errors.log` com stack trace) e `request_id` em toda resposta |
| 📈 | **Monitoramento** | `/metrics` (Prometheus), dashboard Grafana, `/api/v1/monitoring/*` com p95 por programa |
| 🐳 | **Docker** | Build multi-estágio: compila o COBOL e entrega uma imagem enxuta, não-root |

## 🎬 Demonstração

<p align="center"><img src="docs/assets/demo.gif" alt="Demo no terminal" width="90%"></p>

<p align="center"><img src="docs/assets/terminal.png" alt="Sessão real da API" width="90%"></p>

### Registro de 101 bytes → JSON (e o decimal empacotado)

<p align="center"><img src="docs/assets/record-to-json.png" alt="Registro COBOL convertido em JSON e COMP-3" width="100%"></p>

## 🚀 Início rápido

```bash
docker compose up --build
```

Abra **http://localhost:8000/docs**, clique em **Authorize** e use as credenciais de desenvolvimento:

| client_id (`username`) | client_secret (`password`) | API Key |
|---|---|---|
| `demo-client` | `demo-secret` | `demo-api-key` |

Ou pelo terminal:

```bash
TOKEN=$(curl -s -d 'username=demo-client&password=demo-secret' localhost:8000/auth/token \
        | python3 -c 'import sys,json; print(json.load(sys.stdin)["access_token"])')

curl -s -H "Authorization: Bearer $TOKEN" localhost:8000/api/v1/customers/1
curl -s -H "Authorization: Bearer $TOKEN" localhost:8000/api/v1/customers/by-document/11144477735
curl -s -H "X-API-Key: demo-api-key"      "localhost:8000/api/v1/customers?status=ACTIVE&limit=3"
```

> Dados de exemplo (100% fictícios) vêm de `cobol/data/customers.dat` e são copiados para um volume Docker.

## 🧩 Rotinas COBOL expostas

| Programa | Endpoint | Escopo | O que faz |
|---|---|---|---|
| `CUSTINQ` | `GET /api/v1/customers/{id}` | `customers:read` | Consulta cliente por ID |
| `CUSTDOC` | `GET /api/v1/customers/by-document/{documento}` | `customers:read` | Consulta por CPF/CNPJ |
| `CUSTLIST` | `GET /api/v1/customers` | `customers:read` | Lista paginada com filtro de situação |
| `CUSTADD` | `POST /api/v1/customers` | `customers:write` | Cadastra cliente (rejeita documento duplicado) |
| `LOANCALC` | `POST /api/v1/loans/simulations` | `loans:simulate` | Financiamento pela Tabela Price |
| — | `POST /api/v1/convert/layout` · `/decode` · `/decode-batch` · `/encode` | `tools:convert` | Inspeciona/converte **qualquer** registro usando um copybook |

### Exemplo — simulação de financiamento

```bash
curl -s -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
     -d '{"principal": 25000, "annual_rate_percent": 12, "months": 36}' \
     localhost:8000/api/v1/loans/simulations
```
```json
{
  "principal": 25000.0,
  "annual_rate_percent": 12.0,
  "months": 36,
  "monthly_rate_percent": 1.0,
  "installment": 830.36,
  "total_paid": 29892.96,
  "total_interest": 4892.96
}
```

### Exemplo — converter um registro do seu próprio arquivo legado (com COMP-3)

```bash
curl -s -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
     localhost:8000/api/v1/convert/encode -d '{
  "copybook": "01 REG.\n 05 REG-ID PIC 9(4).\n 05 REG-VALOR PIC S9(5)V99 COMP-3.",
  "data": {"id": 42, "valor": -123.45},
  "strip_prefix": "REG-"
}'
# {"layout":"REQUEST","record_size":8,"record":"0042…","record_base64":"MDA0MgASNF0="}
```

Registros binários viajam em **base64** (`record_base64` na codificação,
`record_encoding: "base64"` na decodificação); registros de texto continuam
legíveis, e um `\n` colado no fim é tolerado. Para conferir um layout antes
de converter o arquivo inteiro, use `POST /api/v1/convert/layout`; para
converter as linhas de um arquivo de uma vez, `POST /api/v1/convert/decode-batch`
(um registro estragado vira `{"ok": false, "error": …}` no item, sem derrubar o lote).

## 🔐 Autenticação e escopos

```
POST /auth/token  ──▶  JWT (HS256, expira em 1h)  ──▶  Authorization: Bearer …
```

Cada endpoint exige um **escopo**; um token só carrega os escopos solicitados (e permitidos ao cliente).
O token só vale enquanto o cliente existir na configuração, e os escopos efetivos são a **interseção**
com os atuais: remover um cliente ou reduzir seus escopos revoga o acesso na hora, sem esperar expirar.

Em produção (`LB_ENV=production`) a aplicação **recusa iniciar** sem `LB_JWT_SECRET` forte, sem
`LB_CLIENTS` e com `LB_CORS_ORIGINS=*`. Ambiente desconhecido (ex.: `LB_ENV=prodution`) também é
recusado — nada de cair no modo development em silêncio. Em `LB_CLIENTS`, cliente duplicado,
`api_key` duplicada, tipos errados e segredo vazio são erros de configuração; `"scopes": []`
significa **nenhum** escopo (sem a chave, o cliente recebe todos, por compatibilidade).

```bash
LB_CLIENTS='[{"client_id":"web-app","client_secret":"…","scopes":["customers:read","loans:simulate"]}]'
```

## ⚠️ Erros padronizados

```json
{
  "error": {
    "code": "conflict",
    "message": "Já existe um cliente com este documento.",
    "request_id": "5f0c9d3a7b1e4c2a8d6e0f1a2b3c4d5e",
    "details": { "cobol_status": "12", "cobol_message": "DOCUMENT ALREADY REGISTERED" }
  }
}
```

| Status COBOL | HTTP | `code` |
|:--:|:--:|---|
| `04` | 404 | `not_found` |
| `08` | 422 | `validation_error` |
| `12` | 409 | `conflict` |
| `99` / saída inválida ou gigante | 502 | `legacy_error` |
| timeout | 504 | `legacy_timeout` |
| COBOL ausente / fila cheia | 503 | `legacy_unavailable` / `legacy_busy` |

O `request_id` aparece no cabeçalho `X-Request-ID`, nos logs e em `/api/v1/monitoring/operations`.

## 📊 Observabilidade

```bash
docker compose --profile monitoring up --build   # Prometheus :9090 · Grafana :3000
```

* **Logs** (`/var/log/legacybridge`): uma linha JSON por evento, sem dados pessoais do payload.
  ```json
  {"ts":"2026-11-26T12:00:00.123+00:00","level":"INFO","logger":"legacybridge.cobol","message":"cobol_call","request_id":"5f0c…","program":"custinq","outcome":"ok","cobol_status":"00","duration_ms":8.4}
  ```
* **Métricas**: `legacybridge_http_requests_total`, `legacybridge_http_request_duration_seconds`,
  `legacybridge_cobol_calls_total{program,outcome}` (outcome inclui `busy` para fila cheia),
  `legacybridge_cobol_duration_seconds`, `legacybridge_cobol_inflight`, `legacybridge_auth_failures_total`.
* **Operações**: `GET /api/v1/monitoring/operations` e `/summary` (média, p95, máx. por programa).
* **Health**: `/health` (liveness) e `/ready` (binários, copybooks e dados).

## 🗂️ Estrutura

```
cobol/
  src/          custinq · custlist · custadd · custdoc · loancalc (.cob)
  copybooks/    layouts (.cpy) — fonte única, usada pelo cobc E pelo conversor Python
  data/         customers.dat (fictício)
app/
  cobol/        copybook.py (registro⇄JSON) · runner.py (execução) · programs.py (catálogo)
  routers/      auth · customers · loans · convert · system
  services/     tradução domínio ⇄ COBOL
  observability/ logging JSON · métricas Prometheus
tests/          unitários + API + implementação de referência do contrato
monitoring/     prometheus.yml · dashboard Grafana
docs/           ARCHITECTURE.md · COBOL_CONTRACT.md
```

## 🛠️ Desenvolvimento local

```bash
# GnuCOBOL 3.x instalado (apt install gnucobol | brew install gnucobol)
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

make cobol        # compila cobol/src/*.cob → cobol/bin/
make run          # http://localhost:8000/docs (com reload)
make verify       # ruff + suíte (o mesmo portão da CI)
make test         # suíte com a implementação de referência do contrato
make test-real    # a MESMA suíte contra os binários GnuCOBOL reais
```

## ⚙️ Configuração

| Variável | Padrão | Descrição |
|---|---|---|
| `LB_ENV` | `development` | `development`/`test`/`production` (outro valor = erro) |
| `LB_JWT_SECRET` | *(dev)* | Segredo HS256 (≥ 32 caracteres em produção) |
| `LB_CLIENTS` | cliente demo | Lista JSON de clientes, escopos e API keys |
| `LB_TOKEN_TTL_SECONDS` | `3600` | Validade do token (60 a 86400) |
| `LB_COBOL_TIMEOUT_SECONDS` | `10` | Tempo máximo por execução COBOL |
| `LB_MAX_CONCURRENCY` | `8` | Execuções COBOL simultâneas |
| `LB_QUEUE_TIMEOUT_SECONDS` | `5` | Espera máxima por uma vaga de execução |
| `LB_OPERATIONS_BUFFER` | `500` | Operações recentes guardadas p/ `/monitoring` |
| `LB_CORS_ORIGINS` | *(vazio)* | Origens permitidas, separadas por vírgula (`*` proibido em produção) |
| `LB_METRICS_TOKEN` | *(vazio)* | Se definido, protege `/metrics` com Bearer |
| `LB_CUSTOMER_FILE` | `cobol/data/customers.dat` | Arquivo de dados lido pelas rotinas |
| `LB_LOG_DIR` · `LB_LOG_LEVEL` | `./logs` · `INFO` | Destino e nível de log |

## 🔒 Segurança em resumo

* Execução **sem shell**, caminho fixo, ambiente mínimo, **timeout** com `kill` e **teto de captura**
  da saída (rotina imprimindo sem parar não enche a memória da API).
* Conversão **estrita**: valor que não cabe no `PIC` vira `422` (nunca truncado); caracteres de controle
  são recusados, impedindo injeção de registros no protocolo; copybook hostil (layout gigante,
  repetição absurda, expoente astronômico) é recusado sem alocação descontrolada.
* Comparação de segredos em tempo constante, limite de tentativas de login com memória limitada,
  token com `exp`/`jti` e revogação por configuração (cliente removido = token morto).
* Configuração validada na partida: ambiente, clientes, números e nível de log fora do esperado
  derrubam a aplicação com mensagem clara, em vez de degradarem em silêncio.
* Contêiner **não-root**, sistema de arquivos somente leitura, `no-new-privileges`.

## 🧭 Limitações e próximos passos

* Conversor sem `COMP`/`BINARY` (a ordem de bytes depende da plataforma — por isso não fingimos
  suportar), `OCCURS` e `REDEFINES` (erro explícito) — veja `docs/COBOL_CONTRACT.md`.
  `COMP-3`/`PACKED-DECIMAL` é suportado desde a 1.1.0.
* Dados em arquivo *line sequential* com busca linear: troque pelos seus arquivos indexados reais; a API não muda.
* Métricas e buffer de operações são por processo (um worker Uvicorn): escale com réplicas + Prometheus.
* Rate limiting existe apenas no login; use um API gateway para limites por rota.
* Ideias: `OCCURS` no conversor, rotação de chaves JWT (JWKS), cache de leituras, idempotência no cadastro.

## 📚 Documentação

* [Arquitetura e decisões](docs/ARCHITECTURE.md)
* [Contrato Python ⇄ COBOL e como publicar uma nova rotina](docs/COBOL_CONTRACT.md)
* [Changelog](CHANGELOG.md)

## 📄 Licença

[MIT](LICENSE)
