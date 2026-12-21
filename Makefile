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

# Where the stats snapshot comes from: NAS (SSH address) and CONTAINER, set in a git-ignored file
-include stats/data/nas.mk
CONTAINER ?= IUBot

# Copies every database to stats/data/db/, for the stats and for checking their state. Read-only: see stats/snapshot.py.
db-snapshot:
	@test -n "$(NAS)" || { echo "Set NAS first, e.g. echo 'NAS := root@192.168.0.10' > stats/data/nas.mk"; exit 1; }
	uv run python -m stats.snapshot $(NAS) $(CONTAINER)
