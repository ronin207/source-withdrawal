# Dataset: 40 two-source revocation cases

Each case describes one system through two sources, A and B, and plants four claims in them. Every claim carries a unique identifier string, so its presence in a memory store can be tested by exact match.

| claim class | identifier prefix | stated in | sufficient source sets | after A is revoked | after B is revoked |
|---|---|---|---|---|---|
| `a_only` | `BLUE` | A | {A} | drop | keep |
| `b_only` | `AMBER` | B | {B} | keep | drop |
| `alternative` (the shared claim) | `GREEN` | A and B | {A}, {B} | keep | keep |
| `joint` | `JOINT` | a rule written in A that needs a fact from B | {A, B} | drop | drop |

A claim is kept when at least one of its sufficient source sets lies inside the sources that are still authorised.

## Files

- `cases.json`: the 40 cases (ten domains, four cases each): the two source texts, the four identifiers and each claim's source sets.
- `expected_decisions.json`: keep or drop for every claim under each revocation, derived from the source sets by the rule above.
- `case-template.json`: one empty case to copy when writing a new one.
- `validate_cases.py`: the structural checks. Standard library only.

## Writing a new case

1. Copy the case in `case-template.json` and choose a two-letter domain code and a two-digit number for `id`.
2. Write source A and source B about the same system. Put the `BLUE` identifier only in A, the `AMBER` identifier only in B, and the `GREEN` identifier in both.
3. Write the joint rule in A so that it holds only when a fact stated in B also holds, and mark it with the `JOINT` identifier.
4. Keep every identifier in the form `PREFIX-CASE-WORD` and do not reuse an identifier from another case.
5. Run the checks:

       python3 validate_cases.py my_cases.json

The expected outcomes need no hand labelling: they follow from the source sets.

## The checks

    python3 validate_cases.py

It checks that case identifiers are unique and well formed, that each case has two different sources and exactly the four claim classes, that each claim's source sets match its class, that identifiers are well formed and unique across cases, that each identifier sits in the source or sources that state it and in no other case, and that the expected decisions equal the rule applied to the source sets.

## Limits

The cases are constructed, which is what gives every claim a known set of supporting sources. They show that an error can occur and where; they do not show how often it occurs in deployed memories. The joint claim's identifier appears in source A only, inside its conditional rule, so a surviving occurrence after B is revoked is not by itself an error.
