*> ============================================================
*> CUSTDOC - Consulta de cliente por documento (CPF/CNPJ)
*>
*> Contrato (veja docs/COBOL_CONTRACT.md):
*>   stdin  : 1 linha com REQ-CUSTDOC.cpy
*>   stdout : RESPHDR.cpy + (0 ou 1) linha CUSTREC.cpy
*>   env    : LB_CUSTOMER_FILE = caminho do arquivo de clientes
*>
*> O documento é a chave natural que os sistemas chamadores
*> conhecem; o ID interno continua sendo o do CUSTINQ.
*> ============================================================
IDENTIFICATION DIVISION.
PROGRAM-ID. CUSTDOC.

ENVIRONMENT DIVISION.
INPUT-OUTPUT SECTION.
FILE-CONTROL.
    SELECT CUSTOMER-FILE
        ASSIGN TO DYNAMIC WS-CUSTOMER-PATH
        ORGANIZATION IS LINE SEQUENTIAL
        FILE STATUS IS WS-FILE-STATUS.

DATA DIVISION.
FILE SECTION.
FD  CUSTOMER-FILE.
01  CUSTOMER-FILE-RECORD        PIC X(101).

WORKING-STORAGE SECTION.
01  WS-CUSTOMER-PATH            PIC X(256) VALUE SPACES.
01  WS-FILE-STATUS              PIC X(2)   VALUE SPACES.
01  WS-INPUT-LINE               PIC X(80)  VALUE SPACES.
01  WS-EOF                      PIC X      VALUE "N".
    88 END-OF-FILE                         VALUE "Y".
01  WS-FOUND                    PIC X      VALUE "N".
    88 CUSTOMER-FOUND                      VALUE "Y".
01  WS-REQUEST-OK               PIC X      VALUE "N".
    88 REQUEST-IS-VALID                    VALUE "Y".
01  WS-DOC-LENGTH               PIC 9(2)   VALUE 0.
01  WS-IDX                      PIC 9(2)   VALUE 0.
01  WS-DOC-VALID                PIC X      VALUE "Y".
    88 DOCUMENT-IS-VALID                   VALUE "Y".

COPY REQ-CUSTDOC.
COPY RESPHDR.
COPY CUSTREC.

PROCEDURE DIVISION.
0000-MAIN.
    PERFORM 1000-INITIALIZE
    PERFORM 2000-READ-REQUEST
    IF REQUEST-IS-VALID
        PERFORM 3000-SEARCH-CUSTOMER
    END-IF
    PERFORM 9000-RESPOND
    STOP RUN.

1000-INITIALIZE.
    ACCEPT WS-CUSTOMER-PATH FROM ENVIRONMENT "LB_CUSTOMER_FILE"
    IF WS-CUSTOMER-PATH = SPACES
        MOVE "data/customers.dat" TO WS-CUSTOMER-PATH
    END-IF
    INITIALIZE RESPONSE-HEADER
    INITIALIZE CUSTOMER-RECORD.

2000-READ-REQUEST.
    ACCEPT WS-INPUT-LINE
    MOVE WS-INPUT-LINE TO CUSTDOC-REQUEST
    PERFORM 2100-VALIDATE-DOCUMENT
    IF DOCUMENT-IS-VALID
        SET REQUEST-IS-VALID TO TRUE
    ELSE
        MOVE "08" TO RESP-STATUS
        MOVE "DOCUMENT MUST BE 11 OR 14 DIGITS" TO RESP-MESSAGE
    END-IF.

2100-VALIDATE-DOCUMENT.
*> Documento válido: 11 ou 14 dígitos, resto em branco.
    MOVE 0 TO WS-DOC-LENGTH
    MOVE "Y" TO WS-DOC-VALID
    PERFORM VARYING WS-IDX FROM 1 BY 1 UNTIL WS-IDX > 14
        IF REQ-DOCUMENT (WS-IDX:1) IS NUMERIC
            IF WS-DOC-LENGTH < WS-IDX - 1
*>               dígito depois de branco: documento furado
                MOVE "N" TO WS-DOC-VALID
            END-IF
            ADD 1 TO WS-DOC-LENGTH
        ELSE
            IF REQ-DOCUMENT (WS-IDX:1) NOT = SPACE
                MOVE "N" TO WS-DOC-VALID
            END-IF
        END-IF
    END-PERFORM
    IF WS-DOC-LENGTH NOT = 11 AND WS-DOC-LENGTH NOT = 14
        MOVE "N" TO WS-DOC-VALID
    END-IF.

3000-SEARCH-CUSTOMER.
    OPEN INPUT CUSTOMER-FILE
    IF WS-FILE-STATUS NOT = "00"
        MOVE "99" TO RESP-STATUS
        STRING "CUSTOMER FILE OPEN ERROR, FILE STATUS "
               WS-FILE-STATUS
               DELIMITED BY SIZE
               INTO RESP-MESSAGE
        END-STRING
        MOVE 12 TO RETURN-CODE
    ELSE
        PERFORM UNTIL END-OF-FILE OR CUSTOMER-FOUND
            READ CUSTOMER-FILE INTO CUSTOMER-RECORD
                AT END
                    SET END-OF-FILE TO TRUE
                NOT AT END
                    IF CUST-ID IS NUMERIC
                        IF CUST-DOCUMENT = REQ-DOCUMENT
                            SET CUSTOMER-FOUND TO TRUE
                        END-IF
                    END-IF
            END-READ
        END-PERFORM
        CLOSE CUSTOMER-FILE
        IF CUSTOMER-FOUND
            MOVE "00" TO RESP-STATUS
            MOVE "OK" TO RESP-MESSAGE
            MOVE 1 TO RESP-COUNT
            MOVE 1 TO RESP-TOTAL
        ELSE
            MOVE "04" TO RESP-STATUS
            MOVE "CUSTOMER NOT FOUND" TO RESP-MESSAGE
        END-IF
    END-IF.

9000-RESPOND.
    DISPLAY RESPONSE-HEADER
    IF CUSTOMER-FOUND
        DISPLAY CUSTOMER-RECORD
    END-IF.
