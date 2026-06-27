#!/usr/bin/env python3
"""Prefix the SpacemiT IME mnemonics in kernel inline-asm with `smt.` so the
patched LLVM (XSMTVDotII) assembles the kernels natively. Complements
gen_bridge.py (the .word path for *stock* LLVM)."""
import re, sys, os
# longest-first so vmadot.hp matches before vmadot
MNES = ["vmadotsu.hp","vmadotu.hp","vmadot.hp","vmadotsu","vmadotus","vmadotu",
        "vmadot1","vmadot2","vmadot3","vmadot","vnpack4.vv","vupack.vv","vpack.vv"]
PAT = re.compile(r'"(\s*)(' + "|".join(re.escape(m) for m in MNES) + r')(\s)')
def patch(p, outp):
    s = open(p).read(); n=[0]
    def r(m):
        n[0]+=1; return f'"{m.group(1)}smt.{m.group(2)}{m.group(3)}'
    open(outp,"w").write(PAT.sub(r, s)); return n[0]
if __name__ == "__main__":
    os.makedirs("patched-smt", exist_ok=True)
    for p in sys.argv[1:]:
        c = patch(p, os.path.join("patched-smt", os.path.basename(p)))
        print(f"{os.path.basename(p)}: prefixed {c} IME mnemonics")
