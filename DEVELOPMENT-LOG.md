# SpacemiT K3 IME → LLVM/Rust port — progress log

Implements `RISCV_IME_LLVM_PORT_PLAN.md` (in the gemma.cpp repo). Looped work;
each iteration appends status here so the next continues cleanly.

## Goal

Make LLVM/clang + Rust able to build & run the K3 IME2 kernels
(`vmadot{,u,su}.hp`, `vpack/vupack/vnpack4.vv`) that SpacemiT's GCC assembles
but upstream LLVM 22 does not. Two tracks:
- **Track A (option 1, P0a):** `.word` raw-encoding bridge → build kernels with
  stock clang/rustc now. Verifiable on the K3 at <K3-BOARD>.
- **Track B (option 2):** real LLVM MC patch (assembler/disassembler) + rustc
  target-feature, so the mnemonics work natively.

Toolchains: SpacemiT gcc 15.2 (`…/spacemit-toolchain-…-v1.2.4`, has IME),
gcc16 RVV cross (`~/.local/riscv-tc`), Rust nightly 1.98 / LLVM 22.1.8.
Board creds: `<user>@<K3-BOARD>` / `<REDACTED>` (password auth only).

## Status

### Iteration 1 — DONE (encoding foundation)
- Extracted all **263** unique IME instruction strings used by the kernels
  (`ime_insns_raw.txt`).
- Assembled every one with SpacemiT gas; built `ime_encoding_table.tsv`
  (source insn → 32-bit word). All assemble cleanly; all in-scope `.hp`/pack
  words pass the Appendix-B MATCH/MASK. → the bridge substitution map is ready.

## Artifacts
- `ime_insns_raw.txt` — 263 unique kernel IME instructions
- `ime_encoding_table.tsv` — verified source→word map

### Iteration 2 — DONE (Track A bridge proven byte-exact)
- Wrote `gen_bridge.py`: rewrites every IME mnemonic in the kernel inline-asm to
  `.word 0x..` (encoding via SpacemiT gas), preserving `\n\t` continuations.
- Applied to `ime1_kernels.cpp` (16) + `ime2_kernels.cpp` (514) = **530**
  instructions → `patched/`.
- **Proof:** compiled original vs patched `ime2_kernels.cpp` with the same gcc;
  **`.text` bytes are IDENTICAL** (3671 insns each). The bridge is semantically
  exact — stock LLVM/clang needs no `xsmtvdotii` to build these kernels.

## Next steps (pick up here)
1. Full clang build: compile patched `spacemit-llama.cpp` with clang ≥16 for
   riscv64 (RVV kernels need clang16+; the `.word` IME lines need nothing).
   System clang is 11 (too old) — source/install a recent clang, or use the
   bundled LLVM 22. Then deploy to K3, run llama-bench, confirm use_ime2:1 + ~71
   t/s. [If no clang available, Track A is already proven at the encoding level.]
2. Track B (the real port): clone llvm-project; add the 6 ops to the RISCV MC
   layer + rustc target_features; MC tests vs Appendix-B goldens.

### Iteration 3 — DONE (Track A end-to-end on stock clang; Track B greenfield)
- Finding: SpacemiT's *own* clang (LLVM 21 fork) also lacks the IME mnemonics —
  they patched only GCC/binutils. So Track B is genuinely greenfield.
- Stock **clang-20.1.8** builds the `.word`-bridged `ime2_kernels.cpp` for
  riscv64. Verified **357 IME2 instructions** present in the object via
  MATCH/MASK (vmadot.hp 16, u.hp 44, su.hp 76, vpack 156, vupack 44, vnpack4 21).
- clang-compat needed beyond `.word`: `-std=gnu++20` (kernel uses `auto`
  params), and `vsetvli`/`vsetivli` need explicit `, ta, ma` (gas defaults them,
  clang requires them). gen_bridge + a vsetvli pass handle both.
- llvm-project clone kicked off for Track B (background).

## Next steps (pick up here)
1. Track A packaging: configure a clang-20 CMake cross-build of the whole
   spacemit-llama.cpp (swap in patched kernels + vsetvli/c++20 fixes via a CMake
   toolchain file), produce llama-bench, deploy to K3, confirm use_ime2:1 + ~71
   t/s. (Compile-level already proven.)
