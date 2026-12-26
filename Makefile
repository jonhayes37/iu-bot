# docker login -u jonhayes37
.PHONY: upgrade-deps upgrade-deps-dry-run ensure-docker build-push db-snapshot

IMAGE := jonhayes37/iu-bot
# Every push is also tagged with the commit, so a bad release can be rolled back to a known tag.
VERSION := $(shell git rev-parse --short HEAD)

# Re-pins every outdated direct dependency (runtime and dev), then refreshes the transitive ones.
upgrade-deps:
	python3 scripts/upgrade_dependencies.py

# Only list what upgrade-deps would change.
upgrade-deps-dry-run:
	python3 scripts/upgrade_dependencies.py --dry-run

ensure-docker:
	@docker info >/dev/null 2>&1 || colima start

build-push: ensure-docker
	docker build --platform linux/amd64 -t iu-bot .
	docker tag iu-bot $(IMAGE)
	docker tag iu-bot $(IMAGE):$(VERSION)
	docker push $(IMAGE)
	docker push $(IMAGE):$(VERSION)
	@echo "Pushed $(IMAGE):latest and $(IMAGE):$(VERSION)"

# Where the stats snapshot comes from: NAS (SSH address at home), NAS_REMOTE (the same over Tailscale) and
# CONTAINER, set in a git-ignored file
-include stats/data/nas.mk
CONTAINER ?= IUBot
# REMOTE=true connects over Tailscale, for when you're not on the home network
SNAPSHOT_SERVER_NAME := $(if $(filter true 1,$(REMOTE)),NAS_REMOTE,NAS)
SNAPSHOT_SERVER := $($(SNAPSHOT_SERVER_NAME))

# Copies every database to stats/data/db/, for the stats and for checking their state. Read-only: see stats/snapshot.py.
# Away from home: make db-snapshot REMOTE=true
db-snapshot:
	@test -n "$(SNAPSHOT_SERVER)" || { echo "Set $(SNAPSHOT_SERVER_NAME) in stats/data/nas.mk first (see stats/README.md)"; exit 1; }
	uv run python -m stats.snapshot $(SNAPSHOT_SERVER) $(CONTAINER)
