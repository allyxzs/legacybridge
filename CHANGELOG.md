# Changelog

## 1.1.0 — 2026-12-14

### Novidades

- **Conversor `COMP-3`/`PACKED-DECIMAL`** (decimal empacotado mainframe),
  conferido byte a byte contra o GnuCOBOL: nibbles de dígito, sinal
  `C`/`F` positivo e `D` negativo, nibble inválido recusado. Registros
  binários viajam em base64 (`record_base64` / `record_encoding`).
- **`POST /api/v1/convert/layout`** — inspeciona o layout de um copybook
  campo a campo (offset, tamanho, escala, uso) antes de converter.
- **`POST /api/v1/convert/decode-batch`** — até 1000 registros por chamada,
  com erro isolado por item.
- **Nova rotina COBOL `CUSTDOC`** e endpoint
  `GET /api/v1/customers/by-document/{documento}` (consulta por CPF/CNPJ).
- Conversor mais fiel ao compilador: `SIGN` declarado no grupo e herdado
  pelos subordinados, `SIGN LEADING` (overpunch no primeiro dígito),
  `VALUE` em qualquer posição (inclusive com literais contendo `.`/`*>`),
  registro `01` elementar, grupo `FILLER`.
- `make verify` (ruff + testes) e dependências mínimas atualizadas
  (FastAPI ≥ 0.121, PyJWT ≥ 2.10.1, python-multipart ≥ 0.0.18 etc.).
- Identidade visual nova do README (ponte estaiada sobre o rio de dados),
  com GIF/prints de uma sessão real da API.

### Correções (reproduzidas antes de corrigir)

- `"scopes": []` em `LB_CLIENTS` concedia **todos** os escopos; agora
  significa nenhum. Cliente/`api_key` duplicados, tipos errados e segredo
  vazio passam a ser erro de configuração.
- `LB_ENV` com erro de digitação (ex.: `prodution`) caía em development
  com cliente demo e segredo público; ambiente desconhecido agora derruba
  a partida. Números fora da faixa, nível de log inválido e
  `LB_CORS_ORIGINS=*` em produção também.
- Token JWT de cliente removido da configuração continuava válido até
  expirar; agora o cliente precisa existir e os escopos efetivos são a
  interseção com os atuais.
- O limite de tentativas de login guardava uma chave por
  `ip|client_id` sem teto (DoS de memória); agora é limitado.
- Copybook hostil podia forçar alocações gigantes (`PIC X(50000000)`,
  repetição com milhares de dígitos estourando `ValueError` cru, valor
  `1E+100000000`); layout tem teto de 1 MB e as checagens são por ordem
  de grandeza. `VALUE … OCCURS` era engolido em silêncio, `PIC 9V9V9` e
  nível 60 eram aceitos, `SIGN` em campo sem `S` era ignorado e grupo/
  folha com a mesma chave JSON se sobrescreviam.
- Saída COBOL sem teto de captura (rotina imprimindo sem parar enchia a
  memória); agora stdout/stderr têm limite e o processo é morto ao passar.
  Fila cheia ganha outcome próprio (`busy`) nas métricas/operações.
  Resposta `ok` sem registro virava `IndexError` (500); agora é 502.
  Cabeçalho com `total < count` é quebra de contrato. Falha ao travar o
  arquivo de dados vira 503, não 500.
- Método HTTP inventado pelo cliente criava uma série nova na métrica a
  cada requisição; agora vira `OTHER`. Header de `/metrics` não-ASCII
  derrubava a comparação de token (500); agora é 401.
- A descrição OpenAPI anunciava as credenciais demo também em produção.
- Cadastro aparava nada: nome/e-mail com espaços iam para o registro;
  saldo/principal acima do teto do `PIC S9(9)V99` só falhavam no codec —
  agora são validação 422 com campo nomeado.
- `CUSTADD` não conferia o `WRITE`/`CLOSE` (disco cheio virava
  "cliente criado"); a implementação de referência corrompia o arquivo
  ao anexar num `customers.dat` sem newline final.

### Testes

- 122 testes (eram 69), verdes com a implementação de referência **e**
  contra os binários GnuCOBOL 3.1.2 reais, incluindo os bytes COMP-3 e
  de overpunch conferidos contra programas COBOL de verdade.

## 1.0.0

- API REST (FastAPI) sobre 4 rotinas GnuCOBOL (`CUSTINQ`, `CUSTLIST`,
  `CUSTADD`, `LOANCALC`), conversor registro⇄JSON a partir do copybook,
  JWT com escopos + API Key, logs JSON, métricas Prometheus, dashboard
  Grafana, Docker multi-estágio e suíte com implementação de referência
  do contrato.
