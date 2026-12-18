SCH  := thermometer-c6.kicad_sch
PCB  := thermometer-c6.kicad_pcb
OUT  := out

FAB      := $(OUT)/fab
GITHASH   = $(shell git rev-parse --short HEAD)
TODAY     = $(shell date +%Y-%m-%d)
FAB_STAMP = $(GITHASH) $(TODAY)
# Revision letter comes from circuit.py (the single source of truth) so this
# echo can never disagree with what is actually on the silk.
REV       = $(shell python3 -c 'import sys; sys.path.insert(0,"generator"); import circuit; print(circuit.REV)')
FABPCB   := $(FAB)/board/$(PCB)

.PHONY: all gen erc netlist check invariants pdf svg fab clean pcb route route-pf freeroute drc pcb-img hand \
	pcb2 drc2 gerbers2 gerbers4 gate tidy

all: check pdf

gen:
	python3 generator/generate.py

$(OUT):
	mkdir -p $(OUT)

erc: gen | $(OUT)
	kicad-cli sch erc --severity-all --exit-code-violations --format json -o $(OUT)/erc.json $(SCH) \
		|| (python3 -c "import json;d=json.load(open('$(OUT)/erc.json'));[print(v['severity'],v['type'],'-',v['description'],[i.get('description') for i in v.get('items',[])]) for s in d.get('sheets',[]) for v in s.get('violations',[])]"; exit 1)
	@echo "ERC: clean"

netlist: gen | $(OUT)
	kicad-cli sch export netlist --format kicadsexpr -o $(OUT)/netlist.net $(SCH)
	python3 verify/check_netlist.py $(OUT)/netlist.net

invariants: netlist
	python3 verify/invariants.py $(OUT)/netlist.net

check: erc netlist invariants
	python3 verify/check_footprints.py
	@echo "ALL CHECKS PASSED"

pcb: netlist
	python3 generator/pcb.py

# regenerate generator/pcb_routes.py with the A* autorouter (checked in;
# slow, run explicitly), then re-render the board with the new routes.
# The re-render must happen even when the router leaves terminals unrouted,
# else the board keeps the previous pass's copper over the new placement.
route: pcb
	python3 generator/route.py; rc=$$?; python3 generator/pcb.py; exit $$rc

# PathFinder (negotiated-congestion) experiment router. Same output contract as
# `route`: regenerate generator/pcb_routes.py, then re-render the board. Stage 1
# keeps all authored copper immovable, so the render is pl.TRACKS + pcb_routes
# exactly like `route` -- no separate render path needed.
route-pf: pcb
	python3 generator/pathfind.py; rc=$$?; python3 generator/pcb.py; exit $$rc

# Freerouting DSN round-trip experiment (opens the Freerouting GUI; needs
# java + a display). Writes out/freerouting/routed-a.kicad_pcb for review --
# nothing is harvested automatically. Findings: PATHFINDER-NOTES.md (negative:
# same 12 stragglers as the greedy router; 2.2.4 crashes, use 1.9.0).
FRJAR := $(OUT)/freerouting/freerouting-1.9.0.jar
$(FRJAR):
	mkdir -p $(OUT)/freerouting
	curl -sL -o $@ https://github.com/freerouting/freerouting/releases/download/v1.9.0/freerouting-1.9.0.jar
freeroute: pcb $(FRJAR)
	python3 generator/freeroute.py --jar $(FRJAR)

drc: pcb | $(OUT)
	kicad-cli pcb drc --severity-all --exit-code-violations --schematic-parity --refill-zones \
		--format json -o $(OUT)/drc.json $(PCB) \
		|| (python3 -c "import json;d=json.load(open('$(OUT)/drc.json'));\
[print(v['severity'],v['type'],'-',v['description'],[i.get('description') for i in v.get('items',[])]) \
for k in ('violations','unconnected_items','schematic_parity') for v in d.get(k,[])]" | head -80; exit 1)
	@echo "DRC: clean"

