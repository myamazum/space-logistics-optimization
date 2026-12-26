PYTHON ?= python3
INTERFACE_ROOT ?= ../gmcnf-interface
CPN_ROOT ?= ../cpn-z3-solver-dev

.PHONY: research-release
research-release:
	$(MAKE) -C "$(INTERFACE_ROOT)" research-release \
		PYTHON="$(PYTHON)" \
		SLO_ROOT="$(CURDIR)" \
		CPN_ROOT="$(abspath $(CPN_ROOT))"
