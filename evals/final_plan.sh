#!/usr/bin/env bash
# Final evaluation: one prioritized, resumable script. Plan and estimates: evals/findings/final_execution_plan.md
# Run in the Codespace from the repo root (keys come from .env and are never printed).
#
#   bash evals/final_plan.sh 0          # free: verification, item lists, full dry run of every phase's chain
#   bash evals/final_plan.sh 1          # PAID pilot (21 items x 8 configs + S) -> projection for phases 2-3. STOP and review.
#   bash evals/final_plan.sh 2          # PAID layer 1: all 1,104 questions x A, B, C5, C1 x 1 trial
#   bash evals/final_plan.sh 3          # PAID layer 2: 240 questions x A, A2, B, C1, C2, C2R1, C5, C6 x 3 trials (+ S)
#   bash evals/final_plan.sh 4          # PAID Score 2 quality judge on layers 1 and 2 (cached per answer)
#   bash evals/final_plan.sh 5          # PAID validator experiments (ai, combined) + free recovery analysis
#   bash evals/final_plan.sh 6          # free: final reports, manifest, calibration sheets
#   bash evals/final_plan.sh 7          # optional PAID: reasoning-effort sensitivity + judge bias probes
#   DRY=1 bash evals/final_plan.sh N    # any phase with scripted answers, no API calls (dryrun-* folders)
#
# FAST PLAN (about 1.5-2 h wall, about 10 min of your attention; plan section 7): one process per configuration,
# all in parallel, on the 240-question set only.
#   bash evals/final_plan.sh 0          # free checks (~2 min)
#   bash evals/final_plan.sh f1         # PAID pilot, parallel (~5 min): checks errors and rate limits
#   bash evals/final_plan.sh f2         # PAID 240 questions x 7-8 configs x 3 trials + S, parallel (~60-90 min)
#   bash evals/final_plan.sh f3         # PAID Score 2 in parallel (~10 min), then merge + all reports (free)
#   bash evals/final_plan.sh status     # progress of every parallel folder (run from a second window)
#
# Settings (env): EFFORT (one reasoning effort for every component of every system; default none), CONC
# (same concurrency for every config, for comparable latency), TOTAL_TOKENS (cumulative cap over every paid
# command, spend ledger), and per-phase caps below. Every paid phase asks you to type RUN first.
# Resume: re-run the same phase; finished runs, judgments and quality scores are skipped.
# Monitor from a second terminal:
#   watch -n 30 python -m evals.status evals/results/final-l1        # progress, failures, tokens, latency
#   tail -f evals/results/final_plan.log
set -euo pipefail
cd "$(dirname "$0")/.."

PHASE="${1:-}"
EFFORT="${EFFORT:-none}"
CONC="${CONC:-6}"
TOTAL_TOKENS="${TOTAL_TOKENS:-400000000}"   # hard ceiling across all phases; lower it once the pilot has measured
PILOT_TOKENS="${PILOT_TOKENS:-8000000}"
L1_TOKENS="${L1_TOKENS:-150000000}"         # set to ~1.5x the pilot projection for phase 2
L2_TOKENS="${L2_TOKENS:-200000000}"         # set to ~1.5x the pilot projection for phase 3
JUDGE_TOKENS="${JUDGE_TOKENS:-2000000}"     # Score 2 judge on the pilot (the J5 claim judge has no bank items: no rubrics)
QUALITY_TOKENS="${QUALITY_TOKENS:-40000000}"
VALIDATOR_TOKENS="${VALIDATOR_TOKENS:-1000000}"
OPT_TOKENS="${OPT_TOKENS:-50000000}"

