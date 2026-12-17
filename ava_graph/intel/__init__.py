"""Engineering intelligence over the verification graph.

Built on ``ava_graph`` (Day 4) and ``ava_evidence`` (Day 3); it adds no node
or edge kind and changes no record.

* ``history``      compare executions and campaigns of the same tests
* ``clusters``     group related failures, level by level
* ``investigate``  root-cause hypotheses with ids, tiers and evidence for and against
* ``impact``       what an RTL change reaches, and why
* ``recommend``    which tests to run next, and why
* ``explain``      one traceable document per execution, keyed the way Forge keys it
* ``scenarios``    the labelled fixture history the accuracy figures are measured on
* ``evaluate``     those measurements
"""
