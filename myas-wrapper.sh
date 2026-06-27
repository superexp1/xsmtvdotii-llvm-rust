#!/bin/bash
MYMC=/mnt/ai-storage/dev/spacemit-ime/rust/src/llvm-project/build-mc/bin/llvm-mc
out=a.out; src=""; args=("$@")
for ((i=0;i<${#args[@]};i++)); do
  case "${args[$i]}" in -o) out="${args[$((i+1))]}";; *.s|*.S) src="${args[$i]}";; esac
done
[ -z "$src" ] && { echo "myas: no input" >&2; exit 1; }
tmp=$(mktemp --suffix=.s)
# append xsmt extensions to the .attribute 5 arch string; smt-prefix; vsetvli ta,ma
sed -E 's/(\.attribute[[:space:]]+5,[[:space:]]*"rv64[^"]*)"/\1_xsmtvdot1p0_xsmtvdotii1p0"/' "$src" |
sed -E 's/\b(vmadot[a-z0-9.]*|vpack\.vv|vupack\.vv|vnpack4?\.vv)\b/smt.\1/g' |
sed -E 's/(vset[i]?vli[^#\n]*e(8|16|32|64),[[:space:]]*mf?[1248])([[:space:]]*$)/\1, ta, ma\3/' > "$tmp"
"$MYMC" -triple=riscv64 -mattr=+v,+m,+zmmul,+zfh,+zvfh,+zba,+zicbop,+xsmtvdot,+xsmtvdotii -filetype=obj "$tmp" -o "$out"
rc=$?; rm -f "$tmp"; exit $rc