BANK=evals/dataset_v3_bank.yaml
R=evals/results
DRY="${DRY:-0}"
if [ "$DRY" = 1 ]; then D="--dry-run"; P="dryrun-"; else D=""; P=""; fi
PILOT=$R/${P}final-pilot; L1=$R/${P}final-l1; L2=$R/${P}final-l2; L2S=$R/${P}final-l2-S
OPT=$R/${P}final-effort-medium
LOG=$R/${P}final_plan.log
mkdir -p "$R"
CAP="--max-total-tokens $TOTAL_TOKENS"
E="--reasoning-effort $EFFORT"
RUN="python -m evals.run $D --dataset $BANK --concurrency $CONC $E"
FAST=$R/${P}final-fast; PER_CONFIG_TOKENS="${PER_CONFIG_TOKENS:-40000000}"
FAST_CONFIGS="A B C1 C2 C2R1 C5 C6"

say()  { echo "[$(date +%H:%M:%S)] $*" | tee -a "$LOG"; }
step() { say "▶ $*"; "$@" 2>&1 | tee -a "$LOG"; }
approve() {
  [ "$DRY" = 1 ] && return 0
  echo; echo "PAID STEP: $1"; echo "Reasoning effort $EFFORT, concurrency $CONC, cumulative cap $TOTAL_TOKENS tokens."
  read -r -p "Type RUN to continue, anything else to stop: " ok
  [ "$ok" = RUN ] || { say "stopped before: $1"; exit 0; }
}
clean_tree() {   # results must come from a committed, pushed commit (meta.json records it)
  if [ -n "$(git status --porcelain -- . ':(exclude)evals/results')" ]; then
    git status --short -- . ':(exclude)evals/results'
    say "Working tree has uncommitted code. Commit and push first, so meta.json names a reproducible commit."; exit 1
  fi
  [ "$DRY" = 1 ] || [ -n "$(git branch -r --contains HEAD)" ] || { say "HEAD is not pushed. Push it first."; exit 1; }
  say "commit $(git rev-parse HEAD)"
}
keys() {
  [ "$DRY" = 1 ] && return 0
  python - <<'EOF'
from agent import loop; import os, sys
loop._load_env()
ok = bool(os.environ.get("OPENAI_API_KEY"))
print("OPENAI_API_KEY:", "set" if ok else "MISSING")
sys.exit(0 if ok else 1)
EOF
}
spent() { python - <<EOF | tee -a "$LOG"
from evals.budget import ledger_totals; t = ledger_totals()
print(f"cumulative spend: {t['tokens']:,} tokens over {t['entries']} commands (cap $TOTAL_TOKENS); cost: {t['cost_usd']}")
EOF
}
grade_report() {   # Score 1 + Score 3 (+ Score 2 once scored); intermediate reports after every phase
  step python -m evals.grade "$1"
  step python -m evals.bank_report "$1" --out "$1/bank_report"
  step python -m evals.report "$1"
  say "intermediate reports: $1/bank_report/report.md and $1/report.md"
}
a2_ok() {         # A2 only where its data block exists for every answer item; else it would be A under another name
  python - <<'EOF2'
import sys
from evals import dataset; from evals.context import build
ids = set(open("evals/final/layer2_items.txt").read().split())
items = [i for i in dataset.load("evals/dataset_v3_bank.yaml") if i.id in ids and i.disposition == "answer"]
sys.exit(0 if all(not build(i).startswith("No data") for i in items) else 1)
EOF2
}
par_run() {      # par_run BASE ITEMS_FILE TRIALS CONFIG...: one background process per config, own folder and log
  local base=$1 list=$2 trials=$3; shift 3
  mkdir -p "$base"; local pids=() names=()
  for c in "$@"; do
    say "start $c -> $base/$c (log $base/$c.log)"
    python -m evals.run $D --dataset $BANK --concurrency $CONC $E --items $(cat $list) --configs $c \
      --trials $trials --out $base/$c --max-tokens $PER_CONFIG_TOKENS $CAP > $base/$c.log 2>&1 &
    pids+=($!); names+=($c)
  done
  local failed=0
  for i in "${!pids[@]}"; do
    if wait "${pids[$i]}"; then say "${names[$i]} finished: $(grep -c '"status": "ok"' $base/${names[$i]}/runs.jsonl) ok runs"
    else say "${names[$i]} FAILED (see $base/${names[$i]}.log); re-run this phase to resume"; failed=1; fi
  done
  return $failed
}
same_setup() {     # never mix incompatible folders: same commit, dataset, oracle, snapshots, prompts, effort
  python - "$@" <<'EOF'
import json, sys
keys = ("git_commit", "dataset_hash", "oracle_hash", "snapshots", "prompts", "reasoning_effort", "default_model")
metas = {p: json.load(open(f"{p}/meta.json")) for p in sys.argv[1:]}
ref = next(iter(metas.values()))
bad = [(p, k) for p, m in metas.items() for k in keys if m.get(k) != ref.get(k)]
print("setup identical across " + ", ".join(metas) if not bad else f"MISMATCH: {bad}")
sys.exit(1 if bad else 0)
EOF
}

