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
# 150-QUESTION BUDGET PLAN (plan section 8; this is the plan to run): 150 fixed questions
# (evals/final/eval150_items.txt) x A, B, C1, C2, C2R1, C5, C6 (+A2 once context.py is fixed) + S, run in
# parallel, trial 1 then 2 then 3, never starting a round that would pass the dollar budget. ~1.5 h, ~$15-23.
#   bash evals/final_plan.sh 0          # free checks (~2 min)
#   bash evals/final_plan.sh main       # key 1: pilot (18 questions) + trial rounds within GEN_BUDGET ($19)
#   bash evals/final_plan.sh score2     # Score 2 quality judge (<= QUALITY_CAP per config); KEY=2 to use key 2
#   bash evals/final_plan.sh main2      # only if main stopped early: continue the same rounds on key 2
#   bash evals/final_plan.sh report     # free: merge (equal complete trials only), Scores 1-3, all reports
#   bash evals/final_plan.sh status     # progress, from a second window
# Key 2 goes in .env as OPENAI_API_KEY_2=... (read by this script only; never printed).
#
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
M=$R/${P}final150
M_CONFIGS="A B C1 C2 C2R1 C5 C6 S"
GEN_BUDGET="${GEN_BUDGET:-19}"        # generation dollars on key 1 (pilot excluded); main2 adds KEY2_BUDGET
KEY2_BUDGET="${KEY2_BUDGET:-20}"
PILOT_BUDGET="${PILOT_BUDGET:-1.5}"; QUALITY_CAP="${QUALITY_CAP:-0.45}"   # Score 2 dollars per config folder
PAR="${PAR:-4}"                       # config processes at once (all 9 at once overloads a 2-core Codespace)
LIST150=evals/final/eval150_items.txt; PLIST=evals/final/pilot_items.txt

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
ids = set(open("evals/final/eval150_items.txt").read().split())
items = [i for i in dataset.load("evals/dataset_v3_bank.yaml") if i.id in ids and i.disposition == "answer"]
sys.exit(0 if all(not build(i).startswith("No data") for i in items) else 1)
EOF2
}
use_key2() {      # read OPENAI_API_KEY_2 from .env into OPENAI_API_KEY for this process only (never printed)
  [ "$DRY" = 1 ] && return 0
  local k; k=$(python - <<'EOF2'
from pathlib import Path
for line in Path(".env").read_text().splitlines():
    if line.strip().startswith("OPENAI_API_KEY_2="):
        print(line.split("=", 1)[1].strip().strip('"').strip("'"))
EOF2
)
  [ -n "$k" ] || { say "Put the second key in .env as OPENAI_API_KEY_2=..."; exit 1; }
  export OPENAI_API_KEY="$k"
}
configs_now() { if a2_ok; then echo "$M_CONFIGS A2"; else echo "$M_CONFIGS"; fi; }
rounds() {        # rounds BUDGET: trial rounds 1-3 on the 150 questions within BUDGET dollars (spend read from runs)
  local DB=""; [ "$DRY" = 1 ] && DB="--dry-run"
  step python -m evals.final_budget $DB --base $M --items $LIST150 --configs $(configs_now) --trials 3 \
       --budget $1 --pilot $M-pilot --concurrency $CONC --parallel $PAR $E || say "rounds stopped (see above); every config keeps equal complete trials"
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
main)
  clean_tree; keys
  a2_ok || say "A2 skipped: evals/context.py has data for 53 of 110 answer questions (plan 2.4)"
  approve "pilot: 18 questions x $(configs_now) x 1 trial (<= \$$PILOT_BUDGET), then 150 questions in trial rounds (<= \$$GEN_BUDGET)"
  DB=""; [ "$DRY" = 1 ] && DB="--dry-run"
  step python -m evals.final_budget $DB --base $M-pilot --items $PLIST --configs $(configs_now) --trials 1 \
       --budget $PILOT_BUDGET --first-cap 0.2 --concurrency $CONC $E
  errs=$(cat $M-pilot/*/runs.jsonl | grep -c '"status": "error"' || true)
  say "pilot runs with errors: $errs (rate limits and timeouts show up here)"
  [ "$errs" -le 5 ] || { say "STOP: too many pilot errors. Re-run with CONC=2."; exit 1; }
  rounds $GEN_BUDGET
  spent
  ;;
main2)
  clean_tree; use_key2; keys
  approve "continue the trial rounds on key 2 (total generation budget \$$GEN_BUDGET + \$$KEY2_BUDGET)"
  rounds $(python -c "print($GEN_BUDGET + $KEY2_BUDGET)")
  spent
  ;;
score2)
  [ "${KEY:-1}" = 2 ] && use_key2
  keys
  approve "Score 2: quality judge on every answer/inform response, <= \$$QUALITY_CAP per config folder"
  pids=()
  for c in $(configs_now); do
    [ -f $M/$c/runs.jsonl ] || continue
    python -m evals.quality_judge $M/$c $D $E --concurrency $CONC $( [ "$DRY" = 1 ] || echo "--max-cost $QUALITY_CAP" ) \
      > $M/$c.quality.log 2>&1 &
    pids+=($!)
  done
  for p in "${pids[@]}"; do wait $p || say "a Score 2 process stopped (cap or key); see $M/*.quality.log; re-run to resume"; done
  spent
  ;;
report)
  say "REPORT: merge the config folders (equal complete trials only) and grade"
  parts=$(for c in A A2 B C1 C2 C2R1 C5 C6; do [ -f $M/$c/runs.jsonl ] && echo $M/$c; done)
  rm -rf $M/all
  step python -m evals.final_items --merge $M/all $parts
  grade_report $M/all
  [ -f $M/S/runs.jsonl ] && grade_report $M/S && step python -m evals.specialists --standalone $M/S --pipeline $M/all
  step python -m evals.validator_eval --recovery $M/all
  step python -m evals.calibration export $M/all --n 30
  say "Main results: $M/all/bank_report/report.md and $M/all/report.md; specialists: $M/S/specialists.md"
  ;;
status)
  for d in $M-pilot $M; do [ -d $d ] || continue
    [ -f $d/budget_log.txt ] && tail -n 3 $d/budget_log.txt
    for c in $d/*/; do [ -f $c/runs.jsonl ] && [ "$(basename $c)" != all ] && python -m evals.status ${c%/} | head -n 4; done
  done
  exit 0
  ;;
*) sed -n '2,29p' "$0"; exit 1 ;;
esac
say "phase $PHASE finished"