# Fab export (rev A): render a git-hash+date-stamped standalone board into
# out/fab/, strict-DRC-gate the stamped board, and emit JLCPCB gerbers + drill +
# placement. Refuses a dirty tree so the "rev A <hash> <date>" silk stamp names
# the exact committed source (FAB_FORCE=1 warns instead of failing). The fab DRC
# is the full-severity run on the *stamped* board (what actually ships) gated by
# `drc_summary --gate-fab` (REAL=0 AND DEFERRED=0; every remaining violation must
# be explicitly waived by a scoped rule -- currently NONE, since the J3
# edge-launch copper_edge_clearance waiver was deleted with the 2026-07-20 datum
# respin that removed its cause). `git checkout -- $(PCB)` is a defensive restore of the
# committed board against any stray non-byte-stable zone-fill noise before the
# tree-clean guard, so only real source changes trip it.
fab: check
	@git checkout -- $(PCB)
	@git diff --quiet && git diff --cached --quiet || \
	  { [ "$(FAB_FORCE)" = "1" ] && echo "fab: WARNING dirty tree, stamp $(GITHASH) is a lie" || \
	    { echo "fab: dirty git tree -- commit first (FAB_FORCE=1 to override)"; exit 1; }; }
	python3 verify/check_pcb.py
	rm -rf $(FAB) generator/__pycache__
	mkdir -p $(FAB)/board $(FAB)/gerbers
	PYTHONDONTWRITEBYTECODE=1 FAB_STAMP="$(FAB_STAMP)" PCB_OUT_DIR=$(FAB)/board \
	  python3 generator/pcb.py
	cp $(SCH) thermometer-c6.kicad_pro $(FAB)/board/
	kicad-cli pcb drc --severity-all --schematic-parity --refill-zones \
	  --format json -o $(FAB)/drc.json $(FABPCB)
	python3 verify/drc_summary.py --gate-fab $(FAB)/drc.json
	python3 verify/check_pcb.py $(FABPCB)
	kicad-cli pcb export gerbers \
	  --layers Edge.Cuts,F.Cu,In1.Cu,In2.Cu,B.Cu,F.Mask,B.Mask,F.SilkS,B.SilkS,F.Paste,B.Paste \
	  --subtract-soldermask --check-zones -o $(FAB)/gerbers/ $(FABPCB)
	kicad-cli pcb export drill --format excellon --excellon-units mm \
	  --excellon-zeros-format decimal --excellon-oval-format alternate \
	  --drill-origin absolute --generate-map --map-format gerberx2 \
	  -o $(FAB)/gerbers/ $(FABPCB)
	kicad-cli pcb export pos --format csv --units mm --side front \
	  -o $(FAB)/pos-raw.csv $(FABPCB)
	PYTHONDONTWRITEBYTECODE=1 python3 generator/fab_cpl.py $(FABPCB) \
	  -o $(FAB)/thermometer-c6-cpl.csv --checklist $(FAB)/rotation-checklist.md
	cp bom/thermometer-c6-bom.csv $(FAB)/
	cd $(FAB)/gerbers && python3 -m zipfile -c ../thermometer-c6-gerbers-$(GITHASH)-$(TODAY).zip *
	PYTHONDONTWRITEBYTECODE=1 python3 verify/check_fab.py $(FAB) --stamp "$(FAB_STAMP)"
	@echo "FAB EXPORT OK: $(FAB) (stamp: rev $(REV) $(FAB_STAMP))"

