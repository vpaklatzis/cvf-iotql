# Committed workflow scripts

`kusto/` contains the fixed database, `IoTTelemetry`, and CSV mapping management
commands used by issue 002. Runtime interpolation is limited to a validated
disposable database identifier. Generated queries never execute through the
management endpoint.

Later backlog issues may add narrow entry points only after their interfaces
and validation gates exist.

`validate_issue_015_human_review_approvals.py` validates the two detached
successor approvals against their exact reviewed artifact and payload hashes;
it does not authorize science or open a protected split.

`build_issue_016_preregistration.py` deterministically writes or checks the
post-Issue-016 protocol candidate, semantic diff, and unfilled human-review
request. `validate_issue_016_preregistration.py` verifies that candidate's
approvals, source/config hashes, four-candidate generation budget, label-blind
primary selector, train/validation-only development selector, and pending
authorization state without opening validation or final-test artifacts.
