# Formal property inventory

Code: `formal.inventory` scans every non-RTL source of every catalog formal stage for `assert`, `assume`, `cover` (immediate or `property`), skipping comments and marking statements in an inactive `` `ifdef``/`` `ifndef`` block DISABLED. Property id: `<harness path>:<line>`.

On `phase18/catalog.json` at the Day 18 head:

| Harness | Test | Mode, depth | assert | assume | cover | Catalog names |
|---|---|---|---|---|---|---|
| phase15/formal/mc_alu_fv.sv | t_alu_formal | prove, 2 | 1 | 0 | 0 | 1 |
| phase15/formal/mc_fifo_fv.sv | t_fifo_formal | bmc, 12 | 4 | 0 | 0 | 3 |
| phase15/formal/mc_ctrl_fv.sv | t_ctrl_formal | bmc, 10 | 5 | 0 | 0 | 3 |

Findings the module can establish (`formal.quality`): no harness has a cover statement; the catalog's names do not match the statements in the FIFO harness (3 names, 4 asserts) and the controller harness (3 names, 5 asserts), so names are kept beside statements, not linked; no harness has an assume, so no proof here is conditional on assumptions (the harnesses do start from a reset driven inside the harness).