# Quote bundles: gerbers + drill for the 4-layer board and the 2-layer pricing
# variant, zipped for a fab quote form. Same export flags as `fab`, unstamped
# and ungated: for pricing only, never for an order (`make fab` is the order).
# The 2-layer variant (PCB_LAYERS=2, pcb_layout.LAYERS) renders into out/2layer/
# and never touches the committed board.
L2       := $(OUT)/2layer
L2PCB    := $(L2)/$(PCB)
L4       := $(OUT)/4layer
GBR_2L   := Edge.Cuts,F.Cu,B.Cu,F.Mask,B.Mask,F.SilkS,B.SilkS,F.Paste,B.Paste
GBR_4L   := Edge.Cuts,F.Cu,In1.Cu,In2.Cu,B.Cu,F.Mask,B.Mask,F.SilkS,B.SilkS,F.Paste,B.Paste

# $(call gerbers,LAYERS,BOARD,DIR,ZIP): export into DIR/gerbers/, zip as ZIP
define gerbers
	rm -rf $(3)/gerbers $(4)
	mkdir -p $(3)/gerbers
	kicad-cli pcb export gerbers --layers $(1) \
	  --subtract-soldermask --check-zones -o $(3)/gerbers/ $(2)
	kicad-cli pcb export drill --format excellon --excellon-units mm \
	  --excellon-zeros-format decimal --excellon-oval-format alternate \
	  --drill-origin absolute --generate-map --map-format gerberx2 \
	  -o $(3)/gerbers/ $(2)
	cd $(3)/gerbers && python3 -m zipfile -c $(abspath $(4)) *
	@echo "GERBERS: $(4)"
endef

# The project file carries the board's design rules and DRC severities; a
# PCB_OUT_DIR render does not write one, so the variant gets a copy.
# The schematic and a local.3dmodels symlink ride along, as in `hand`, so the
# GUI's DRC parity test and 3D viewer work there; pcb.py writes the
# fp-lib-table itself.
pcb2: netlist
	mkdir -p $(L2)
	cp thermometer-c6.kicad_pro $(L2)/
	PYTHONDONTWRITEBYTECODE=1 PCB_LAYERS=2 PCB_OUT_DIR=$(L2) python3 generator/pcb.py
	cp $(SCH) $(L2)/
	ln -sfn ../../local.3dmodels $(L2)/local.3dmodels

drc2: pcb2 | $(OUT)
	kicad-cli pcb drc --severity-all --exit-code-violations --schematic-parity --refill-zones \
		--format json -o $(OUT)/drc2.json $(L2PCB) \
		|| (python3 -c "import json;d=json.load(open('$(OUT)/drc2.json'));\
[print(v['severity'],v['type'],'-',v['description'],[i.get('description') for i in v.get('items',[])]) \
for k in ('violations','unconnected_items','schematic_parity') for v in d.get(k,[])]" | head -80; exit 1)
	@echo "DRC2: clean"

# The board gate: every check a copper or placement change must pass, on the
# 4-layer board and on the 2-layer variant. Order matters: the rule checks
# read the board `pcb` renders and drc_summary digests the json `drc` writes.
# A change can pass on 4 layers and fail on the variant, whose back-side pour
# is its only ground plane (pcb-edit skill).
gate: check
	rm -rf generator/__pycache__
	$(MAKE) --no-print-directory drc
	python3 verify/drc_summary.py --gate
	python3 verify/check_pcb.py
	python3 verify/via_rules.py
	python3 verify/track_rules.py
	python3 verify/hand_diff.py $(PCB)
	$(MAKE) --no-print-directory drc2
	PCB_LAYERS=2 python3 verify/check_pcb.py $(L2PCB)
	PCB_LAYERS=2 python3 verify/via_rules.py $(L2PCB)
	PCB_LAYERS=2 python3 verify/track_rules.py $(L2PCB)
	@echo "GATE: clean (4-layer board and 2-layer variant)"

# Mechanical trace clean-up, each move gated on both variants (trace-tidy
# skill). Slow: one render + DRC pair per candidate batch. Rerun until the
# three summaries accept nothing, then `make gate` and commit.
tidy:
	PYTHONDONTWRITEBYTECODE=1 python3 generator/straighten.py
	PYTHONDONTWRITEBYTECODE=1 python3 generator/straighten.py --layout
	PYTHONDONTWRITEBYTECODE=1 python3 generator/straighten.py --vias
	PYTHONDONTWRITEBYTECODE=1 python3 generator/straighten.py --sigvias
	PYTHONDONTWRITEBYTECODE=1 python3 generator/straighten.py
	python3 verify/tidy_survey.py