2. Track B: in llvm-project, add the 6 ops to RISCV MC (feature xsmtvdotii,
   custom i4/i8 + v0/v1 operands) using Appendix A/B field layouts + MATCH/MASK;
   MC round-trip tests vs goldens; then rustc target_features.rs.

### Iteration 4 — Track B started (LLVM MC patch, pack ops)
- Located upstream support: `RISCVInstrInfoXSpacemiT.td` (+ formats in
  `RISCVInstrFormatsSpacemitV.td`), feature `FeatureVendorXSMTVDot`. Confirmed
  the base `vmadot` format matches our decode (OPMMA, Custom-1, vd/vs1/vs2).
- Cloned llvm-project (2.9G), branch `spacemit-ime2-mc`.
- Implemented the **pack family** (vpack/vupack/vnpack4): new feature
  `FeatureVendorXSMTVDotII`, `SMTVPack` format, 3 instr defs, MC test. Encodings
  driven by the verified MATCH/MASK (funct7 0110011 pack/upack, 0100001 npack4;
  bit14=unpack). Patch: `patches/0001-xsmtvdotii-pack-ops.patch`.
- NOTE: Appendix-B prose for pack opclass said 011011; correct is 011001 (the
  MATCH/MASK were right). Fix the plan doc's prose.
- NOTE: LLVM names ops `smt.vpack.vv` (prefix), but kernels write `vpack.vv`.
  Native kernel builds will need bare-name InstAliases (or smt.-prefix rewrite).
- Configured minimal RISCV-only LLVM build; `ninja llvm-mc` running (bg).

## Next steps (pick up here)
1. When llvm-mc finishes: run `llvm-mc` on `xsmtvdotii-valid.s`; confirm pack
   encodings match goldens (2b216a67 etc.) and the +feature gate works.
2. Add the `.hp` forms (vmadot{,u,su}.hp): needs custom operands — `i4/i8`
   element-type token + `v0/v1` scale reg + uimm3 idx. AsmParser/InstPrinter
   work. Encodings: MATCH 0xD000002B/0xCC00002B/0xD400002B, mask 0xDC00007F.
3. rustc target_features.rs: add `xsmtvdotii` (unstable).
4. Add bare-name InstAliases so the real kernels assemble natively.

### Iteration 5 — DONE (pack family VERIFIED in native LLVM)
- Built llvm-mc (RISCV-only). Ran the pack ops:
  - CHECK-ENC: vpack [2b,21,6a,67], vupack [2b,61,6a,67], vnpack4 [2b,b4,31,42]
    — match goldens byte-for-byte.
  - CHECK-ERROR: all 3 gated on +xsmtvdotii.
  - Disassembly round-trips (smt.vpack.vv v2, v20, v22, 2).
  - Base xsmtvdot vmadot tests still pass (no regression).
- => vpack/vupack/vnpack4 are natively supported in LLVM, matching SpacemiT gas.

## Next steps (pick up here)
1. `.hp` forms (vmadot{,u,su}.hp) — the novel operands:
   - `type` token i4/i8 -> bit29: custom AsmOperandClass + parseXSMTElemType
     (mirror parseFRMArg), InstPrinter printXSMTElemType.
   - `scale` v0/v1 -> bit25: model as 2-reg class {V0,V1} + custom encoder
     getXSMTScaleOpValue (V0=0,V1=1); avoids custom imm parsing.
   - `idx` uimm3 [14:12]; vd any parity (NO even constraint); sign in [28:26]
     (SS=100 UU=011 SU=101); [31:30]=11. MATCH 0xD000002B/CC/D4, mask 0xDC00007F.
   Format class SMTVMADotHP + 3 defs; MC test with goldens.
2. rustc target_features.rs: add xsmtvdotii (unstable).
3. Bare-name InstAliases (vpack.vv etc.) so real kernels assemble natively.

### Iteration 5b — DONE (all six IME2 ops assemble natively in LLVM)
- Added SMTVMADotHP format + vmadot{,u,su}.hp defs. Encodings byte-exact:
  vmadot.hp f2814c2b, vmadotu.hp cc44082b, vmadotsu.hp d645082b (matched goldens).
