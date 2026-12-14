# Arquitetura

```
Cliente web / app ──HTTPS──▶ FastAPI ──subprocess──▶ GnuCOBOL ──▶ customers.dat
                              │  ▲                      (stdin/stdout)
         JWT / API Key ───────┘  └── copybooks (.cpy) = fonte única dos layouts
                              │
                logs JSON · /metrics · /monitoring
```

| Camada | Pasta | Responsabilidade |
|---|---|---|
| Rotinas legadas | `cobol/src` | Regras de negócio e acesso aos dados |
| Layouts | `cobol/copybooks` | Contrato de bytes, lido pelo `cobc` **e** pelo Python |
| Conversor | `app/cobol/copybook.py` | registro ⇄ JSON, estrito (sem truncar, sem arredondar) |
| Runner | `app/cobol/runner.py` | processo, timeout, concorrência, `flock`, protocolo |
| Serviços | `app/services` | Tradução domínio ⇄ COBOL; status COBOL → erros HTTP |
| API | `app/routers`, `app/main.py` | Rotas, autenticação, erros padronizados |
| Observabilidade | `app/observability` | Logs JSON, métricas Prometheus, buffer de operações |

## Decisões de projeto
* **Processo por chamada** em vez de FFI/`libcob`: isolamento total (um crash do COBOL não derruba a API),
  timeout garantido (`kill`) e zero acoplamento de memória. Custo: alguns ms por chamada.
* **Copybook como contrato**: alterar um campo no `.cpy` atualiza compilador e conversor ao mesmo tempo.
* **Conversão estrita**: valor que não cabe no `PIC` → `422`, nunca truncamento silencioso. Caracteres de
  controle são rejeitados (impede injetar registros/linhas no protocolo) e copybook hostil
  (layout gigante, repetição absurda) é recusado sem alocação descontrolada.
* **Configuração que falha alto**: ambiente desconhecido, cliente malformado/duplicado, número fora
  da faixa e CORS `*` em produção derrubam a partida com `ConfigError` — degradar em silêncio
  (ex.: typo em `LB_ENV` caindo no modo demo) é o pior modo de falha.
* **Revogação por configuração**: token JWT só vale para cliente ainda presente em `LB_CLIENTS`,
  com escopos intersectados com os atuais.
* **Dinheiro**: `Decimal` ponta a ponta; só vira número JSON na serialização final.
* **PII fora dos logs**: payloads de requisição nunca são registrados.
* **Um worker Uvicorn**: métricas e buffer de operações vivem em memória por processo. Para escalar,
  use várias réplicas e o Prometheus (agrega por instância).

## Limitações conhecidas
* O arquivo `customers.dat` é *line sequential* e a busca é linear — adequado para demonstração; em
  produção aponte as rotinas para seus arquivos indexados/ DB2 reais (a API não muda).
* Swagger UI carrega seus assets de um CDN; em redes isoladas, hospede-os localmente.
* Rate limiting existe apenas no login; use um API gateway para limites por rota.
* O conversor não suporta `COMP`/`BINARY` (ordem de bytes da plataforma), `OCCURS` nem `REDEFINES`;
  `COMP-3` é suportado desde a 1.1.0.