case "$PHASE" in
0)
  say "PHASE 0: free verification (no API calls)"
  clean_tree
  step python -m pytest -q
  step python -m evals.oracle --check
  step python -m evals.final_items --check
  step python - <<'EOF'
# A2 must have its data block for the questions it answers; otherwise A2 is A under another name.
from evals import dataset; from evals.context import build
ids = set(open("evals/final/layer2_items.txt").read().split())
items = [i for i in dataset.load("evals/dataset_v3_bank.yaml") if i.id in ids and i.disposition == "answer"]
empty = sum(1 for i in items if build(i).startswith("No data"))
print(f"A2 data coverage on layer-2 answer items: {len(items) - empty}/{len(items)}"
      + ("  -> A2 NOT VALID: extend evals/context.py or drop A2 (plan section 2.4)" if empty else "  OK"))
EOF
  step python -m evals.validator_eval --mode deterministic          # validator.py changed in PR #29: refresh (free)
  say "dry run of every phase's chain on the pilot list"
  step python -m evals.run --dry-run --dataset $BANK --items $(cat evals/final/pilot_items.txt) \
       --configs A A2 B C1 C2 C2R1 C5 C6 --trials 1 --out $R/dryrun-final-check --concurrency $CONC $E
  step python -m evals.quality_judge $R/dryrun-final-check --dry-run $E
  grade_report $R/dryrun-final-check
  say "historical record only: Round 1 A2 (dataset_v2, commit a24b367) regraded under v3.2 in a copy, never mixed"
  rm -rf $R/round1-a2-v32 && cp -r $R/a2 $R/round1-a2-v32
  step python -m evals.grade $R/round1-a2-v32
  ;;
1)
  clean_tree; keys
  approve "pilot: 21 items x A, A2, B, C1, C2, C2R1, C5, C6 x 1 trial = 168 runs, + S on its 7 owned items, + Score 2"
  say "PHASE 1: pilot (material pipeline changes since Round 2: Responses API, prompts, fairness fixes)"
  step $RUN --items $(cat evals/final/pilot_items.txt) --configs A A2 B C1 C2 C2R1 C5 C6 --trials 1 \
       --out $PILOT --max-tokens $PILOT_TOKENS $CAP
  step $RUN --items $(cat evals/final/pilot_items.txt) --configs S --trials 1 --out ${PILOT}-S --max-tokens $PILOT_TOKENS $CAP
  for d in $PILOT ${PILOT}-S; do
    step python -m evals.quality_judge $d $D $E --max-tokens $JUDGE_TOKENS $CAP
    grade_report $d
  done
  step python -m evals.final_items --project $PILOT --concurrency $CONC
  spent
  say "REVIEW before phase 2: error/timeout counts (evals.status), tokens and hours above, A2 coverage, and a"
  say "few answers per config. Then set L1_TOKENS / L2_TOKENS to ~1.5x the projection and run phase 2."
  ;;
