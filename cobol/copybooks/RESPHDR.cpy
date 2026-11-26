*> ============================================================
*> RESPHDR - Cabeçalho padrão de resposta (72 bytes)
*>
*> Toda rotina COBOL do LegacyBridge imprime esta linha primeiro.
*> As linhas seguintes (se houver) são registros de detalhe.
*>
*>   RESP-STATUS   00 sucesso | 04 não encontrado | 08 validação
*>                 12 conflito | 99 erro técnico
*> ============================================================
01 RESPONSE-HEADER.
   05 RESP-STATUS        PIC X(2).
   05 RESP-MESSAGE       PIC X(60).
   05 RESP-COUNT         PIC 9(4).
   05 RESP-TOTAL         PIC 9(6).
