# FuseSoC / Edalize integration

**Decision: configuration provider, not build backend.** FuseSoC resolves the core into an EDAM file; AVA builds with its own stages. If Edalize's Makefile ran the tool, AVA would see one `make` exit status and lose the per-stage records, classes and timeouts.

Flow (`ava_graph/eda/fusesoc.py`, `python -m ava_graph.eda fusesoc-spec`):

1. `fusesoc --cores-root {repo}/phase3 run --setup --target sim --tool verilator --build-root build VLNV`, run through `run_and_record` with isolation: the record keeps FuseSoC's version, the command and the EDAM file's hash.
2. Read the EDAM: `toplevel`, `files`, `parameters`.
3. Map each exported copy `src/<core>/<rel>` back to `<core dir>/<rel>` in the repo and require the same SHA-256. A copy that differs is refused.
4. Write the resolved `top`, `sources` and `defines` into the template's build stages; the spec gets `provenance` with the FuseSoC record id and digest, the EDAM hash and the file map.

Core added: `phase3/ava_phase3_alu.core` (`ava:phase3:alu_tb:1.0.0`, filesets rtl + tb, target sim, `NVEC` and `INJECT_BUG` as vlogdefine).

Supported: systemVerilogSource and verilogSource files; vlogdefine parameters with integer defaults. Refused with a reason: include files, VPI, hooks, other file types, vlogparam (a module parameter, which `-D` would get wrong), non-integer parameters. Dependencies between cores work as far as FuseSoC resolves them, but only one-core projects were run here.

Ran here: FuseSoC 2.4.7, Edalize 0.6.8 (Demo A). IP-XACT: not used; FuseSoC's file types follow IP-XACT 2014 names, which is all AVA reads.