2)
  clean_tree; keys
  approve "layer 1: 1,104 questions x A, B, C5, C1 x 1 trial = 4,416 runs (see the pilot projection for tokens/hours)"
  say "PHASE 2: layer 1 (breadth, the primary comparison on every question)"
  step $RUN --configs A B C5 C1 --trials 1 --out $L1 --max-tokens $L1_TOKENS $CAP
  grade_report $L1; spent
  ;;
3)
  clean_tree; keys
  approve "layer 2: 240 questions x 8 configs x 3 trials = 5,760 runs, + S on 95 owned items x 3 = 285 runs"
  say "PHASE 3: layer 2 (pass^3, ablation ladder, dependent vs independent)"
  if a2_ok; then A2C=A2; else A2C=""; say "A2 SKIPPED: evals/context.py lacks data for some answer items (plan 2.4)"; fi
  step $RUN --items $(cat evals/final/layer2_items.txt) --configs A $A2C B C1 C2 C2R1 C5 C6 --trials 3 \
       --out $L2 --max-tokens $L2_TOKENS $CAP
  step $RUN --items $(cat evals/final/layer2_items.txt) --configs S --trials 3 --out $L2S --max-tokens $L2_TOKENS $CAP
  for d in $L2 $L2S; do grade_report $d; done
  same_setup $L1 $L2 $L2S | tee -a "$LOG"
  spent
  ;;
4)
  keys
  approve "Score 2 quality judge: ~3,500 answers in layer 1 + ~5,200 in layer 2 (one call each, cached)"
  say "PHASE 4: Score 2 (provisional until human calibration)"
  for d in $L1 $L2 $L2S; do
    step python -m evals.quality_judge $d $D $E --concurrency $CONC --max-tokens $QUALITY_TOKENS $CAP
    grade_report $d
  done
  spent
  ;;
5)
  say "PHASE 5: validator experiments"
  if [ "$DRY" != 1 ]; then
    keys
    approve "validator on 36 labelled cases: ai + combined x 3 repeats (~216 small calls)"
    for MODE in ai combined; do
      step python -m evals.validator_eval --mode $MODE --repeats 3 $E --max-tokens $VALIDATOR_TOKENS $CAP
    done
  fi
  step python -m evals.validator_eval --recovery $L2      # free: what revision rounds fixed, from saved runs
  spent
  ;;
6)
  say "PHASE 6: final reports (free)"
  for d in $L1 $L2 $L2S; do grade_report $d; done
  step python -m evals.specialists --standalone $L2S --pipeline $L2
  step python -m evals.validator_eval --report
  step python -m evals.cards
  step python -m evals.calibration export $L2 --n 30
  same_setup $L1 $L2 $L2S | tee -a "$LOG"
  python - $L1 $L2 $L2S <<'EOF' | tee $R/${P:-}final_MANIFEST.md
import json, sys
print("# Final evaluation manifest\n")
for d in sys.argv[1:]:
    m = json.load(open(f"{d}/meta.json"))
    print(f"## {d}\n- commit {m['git_commit']} (dirty: {m['git_dirty']})\n- dataset {m['dataset']} ({m['dataset_hash']}), "
          f"oracle {m.get('oracle_hash')}\n- data snapshots {m['snapshots']}\n- model {m['default_model']}, reasoning effort "
          f"{m.get('reasoning_effort')}; components {json.dumps(m.get('components'))}\n- configs {', '.join(m['configs'])}; "
          f"trials {m['trials']}; retries {m['retries']}\n- prompts {m['prompts']}\n")
EOF
  spent
  say "Commit evals/results/final-*/ (runs.jsonl, graded.jsonl, quality.jsonl, judgments, meta.json, reports) and the manifest."
  ;;
