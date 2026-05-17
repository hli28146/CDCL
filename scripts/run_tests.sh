#!/bin/bash

TIMEOUT=${1:-60}
CDCL_BIN="./src/cdcl"
MINISAT_BIN="minisat"
ORIG_DIR="data/dataset"
GEN_DIR="data/dataset_generated"
RESULTS_DIR="data/results"
mkdir -p "$RESULTS_DIR"

RESULT_FILE="$RESULTS_DIR/test_results.csv"

echo "filename,vars,clauses,cdcl_result,cdcl_time,cdcl_decisions,cdcl_propagations,cdcl_conflicts,minisat_result,minisat_time" > "$RESULT_FILE"

process_cnf() {
    local cnf="$1"
    local bn=$(basename "$cnf")
    local header=$(head -1 "$cnf" 2>/dev/null)
    local vars=$(echo "$header" | awk '{print $4}')
    local clauses=$(echo "$header" | awk '{print $5}')

    local cdcl_out=$(timeout $TIMEOUT $CDCL_BIN "$cnf" 2>/dev/null 2>&1)
    local cdcl_status=$?
    local cdcl_res cdcl_time cdcl_dec cdcl_prop cdcl_conf
    if [ $cdcl_status -eq 124 ]; then
        cdcl_res="TIMEOUT"; cdcl_time="$TIMEOUT"; cdcl_dec="-"; cdcl_prop="-"; cdcl_conf="-"
    else
        cdcl_res=$(echo "$cdcl_out" | grep "^s " | awk '{print $2}')
        cdcl_time=$(echo "$cdcl_out" | grep "^c Time:" | awk '{print $3}')
        cdcl_dec=$(echo "$cdcl_out" | grep "^c Decisions:" | awk '{print $3}')
        cdcl_prop=$(echo "$cdcl_out" | grep "^c Propagations:" | awk '{print $3}')
        cdcl_conf=$(echo "$cdcl_out" | grep "^c Conflicts:" | awk '{print $3}')
    fi
    [ -z "$cdcl_res" ] && cdcl_res="ERROR"
    [ -z "$cdcl_time" ] && cdcl_time="-"

    local ms_err=$(timeout $TIMEOUT $MINISAT_BIN "$cnf" /dev/null 2>&1)
    local ms_status=$?
    local ms_res ms_time
    if [ $ms_status -eq 124 ]; then
        ms_res="TIMEOUT"; ms_time="$TIMEOUT"
    elif [ $ms_status -eq 10 ]; then
        ms_res="SATISFIABLE"; ms_time=$(echo "$ms_err" | grep "CPU time" | awk '{print $4}')
    elif [ $ms_status -eq 20 ]; then
        ms_res="UNSATISFIABLE"; ms_time=$(echo "$ms_err" | grep "CPU time" | awk '{print $4}')
    elif echo "$ms_err" | grep -q "UNSATISFIABLE"; then
        ms_res="UNSATISFIABLE"; ms_time=$(echo "$ms_err" | grep "CPU time" | awk '{print $4}')
    elif echo "$ms_err" | grep -q "SATISFIABLE"; then
        ms_res="SATISFIABLE"; ms_time=$(echo "$ms_err" | grep "CPU time" | awk '{print $4}')
    elif echo "$ms_err" | grep -q "INDETERMINATE"; then
        ms_res="TIMEOUT"; ms_time="$TIMEOUT"
    else
        ms_res="ERROR"; ms_time="-"
    fi
    [ -z "$ms_time" ] && ms_time="-"

    echo "$bn,$vars,$clauses,$cdcl_res,$cdcl_time,$cdcl_dec,$cdcl_prop,$cdcl_conf,$ms_res,$ms_time" >> "$RESULT_FILE"

    local match="OK"
    if [ "$cdcl_res" != "$ms_res" ] && [ "$cdcl_res" != "ERROR" ] && [ "$ms_res" != "ERROR" ] && [ "$cdcl_res" != "TIMEOUT" ] && [ "$ms_res" != "TIMEOUT" ] && [ "$cdcl_res" != "UNKNOWN" ] && [ "$ms_res" != "UNKNOWN" ]; then
        match="MISMATCH"
    fi
    echo "  $bn: CDCL=$cdcl_res(${cdcl_time}s) MiniSAT=$ms_res(${ms_time}s) $match"
}

echo "Testing generated dataset..."
for cnf in "$GEN_DIR"/*.cnf; do
    [ -f "$cnf" ] || continue
    process_cnf "$cnf"
done

echo ""
echo "Testing original dataset..."
for cnf in "$ORIG_DIR"/*.cnf; do
    [ -f "$cnf" ] || continue
    process_cnf "$cnf"
done

echo ""
echo "Done! Results saved to $RESULT_FILE"