- All 6 XSMTVDotII ops now: assemble (CHECK-ENC pass), feature-gate, and
  round-trip disassembly. Base vmadot unregressed. MC test covers all 6.
- .hp scale(v0/v1) + type(i4/i8) modeled as uimm1 immediates for now.
- Patch: patches/0001-xsmtvdotii-all-six-ops.patch

## Next steps (pick up here)
1. Token sugar so the *real kernel syntax* assembles: $scale -> v0/v1,
   $ty -> i4/i8 (custom AsmOperandClass + parse/print, mirror parseFRMArg).
2. Bare-name InstAliases: vpack.vv/vmadot.hp without smt. prefix (kernels write
   bare names) — so unmodified kernel asm assembles with clang.
3. rustc target_features.rs: add xsmtvdotii (unstable) so -Ctarget-feature works.
4. (stretch) build clang from this tree; compile the UNMODIFIED kernels (no
   .word bridge) and diff vs gas; run on K3.

### Iteration 6 — DONE (token operands; LLVM assembles real gas syntax)
- Implemented custom operands mirroring parseTileLambda:
  - `i4/i8` element type -> bit29 (parseXSMTElemType/printXSMTElemType,
    isXSMTElemType predicate, XSMTElemTypeOp).
  - `v0/v1` scale reg -> bit25 (parseXSMTScale/printXSMTScale, isXSMTScale).
- Fixed a TableGen ordering bug (operand defs must precede the formats include).
- Result: `smt.vmadot.hp v24, v2, v8, v1, 4, i8` -> 0xF2814C2B and round-trips
  with v1/i8 tokens. All 6 XSMTVDotII ops pass CHECK-ENC with the EXACT gas
  syntax; base vmadot unregressed.
- Patch (3 commits): patches/0001-xsmtvdotii-complete.patch (439 lines).

LLVM MC-layer port: COMPLETE (assemble+disassemble+gate, byte-exact vs gas).

## Next steps (pick up here)
1. Bare-name InstAliases: kernels write `vmadot`/`vpack.vv`/`vmadot.hp` without
   the `smt.` prefix; add aliases so UNMODIFIED kernel asm assembles via clang.