7)
  keys
  approve "optional: reasoning-effort sensitivity, 240 layer-2 questions x B, C5, C1 x 1 trial at medium (720 runs)"
  step python -m evals.run $D --dataset $BANK --concurrency $CONC --reasoning-effort medium \
       --items $(cat evals/final/layer2_items.txt) --configs B C5 C1 --trials 1 --out $OPT --max-tokens $OPT_TOKENS $CAP
  grade_report $OPT
  approve "optional: judge bias probes (J0, J5 x 3; synthetic answers with known truth)"
  # consistency/position need rubric items with saved answers; the bank has none (plan section 4.4)
  step python -m evals.bias probes $D $E --judges J0 J5 --repeats 3 --max-tokens $OPT_TOKENS $CAP
  step python -m evals.bias report $D
  spent
  ;;
f1)
  clean_tree; keys
  approve "fast pilot: 21 questions x ${FAST_CONFIGS} (+A2 if ready) x 1 trial + S, all configs in parallel"
  if a2_ok; then FC="$FAST_CONFIGS A2"; else FC="$FAST_CONFIGS"; say "A2 skipped (plan 2.4)"; fi
  par_run $FAST-pilot evals/final/pilot_items.txt 1 $FC S
  for c in $FC S; do step python -m evals.quality_judge $FAST-pilot/$c $D $E --concurrency $CONC --max-tokens $JUDGE_TOKENS $CAP; done
  step python -m evals.final_items --merge $FAST-pilot/all $(for c in $FC; do echo $FAST-pilot/$c; done)
  grade_report $FAST-pilot/all
  step python -m evals.final_items --project $FAST-pilot/all --concurrency $CONC --fast
  say "pilot runs with errors (rate limits show up here): $(cat $FAST-pilot/*/runs.jsonl | grep -c '"status": "error"' || true)"
  spent
  say "REVIEW: errors above (rate limits show as errors), then run f2. If many errors, lower CONC (e.g. CONC=3)."
  ;;
f2)
  clean_tree; keys
  approve "fast main run: 240 questions x ${FAST_CONFIGS} (+A2 if ready) x 3 trials (5,040+ runs) + S (285), in parallel"
  if a2_ok; then FC="$FAST_CONFIGS A2"; else FC="$FAST_CONFIGS"; say "A2 skipped (plan 2.4)"; fi
  par_run $FAST evals/final/layer2_items.txt 3 $FC S
  spent
  ;;
f3)
  keys
  approve "fast Score 2: quality judge on every answer/inform response of the main run, one process per config"
  pids=()
  for d in $FAST/*/; do d=${d%/}; [ -f $d/runs.jsonl ] && [ "$(basename $d)" != all ] || continue
    python -m evals.quality_judge $d $D $E --concurrency $CONC --max-tokens $PER_CONFIG_TOKENS $CAP > $d.quality.log 2>&1 &
    pids+=($!)
  done
  for p in "${pids[@]}"; do wait $p || say "a quality-judge process failed (see $FAST/*.quality.log); re-run f3"; done
  rm -rf $FAST/all
  step python -m evals.final_items --merge $FAST/all $(ls -d $FAST/*/ | grep -v -e '/all/' -e '/S/' | sed 's:/$::')
  grade_report $FAST/all
  grade_report $FAST/S
  step python -m evals.specialists --standalone $FAST/S --pipeline $FAST/all
  step python -m evals.validator_eval --recovery $FAST/all
  step python -m evals.calibration export $FAST/all --n 30
  spent
  say "Main results: $FAST/all/bank_report/report.md (Scores 1-3, pass^3, paired tests) and $FAST/all/report.md"
  ;;
status)
  for d in $FAST-pilot $FAST; do [ -d $d ] || continue
    for c in $d/*/; do [ -f $c/runs.jsonl ] && [ "$(basename $c)" != all ] && python -m evals.status ${c%/} | head -n 4; done
  done
  exit 0
  ;;
*) sed -n '2,29p' "$0"; exit 1 ;;
esac
say "phase $PHASE finished"
