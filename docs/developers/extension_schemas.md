# Extension Schemas (Step 13)

An extension is a spec of the host's own for a domain the core steps do not describe: a database, a model, a queue.
The host writes its schema and its data. The items of the data are nodes of the spec graph: they link to the nodes
of earlier steps, a task criterion refines them, a verifier proves them, and the implementer reads them in the context
pack.

The commands below are run from the host root. The id and step forms, `step create`, `node`, `attest`, `stale`,
`trace`, `verify`, `status` and `spec-check` take `--repo-root ./devspec_toolkit --spec-root ./spec --git-root .`; a
`specdev json` command that is given a file path takes `--repo-root ./devspec_toolkit` only. The flags are left out
of the command lines of this guide.

## The parts

| Part | Place | Says who it is |
|---|---|---|
| The manifest entry | `spec/13_extension_manifest.json`, `.extensions[]` | `"extension_id": "ext-NN-<topic>"` |
| The schema file | `spec/extensions/ext_NN_<topic>.schema.json` | `"$id": "vc:ext-NN-<topic>"` (JSON Schema draft 2020-12) |
| The data file | `spec/extensions/ext_NN_<topic>.json` | `"$schema": "vc:ext-NN-<topic>"` |

The file names are the `extension_id` with its hyphens replaced by underscores. The tool finds the two files by a scan
of `spec/extensions/`: nothing is registered by hand, and nothing of a host enters `tools/schema_registry.json`. Step
13 owns every JSON file directly in that folder; a sub-folder and a file that is not `.json` are not read.

```mermaid
flowchart LR
  entry["ext-01-database<br/>extension (plan)"]
  ds["ds-identity<br/>datastore (context)"]
  tbl["tbl-reset-token<br/>table (obligation)"]
  comp["identity-service<br/>component, step 02"]
  fr["fr-password-reset<br/>FR, step 04"]
  fix["fix-password-reset-reused-token<br/>fixture, step 08"]
  tc["tc-reset-token-table<br/>task criterion, step 14"]
  entry -- justified_by --> comp
  entry -- justified_by --> fr
  ds -- derives_from --> comp
  tbl -- derives_from --> fr
  ds -. "holds (nested: tables[] of the item)" .-> tbl
  tbl -- verified_by --> fix
  tc -- refines --> tbl
  tc -- verified_by --> fix
```

This is the example of the toolkit: `tests/fixtures/extension_example/` is laid over the worked example
`tests/fixtures/graph_example`. Its schema file, `spec/extensions/ext_01_database.schema.json`, is the model of a host
schema. Its deltas `declare_extension` and `refine_table` add the manifest entry and the task criterion; the other
deltas each break one rule of the table under "Findings".

## The manifest entry

An entry is a node of kind `extension`, role `plan`. Its `justified_by` is required and lists at least one node that
makes the extension necessary: a component, a third party, a capability, an FR or an NFR. The prose `justification`
says why and names no id (E752 reports an id in the text). The other fields and their bounds are in
`prompts/prompt_13_extension_manifest.md`.

## The schema file

The host writes it as a file; it is the host's own JSON Schema. What it may declare (kinds, roles, links, the keys
that are refused) is in [schema-annotations.md](schema-annotations.md), "An extension schema". In short:

