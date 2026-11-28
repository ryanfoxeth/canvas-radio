MODRETRO_TOOLCHAIN = $(HOME)/Library/Application Support/modretro-chromatic/toolchain/.local
GBDK_HOME ?= $(shell if test -x "$(MODRETRO_TOOLCHAIN)/gbdk/bin/lcc"; then printf '%s' "$(MODRETRO_TOOLCHAIN)/gbdk"; fi)
PYTHON ?= $(shell if test -x "$(MODRETRO_TOOLCHAIN)/pyboy-venv/bin/python"; then printf '%s' "$(MODRETRO_TOOLCHAIN)/pyboy-venv/bin/python"; else printf '%s' python3; fi)
PYBOY_PYTHON ?= $(PYTHON)
LCC = "$(if $(strip $(GBDK_HOME)),$(GBDK_HOME)/bin/lcc,lcc)"
DEFAULT_COLLECTION = build/collections/first100
COLLECTION_DIR ?= $(DEFAULT_COLLECTION)
EDITION ?= games-and-sci-fi
EDITION_SOURCES = collections/$(EDITION)/canvas_sources.json
EDITION_BUILD = build/collections/$(EDITION)
CREDITS_SNAPSHOT ?= $(wildcard collections/$(EDITION)/credits_sources.json)
ATTRACT_SNAPSHOT ?=
MANIFEST = $(COLLECTION_DIR)/assets/manifest.json
DEFAULT_MANIFEST = $(DEFAULT_COLLECTION)/assets/manifest.json
ROM = $(COLLECTION_DIR)/CanvasRadio.gbc
ENGINE = $(filter-out src/canvas_art_%.c src/canvas_catalog.c src/canvas_catalog_page_%.c src/canvas_credits_%.c src/canvas_attract_%.c,$(wildcard src/*.c)) $(wildcard src/*.h)
GENERATED = $(wildcard $(COLLECTION_DIR)/src/canvas_art_*.c $(COLLECTION_DIR)/src/canvas_catalog*.c $(COLLECTION_DIR)/src/canvas_detail_*.c $(COLLECTION_DIR)/src/canvas_credits_*.c $(COLLECTION_DIR)/src/canvas_attract_*.c $(COLLECTION_DIR)/src/canvas_catalog.inc)
CAPTURE_FLAGS = $(if $(filter $(DEFAULT_COLLECTION),$(COLLECTION_DIR)),--first-100)

.PHONY: all art capture edition fetch-edition
all: $(ROM)

$(DEFAULT_MANIFEST): tools/import_canvases.py tools/palette_seams.py assets/canvas_sources.json $(wildcard assets/similar_sources.json assets/basepaint/*.png)
	GBDK_HOME="$(GBDK_HOME)" "$(PYTHON)" tools/import_canvases.py --gallery-title --output-root "$(DEFAULT_COLLECTION)"
	touch "$@"

art: $(DEFAULT_MANIFEST)

fetch-edition:
	"$(PYTHON)" tools/fetch_collection_images.py "$(EDITION_SOURCES)" \
		$(if $(ATTRACT_SNAPSHOT),--attract-snapshot "$(ATTRACT_SNAPSHOT)")

edition:
	GBDK_HOME="$(GBDK_HOME)" "$(PYTHON)" tools/import_canvases.py \
		--source-manifest "$(EDITION_SOURCES)" --overview-filter adaptive --detail \
		--full-height-fit --fit-choices assets/fit_choices.json --gallery-title \
		$(if $(CREDITS_SNAPSHOT),--credits-snapshot "$(CREDITS_SNAPSHOT)") \
		$(if $(ATTRACT_SNAPSHOT),--attract-snapshot "$(ATTRACT_SNAPSHOT)") \
		--artwork-overrides assets/artwork_overrides.json --output-root "$(EDITION_BUILD)"
	$(MAKE) COLLECTION_DIR="$(EDITION_BUILD)"

$(ROM): $(MANIFEST) $(ENGINE) $(GENERATED) Makefile
	@if grep -Eq '^[[:space:]]*#pragma[[:space:]]+bank[[:space:]]+255([[:space:]]|$$)' $(GENERATED); then \
		printf '%s\n' 'Regenerate this collection. GBDK now reserves bank 255 as the automatic banking marker.' >&2; \
		exit 1; \
	fi
	cp $(ENGINE) "$(COLLECTION_DIR)/src/"
	$(LCC) -autobank -Wf--Werror -Wm-yC -Wm-yt0x19 -Wm-yoA -Wm-ynCANVASRADIO -Wl-j -Wm-yS -o "$@" "$(COLLECTION_DIR)/src/"*.c

capture: $(ROM)
	"$(PYBOY_PYTHON)" tools/capture_comparison.py "$(ROM)" "$(COLLECTION_DIR)/CanvasRadio-Comparison.wav" \
		--manifest "$(MANIFEST)" $(CAPTURE_FLAGS)