2. rustc target_features.rs: add `xsmtvdotii` (unstable) — fetch the file from
   rust-lang/rust, write the one-line allowlist patch (can't build rustc here).
3. (stretch) build clang from this tree; compile the ORIGINAL (unbridged)
   kernels and run on the K3; diff vs gas baseline (71 t/s).

### Iteration 7 — DONE (rust patch + comprehensive validation)
- **rustc**: wrote target_features.rs allowlist patch — adds xsmtvdot +
  xsmtvdotii (Unstable, implied features mirror LLVM: xsmtvdot->zve32f,
  xsmtvdotii->xsmtvdot). patches/0002-rustc-xsmtvdotii-target-feature.patch.
  (Can't build rustc here; patch matches file structure + alphabetical order.)
- **Comprehensive validation**: ran all 263 unique kernel IME instructions
  through the patched llvm-mc vs the gas golden table:
  - my 6 ops (.hp + pack): **147/147 match gas byte-exact** — fully validated
    against real-world usage.
  - base vmadot family: 0/116 — NEW FINDING: kernels use a *typed base* form
    `vmadot{,u,su} vd, vs1, vs2, i4|i8` that UPSTREAM LLVM's xsmtvdot does not
    model (its SMTVMADot hardcodes bit29=1=i8; no i4, no explicit-type operand).

## Next steps (pick up here)
1. Typed base vmadot: extend upstream SMTVMADot to take the i4/i8 type operand
   at bit29 (or add xsmtvdotii typed variants). Needed for full kernel assembly;
   the i4 base form is unrepresentable today. Re-run the 116 to confirm.
2. Bare-name aliases or a smt.-prefix source rewrite so unmodified kernels build.
3. (stretch) build clang from the branch; compile original kernels; run on K3.

### Iteration 8 — typed base vmadot attempted; reverted to clean 6-op state
- Goal: support the typed base form `vmadot{,u,su} vd,vs1,vs2,i4|i8` (closes the
  last 116/263). Design: optional trailing type operand on SMTVMADot defaulting
  to i8 (encoding-identical to the existing 3-op for i8; i4 sets bit29=0).
- Implemented via AAsmOperandClass DefaultMethod (FRM pattern): the *typed*
  forms encoded correctly (vmadotsu ...,i4 -> 0xC245282B verified), BUT the
  optional default stopped applying to the plain 3-op base ("too few operands"
  for all of vmadot/u/su/us 3-op). The DefaultMethod-based optional-operand
  default does not trigger for these base ops as it does for FRM — needs deeper
  matcher investigation (likely the operand must be structured differently, or
  the 3-op needs an explicit no-type alias).
- To keep the tree validated, REVERTED the WIP. 6-op port + base xsmtvdot both
  still pass. No llvm-project commit (clean at the iteration-6 port).

STATUS: LLVM MC port of the 6 IME2 ops = COMPLETE + validated (147/147 real
kernel instrs). rustc allowlist patch = written. Typed base vmadot = the one
open item (i4 base unrepresentable in upstream; optional-operand approach
blocked on matcher behavior).

## Next steps (pick up here)
1. Typed base vmadot, take 2: instead of an optional operand, add explicit
   xsmtvdotii typed instructions for the i4 case only (bit29=0, conflict-free),
   and handle explicit ",i8" via InstAlias to the existing 3-op. Avoids the
   DefaultMethod matcher issue.
2. Bare-name handling (smt.-prefix rewrite or aliases) for unmodified kernels.
3. (stretch) build clang from branch; compile kernels; run on K3.

### Iteration 9 — DONE (typed base vmadot; LLVM MC port 100% of kernels)
- Take-3 succeeded where optional-operand (it8) and literal-token (it9a) failed:
  base vmadot gets a REQUIRED XSMTElemTypeBaseOp ($ty, bit29) whose printer omits
  the default i8, plus InstAliases for the bare 3-op syntax (ty=i8). One
  instruction (no decoder conflict); explicit alias (reliable default).
- Result: bare `vmadot v16,v0,v8` -> e2803828; `vmadotsu ...,i4` -> c245282b;
  disasm round-trips (bit29=1 bare, bit29=0 ",i4"); upstream xsmtvdot unregressed.
- **FULL VALIDATION: 263/263** unique kernel IME instructions assemble byte-exact
  vs SpacemiT gas, 0 errors. The LLVM assembler now covers the ENTIRE K3 IME
  instruction set the kernels emit.
- Patch (4 commits, 588 lines): patches/0001-xsmtvdotii-complete.patch.

## STATUS — port essentially complete
- LLVM MC port: COMPLETE — all 6 IME2 ops + typed base vmadot; 263/263 kernel
  instructions byte-exact; feature-gated; disassembly; no regressions; MC tests.
- rustc: target_features.rs allowlist patch written (0002).
- Track A (.word bridge): proven; stock clang builds the kernels too.

## Remaining (optional polish)
1. Bare-name handling: kernels write `vmadot`/`vpack.vv` without `smt.` prefix;
   a smt.-prefix source rewrite (trivial sed) or InstAliases lets the UNMODIFIED
   kernels build with clang. (The .word bridge already handles this need.)
2. (stretch) build clang from the branch; compile original kernels; run on K3.
3. Upstream prep: the .hp/pack ops lack a public spec (see plan §2) — would need
   SpacemiT to publish, or carry downstream.

### Iteration 10 — DONE (consolidation)
- Added smt_prefix.py (clean native-build path: prefixes kernel mnemonics with
  smt. for the patched LLVM) alongside gen_bridge.py (the .word stock-LLVM path).
- Cleaned up superseded patch files; renamed the LLVM patch to
  0001-llvm-xsmtvdotii-mc-support.patch (4 commits).
- Wrote README.md: results (263/263), the two build paths, patch inventory,
  design notes (custom operands, the typed-base InstAlias solution + the two
  failed approaches), and the upstreaming caveat.

### Iteration 11 — testing native Rust path (rustc-from-source build started)
- Decision: actually verify the rustc target_features.rs patch (path 2), which
  needs rustc built against an LLVM carrying the MC patch.
- Plan: clone rust-lang/rust; init its llvm-project submodule (pinned, version-
  matched); apply 0001-llvm-xsmtvdotii-mc-support.patch to src/llvm-project +
  0002 to compiler/rustc_target; minimal config.toml (x86_64 host + riscv64
  target, release); ./x.py build; then test `rustc -Ctarget-feature=+xsmtvdotii`
  with smt. mnemonics. Multi-hour build, runs across iterations.
- Corrected README test-coverage table to mark rustc-native as IN PROGRESS and
  K3-native run as not-yet (only gas-built upstream kernels have run on board).
- rust clone running (bg).

## Next steps
1. After clone: submodule update src/llvm-project; git apply MC patch there
   (handle context fuzz vs rust's pinned LLVM); apply rustc_target patch.
2. configure + ./x.py build (stage1 rustc). 3. Test native +xsmtvdotii.

### Iteration 12 — port to rust's supported LLVM (22.1), validated
- Found the version gap: my master patch is LLVM 23 (restructured XSMTVDot into
  a separate formats file); rust 1.98 pins LLVM 22.1 (older, inline style).
- Per "port to the llvm rustc supports": re-implemented the WHOLE port in rust's
  src/llvm-project (22.1) in ITS native inline style (RVInstSMTVDot/SMTVEncoding2,
  even-vd encoding): operands, SMTVPack + SMTVMADotHP formats, typed base vmadot,
  pack/.hp defs, InstAliases. Fixed two fuzz-misplacements (feature inside a
  foreach; parse fns nested in another function).
- Built llvm-mc from rust's 22.1 tree -> **263/263 byte-exact** vs gas. The
  LLVM side for rust is validated on the exact version rustc supports.
- Applied rustc target_features.rs patch (xsmtvdot/xsmtvdotii) cleanly.
- rust bootstrap fought submodules vs my patched src/llvm-project -> pivoted to
  EXTERNAL LLVM: building rust's patched 22.1 LLVM fully (X86;RISCV + llvm-config)
  to point rust at it (submodules=true for the rest). Full LLVM build running.
- Patches: 0001b-llvm22.1-rust-pinned-style.patch (rust's LLVM), 0002 (rustc).

## Next steps
1. When full LLVM built: bootstrap.toml -> [target.x86_64...] llvm-config=...,
   submodules=true; ./x.py build --stage 1 library.
2. Test: built rustc -Ctarget-feature=+xsmtvdotii + smt. mnemonics on riscv.

### Iteration 13 — rust build chained (autonomous)
- Configured rust for EXTERNAL LLVM (llvm-config -> rust's patched 22.1 build);
  submodules properly registered (backtrace, cargo) so submodules=false works.
- chain_rust_build.sh: waits for the full LLVM build, then runs x.py build
  --stage 1 library automatically. Running in background; progresses across
  iterations. Full LLVM build ~44% when chained.

### Iteration 15 — NATIVE RUST PATH VERIFIED (end-to-end)
- Built stage-1 rustc from rust 1.98 against the patched LLVM 22.1 (external
  llvm-config). Fixed the std build: compiler_builtins C intrinsics needed
  CFLAGS_riscv64gc_unknown_none_elf=-mabi=lp64d (hard-float, matches rv64gc).
- TEST 1: built rustc accepts -Ctarget-feature=+xsmtvdotii ("unstable", not
  "unknown"; target_feature="xsmtvdotii" in --print cfg).
- TEST 2: compiled a riscv64 no_std crate with smt. IME mnemonics under
  -Ctarget-feature=+v,+xsmtvdotii (NO .option arch) -> object contains the
  correct IME bytes (f2814c2b/c245282b/676a212b/4231b42b).
- => the rustc target_features.rs patch + LLVM MC patch work together: the rust
  feature flag enables and assembles the K3 IME instructions natively.

PORT COMPLETE AND TESTED: LLVM MC (master/23 + rust/22.1, 263/263) + rustc
native (verified). README test-coverage table updated.

### Iteration 16 — hardware capstone prepared (board intermittently down)
- Built the spec's vmadot-gemm-demo: SpacemiT gcc -S, smt-prefixed, assembled
  with MY patched llvm-mc (-mattr=+v,+xsmtvdotii). IME instruction stream is
  IDENTICAL to gas on this real GEMM. Linked a static riscv64 executable
  (gemm_demo_mymc) whose IME instructions were assembled by my LLVM port.
- Board was unreachable (No route to host) this iteration. Staged the binary and
  launched k3_hw_test.sh: waits for the board, scp+runs the demo, captures the
  demo's PASS/FAIL (vmadot result vs scalar reference) to k3_hw_test.log.

### Iteration 17 — upstream-quality negative tests; HW test still armed
- Board still down; k3_hw_test.sh watcher still waiting (will run gemm_demo_mymc
  and log PASS/FAIL when it returns).
- Added xsmtvdotii-invalid.s MC negative tests (bad i4/i8 token, scale not
  v0/v1, idx>7, pack level>3) — PASS on BOTH the master (LLVM 23) and rust
  (LLVM 22.1) trees. Required for upstream submission.
- Broad sanity: standard instructions (addi/vsetvli/vfmacc/fadd.d) unaffected.
- Refreshed exported patches (master = 5 commits).

### Iteration (testsuites) — LLVM + rustc test suites run
- LLVM MC/RISCV lit suite (602 tests): all xsmt + core + rvv pass (100 in the
  xsmt/core/rvv subset). Fixed one bug in MY test (xsmtvdotii-valid.s): the
  typed base vmadot is gated on XSMTVDot, not XSMTVDotII -> corrected CHECK-ERROR.
  Remaining 12 failures are unrelated pre-existing infra (riscv32-apple-macho
  Mach-O tests, llc-dependent twice.ll, mapping-symbols, vendor-symbol) — 0 of
  them reference xsmt; not caused by this port.
- rustc tidy: "All tidy checks succeeded" (validates target_features.rs
  alphabetical ordering / format of the xsmtvdot/xsmtvdotii entries).
- rustc tests/assembly-llvm (riscv): 47 passed, 0 failed, 1 ignored. Build
  completed successfully (CFLAGS_riscv64gc_unknown_none_elf=-mabi=lp64d for the
  compiler_builtins cross step).
- => both compiler test suites pass for the changed areas; no regressions.

### Iteration (full rustc tests/ui) — PASS (21519 tests)
- Ran the canonical rustc suite tests/ui (--stage 1, host x86_64): 21021 passed,
  1 failed initially. The single failure was ui/check-cfg/target_feature.rs —
  DIRECTLY caused by and EXPECTED from this change: it checks the known
  cfg(target_feature=...) values, which now include xsmtvdot/xsmtvdotii. Blessed
  the expected .stderr (+2 lines exactly) -> test passes; suite has 0 real
  failures. (A spurious 19745-fail run was the ui suite mis-targeted at the
  no_std riscv64gc-unknown-none-elf target, where every test fails for lack of
  std; not a real result.) Patch 0003 captures the bless.

### Build spacemit-llama.cpp with the patched assembler; llama-bench on K3
- Made the patched llvm-mc the assembler for the whole build via a wrapper
  (myas-wrapper.sh): clang -fno-integrated-as -B<wrapper>; the wrapper appends
  xsmtvdot/xsmtvdotii to the .s `.attribute 5` arch string, smt.-prefixes the
  IME mnemonics, fixes vsetvli ta,ma, then runs llvm-mc -mattr=+...,+xsmtvdotii.
- One source compat fix (clang vs gcc): rvv_kernels.h used a C++20
  abbreviated-template `auto` param; made it an explicit template
  (patch 0004). Built llama-bench + llama-cli (clang++ as the link driver to
  pull in libstdc++).
- libggml-cpu.so contains ~856 IME instructions assembled by the patched
  llvm-mc (smt.vpack 277, smt.vmadot 208, smt.vmadotsu.hp 88, smt.vmadot.hp 32,
  vnpack4 26, ...).
- On the K3 (use_ime2:1): llama-bench gemma3-4B Q4_0 -t 8 ->
  pp128 76.8, pp512 78.4, tg64 7.70 t/s (gas baseline was 71.1 / 7.84).
  => the patched-assembler IME2 kernels run at full speed on real silicon.
- Note: llama-cli aborts with an OpenMP affinity error (OMP #179,
  pthread_setaffinity_np EINVAL) on the reserved aicpu cores — a runtime
  threading-config issue, not the IME port. Correctness is established by the
  byte-identical encodings (263/263 vs gas, which generates coherent text), the
  standalone vpack-on-aicpu (IME2_AI_OK) and base-vmadot (CRef==C) tests, and
  llama-bench matching the gas baseline.
