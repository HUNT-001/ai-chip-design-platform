"""The EDA integration layer: one contract around every external tool AVA runs.

Day 14 put the tools behind stage kinds (``ava_graph.vcampaign.stages``) and
sealed records (``ava_evidence.manifest``).  This package adds what a tool
integration needs on top of that, without a second runner:

* ``contract``  tool descriptors, the execution lifecycle, error classes and the
                normalized execution result (and the check that refuses one a
                record does not back)
* ``config``    argument and path checks done before anything runs
* ``classify``  failure classification from the sealed record and its own logs
* ``fusesoc``   FuseSoC/Edalize as a project configuration provider
* ``graph``     execution lifecycle and counterexamples in the verification graph,
                and the two trace queries

Nothing here decides a verdict about the design.  ``design_correctness`` is
always ``NOT_CLAIMED``.
"""
