set -euo pipefail

CSV="student-data.csv"
OUTDIR="logs"
mkdir -p "$OUTDIR"

# Warmup to reduce JIT / interpreter overhead
warmup() {
  python3 student_memdb.py "$CSV" /tmp/warm.csv age bubble >/dev/null 2>&1 || true
  java StudentMemDB "$CSV" /tmp/warm.csv age bubble >/dev/null 2>&1 || true
  julia student_memdb.jl "$CSV" /tmp/warm.csv age bubble >/dev/null 2>&1 || true
}

# Build the actual run command per language
mk_cmd() {
  local lang="$1" algo="$2"
  case "$lang" in
    python) echo "python3 student_memdb.py \"$CSV\" \"out_${lang}_${algo}.csv\" age \"$algo\"" ;;
    java)   echo "java StudentMemDB \"$CSV\" \"out_${lang}_${algo}.csv\" age \"$algo\"" ;;
    julia)  echo "julia student_memdb.jl \"$CSV\" \"out_${lang}_${algo}.csv\" age \"$algo\"" ;;
  esac
}

# Run one job: collect both /usr/bin/time -v and pidstat
run_one() {
  local lang="$1" algo="$2"
  local base="${lang}_${algo}"
  local cmd; cmd=$(mk_cmd "$lang" "$algo")

  echo "=== [$lang][$algo] time -v ==="
  /usr/bin/time -v bash -lc "$cmd" \
      > "$OUTDIR/${base}.out" 2> "$OUTDIR/${base}.log"

  echo "=== [$lang][$algo] pidstat ==="
  # Run the target program in background
  bash -lc "$cmd" > "$OUTDIR/${base}_pid.out" 2> "$OUTDIR/${base}_pid.err" &
  TARGET=$!

  # Start pidstat sampler (CPU + disk + memory)
  pidstat -dur -p "$TARGET" 1 > "$OUTDIR/${base}_pidstat.txt" &
  PIDSAMPLER=$!

  # Wait for program, then stop pidstat
  wait "$TARGET" || true
  kill "$PIDSAMPLER" 2>/dev/null || true
}

# -------- Main --------
if ! command -v pidstat >/dev/null 2>&1; then
  echo "pidstat not found. Install it first: sudo apt-get update && sudo apt-get install -y sysstat"
  exit 1
fi

if [ -f StudentMemDB.java ]; then
  javac StudentMemDB.java
fi

warmup

for lang in python java julia; do
  for algo in bubble insertion; do
    run_one "$lang" "$algo"
  done
done

echo "Done. Logs are stored in $OUTDIR/:"
echo "  *.log          -> /usr/bin/time -v outputs"
echo "  *_pidstat.txt  -> pidstat time-series data"
echo "  *.out/*.err    -> program stdout/stderr"

