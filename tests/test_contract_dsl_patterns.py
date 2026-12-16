"""#161: @contract stacked above @for_instruction must keep the pattern.

Decorators apply bottom-up, so for_instruction ran before contract had
registered anything and every built-in contract kept pattern=None.  A None
pattern applies to every record, so ecall_generates_trap failed any record
without a trap once real commit logs reached the runner.
"""
from AGENT_H import contract_dsl
from AGENT_H.contract_dsl import ContractRunner, _REGISTRY, contract, for_instruction

EXPECTED_PATTERNS = {
    "x0_always_zero": None,
    "mul_result_matches": r"mul\b",
    "div_rem_defined": r"div\w*|rem\w*",
    "mret_restores_pc": r"mret",
    "ecall_generates_trap": r"ecall",
    "csr_write_reflected": r"csrr[ws].*",
}


def _builtins():
    return {c.name: c for c in _REGISTRY if c.fn.__module__ == contract_dsl.__name__}


def test_every_builtin_contract_keeps_its_instruction_pattern():
    got = {name: c.pattern for name, c in _builtins().items()}
    assert got == EXPECTED_PATTERNS


def test_ecall_contract_does_not_apply_to_an_addi():
    ecall = _builtins()["ecall_generates_trap"]
    assert not ecall.applies("addi x1, x0, 1")
    assert ecall.applies("ecall")


def _rec(pc, disasm):
    return {"pc": pc, "disasm": disasm, "regs": {"x0": "0x0", "x1": "0x1"}}


def test_clean_nop_log_has_no_contract_violations():
    log = [_rec(f"0x{0x80000000 + 4 * i:08x}", "addi x0, x0, 0") for i in range(20)]
    r = ContractRunner().check(log, [dict(e) for e in log])
    assert r["total_violations"] == 0, r


def test_an_ecall_without_a_trap_is_still_caught():
    log = [_rec("0x80000000", "ecall")]
    r = ContractRunner().check(log, [dict(e) for e in log])
    assert r["total_violations"] == 1
    assert r["violations"][0]["contract"] == "ecall_generates_trap"


def test_decorators_work_in_either_order():
    before = len(_REGISTRY)
    try:
        @contract("pattern below")
        @for_instruction(r"lw\b")
        def _below(ctx):
            pass

        @for_instruction(r"sw\b")
        @contract("pattern above")
        def _above(ctx):
            pass

        added = {c.name: c.pattern for c in _REGISTRY[before:]}
        assert added == {"_below": r"lw\b", "_above": r"sw\b"}
    finally:
        del _REGISTRY[before:]
