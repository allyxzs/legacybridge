*> ============================================================
*> CUSTREC - Registro de cliente (101 bytes)
*>
*> Usado pelo arquivo customers.dat e pelas linhas de detalhe
*> de CUSTINQ, CUSTLIST e CUSTADD.
*>
*>   CUST-STATUS   A ativo | I inativo | B bloqueado
*>   CUST-SINCE    data de cadastro (AAAAMMDD)
*> ============================================================
01 CUSTOMER-RECORD.
   05 CUST-ID            PIC 9(6).
   05 CUST-NAME          PIC X(30).
   05 CUST-DOCUMENT      PIC X(14).
   05 CUST-EMAIL         PIC X(30).
   05 CUST-BALANCE       PIC S9(9)V99 SIGN IS LEADING SEPARATE.
   05 CUST-STATUS        PIC X(1).
   05 CUST-SINCE         PIC 9(8).