| It declares | With | Rule |
|---|---|---|
| A kind | `x-node` on an array property: `kind`, `role`, `id`, `contract` | The role is `context` or `obligation-system`. The kind name is used by no toolkit kind and no other extension |
| A link | `x-link` on an array property of the item (not of an object or array further down it, nor on its `items`: ANNOT-05), or anywhere the property applies in place (a `$ref`, `allOf`, `anyOf`, `oneOf`, `then`, `else`, `dependentSchemas`, in this file or another), one per field, named with a link verb: `kinds`, `required`, `built`, `same_step_kinds`, `additional_kinds` (the verb decides `built`: a `built` key that contradicts it is refused) | It names nodes of earlier steps by the name of their kind (`fr`, `criterion`, `api`, `component`, `third-party`, `fixture`, `job`, ...: `specdev node show <id>` prints the kind of a node); a kind of step 13 only when `same_step_kinds` lists it too. A verb keeps its meaning: `relies_on` and `part_of` name third parties only (`third-party`), and one that names another kind is refused (a line of the E520 below). The nodes of an extension held in another of its nodes are nested in its item; a node of the extension that another depends on is named in a plain field with no `x-link`; a dependency that no verb's meaning states (an item's use of a secret of step 02a; a dependency on an item of another extension that no verb states, as a delivery rule's use of a token policy) is a plain field too: the closed set of verbs is enough, and a plain field is data, so nothing resolves the id it holds. A verb that does state a dependency on another extension's item may name that kind when `same_step_kinds` lists it, with no new verb |
| The proof of an obligation | A `verified_by` link to `fixture` and `job` on the obligation kind | Each item names there what proves it; a `verified_by` that names another kind is refused (a line of the E520 of the extension schemas) |
| A seed as a source | `seed` in the `kinds` of a `derives_from` | The seed manifest routes the seed to step 13: `specdev json patch spec/common/seed_manifest.json '.step_requirements."13"' '["<seed-id>"]'` while step 13 has no route, `specdev json insert spec/common/seed_manifest.json '.step_requirements."13"' '"<seed-id>"'` once it has one (the patch replaces the list); E749 at the step gate otherwise |
| Open items | `"ambiguities": {"$ref": "vc:core:collections#ambiguityList"}` at the top | Without the property the data file may hold no such list |
| Shared shapes | `$ref` to `vc:core:*` and to another extension schema of the folder (`vc:ext-NN-<topic>#/...`) | A kind of a toolkit step schema may not be reached by `$ref` |

A kind may be nested in another kind (an index in a table): the array property with the `x-node` of the inner kind
stands among the `properties` of the item of the outer kind, and each inner item is a node held by the outer item.
The label that `specdev node show` and the packs print for an item is the first of `title`, `name`, `statement`,
`text`, `description`, `summary`, `label` and `preferred_label` that it holds. Each item declares `lifecycle`; an obligation item also
`scope`, `scope_reason` and the reason rule; an item that `specdev node rename` is to rename declares `aliases` (an
array of `vc:core:atoms#kebabId`).

## The life of an extension

