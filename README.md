# SpacemiT K3 IME → LLVM / Rust port

Implementation of `RISCV_IME_LLVM_PORT_PLAN.md` (in the gemma.cpp repo): make
LLVM/clang and Rust able to build & run the SpacemiT K3 **IME** matrix kernels
(`vmadot{,u,su}.hp`, `vpack/vupack/vnpack4.vv`, and the typed base
`vmadot{,u,su} …, i4|i8`) that SpacemiT's GCC assembles but upstream LLVM did
not. Author: MK <mike@superexp.ai> — powered by Claude.

## Result

**The native LLVM assembler now covers the entire K3 IME instruction set the
kernels emit:** all **263** unique IME instructions in `spacemit-llama.cpp`'s
`ime1/ime2_kernels.cpp` assemble **byte-exact** vs SpacemiT `gas` (263/263),
feature-gated on `+xsmtvdotii`, with disassembly round-trip and no regression to
the upstream `xsmtvdot` base.

### Test coverage (honest status)

| Component | Tested? | Evidence |
| --------- | :-----: | -------- |
| LLVM MC (assemble/disasm/gate) | yes | `llvm-mc`, 263/263 byte-exact; MC tests |
| `.word` bridge — stock clang   | yes | identical `.text` vs gcc; clang-20 builds kernels |
| `.word` bridge — stock rustc   | yes | nightly rustc emits the IME words correctly |
| LLVM MC on rust's pinned LLVM 22.1 | yes | `llvm-mc` from rust's tree: 263/263 byte-exact |
| rustc `target_features.rs` patch (native `+xsmtvdotii`) | **yes** | built rustc from source against patched LLVM 22.1; `-Ctarget-feature=+xsmtvdotii` accepted and emits correct IME bytes (see below) |
| LLVM base `vmadot` on real K3 | **yes** | `llvm-mc`-assembled GEMM runs on the K3, `CRef == C` |
| rustc base `vmadot` on real K3 | **yes** | `vmadot` emitted by the patched rustc; GEMM runs, `CRef == C` |
| LLVM IME2 (full kernels) on real K3 | **yes** | `spacemit-llama.cpp` built with this assembler runs `llama-bench` at `use_ime2:1`, 78 t/s pp512 (see below) |

LLVM and rustc test suites were also run: `MC/RISCV` lit (xsmt + core + rvv all
pass), rustc `tidy`, `tests/assembly-llvm` (riscv: 47/0), and the full
`tests/ui` (21,519 tests — the only change needed was blessing the
`check-cfg/target_feature` known-values list, patch `0003`).

### Native Rust verification (built rustc + patched LLVM 22.1)

A stage-1 rustc was built from `rust-lang/rust` 1.98 with `0002-rustc-...patch`
applied, linked against rust's pinned LLVM 22.1 carrying the MC patch
(`0001b-llvm22.1-rust-pinned-style.patch`). Results:

