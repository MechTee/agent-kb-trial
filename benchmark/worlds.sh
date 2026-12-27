#!/usr/bin/env bash
# Generates every world of the study into corpus/ and proves its golds from the documents.
# The same seeds and rates give the same bytes, so this replaces a download.
set -euo pipefail
cd "$(dirname "$0")/.."

world() { # name seed size questions [more options of gen]
  python3 -m kbtrial gen --out "corpus/$1" --seed "$2" --difficulty structural --size "$3" --questions "$4" --rates benchmark/rates.json "${@:5}" > /dev/null
  local proof
  proof=$(python3 proof/solve.py "corpus/$1" --out "corpus/$1/proof.jsonl" | tail -1) || { echo "$1: not proven, $proof" >&2; return 1; }
  echo "$1: $proof"
}

for s in 21 22 23 24 25 26; do world "f$s-S" "$s" S 150 --projects 48 --clients 24 --people 120; done  # part A
for s in 2 3 4 5; do world "b$s-M" "$s" M 200; done                                                    # part B
for s in 2 3; do world "s$s-S" "$s" S 200; world "s$s-L" "$s" L 200; done                              # size curve
