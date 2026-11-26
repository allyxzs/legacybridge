*> Requisição de CUSTLIST - listagem paginada (10 bytes)
*>   REQ-LIMIT   0 = padrão (20), máximo 100
*>   REQ-STATUS  branco = todos | A | I | B
01 CUSTLIST-REQUEST.
   05 REQ-OFFSET         PIC 9(6).
   05 REQ-LIMIT          PIC 9(3).
   05 REQ-STATUS         PIC X(1).