- `-Ctarget-feature=+xsmtvdotii` is **accepted** (warns "unstable", not "unknown
  and unstable"; appears in `--print cfg` as `target_feature="xsmtvdotii"`).
- Compiling a riscv64 `no_std` crate with `asm!("smt.vmadot.hp …")` under
  `-Ctarget-feature=+v,+xsmtvdotii` (no `.option arch`) emits the correct IME
  bytes: `vmadot.hp`→`f2814c2b`, `vmadotsu …,i4`→`c245282b`,
  `vpack.vv`→`676a212b`, `vnpack4.vv`→`4231b42b`.

| op class                                   | LLVM 22 before | after this port |
| ------------------------------------------ | :------------: | :-------------: |
| base `vmadot{,u,su}` 3-op (i8)             | yes            | yes             |
| typed base `vmadot{,u,su} …, i4`/`i8`      | **no**         | **yes**         |
| `vmadot{,u,su}.hp` (IME-II scaled fp16)    | **no**         | **yes**         |
| `vpack.vv` / `vupack.vv` / `vnpack4.vv`    | **no**         | **yes**         |

## Running on the K3 — and how SpacemiT's runtime uses the IME

The K3 is **heterogeneous**, which determines where IME instructions are legal:

| cores | `marchid`      | IME | VLEN | userspace schedulable |
| ----- | -------------- | --- | ---- | --------------------- |
| 0–7   | `0x…58000002`  | IME1 | 256  | yes (`Cpus_allowed_list: 0-7`) |
| 8–15  | `0x…41000002`  | IME2 | 1024 | **no — reserved "aicpu" cores** |

- **Base `vmadot` (IME1)** is legal on the normal cores (0–7). A GEMM demo whose
  `vmadot` is assembled by this LLVM port — and a second one whose `vmadot` is
  emitted by the patched **rustc** — both run there and match the scalar
  reference (`CRef == C`).
- **IME2 ops (`vpack`/`vupack`/`vnpack4`/`.hp`)** are **illegal** on cores 0–7
  and only execute on the reserved aicpu cores (8–15). `taskset` to those cores
  fails (`Invalid argument`) because a normal process is confined to 0–7.

### How `spacemit-llama.cpp` reaches the aicpu cores

(from `ggml/src/ggml-cpu/spacemit/ime_env.cpp`, `ime.cpp`, `spine_*`)

1. **Detect** — read each core's `marchid`, find the IME-capable ("perfer")
   cores, build `cpu_mask` (here `0xff00` = cores 8–15).
2. **Gain access** — a worker thread calls `bind_ai_thread()`, which
   `write("0")` to **`/proc/set_ai_thread`** — a SpacemiT kernel-driver hook that
   hands the thread to the aicpu cores. (Verified live: writing `0` flips the
   thread's `Cpus_allowed_list` from `0-7` to `8-15`.)
3. **Pin** — `pthread_setaffinity_np` pins it to a specific AI core.
4. **Memory/scratch** — tightly-coupled memory via `/dev/tcm` and
   `/dev/tcm_sync_mem` (the `spine_tcm`/`spine_barrier` layer) for operand
   staging + multicore barriers, plus 1 GB hugepages (`HUGETLB_1G_IOC_ALLOC`)
   and `/dev/ai_dma` for bulk transfers.
5. **Run** — `ime.cpp` selects a GEMM kernel by quant type
   (`ime2::gemm_kernel_i8i4_hp`, `_i8i8`, `_i8i4`, `_i8i2k`, `_i8mxfp4`, …, or
   `ime1::gemm_kernel_i8i4`); on the bound AI core it emits the `vmadot`/`.hp`/
   `vpack` instructions — now legal — with the pack ops laying operands into the
   2D MAC-tile layout (in TCM) and `.hp` doing the scaled fp16 multiply-add.

So it is **not** ordinary threading: a driver handshake (`/proc/set_ai_thread`)
+ affinity + TCM/DMA, then the IME GEMM runs on the dedicated matrix cores. The
other SpacemiT AI stacks (`spacemit-onnxruntime`, the `oneDNN`/`ncnn` forks) use
the same `spine`/IME runtime.

Using that exact handshake, a `vpack.vv` assembled by **this LLVM port** runs
correctly on a K3 AI core (`IME2_AI_OK`, VLEN reported as 1024) — confirming the
ported IME2 encodings execute on real silicon.

### Full IME2 workload: `spacemit-llama.cpp` built with this assembler

The whole `spacemit-llama.cpp` was built with the patched **llvm-mc** as the
assembler (clang `-fno-integrated-as -B<myas-wrapper.sh>`; the wrapper appends
`xsmtvdot`/`xsmtvdotii` to the `.s` arch attribute, `smt.`-prefixes the IME
mnemonics, and runs llvm-mc). `libggml-cpu.so` then contains **~856 IME
instructions assembled by this port** (`smt.vpack` 277, `smt.vmadot` 208,
`smt.vmadotsu.hp` 88, `smt.vmadot.hp` 32, …). On the K3 (`use_ime2: 1`):

```
llama-bench  gemma3 4B Q4_0  -t 8
  pp128 76.8   pp512 78.4   tg64 7.70  t/s     (gas baseline: 71.1 / 7.84)
```

So the IME2 kernels assembled by this LLVM port run at **full speed** in a real
LLM inference on the AI cores. (One source compat fix was needed for clang:
`rvv_kernels.h`'s C++20 abbreviated-template `auto` param → explicit template,
patch `0004`. `llama-cli` interactive generation hits an unrelated OpenMP
affinity error on the reserved aicpu cores; correctness rests on the
byte-identical encodings vs gas plus the standalone `vpack`/`vmadot` HW tests.)

## Two build paths

Both are validated; pick by whether you can patch LLVM.

**A. `.word` bridge — stock LLVM/clang, no patch.** Rewrite the kernels' IME
mnemonics to their machine encodings; stock clang assembles them. Proven to
build the kernels and produce byte-identical `.text` vs gcc.

```sh
python3 gen_bridge.py <ime1_kernels.cpp> <ime2_kernels.cpp>   # -> patched/
# build the patched tree with stock clang>=16 (-std=gnu++20; vsetvli needs ta,ma)
```

**B. Native LLVM patch — real mnemonics.** Apply the MC-layer patch, build
clang, prefix the kernel mnemonics with `smt.`, and build normally.

```sh
cd llvm-project && git apply .../patches/0001-llvm-xsmtvdotii-mc-support.patch
python3 smt_prefix.py <ime1_kernels.cpp> <ime2_kernels.cpp>   # -> patched-smt/
# build with clang -march=rv64gcv..._xsmtvdotii
```

## Patches

- `patches/0001-llvm-xsmtvdotii-mc-support.patch` (6 commits) — LLVM RISC-V MC
  support: `FeatureVendorXSMTVDotII`, the `SMTVPack` / `SMTVMADotHP` formats and
  the typed-base `vmadot`, custom operands (`i4/i8` token, `v0/v1` scale), the
  `printXSMT*` printers, `parseXSMT*` parsers, `InstAlias`es for the bare 3-op
  form, and MC tests (`llvm/test/MC/RISCV/xsmtvdotii-valid.s`).
- `patches/0002-rustc-xsmtvdotii-target-feature.patch` — adds `xsmtvdot` /
  `xsmtvdotii` to rustc's `RISCV_FEATURES` allowlist (unstable), so
  `-Ctarget-feature=+xsmtvdotii` works once Rust vendors an LLVM with the above.

## Design notes (the hard parts)

- **Custom operands.** `i4/i8` and `v0/v1` are parsed via custom
  `AsmOperandClass` + `parseXSMT*` (mirroring `parseTileLambda`) and printed via
  `printXSMT*`; each is a 1-bit field (bit29 / bit25).
- **Typed base `vmadot`.** The kernels use both bare 3-op (default i8) and
  explicit `…, i4|i8`. Bare and explicit-i8 share the same bytes, so they are
  ONE instruction (no decoder conflict): a required type operand whose printer
  omits the default i8 (3-op disassembly unchanged) plus `InstAlias`es for the
  bare syntax. Two earlier approaches failed — an *optional* `DefaultMethod`
  operand (default never triggered) and a *literal* `i4` token (parser rejected
  it); the InstAlias approach is the one that works.
- **Encodings** were reverse-engineered from SpacemiT `gas` by single-operand
  XOR diffing and machine-verified; see `ime_encoding_table.tsv` and the plan's
  Appendix A/B.

## Upstreaming caveat

The `.hp` and `vpack/vupack/vnpack4` ops are **not in SpacemiT's public IME
spec** (only `vmadot`/`vfmadot` + slide forms are). LLVM's vendor-extension
policy needs a public spec, so these would need SpacemiT to document them, or be
carried downstream. The base `vmadot` typed form extends the already-upstreamed
`xsmtvdot`.

## Artifacts

- `ime_encoding_table.tsv` — 263 kernel IME instructions → verified words
- `ime_insns_raw.txt` — the unique instruction list
- `gen_bridge.py` / `smt_prefix.py` — the two kernel-rewrite tools
- `DEVELOPMENT-LOG.md` — per-iteration build log

See `DEVELOPMENT-LOG.md` for the full iteration history and `RISCV_IME_LLVM_PORT_PLAN.md`
(gemma.cpp repo) for the plan and encoding appendices.
