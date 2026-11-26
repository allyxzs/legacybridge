# Contrato Python ⇄ COBOL

Cada rotina é um **executável GnuCOBOL** que fala um protocolo de texto de largura fixa. Sem sockets, sem
bibliotecas proprietárias: apenas `stdin`, `stdout` e variáveis de ambiente.

```
          1 linha                          1 cabeçalho + N detalhes
Python ───────────▶ stdin  [ rotina COBOL ] stdout ───────────▶ Python
 encode(REQ-*.cpy)                               decode(RESPHDR.cpy, CUSTREC.cpy…)
```

## Entrada
Uma linha de largura fixa, definida por `cobol/copybooks/REQ-<PROGRAMA>.cpy`.

## Saída
1. **Cabeçalho** (`RESPHDR.cpy`, 72 bytes): `status(2) mensagem(60) count(4) total(6)`.
2. **`count` linhas de detalhe** (somente se `status = 00`).

| Status | Significado | HTTP |
|:------:|-------------|:----:|
| `00` | Sucesso | 200 / 201 |
| `04` | Não encontrado | 404 |
| `08` | Validação (regra de negócio) | 422 |
| `12` | Conflito (ex.: documento duplicado) | 409 |
| `99` | Erro técnico (também `RETURN-CODE ≠ 0`) | 502 |

Qualquer saída fora do contrato (status desconhecido, número de linhas diferente de `count`, linha com
caracteres inválidos) vira `CobolProtocolError` → **502** + registro em `errors.log`.

## Ambiente
`LB_CUSTOMER_FILE` — caminho do arquivo de clientes (`ASSIGN TO DYNAMIC`).

## Concorrência
Rotinas marcadas com `writes=True` (ex.: `CUSTADD`) são executadas sob `flock` exclusivo, inclusive entre
processos. Leituras rodam em paralelo, limitadas por `LB_MAX_CONCURRENCY`.

## Publicando uma nova rotina
1. Crie `cobol/copybooks/REQ-MINHAROTINA.cpy` (e, se houver detalhe, o copybook de saída).
2. Escreva `cobol/src/minharotina.cob` (copie `loancalc.cob` como modelo): `ACCEPT` da linha, `DISPLAY` do
   `RESPONSE-HEADER` e dos detalhes.
3. Registre em `app/cobol/programs.py`.
4. Crie o serviço/rota em `app/services` e `app/routers`, e a implementação de referência em
   `tests/reference_cobol.py` para o teste de contrato.

## Tipos de campo suportados pelo conversor
`PIC X(n)`, `9(n)`, `S9(n)V9(m)`, `SIGN IS LEADING|TRAILING SEPARATE`, sinal *overpunch*, grupos aninhados e
`FILLER`. **Não suportado:** `COMP`/`COMP-3`, `OCCURS`, `REDEFINES`, figuras editadas — falham com erro claro.
Para arquivos binários/EBCDIC, converta-os para texto na origem (ou estenda `copybook.py`).
