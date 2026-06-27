#!/usr/bin/env python3
"""Rewrite SpacemiT IME mnemonics in kernel inline-asm to `.word 0x..` so that
stock LLVM/clang (no xsmtvdotii) can assemble them. Encoding via SpacemiT gas."""
import re, subprocess, tempfile, os, sys
TC="/mnt/ai-storage/dev/spacemit-ime/spacemit-toolchain-linux-glibc-x86_64-v1.2.4/bin"
GAS=[f"{TC}/riscv64-unknown-linux-gnu-gcc","-march=rv64gcv_zfh_zvfh_zba_zicbop_xsmtvdotii","-mabi=lp64d","-c"]
OBJD=f"{TC}/riscv64-unknown-linux-gnu-objdump"
MNE=r"(?:vmadot[a-z0-9.]*|vpack\.vv|vupack\.vv|vnpack4?\.vv)"
# match an instruction inside a C string literal: "  <mne ops>  \n\t"
PAT=re.compile(r'"(\s*)('+MNE+r')([^"\\]*?)(\s*)(\\n\\t)?\s*"')

cache={}
def encode(insn):
    if insn in cache: return cache[insn]
    with tempfile.TemporaryDirectory() as d:
        s=os.path.join(d,"a.s"); o=os.path.join(d,"a.o")
        open(s,"w").write(".text\ng: "+insn+"\n")
        r=subprocess.run(GAS+[s,"-o",o],capture_output=True,text=True)
        if r.returncode!=0: raise RuntimeError(f"asm fail {insn!r}: {r.stderr.strip()}")
        dis=subprocess.check_output([OBJD,"-d",o]).decode()
        for ln in dis.splitlines():
            m=re.match(r'\s+[0-9a-f]+:\s+([0-9a-f]{8})',ln)
            if m: cache[insn]=int(m.group(1),16); return cache[insn]
    raise RuntimeError("no word for "+insn)

def repl(m):
    lead,mne,ops,trail,nl = m.groups()
    insn=(mne+" "+ops.strip()).strip()
    insn=re.sub(r'\s+',' ',insn); insn=re.sub(r',\s*',',',insn)
    w=encode(insn)
    nlp=nl if nl else ""
    return f'".word 0x{w:08x}{(" "+nlp) if nlp else ""}"'

def patch(path,outpath):
    src=open(path).read()
    n=[0]
    def r(m):
        n[0]+=1; return repl(m)
    out=PAT.sub(r,src)
    open(outpath,"w").write(out)
    return n[0]

if __name__=="__main__":
    total=0
    for p in sys.argv[1:]:
        out=os.path.basename(p)
        cnt=patch(p,os.path.join("patched",out))
        print(f"{os.path.basename(p)}: rewrote {cnt} IME instructions")
        total+=cnt
    print("total rewritten:",total)
