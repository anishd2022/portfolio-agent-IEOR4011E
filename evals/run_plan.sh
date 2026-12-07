#!/usr/bin/env bash
# Prioritized evaluation plan for a ~60-minute window. Run in the Codespace (keys come from .env; never printed).
#
#   bash evals/run_plan.sh 1        # Stage 1: free verification, then (after approval) the paid pilot
#   bash evals/run_plan.sh 2        # Stage 2: architecture comparison + validator ablations + validator experiments
#   bash evals/run_plan.sh 3        # Stage 3: specialists + judge-bias experiments
#   bash evals/run_plan.sh 4        # Stage 4: reports and plots (free)
#   DRY=1 bash evals/run_plan.sh 1  # whole stage with scripted answers, no API calls (writes dryrun-* folders)
#
# Every paid stage asks for approval (type RUN). Resumable: re-run the same stage; finished runs/judgments are
# skipped, finished validator/bias experiments are skipped by their output file. Monitor from a second terminal:
#   watch -n 20 python -m evals.status evals/results/prelim-p1      # or pilot / specialists-x1
#   tail -f evals/results/run_plan.log
# Budget: every paid command gets its own cap and the cumulative cap TOTAL_TOKENS (spend ledger, all stages).
set -euo pipefail
cd "$(dirname "$0")/.."

STAGE="${1:-}"
TOTAL_TOKENS="${TOTAL_TOKENS:-20000000}"      # cumulative cap across every paid command (ledger)
PILOT_TOKENS="${PILOT_TOKENS:-1500000}"
PRELIM_TOKENS="${PRELIM_TOKENS:-6000000}"     # set to ~1.5x the pilot's "one formulation" projection for A+B+C1
ABLATION_TOKENS="${ABLATION_TOKENS:-6000000}" # C2, C5, C6: ~1.5x the pilot's C1 projection x 3
SPEC_TOKENS="${SPEC_TOKENS:-1000000}"
JUDGE_TOKENS="${JUDGE_TOKENS:-300000}"
VALIDATOR_TOKENS="${VALIDATOR_TOKENS:-600000}"
BIAS_TOKENS="${BIAS_TOKENS:-1500000}"
CONC="${CONC:-4}"                              # same concurrency for every config (latency comparability)

R=evals/results
DRY="${DRY:-0}"
if [ "$DRY" = 1 ]; then D="--dry-run"; P="dryrun-"; else D=""; P=""; fi
PILOT=$R/${P}pilot; PRELIM=$R/${P}prelim-p1; SPEC=$R/${P}specialists-x1
LOG=$R/${P}run_plan.log
mkdir -p "$R"
CAP="--max-total-tokens $TOTAL_TOKENS"

say()  { echo "[$(date +%H:%M:%S)] $*" | tee -a "$LOG"; }
step() { say "▶ $*"; "$@" 2>&1 | tee -a "$LOG"; }
approve() {
  [ "$DRY" = 1 ] && return 0
  echo; echo "PAID STEP: $1"; echo "Cumulative cap: $TOTAL_TOKENS tokens (ledger: $R/spend_ledger.jsonl)."
  read -r -p "Type RUN to continue, anything else to stop: " ok
  [ "$ok" = RUN ] || { say "stopped before: $1"; exit 0; }
}
keys() {
  [ "$DRY" = 1 ] && return 0
  python - <<'EOF'
from agent import loop; import os, sys
loop._load_env()
ok = bool(os.environ.get("OPENAI_API_KEY"))
print("OPENAI_API_KEY:", "set" if ok else "MISSING", "| LANGSMITH:", "set" if os.environ.get("LANGSMITH_API_KEY") else "not set")
sys.exit(0 if ok else 1)
EOF
}
spent() { python - <<EOF | tee -a "$LOG"
from evals.budget import ledger_totals; t = ledger_totals()
print(f"cumulative spend: {t['tokens']:,} tokens over {t['entries']} commands (cap $TOTAL_TOKENS); cost: {t['cost_usd']}")
EOF
}
report() { step python -m evals.grade "$1"; step python -m evals.report "$1"; say "intermediate report: $1/report.md"; }

case "$STAGE" in
1)
  say "STAGE 1a: free verification"
  step git log --oneline -1
  step python -m pytest -q
  step python -m evals.oracle --check
  step python -m evals.run --dry-run --configs A B C1 --trials 1 --one-formulation --out $R/dryrun-check --concurrency $CONC
  step python -m evals.judge $R/dryrun-check --dry-run
  report $R/dryrun-check
  keys
  approve "pilot: 7 items x A, B, C1 x 1 trial = 21 runs + judge (~6 calls)   [~5-10 min]"
  say "STAGE 1b: pilot"
  step python -m evals.run $D --pilot --out $PILOT --concurrency $CONC --max-tokens $PILOT_TOKENS $CAP
  step python -m evals.judge $PILOT $D --max-tokens 100000 $CAP
  report $PILOT
  spent
  say "Set PRELIM_TOKENS / ABLATION_TOKENS from the projection above (~1.5x), then: bash evals/run_plan.sh 2"
  ;;
