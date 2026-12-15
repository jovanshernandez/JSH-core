PYTHON ?= python3
TF ?= terraform
ZONE := projects/landing-zone

.PHONY: demo test observe recover archive unit

demo: observe recover

observe:
	cd projects/observability && $(PYTHON) demo.py

recover:
	cd projects/recovery && $(PYTHON) demo.py

unit:
	cd projects/observability && $(PYTHON) -m unittest discover -v
	cd projects/recovery && $(PYTHON) -m unittest discover -v

archive:
	$(TF) -chdir=$(ZONE) fmt -check -recursive
	$(TF) -chdir=$(ZONE) init -backend=false -input=false -lockfile=readonly
	$(TF) -chdir=$(ZONE) validate
	$(TF) -chdir=$(ZONE) test

test: unit archive
