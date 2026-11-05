
COMPOSE = docker compose -f docker-compose.app.yml -f docker-compose.db.yml -f docker-compose.migrate.yml
DEV_COMPOSE = docker compose -f docker-compose.dev.yml
API     = http://localhost:8000



.PHONY: help initialize fresh docs start stop wait build restart dev ps reset env wait logs shell psql \
        seed seed-today test \




help: ## show this list
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  make %-14s %s\n", $$1, $$2}'



initialize: build start wait ## build, initialize everything, and wait until it is ready

fresh: reset initialize ## delete the database and initialize clean

docs: ## open the API docs in your browser
	bash tools/open.sh $(API)/docs



start: ## build and initialize everything in the background
	$(COMPOSE) up -d

stop: ## stop everything, keep the data
	$(COMPOSE) stop

wait: ## wait until the API is ready
	API=$(API) bash tools/wait.sh



restart: ## restart the API and both workers
	$(COMPOSE) restart $(service)

build: ## rebuild the images without starting
	$(COMPOSE) build

dev: ## enhance development by enabling auto-reload for apis and db port exposure
	$(DEV_COMPOSE) up -d



ps: ## show what is running
	$(COMPOSE) ps

reset: ## stop everything and DELETE the database
	$(COMPOSE) down --volumes


env: ## create .env from .env.example if it is missing
	@test -f .env || cp .env.example .env

generate-key: ## generate any key needed for the system (master, admin, normal)
	$(COMPOSE) run --rm app python -m tools.generate_keys



logs: ## follow the logs (make logs service=app for one service)
	$(COMPOSE) logs --follow --tail=100 $(service)

shell: ## open a shell inside the API container
	$(COMPOSE) exec app bash

psql: ## open a Postgres prompt
	$(COMPOSE) exec postgres psql --username ledgerline --dbname ledgerline



# data 

seed: ## load the BrightDesk sample company
	$(COMPOSE) run --rm app python -m tools.seed_brightdesk

seed-today: ## same as seed, but dated today, so "expires in 24 days" stays true
	$(COMPOSE) run --rm app python -m tools.seed_brightdesk --as-of today



test: ## run the tests (locally) that need no database 
	set -a && source .env && set +a  && pytest tests/test_units.py tests/test_metrics.py tests/test_brightdesk_seed.py -k "not real_database" -q
