COBC       ?= cobc
COBOL_SRC  := $(wildcard cobol/src/*.cob)
COBOL_BINS := $(patsubst cobol/src/%.cob,cobol/bin/%,$(COBOL_SRC))

.PHONY: cobol run test test-real verify seed up monitoring down logs clean

cobol: $(COBOL_BINS)  ## compila as rotinas COBOL (requer GnuCOBOL)

cobol/bin/%: cobol/src/%.cob $(wildcard cobol/copybooks/*.cpy)
	@mkdir -p cobol/bin
	$(COBC) -x -free -Wall -I cobol/copybooks -o $@ $<

run: cobol  ## API local em http://localhost:8000/docs
	uvicorn app.main:create_app --factory --reload --port 8000

test:  ## testes com o COBOL de referência (sem GnuCOBOL)
	pytest

test-real: cobol  ## os mesmos testes contra os binários GnuCOBOL reais
	LB_TEST_REAL_COBOL=1 pytest

verify:  ## lint + testes (o mesmo portão da CI)
	ruff check app tests scripts
	pytest

seed:  ## regenera cobol/data/customers.dat
	python scripts/seed_data.py

up:  ## sobe a API em Docker
	docker compose up --build -d

monitoring:  ## API + Prometheus + Grafana
	docker compose --profile monitoring up --build -d

down:
	docker compose --profile monitoring down

logs:
	docker compose logs -f api

clean:
	rm -rf cobol/bin/* logs .pytest_cache
