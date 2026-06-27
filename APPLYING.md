# Applying the patches

These patches add SpacemiT K3 **IME** (Integer Matrix Extension, `xsmtvdotii`)
support to LLVM and Rust. There are two LLVM variants — pick the one matching
your tree — plus the Rust changes.

## LLVM

The two LLVM patches implement the **same** instructions; they differ only in
code style to match the LLVM version they target.

| Patch | LLVM version | Style |
| ----- | ------------ | ----- |
| `patches/0001-llvm-xsmtvdotii-mc-support.patch` | 23 (current `main`) | separate `RISCVInstrFormatsSpacemitV.td` |
| `patches/0001b-llvm22.1-rust-pinned-style.patch` | 22.1 | inline formats (`RVInstSMTVDot`/`SMTVEncoding2`) |

```sh
# upstream main (LLVM 23)
git -C llvm-project am   path/to/patches/0001-llvm-xsmtvdotii-mc-support.patch
# OR, against an LLVM 22.1 tree (e.g. rust's src/llvm-project):
git -C llvm-project apply path/to/patches/0001b-llvm22.1-rust-pinned-style.patch
```

If a hunk fuzzes (vendor `XSMTVDot` base support has shifted between releases),
apply with `patch -p1 --fuzz=3` and check the result builds. Build & test:

```sh
cmake -S llvm -B build -G Ninja -DLLVM_TARGETS_TO_BUILD=RISCV -DCMAKE_BUILD_TYPE=Release
ninja -C build llvm-mc FileCheck count not
build/bin/llvm-lit llvm/test/MC/RISCV/xsmtvdotii-valid.s llvm/test/MC/RISCV/xsmtvdotii-invalid.s
```

## Rust

```sh
# rust-lang/rust checkout
git apply path/to/patches/0002-rustc-xsmtvdotii-target-feature.patch   # allowlist
git apply path/to/patches/0003-rustc-ui-test-bless-target-feature.patch # ui test bless
# build rust against an LLVM carrying the 22.1 patch (external llvm-config or its submodule)
```

After building, the feature works natively:

```rust
#![no_std]
use core::arch::asm;
pub unsafe fn k() { asm!("smt.vmadot.hp v24, v2, v8, v1, 4, i8"); }
// rustc --target riscv64gc-unknown-none-elf -Ctarget-feature=+v,+xsmtvdotii
```

## Building the SpacemiT kernels without patching a compiler

`gen_bridge.py` rewrites the IME mnemonics in `spacemit-llama.cpp`'s kernels to
`.word` encodings so **stock** clang/rustc assemble them (no extension support
needed). `smt_prefix.py` instead prefixes them with `smt.` for a patched LLVM.
`ime_encoding_table.tsv` is the verified source-instruction → 32-bit-word map.

## What's covered

The six instructions LLVM lacked and the kernels use — `vmadot{,u,su}.hp`,
`vpack/vupack/vnpack4.vv`, and the typed base `vmadot{,u,su} …, i4|i8` — all
assemble byte-exact vs SpacemiT `gas` (263/263 unique kernel instructions),
feature-gated, with disassembly and invalid-operand diagnostics. See `README.md`
and `DEVELOPMENT-LOG.md`.
