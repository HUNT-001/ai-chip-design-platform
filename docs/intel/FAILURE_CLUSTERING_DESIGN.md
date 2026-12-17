# Failure clustering

`ava_graph/intel/clusters.py` groups failures at five levels. Each level is a
deterministic key or a deterministic walk over graph edges; no learned model
is used.

| Level | Two failures share a cluster when | Strength |
|---|---|---|
| `exact` | same Forge signature, `sha256(type|field|mnemonic)[:12]` | derived |
| `normalized` | same type, field and unit; unit is the single annotated module, else the opcode class (RV32IM table) | derived or inferred |
| `module` | annotated to the same module | inferred (design annotation) |
| `module_family` | annotated to the same module, or to modules joined by one `MODULE_DEPENDS_ON_MODULE` edge | inferred |
| `conditions` | same campaign, commit and tool versions | recorded |

Union-find joins failures; every cluster lists its failures, executions,
tests, campaigns, signatures, the campaigns it recurs in, and how many members
rest on weak evidence. `related_failures(fid)` answers "what else shares each
level's fact with this failure". A cluster is a lead for triage, never a
finding that its members share a cause.

## Measured on the labelled fixture

Nine failures, five ground-truth groups (the add-path regression in two
campaigns, the tool-version CSR failure in two campaigns, and three singletons:
the flaky multiply, the dirty-tree store failure, the disputed shift
failure). Pairwise precision and recall:

| Level | Precision | Recall | F1 | False-positive pairs | False-negative pairs |
|---|---|---|---|---|---|
| exact | 1.00 | 0.43 | 0.60 | 0 | 4 |
| normalized | 1.00 | 1.00 | 1.00 | 0 | 0 |
| module | 1.00 | 1.00 | 1.00 | 0 | 0 |
| module_family | 0.44 | 1.00 | 0.61 | 9 | 0 |
| conditions | 0.15 | 0.29 | 0.20 | 11 | 5 |

Why each level errs, from the false pairs:

* `exact` misses: `add` and `addi` are one defect (the same ALU path) with two
  signatures, because the mnemonic is part of the signature.
* `module_family` over-merges: `alu` instantiates `mul` and `shifter`, so the
  flaky multiply and the disputed shift failure join the add-path group.
* `conditions` mixes unrelated failures that ran in the same campaign and
  splits one defect across campaigns. It answers "what else broke in this
  run", not "what is the same bug".
* `normalized` and `module` score perfectly here because the fixture has
  exactly one module per opcode class and every failure is annotated. That is
  a property of the fixture, not evidence they generalize: on the real Ibex
  sample only 292 of 646 failures carry an annotation, and the other 354 stay
  singletons at the module levels.

These are numbers on nine synthetic failures. They show how each rule behaves
on a known construction; they are not real-world precision or recall.

## Why no ML model

A learned or embedding similarity would need labelled real failure groups to
train or even to evaluate, and the repository has none: every real failure in
the sample is a deliberately injected trace fault. On the fixture the
deterministic `normalized` level already separates the groups, so an
embedding could not show an improvement there, and any score it produced
could not be checked. The comparison is left as Day 7 work against a real
labelled set (`DAY_7_IMPLEMENTATION_BACKLOG.md`), with these deterministic
levels as the baseline it must beat.

## Use

```
python -m ava_graph query --graph g.json cluster_failures --args '{"level": "normalized"}'
```