2)
  keys
  approve "architecture comparison: 11 items x A, B, C1 x 3 = 99 runs + judge   [~15-20 min]"
  say "STAGE 2a: A, B, C1 (one formulation per base question)"
  step python -m evals.run $D --configs A B C1 --trials 3 --one-formulation --out $PRELIM --concurrency $CONC \
       --max-tokens $PRELIM_TOKENS $CAP
  step python -m evals.judge $PRELIM $D --max-tokens $JUDGE_TOKENS $CAP
  report $PRELIM; spent
  approve "validator ablations: 11 items x C2, C5, C6 x 3 = 99 pipeline runs (same folder as C1, for Table B)   [~15-20 min]"
  say "STAGE 2b: ablations C2 (judge off), C5 (C2 without revisions), C6 (validator bypassed)"
  step python -m evals.run $D --configs C2 C5 C6 --trials 3 --one-formulation --out $PRELIM --concurrency $CONC \
       --max-tokens $ABLATION_TOKENS $CAP
  step python -m evals.judge $PRELIM $D --max-tokens $JUDGE_TOKENS $CAP
  report $PRELIM; spent
  if [ "$DRY" != 1 ]; then
    approve "validator on 36 labelled cases: ai + combined, 1 repeat each (~72 small calls)   [~5 min]"
    say "STAGE 2c: validator experiments"
    for MODE in ai combined; do
      if [ -f $R/validator/$MODE.json ]; then say "validator $MODE done (skip)"; else
        step python -m evals.validator_eval --mode $MODE --repeats 1 --max-tokens $VALIDATOR_TOKENS $CAP; fi
    done
    step python -m evals.validator_eval --recovery $PRELIM
    spent
  fi
  ;;
3)
  keys
  approve "specialists: 14 x S, A x 1 = 28 runs + judge   [~5 min]"
  say "STAGE 3a: specialists"
  step python -m evals.run $D --dataset evals/specialists_v1.yaml --configs S A --trials 1 --out $SPEC \
       --concurrency $CONC --max-tokens $SPEC_TOKENS $CAP
  step python -m evals.judge $SPEC $D --max-tokens 100000 $CAP
  report $SPEC; spent
  approve "judge bias: probes (J0, J5 x 3), position (J0), consistency (J0 x 3), regrade with J0   [~10 min]"
  say "STAGE 3b: judge bias"
  BIAS=$R/bias; [ "$DRY" = 1 ] && BIAS=$R/bias-dryrun
  [ -f $BIAS/probes.json ] && say "probes done (skip)" || \
    step python -m evals.bias probes $D --judges J0 J5 --repeats 3 --max-tokens $BIAS_TOKENS $CAP
  step python -m evals.judge $PRELIM $D --judge-id J0 --max-tokens $JUDGE_TOKENS $CAP   # cached per answer
  [ -f $BIAS/position.json ] && say "position done (skip)" || \
    step python -m evals.bias position $D --run $PRELIM --judges J0 --max-tokens $BIAS_TOKENS $CAP
  [ -f $BIAS/consistency.json ] && say "consistency done (skip)" || \
    step python -m evals.bias consistency $D --run $PRELIM --judge J0 --repeats 3 --max-tokens $BIAS_TOKENS $CAP
  spent
  say "Optional if time remains (paid): J3/J4 regrades and probes, consistency x5 — see evals/README.md section 9"
  ;;
4)
  say "STAGE 4: reports and plots (free)"
  for d in $PILOT $PRELIM $SPEC; do [ -f $d/runs.jsonl ] && report $d || say "skip $d (not run)"; done
  [ -f $SPEC/graded.jsonl ] && step python -m evals.specialists --standalone $SPEC --pipeline $PRELIM
  step python -m evals.validator_eval --report
  step python -m evals.bias report $D --run $PRELIM
  step python -m evals.cards
  step python -m evals.calibration export $PRELIM --n 30
  spent
  say "Outputs: $PRELIM/report.md + tables/ + plots/, $SPEC/specialists.md, $R/validator/report.md, $R/bias/report.md"
  ;;
*) sed -n '2,16p' "$0"; exit 1 ;;
esac
say "stage $STAGE finished"
