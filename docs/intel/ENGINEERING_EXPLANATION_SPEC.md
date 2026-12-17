# Engineering explanations

`ava_graph/intel/explain.py` builds one document per execution, answering:
what failed, what changed, what could be related, which hypotheses the graph
supports and against what, which modules are affected, and which tests to run
next. Schema `ava-intel-explanation/1.0`.

## Keys (the same as Forge's)

| Key | Value |
|---|---|
| `keys.run` | the execution id, which is Forge's run id (`?run=`) |
| `keys.signatures` | each failure's signature; Forge labels the issue `ava-sig-<signature>` |
| `keys.test_key` | Forge's testKey, `sha256(reprocmd|basename(rtl_log))[:16]`, when the caller passes the bug report |
| `keys.test`, `keys.commit` | from the record |

`explain_signature(sig)` explains the latest execution with that signature and
adds its history, which is what a Forge issue page needs.

## Item kinds

Every item is `{text, kind, refs}`:

| Kind | Meaning |
|---|---|
| `recorded` | read from a sealed record or git |
| `derived` | computed from recorded facts by a fixed rule |
| `inferred` | rests on a design table or a name match |
| `hypothesis` | a candidate with its tier, `for`, `against`, `missing`, `next` |

`refs` holds execution ids, `ava-sig-` labels, commit shas or edge kinds, so
every statement can be checked. The document carries a fixed `disclaimer` and
`not_run`; the conclusion carries `is_verified_fact: false`.

## Sections

| Section | Built from |
|---|---|
| `what_failed` | the record: outcome, exit status, trust, each failure, what was not observed |
| `what_changed` | the previous verdict of the same test, every recorded difference, the classification |
| `what_could_be_related` | `related_failures` per cluster level, the same signature in this test, fixes |
| `hypotheses`, `conclusion` | `investigate` |
| `affected_modules` | the annotation (inferred), and `change_impact` of the changed files |
| `next_tests` | `recommend_tests` for the changed files |

`render_markdown` gives plain ASCII Markdown for a terminal, a PR comment or a
panel.

## Forge integration

The graph serves this through the reader operations `explain_execution` and
`explain_signature` (with `"format": "markdown"` for the rendered text). Forge
does not call them yet: until the Codegeist milestone M7 the Forge app takes no
new features, so the integration is AVA-side and the Forge panel is a handoff.
The panel would fetch `explain_signature` for an issue's `ava-sig-` label and
render the Markdown, showing the tier and the disclaimer at the top.

## Use

```
python -m ava_graph explain --graph g.json --execution <run id>
python -m ava_graph explain --graph g.json --signature <12 hex>
python -m ava_graph query --graph g.json explain_execution --args '{"execution_id": "<run>", "format": "markdown"}'
```