| Stage | Command | What happens |
|---|---|---|
| Declare | `specdev step create 13 --from <manifest-draft>` | Writes the manifest with its entries and the lock entry of each `justified_by` |
| Write the schema | none: a file (no command creates `spec/extensions/` or a schema file) | The step gate reports an entry with no schema file |
| Write the data | `specdev step create 13 <extension-id> --from <data-draft>` | Checks the draft against the schema file, resolves every link, writes the data file and the lock entries |
| Gate the step | `specdev spec-check spec --step 13` | `RESULT: CLEAR` when the files, the schema and the links hold |
| Schedule (step 14) | `specdev json insert --id <task-id> .acceptance_criteria '<criterion>'` | A criterion `refines` the obligation and lists one of the obligation's verifiers. E740 for an obligation nothing uses (see below), E744 for a task that falls under an item with a `constrains` link and does not refine it, E745 for a verifier the obligation does not name |
| Plan, build, review | `specdev trace --recipe 16a <task-id>`, `--recipe 16b <plan-item-id>`, `--recipe 16c <milestone-id>` | The obligation is under `obligations` (each one another node holds, a nested item or a criterion of an FR, with the nodes that hold it in brackets, nearest first); the section `extension context` lists the context nodes it links to, the context nodes nested in it at any depth, and each obligation of an extension it links to that is not under `obligations` (one hop: not what those link to in turn). Only nodes of extensions are listed there: an API or a criterion the obligation itself names in `constrains` or `derives_from` is in no section of the pack, as for an obligation of the toolkit (read it with `specdev node show <id>`). The row is printed in every pack of a host where an extension declares an obligation kind that holds a context kind nested in its items or links to a context kind of an extension, and reads `none` when the pack holds no such node; where the obligation kinds link only to obligation kinds of an extension, it is printed when it has a node; otherwise there is no row (the example: `tbl-reset-token (ds-identity)` under `obligations`, no `extension context`; with the table's columns made a context kind, `extension context  col-reset-token-expires-at, col-reset-token-member-id, col-reset-token-token-hash, col-reset-token-used-at`, and `none` once no criterion refines the table). A context node of an extension that `constrains` a node of the pack is under `constraints`, as an invariant or an NFR is (`constraints  inv-reset-token-single-use, nfr-latency-reset-email, ret-member-credential-purge` when the retention rule constrains the refined table) |
| Prove | `specdev verify bind <verifier-id> --command "<command>" --guard "<regex>" --proves <node-id>`, `specdev verify run --milestone <milestone-id>` | The binding names the obligation. A fixture that is bound for other nodes already gets a second binding with `--proves <obligation-id>`: the finding of the close gate gives the command. An obligation of an extension is proven at stage `dev`. The run of a milestone runs the verifiers its criteria name |
| Release | `specdev release prep` | Runs every binding still without evidence, so also a verifier that only the obligation names. The release gate asks that the obligation is built (a closed criterion refines it: E914 otherwise) and proven (E348 otherwise) |

Later changes:

| Change | Command |
|---|---|
| An entry more | `specdev json insert --step 13 .extensions '<entry>'`, then its two files. The entry carries its `extension_id`: none is made for it (E767 below) |
| The first entry of a manifest that says `none-required` | `specdev json insert --step 13 .extensions '<entry>'` is refused (E767, nothing written): the decision `none-required` allows no entry, and the first entry changes the decision, its rationale and `canonical_refs_used` in one write. The message prints the operations with the entry and its labels filled in: write them into a file, put the rationale (at least 40 characters) in place of `<why the project needs this extension>`, then run the two commands it prints, `specdev json patch spec/13_extension_manifest.json --batch <ops-file>` and `specdev attest <extension-id> --yes` with the root flags of the host. The operations are checked first: an entry the schema refuses is refused in the schema's words, and no operation is printed |
| A field or a link of an item | `specdev json patch --id <node-id> .<field> '<value>'`, `specdev json insert --id <node-id> .<list-field> '<value>'` |
| Remove an item | `specdev json delete --id <node-id>` |
| A new item at the top of a data file | `specdev json insert --step 13 .<section> '<item>'`: the tool finds the one data file whose schema declares the section, inserts the item there and writes the lock entries of its links. When two data files declare that section, the command is refused and names both: insert by path, `specdev json insert spec/extensions/ext_NN_<topic>.json .<section> '<item>'`, then `specdev attest <new-id> --yes` |
| A new item nested in an item | `specdev json insert --id <parent-id> .<list-field> '<item>'` |
| Rename an item | `specdev node rename <old-id> <new-id>` (the item's schema declares `aliases`) |
| Rename an entry | Not by id: E770 says how to do it by hand |
| Remove an extension | In this order: the criteria that refine its obligations and the links of other extensions to its kinds (the link property out of `properties` and `required` in that schema file, then the field out of each item by path), and each plain field of another extension that names one of its nodes pointed at another node (`json patch --id`) or, when none takes its place, taken out as a link field is: out of the schema file first (`properties` and `required`; while `required` lists it, the delete of the field is refused, `'<field>' is a required property`), then out of each item by path (no check reports a plain field); `specdev json delete --id <extension-id>`; `git rm` of its two files; its label out of `canonical_refs_used` of the manifest (`specdev json delete spec/13_extension_manifest.json '.canonical_refs_used[<index>]'`); `specdev attest --prune`, then `specdev stale` and `specdev attest <node-id> --yes` for each holder it lists |
| Remove the last extension | The criteria and links go first, as above. `specdev json delete --id <extension-id>` of the last entry of a manifest that says `extensions-required` is refused (E767, nothing written): the decision needs an entry, and removing the last one changes the decision to `none-required`, its rationale and `canonical_refs_used` in one write. The message prints the operations (the labels the rest of the manifest still uses kept): write them into a file, put the rationale (at least 40 characters) in place of `<why no domain needs an extension now>`, then run the three commands it prints, `specdev json patch spec/13_extension_manifest.json --batch <ops-file>`, `git rm` of the extension's files and `specdev attest --prune` with the root flags of the host |
| The schema file | Edit the file, then `specdev spec-check spec --step 13` |

An edit of a contract field of an item makes the links that point at it suspect (E763), and so does an id added to,
taken out of or changed in one of the item's own link fields (a new verifier in `verified_by` too): `specdev stale`
lists them, `specdev attest <node-id> --yes` accepts each after it is read. On a milestone in progress the recorded
actions of the plan items that realise the item become stale with it (E812 at the close gate: record the action
again).

When an obligation is used and when it is built are two questions. It is **used** (no E740) when a criterion refines
it, when another item links to it (`verified_by` and `justified_by` are not uses), or when an item nested in it is
used. It is **built** (no E914 at the release gate) when a criterion of a closed milestone refines it, or when every
obligation nested in it that is in scope is built. So an obligation that holds nested obligations needs no criterion
of its own, and one that only another item links to passes the step gates and still needs a criterion before the
release.

While a schema file is refused, or is removed while another schema still names one of its kinds, no graph command
runs (`stale`, `node`, `status` answer with the E520 of the cause): correct the file the finding names. `specdev node show <id>`, `trace`, `stale`, `attest`
and `status` treat a node of an extension like any other node.

## Open items

An open item of step 13 is a question about a seed or about nodes of earlier steps; an item about a node of step 13
itself is refused (E702). It stands in the manifest (`specdev json insert --step 13 .ambiguities '<item>'`) or in the
`ambiguities` list at the top of a data file whose schema declares it (written by path; the two commands are in
`prompts/prompt_13_extension_manifest.md`, "Open Items"; the insert creates the list when the file has none yet). Both are open items of step 13: W630 at the step gate, E631
at the merge gate, and `specdev upstream-backlog spec` lists them.

## Which folder a command reads

A command reads the spec folder it is told: `--spec-root`, else the folder it is handed.

| Command | Handed | Reads |
|---|---|---|
| `specdev spec-check spec`, `validate-all spec` | The spec folder | The extensions of that folder |
| `specdev validate spec/extensions/ext_01_database.json`, `json schema`, `context review` with no `--spec-dir` | One file | The path alone: the folder above a folder called `extensions` is taken for the spec folder |
| `canonical-integrity`, `canonical-autofix`, `spec-quality-lint`, `validate-all` on `spec/extensions` | The `extensions` folder | Needs `--spec-root ./spec`. Without it the folder is taken for a spec folder: `validate-all`, `canonical-integrity` and `canonical-autofix` report each data file as E520 `schema_uri_mismatch`, with the way out in the message |

`specdev validate` on a schema file prints what the step gate says of that schema (`OK` when it is accepted). A copy of a data file outside a folder called `extensions` is E520 `schema_uri_mismatch`: the schema of an extension judges its own data file and no other.

## Findings

Every text below is copied from a run on a copy of the example. Step 13 owns them unless the row says otherwise.
One mistake is one finding: a refused schema file brings no second line about its data file, and the graph commands
answer with that same finding. A schema of the folder whose `$ref` reaches the refused one is refused too, with its own
line that names the refused file it depends on (`refers at ... which is refused: correct that file first`).

| Finding | Meaning | What to do |
|---|---|---|
| E520 `13_extension_manifest.json: Extension 'ext-01-database' has no schema: expected extensions/ext_01_database.schema.json (a JSON Schema whose "$id" is "vc:ext-01-database")` | An entry without its schema file | Write the schema file |
| E520 `13_extension_manifest.json: Extension 'ext-01-database' has no file: expected extensions/ext_01_database.json (its "$schema" is "vc:ext-01-database")` | An entry without its data file | `specdev step create 13 ext-01-database --from <draft>` |
| E520 `extensions/ext_03_queue.json: no entry of 13_extension_manifest.json declares it; declare the extension 'ext-03-queue' in 13_extension_manifest.json (an entry with that extension_id), or delete the file` | A JSON file of the folder that belongs to no entry. A name of another form reads `extensions/notes.json: no entry of 13_extension_manifest.json declares it; an extension's files are named ext_NN_<topic>.schema.json and ext_NN_<topic>.json: give it the name of a file of an extension and declare that extension, or delete the file`. It is the one finding about the file: its `$schema` and its shape are not judged | Declare the entry, or delete the file |
| E520 `extensions/ext_01_database.json: the spec has no 13_extension_manifest.json to declare it` | Files of an extension and no manifest | Create the manifest |
| E520 `Extension schema extensions/ext_01_database.schema.json is not a valid JSON Schema: 'arrray' is not valid under any of the given schemas (at /properties/datastores/items/properties/tables/type). Until it is corrected, its data file extensions/ext_01_database.json is not checked and the graph of this spec is not built` | The schema file is no JSON Schema | Correct the place the message names |
| E520 `Extension schema extensions/ext_01_database.schema.json has the "$id" "vc:ext-01-db"; its file name gives "$id": "vc:ext-01-database". Until it is corrected, its data file extensions/ext_01_database.json is not checked and the graph of this spec is not built` | A wrong `$id`; the `$id` of a toolkit schema reads `has the "$id" of a toolkit schema ("vc:core:atoms")` | Set the `$id` the message gives |
| E520 `Extension schema extensions/ext_02_cache.schema.json names the dialect "$schema": "..."; an extension schema is read as JSON Schema draft 2020-12: leave "$schema" out or set it to "https://json-schema.org/draft/2020-12/schema". Until it is corrected, ...` | Another draft | As the message says |
| E520 `Extension schema extensions/ext_01_database.schema.json has the definition "#/$defs/named", which refers to itself through allOf (the "$ref" at /$defs/named/allOf/0/$ref), so no item can be judged by it. Until it is corrected, ...` | A definition that reaches itself through `allOf`, `anyOf`, `oneOf`, `not`, `if`, `then`, `else` or `dependentSchemas` (the message names the keyword), in one file or by way of another schema of the folder (each file of the loop is refused, naming the other). A `$dynamicRef` is judged as a `$ref`: the end reads `(the "$dynamicRef" at <pointer>)` when the loop runs through one. A tree that is recursive through `properties` or `items` is legal | Take the `$ref` out of the applicator; to nest the definition, reach it through `properties` or `items` |
| E520 `Extension schema extensions/ext_01_database.schema.json has a "$ref" that resolves to nothing at /properties/datastores/items/properties/tables/items/allOf/1/$ref ("#/$defs/missing"): this file has nothing at #/$defs/missing. Until it is corrected, ...` | A `$ref` (or a `$dynamicRef`: the message names the keyword written) names nothing, whether or not an item of the data file reaches it. The end reads `the schema "<uri>" has nothing at #<pointer>` for a schema that exists (a JSON Schema meta-schema too: `the schema "https://json-schema.org/draft/2020-12/schema" has nothing at #/$defs/nope`), or `no schema has the URI "<uri>", in the toolkit or in the extensions folder`; more refs of the file that resolve to nothing are counted after it (`; 1 more "$ref" of this file resolves to nothing`) | Correct the `$ref` |
| E520 `Extension schema extensions/ext_01_database.schema.json has at /$defs/base/$id the "$id" of a toolkit schema ("vc:core:step-base"); a "$id" inside a file gives its schema that URI, and a URI names one schema: remove it, or give it a URI no other schema has. Until it is corrected, ...` | A `$id` inside the file (not at its top) takes a URI another schema has: `of a toolkit schema`, `of the schema extensions/<other file>`, `of this file itself`, or `of the schema at /$defs/a of this file ("vc:ext-01-database-dup")` for two inner `$id`s of one file (an `$id` that ends in an empty fragment, `vc:core:step-base#`, is the same URI as without the `#`) | Remove the inner `$id`, or give it a URI no other schema has |
| E520 `Extension schema extensions/ext_02_cache.schema.json refers at /properties/t/$ref ("vc:ext-01-database#/properties/datastores/items/properties/tables") to the schema extensions/ext_01_database.schema.json, which is refused: correct that file first (its own finding says why). Until it is corrected, ...` | A schema whose `$ref` reaches a refused schema of the folder is refused too; the refused file keeps its own finding | Correct the refused file first |
| E520 `Extension schema extensions/ext_01_database.schema.json is nested too deep to be read: its objects and arrays go down more than the 100 levels the toolkit follows. Until it is corrected, ...` | Its objects and arrays go down more than 100 levels (the top object is level 1); the depth is checked once, where the file is read. The bound is on the nesting of the file: 100 holds a right schema with 40 `allOf` levels at an item, and is below the 117 levels at which a chain of `not` exhausts the stack when read. A chain of `$ref` hops is bounded apart (the next row) | Flatten it: move deep parts into `$defs` and `$ref` them |
| E520 `Extension schema extensions/ext_01_database.schema.json has "$ref"s that go through more than 100 schemas in a row (from the "$ref" at /properties/datastores/items/properties/tables/items/allOf/1/$ref), more than the toolkit follows. Until it is corrected, ...` | A chain of more than 100 `$ref` hops through distinct schemas starts in the file: each hop goes to a schema of the file or of another extension schema of the folder, from a `$ref` of the one before (the message names the `$ref` the longest chain starts at, and ends `, by way of <file>` when the chain runs on into other files; only the file it starts in is refused). A schema of the toolkit ends a chain, and so does a `$ref` back to a schema already on the chain (a recursive tree, or a loop of the row above). The chain is counted in one pass over the file in document order, and the chain onward from a schema is counted once, where the pass first reaches it. The walks of the toolkit may follow more hops than that: a ring of 99 schemas entered at two places counts 99, and a walk may go around it from each entry. 100 holds a right chain of 40, and is below the about 175 hops at which a chain at the end of a file 100 levels deep exhausts the stack when read. A walk that needs more of the stack than the command has is never a crash: it is one E520 `the extension schemas of the spec folder (extensions/*.schema.json) were not checked in this call: reading the node kinds they declare needs more of the stack than this call has left (...). Nothing in them was found wrong; ...`. When the kinds are known (a walk that ended earlier in the process is remembered) and only the validation of the data file runs out, it is one E520 `Extension data file extensions/ext_01_database.json was not checked in this call: checking it against its schema needs more of the stack than this call has left. Nothing in it was found wrong` | Shorten the chain: fold definitions that only pass on to the next into it |
| E520 `13_extension_manifest.json: Extension 'ext-01-database' has no file: expected extensions/ext_01_database.json (its "$schema" is "vc:ext-01-database"); the file ext_01_database.json at the top of the spec folder, where 1.1.1 kept it, is that file: move it to extensions/ext_01_database.json, next to its schema extensions/ext_01_database.schema.json` | The data file is at the place 1.1.1 documented; it is not checked there | `git mv spec/ext_01_database.json spec/extensions/ext_01_database.json` |
| E520 `schema_uri_mismatch the data file extensions/ext_01_database.json has the "$schema" "vc:ext-09-nowhere"; its file name gives "$schema": "vc:ext-01-database" (it is judged by extensions/ext_01_database.schema.json and by no other schema)` | The data file names another schema | Set the `$schema` the message gives |
| E520 `schema_not_found uri=vc:ext-01-database detail=Schema not found for vc:ext-01-database: it names an extension schema, which is read from extensions/ext_01_database.schema.json in the spec folder (a JSON Schema whose "$id" is "vc:ext-01-database"). Write that file, or correct it if `specdev spec-check` reports it.` | The schema file of the data file is missing, from `specdev validate <data file>` on the file alone. In a walk of the folder (`spec-check`, `validate-all`) the entry's `has no schema` is the one finding of that cause, and a schema file that is refused brings no such line either | Write the schema file |
| E520 `extensions/ext_01_database.json:datastores/0/tables/0/columns: 'x' is not of type 'array'` | The data does not validate | Correct the item, by node id |
| E320 `13_extension_manifest.json: Extension 'ext-01-database' required_schema_sections[3] 'migrations' is not a property of its schema extensions/ext_01_database.schema.json` | The entry promises a section the schema does not declare | Declare the property, or correct the entry |
| E520 `the extension schemas of the spec folder (extensions/*.schema.json) declare node kinds or links the graph cannot use; no kind of an extension is loaded and the graph of this spec is not built until each line is corrected in the schema it names: ...` | One finding for all schemas; each line names a schema file and a place. The lines are listed in [schema-annotations.md](schema-annotations.md), "An extension schema". While a schema file of the folder is refused this finding waits: a link to a kind of the refused file is not called undeclared | Correct every line. Until then no node of any extension is in the graph |
| E520 `the extension schemas of the spec folder (extensions/*.schema.json) declare node kinds or links the graph cannot use; ...:` with the line `ANNOT-03 extensions/ext_01_database.schema.json /properties/datastores/items/properties/tables: the items of node 'table' stand only under "if" at /properties/datastores/items/properties/tables/if, which describes no item; move them beside the x-node, or to "then"/"else"` | The items of a node, an `x-node` or an `x-link` stand only under `not` or `if`. Neither describes the value (JSON Schema 2020-12: a value valid against `not` is invalid against its subschema, and `if` does not affect validation), so nothing there is an item or a link of it; the line names the keyword. For an `x-link` the line reads `x-link 'relies_on' stands only under "not" at ..., which describes no item; move it to the item, or to "then"/"else"` | Move it beside the `x-node` or onto the item, or into `then`/`else` |
| E520 `the extension schemas of the spec folder (extensions/*.schema.json) declare node kinds or links the graph cannot use; ...:` with the line `ANNOT-03 extensions/ext_01_database.schema.json /$defs/tables: x-node 'table' is reached from no item: no schema refers to it from the top of a schema file through properties, items, additionalProperties, "$ref" and the keywords that describe the value; refer to it with a "$ref" where its collection belongs, or remove it` | An `x-node` that no schema of the folder reaches from its top (an array of items left in `$defs` that no property refers to, in this file or another extension schema). A node is read where a collection of the data holds it, so this one declares nothing | Refer to it with a `$ref` from the property that holds the collection, in this file or another, or remove it |
| E520 `the extension schemas of the spec folder (extensions/*.schema.json) declare node kinds or links the graph cannot use; ...:` with the line `ANNOT-05 extensions/ext_01_database.schema.json /$defs/relies: x-link is reached from no item: no schema refers to it from the top of a schema file through properties, items, additionalProperties, "$ref" and the keywords that describe the value; refer to it with a "$ref" from the link field of the item, or remove it` | An `x-link` that no item reaches (a link field left in `$defs` that no property of an item refers to). A link is read on the item that holds the field, so this one links nothing | Refer to it with a `$ref` from the link field of the item (`"relies_on": {"$ref": "#/$defs/relies"}`), or remove it |
| E520 `the extension schemas of the spec folder (extensions/*.schema.json) declare node kinds or links the graph cannot use; ...:` with the line `ANNOT-05 extensions/ext_01_database.schema.json /properties/datastores/items/properties/tables/items/properties/verified_by/items: x-link stands on the "items" of the field 'verified_by', which describes each member, not the field: move it up to the field 'verified_by'` | The `x-link` is on the `items` (or `additionalProperties`) of the link field. They describe each id the field lists, not the field, so the field has no link. It is the one line of that `x-link`: no check of its verb, type or `built` runs | Move the `x-link` up to the field, beside `items` |
| E520 `the extension schemas of the spec folder (extensions/*.schema.json) declare node kinds or links the graph cannot use; ...:` with the line `ANNOT-05 extensions/ext_01_database.schema.json: the field 'verified_by' of the item of 'table' has more than one x-link, at /properties/datastores/items/properties/tables/items/properties/verified_by and /properties/datastores/items/properties/tables/items/then/properties/verified_by; a field has one: keep one and remove the other` | Two `x-link`s reach one field of one item: a field is its property schema plus what applies to it in place, wherever the property is declared (here again under `then`). One collection with two `x-node`s is the same line, `ANNOT-03 ...: one collection has more than one x-node, at ... and ...; a collection has one: keep one and remove the other` | Keep one declaration; remove the other |
| E740 `table tbl-reset-token is not used by any node; a node of this kind is used by task-criterion refines (step 14): link it, or set scope later or out with a scope_reason` (owner: step 14) | An obligation nothing uses: no criterion refines it, no other item links to it and no item nested in it is used | Add the criterion at step 14, or park the item with `scope` and `scope_reason` |
| E745 `task criterion tc-reset-token-table refines tbl-reset-token but none of its verifiers (fix-password-reset-expired-token) is named in verified_by of tbl-reset-token; list in verified_by of tc-reset-token-table a verifier that tbl-reset-token names (fix-password-reset-reused-token), or add a verifier of tc-reset-token-table to verified_by of tbl-reset-token` (owner: step 14) | The criterion and the obligation name different verifiers. When the obligation names no fixture or job, the message gives only the second way (`... is named in verified_by of tbl-reset-token; add a verifier of tc-reset-token-table to verified_by of tbl-reset-token`) | One of the ways the message gives. For a kind with no `verified_by` the message says to declare the link in the schema first |
| E348 `table tbl-reset-token has no verifier to prove it: name a fixture or a job in verified_by of tbl-reset-token` (release gate) | The obligation names no verifier. A task criterion whose listed verifiers all stand and none of which the obligation names gets the words of E745 for that pair (`task criterion <c> refines tbl-reset-token but none of its verifiers (...) is named in verified_by of tbl-reset-token; ...`). For a kind with no such link: `the kind table declares no verified_by link; declare one to a fixture or a job in extensions/ext_01_database.schema.json, then name the verifier in verified_by of tbl-reset-token` | Name the verifier, after declaring the link when the kind has none |
| E811 `task-criterion tc-expired-token-clause: its verifier fix-password-reset-expired-token has the binding ver-alpha, but no binding of fix-password-reset-expired-token proves cl-token-expires-after-lifetime; add one that does with `specdev verify bind fix-password-reset-expired-token --proves cl-token-expires-after-lifetime --command "<command>" --guard "<regex>"`` (close gate; E348 at the release gate; from the example `tests/fixtures/extension_life`) | The verifier is bound for other nodes and no binding of it names the obligation the criterion refines. A binding below the stage the node needs reads `has the binding <id> at stage <stage>, and <node> needs stage <stage>` | Run the command the finding gives, with the command and the guard of the test |
| E210 `CROSS_ARTIFACT_DRIFT canonical_refs_used_missing extensions/ext_01_database.json ids=['cn:project:term:reset-token'] — run './tools/run_specdev.sh canonical-autofix spec --repo-root ./devspec_toolkit --write' to sync` (owner: `merge-check`) | An item of the data file uses a canonical reference that the file's `canonical_refs_used` does not list | List the reference in `canonical_refs_used` of the data file, as in a step file |
| E749 `tbl-reset-token derives from seed seed-accounts, which the seed manifest does not route to step 13; add seed-accounts to step_requirements["13"], or remove the link and run specdev attest --prune` | A seed that is not routed to step 13 | Route it, or remove the link |
| E767 from `step create 13 <extension-id>` | The draft is not written: the entry, the schema file or the manifest is missing, the data file exists, the draft names another `$schema`, does not validate or holds a link that does not resolve | The message names the command to run first; see [error-codes.md](error-codes.md), E767 |
| E767 `the new extension has no extension_id, and none is made for it: the schema requires extension_id to match ^ext-[0-9]{2}-[a-z0-9-]+$ (ext-NN-<topic>, NN its number in two digits: the id names the extension's two files, extensions/ext_NN_<topic>.schema.json and extensions/ext_NN_<topic>.json); give the item its extension_id` (owner: the command) | `json insert --step 13 .extensions` of an entry without `extension_id`. An item of a data file whose schema sets a pattern on its id field that the id made from its text does not match is refused the same way, without the part in brackets | Give the entry its `extension_id` |
| E767 `the decision of 13_extension_manifest.json is extensions-required (.extension_decision.status), which needs at least one entry in .extensions, and ext-01-database is the last entry, so it is not deleted and nothing was written. Removing the last entry changes that decision to none-required, its rationale and the canonical labels (canonical_refs_used) in one write. Write these operations into a file, with the rationale (at least 40 characters) in place of <why no domain needs an extension now>:` then the operations, then `then run `specdev json patch spec/13_extension_manifest.json --batch <ops-file>`, remove the extension's files with `git rm spec/extensions/ext_01_database.schema.json spec/extensions/ext_01_database.json` and drop the lock entries of the links of its nodes with `specdev attest --prune --repo-root ./devspec_toolkit --spec-root spec --git-root .`` (owner: the command; the toolkit at `./devspec_toolkit` in the host) | `json delete --id` of the last entry (a file not on disk is left out of the `git rm`) | Write the operations into a file and run the three commands |
| ``Error: .notes is not in spec/extensions/ext_01_database.json and the schema of the file does not declare .notes, so it cannot be added: `json patch` is refused the same way (path .: Unevaluated properties are not allowed ('notes' was unexpected)); declare it in extensions/ext_01_database.schema.json (the schema file of this extension, in the spec folder) first, then insert again`` (`json insert` by path; by id the same words are E767, start `'<node-id>' has no .<field> and`, and name the field and the schema's refusal relative to the node: `E767 'tbl-reset-token' has no .nope and the schema of the file does not declare .nope, so it cannot be added: `json patch` is refused the same way (Additional properties are not allowed ('nope' was unexpected)); declare it in ...`) | `json insert` into a field the data file does not hold and its schema does not declare | Declare the property in the schema file, then insert again |
| E770 from `specdev node rename <extension-id> <new-id>` | An entry is not renamed by id | Follow the message: move the two files, edit the `$id` and the `$schema`, then the id of the entry |
| E708 `the tree at ref 'main' cannot be read: the graph refuses the extension schemas that tree holds, as they are at that ref (...)` | A command that reads an old commit (`diff`, the base of the step gate, `trace --since`) found a schema there that the graph refuses | Nothing to correct at the head. Name a ref whose schema is right; the step gate goes on with `base: unavailable` and says so in a `note:` |
| E708 `the tree at ref 'main' cannot be read in this call: its extension schemas were not checked, since checking them needs more of the stack than this call has left; nothing in them was found wrong` | A command that reads an old commit was called with too little of the stack left to check that tree's extension schemas | Nothing to correct: run the command again from a shell; the step gate goes on with `base: unavailable` |

## A host that comes from 1.1.1

The steps are in [workflow_migrate_1_2_0.md](workflows/workflow_migrate_1_2_0.md), "Step 13: the files and the links
of an extension". A host whose manifest says `none-required` has nothing to do.

## Known limits

- A context node that is reached only through another context node is not in a pack. Link the obligation to each
  context node its implementer must read.
- A command that is handed one file reads the path alone (see "Which folder a command reads"): a data file kept
  outside a folder called `extensions` is not judged by its extension schema.
- Only `.json` files are read. A schema or a data file in another format is not seen.
