*> Requisição de LOANCALC - simulação de financiamento (22 bytes)
*>   REQ-ANNUAL-RATE   taxa nominal anual em % (ex.: 012.5000 = 12,5%)
*>   REQ-MONTHS        prazo em meses (1 a 360)
01 LOANCALC-REQUEST.
   05 REQ-PRINCIPAL      PIC S9(9)V99 SIGN IS LEADING SEPARATE.
   05 REQ-ANNUAL-RATE    PIC 9(3)V9(4).
   05 REQ-MONTHS         PIC 9(3).
