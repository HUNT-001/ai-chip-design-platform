# Risk feature definition

| Id | Name | Kind | Points |
|---|---|---|---|
| C1 | change_class | deterministic | riskiest class: state_machine, reset_behavior, interface, header, unclassified, module added/removed, instance_parameter_override 3; parameter, memory, pipeline, handshake, arithmetic 2; assertion-only, documentation 0 |
| C2 | change_size | deterministic | +1 above 20 changed lines, +2 above 60 |
| C3 | classification_uncertainty | heuristic | +2 unclassified, +1 mixed |
| D1 | dependency_position | deterministic | indirect through ports/parameters +2, logic only +1 |
| D2 | sibling_of_protocol_change | heuristic | +1 |
| O1 | objective_criticality | deterministic | +2 critical objective exposed, +1 high |
| H1 | linked_test_failures | statistical | +1 per recorded failure of a linked test, max 2 |
| H2 | prior_regression_here | statistical | +2 a linked test failed at a revision that changed this module |
| H3 | intermittent_linked_test | statistical | +1 |
| M1 | no_linked_test | missing | +3 |
| M2 | only_inferred_links | missing | +1 |
| M3 | no_history | missing | +1 |
| M4 | unknown_impact | missing | +3 |
| D8 | day8_graph_risk | deterministic | the Day 8 score, when a graph is given |

Not scored: the number of dependents (reported as blast radius only, as in Day 8).
Mandatory policy constraints are not features: they are rules M1-M9 in the selector.
