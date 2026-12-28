RUN := uv run --locked --group build-tools
OUT := ../../dist/tools/ticket-adapter
WORK := build/standalone

.PHONY: build lint test clean bootstrap sync lock package

bootstrap: sync

sync:
	uv sync --extra dev --group build-tools

lock:
	uv lock

build:
	mkdir -p $(WORK) $(OUT)
	$(RUN) python -m PyInstaller --noconfirm --onefile --log-level WARN \
		--name ticket-adapter --distpath $(OUT) --workpath $(WORK)/work \
		--specpath $(WORK) --paths src --collect-submodules markdown.extensions \
		--copy-metadata markdown standalone.py
	rm -rf $(OUT)/skills
	cp -R skills $(OUT)/skills
	test -s $(OUT)/skills/ticket-management/SKILL.md

lint:
	$(RUN) ruff check --select E4,E7,E9,F src tests standalone.py

test:
	PLANE_BACKEND=mock $(RUN) --extra dev python -m pytest tests

package:
	uv build --out-dir ../../dist

clean:
	rm -rf $(WORK) $(OUT)