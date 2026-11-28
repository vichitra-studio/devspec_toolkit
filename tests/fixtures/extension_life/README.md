# extension_life: two host extensions and the files of their whole life

Used by `tests/integration/test_extension_life.py` (support: `tests/integration/_extension_life.py`). The host is the
worked example as `ready_host` builds it; the names below are of that example, of no real project.

## The two extensions
- `ext-01-reset-token-policy` (the rules a reset token obeys). A context kind `key-material` (links to a component
  and to a secret of step 02a); an obligation kind `token-policy` (derives from an FR, relies on the key, names
  fixtures as verifiers); an obligation kind `policy-clause` nested in the policy (derives from a criterion or an
  invariant, `constrains` an API, has verifiers of its own); a section with no node (`review_checks`).
- `ext-02-reset-mail` (the mail that carries the link). A context kind `mail-channel` (derives from a seed, relies
  on a third party); an obligation kind `delivery-rule` (derives from an FR, is `part_of` its channel, relies on the
  `token-policy` of the other extension, names a job as verifier); a section with no node; open items (`ambiguities`).

## The files
- `spec/extensions/`: the two schema files and the two data files as the life leaves them (the final state).
- `manifest_entries.json`: the decision, the two entries and the labels they use, for `13_extension_manifest.json`.
- `roadmap_criteria.json`: the five criteria of the task that refine the obligations in scope.
- `drafts/`: the two data files as first written (`step create 13 <entry> --from`), the five plan items of the
  milestone, and the open item of stage 1.

## What the test replays (each stage on a copy of the state the stage before left)
1 author (entries, schema and data files, seed route, open item, step gate, `step ready 14`); 2 the criteria of step
14 and what the gate says of an obligation nothing uses; 3 edits by id and the lock (patch, insert, nested insert,
delete, rename, a new top-level item); 4 two upstream edits, `stale`, `attest` upward first; 5 removal of an item a
criterion refines, then of the whole first extension with its files first (the refused state); 5b that removal in
the order prompt 13 gives, the graph read after every step; 6 the merge gate on a branch with the open item,
answered, deleted; 7 the milestone (packs 16a, 16b, 16c, plan items, records, bindings, run, review, sign-off,
close); 8 `release prep` on proven obligations and on one that is bound and never run, and the refused cut; 9
eighteen mistakes, one finding each at the step gate of 13, on this fixture and on `tests/fixtures/extension_example`.

## What it does NOT cover
- A cut that passes: the worked example has debt of its own, so `release --tag` is only seen to refuse.
- A binding at a stage below the one its node needs; two levels of nesting; a schema that reaches itself through
  `allOf`; a stray schema file with no entry (a stray data file and a stray `notes.json` are covered).
- The merge gate while a schema is refused; `specdev diff` between two commits; a base ref whose schema is refused.
- An edit of an obligation after its plan item is recorded (the stale record, E812 and E343).
- One finding the texts do not settle, left out of every comparison: E740 of `nfr-latency-reset-email` (whether
  `justified_by` of an entry is a use).