gerbers2: pcb2
	$(call gerbers,$(GBR_2L),$(L2PCB),$(L2),$(L2)/thermometer-c6-2layer-gerbers.zip)

gerbers4: pcb
	$(call gerbers,$(GBR_4L),$(PCB),$(L4),$(L4)/thermometer-c6-4layer-gerbers.zip)

# GUI hand-routing copy (HAND-ROUTING.md step 1). Run `make pcb` first.
#
# The .kicad_dru MUST come along: without it the GUI -- and any kicad-cli drc
# run from this directory -- silently loses every scoped waiver rule and
# reports violations the real board does not have (68 vs 7, observed).
#
# local.3dmodels is SYMLINKED, not copied: the board stores its model paths as
# ${KIPRJMOD}/local.3dmodels/<part>.step, and KIPRJMOD resolves to whichever
# directory holds the .kicad_pro -- so in out/hand/ the local STEP models go
# unresolved and the 3D viewer falls back to bare pads. A symlink fixes that
# without duplicating the files or baking an absolute path into the board.
#
# The schematic rides along so the GUI's DRC can run its parity test, and the
# fp-lib-table with a local.pretty symlink so ${KIPRJMOD}/local.pretty resolves
# there and DRC finds the project-local footprint library.
#
# Refuses if the existing copy is newer than the generated board, since that
# means un-harvested GUI edits. FORCE=1 discards them. Refuses outright while
# KiCad holds a lock file in the copy's directory: the GUI has it open.
hand: | $(OUT)
	@if ls -A $(OUT)/hand 2>/dev/null | grep -q '\.lck$$'; then \
	  echo "REFUSING: KiCad has $(OUT)/hand open (lock file present)."; \
	  echo "  Save and close it there first; FORCE does not override this."; \
	  exit 1; \
	fi
	@if [ -e $(OUT)/hand/$(PCB) ] && [ $(OUT)/hand/$(PCB) -nt $(PCB) ] && [ -z "$(FORCE)" ]; then \
	  echo "REFUSING: $(OUT)/hand/$(PCB) is newer than $(PCB)."; \
	  echo "  It may hold un-harvested GUI edits, which this would overwrite."; \
	  echo "  Harvest first (HAND-ROUTING.md step 3), or re-run with FORCE=1."; \
	  exit 1; \
	fi
	mkdir -p $(OUT)/hand
	cp $(PCB) $(SCH) thermometer-c6.kicad_pro thermometer-c6.kicad_dru \
	  fp-lib-table $(OUT)/hand/
	ln -sfn ../../local.3dmodels $(OUT)/hand/local.3dmodels
	ln -sfn ../../local.pretty $(OUT)/hand/local.pretty
	@echo "HAND COPY READY: $(OUT)/hand/$(PCB) (schematic, DRU, local footprints + 3D models linked)"

pcb-img: pcb | $(OUT)
	kicad-cli pcb export svg --mode-multi --layers F.Cu,B.Cu,Edge.Cuts,F.SilkS,B.SilkS,F.Fab -o $(OUT)/pcb-svg $(PCB)
	kicad-cli pcb render --side top -o $(OUT)/pcb-top.png $(PCB)
	kicad-cli pcb render --side bottom -o $(OUT)/pcb-bottom.png $(PCB)

pdf: gen | $(OUT)
	kicad-cli sch export pdf -o $(OUT)/$(basename $(SCH)).pdf $(SCH)

svg: gen | $(OUT)
	kicad-cli sch export svg -o $(OUT)/svg $(SCH)

clean:
	rm -rf $(OUT)
