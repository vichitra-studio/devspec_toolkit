"""Tests for specdev_tools.core.json_output.format_errors_json and error_to_dict."""
from __future__ import annotations

import json

from specdev_tools.core.errors import SpecError
from specdev_tools.core.json_output import _make_remediation, error_to_dict, format_errors_json


class TestFormatErrorsJson:
    """Unit tests for the shared JSON output formatter."""

    def test_empty_errors_returns_pass(self) -> None:
        result = json.loads(format_errors_json([]))
        assert result["status"] == "PASS"
        assert result["error_count"] == 0
        assert result["warning_count"] == 0
        assert result["errors"] == []

    def test_only_warnings_returns_warn(self) -> None:
        errors = [
            SpecError(code="W571", message="vague quantifier found"),
            SpecError(code="W593", message="vague language in free text"),
        ]
        result = json.loads(format_errors_json(errors))
        assert result["status"] == "WARN"
        assert result["error_count"] == 0
        assert result["warning_count"] == 2
        assert len(result["errors"]) == 2
        assert all(e["severity"] == "warning" for e in result["errors"])

    def test_only_errors_returns_fail(self) -> None:
        errors = [
            SpecError(code="E510", message="placeholder found"),
        ]
        result = json.loads(format_errors_json(errors))
        assert result["status"] == "FAIL"
        assert result["error_count"] == 1
        assert result["warning_count"] == 0

    def test_mixed_errors_and_warnings_returns_fail(self) -> None:
        errors = [
            SpecError(code="E510", message="placeholder found"),
            SpecError(code="W571", message="vague quantifier"),
            SpecError(code="E520", message="unresolved input"),
        ]
        result = json.loads(format_errors_json(errors))
        assert result["status"] == "FAIL"
        assert result["error_count"] == 2
        assert result["warning_count"] == 1
        assert len(result["errors"]) == 3

    def test_context_dict_merging(self) -> None:
        result = json.loads(
            format_errors_json([], context={"command": "validate-all", "spec_dir": "/tmp/spec"})
        )
        assert result["command"] == "validate-all"
        assert result["spec_dir"] == "/tmp/spec"
        assert result["status"] == "PASS"

    def test_context_does_not_overwrite_core_fields(self) -> None:
        # context keys with same names as core fields will overwrite — this is
        # by design so callers can inject additional metadata, but core fields
        # should be set before context is merged.
        result = json.loads(
            format_errors_json(
                [SpecError(code="E510", message="placeholder")],
                context={"command": "test"},
            )
        )
        assert result["command"] == "test"
        # status should still reflect errors (set before context merge)
        assert result["status"] == "FAIL"

    def test_error_with_path_field(self) -> None:
        errors = [
            SpecError(code="E510", message="placeholder found", path="spec/04_frs.json"),
        ]
        result = json.loads(format_errors_json(errors))
        assert result["errors"][0]["path"] == "spec/04_frs.json"
        assert result["errors"][0]["code"] == "E510"
        assert result["errors"][0]["message"] == "placeholder found"
        assert result["errors"][0]["severity"] == "error"

    def test_error_without_path_omits_path_key(self) -> None:
        errors = [
            SpecError(code="E510", message="placeholder found"),
        ]
        result = json.loads(format_errors_json(errors))
        assert "path" not in result["errors"][0]

    def test_output_is_valid_json(self) -> None:
        errors = [
            SpecError(code="E510", message='has "quotes" and \\ backslashes'),
        ]
        raw = format_errors_json(errors)
        parsed = json.loads(raw)
        assert parsed["errors"][0]["message"] == 'has "quotes" and \\ backslashes'

    def test_severity_classification(self) -> None:
        errors = [
            SpecError(code="E510", message="err"),
            SpecError(code="W571", message="warn"),
        ]
        result = json.loads(format_errors_json(errors))
        assert result["errors"][0]["severity"] == "error"
        assert result["errors"][1]["severity"] == "warning"


class TestErrorToDict:
    """Unit tests for the error_to_dict helper."""

    def test_minimal_error_has_no_optional_fields(self) -> None:
        err = SpecError(code="E510", message="placeholder found")
        d = error_to_dict(err)
        assert d["code"] == "E510"
        assert d["message"] == "placeholder found"
        assert d["severity"] == "error"
        assert "path" not in d
        assert "subcode" not in d
        assert "file" not in d
        assert "jq_path" not in d
        assert "value" not in d

    def test_all_structured_fields_included_when_set(self) -> None:
        err = SpecError(
            code="E110",
            message="UNKNOWN_CANONICAL_ID cn:project:foo spec/01.json:entity_ref",
            subcode="UNKNOWN_CANONICAL_ID",
            file="spec/01_capabilities.json",
            jq_path=".entity_ref",
            value="cn:project:foo",
        )
        d = error_to_dict(err)
        assert d["subcode"] == "UNKNOWN_CANONICAL_ID"
        assert d["file"] == "spec/01_capabilities.json"
        assert d["jq_path"] == ".entity_ref"
        assert d["value"] == "cn:project:foo"

    def test_empty_string_value_is_included(self) -> None:
        err = SpecError(code="E530", message="test", value="")
        d = error_to_dict(err)
        assert "value" in d
        assert d["value"] == ""

    def test_none_value_omits_key(self) -> None:
        err = SpecError(code="E530", message="test", value=None)
        d = error_to_dict(err)
        assert "value" not in d

    def test_render_text_unchanged(self) -> None:
        owned = SpecError(code="E700", message="no node", path="a.json", owner="step:04", node_id="fr-x")
        assert owned.render() == "E700 a.json no node"
        assert SpecError(code="E700", message="no node", owner="step:04").render() == "E700 no node"

    def test_error_to_dict_adds_keys_only_when_set(self) -> None:
        assert "owner" not in error_to_dict(SpecError(code="E700", message="m"))
        assert "node_id" not in error_to_dict(SpecError(code="E700", message="m"))
        d = error_to_dict(SpecError(code="E700", message="m", owner="step:04", node_id="fr-x"))
        assert d["owner"] == "step:04"
        assert d["node_id"] == "fr-x"
        only_owner = error_to_dict(SpecError(code="E520", message="m", owner="step:04"))
        assert only_owner["owner"] == "step:04"
        assert "node_id" not in only_owner

    def test_empty_string_subcode_is_included(self) -> None:
        err = SpecError(code="E530", message="test", subcode="")
        d = error_to_dict(err)
        assert "subcode" in d
        assert d["subcode"] == ""

    def test_empty_string_file_is_included(self) -> None:
        err = SpecError(code="E530", message="test", file="")
        d = error_to_dict(err)
        assert "file" in d
        assert d["file"] == ""

    def test_empty_string_jq_path_is_included(self) -> None:
        err = SpecError(code="E530", message="test", jq_path="")
        d = error_to_dict(err)
        assert "jq_path" in d
        assert d["jq_path"] == ""

    def test_structured_fields_appear_in_format_errors_json(self) -> None:
        err = SpecError(
            code="E530",
            message="INVENTED_ENUM_OR_ID spec/12.json:jobs[0].steps[0].command=frobulate",
            subcode="INVENTED_ENUM_OR_ID",
            file="spec/12_ci_gates.json",
            jq_path=".jobs[0].steps[0].command",
            value="frobulate",
        )
        result = json.loads(format_errors_json([err]))
        entry = result["errors"][0]
        assert entry["subcode"] == "INVENTED_ENUM_OR_ID"
        assert entry["file"] == "spec/12_ci_gates.json"
        assert entry["jq_path"] == ".jobs[0].steps[0].command"
        assert entry["value"] == "frobulate"


class TestMakeRemediation:
    """Unit tests for DEVSPEC-11 structured remediation blocks."""

    def test_e110_unknown_canonical_id_shape(self) -> None:
        err = SpecError(
            code="E110",
            message="UNKNOWN_CANONICAL_ID cn:project:foo spec/01.json:entity_ref",
            subcode="UNKNOWN_CANONICAL_ID",
            file="spec/01_capabilities.json",
            jq_path=".entity_ref",
            value="cn:project:foo",
        )
        r = _make_remediation(err)
        assert r is not None
        assert r["guide_code"] == "E110-UNKNOWN_CANONICAL_ID"
        assert r["parameters"]["fix_kind"] == "REGISTER_CANON_ENTRY"
        candidates = r["parameters"]["candidates"]
        assert len(candidates) >= 1
        assert candidates[0]["kind"] == "canon_accept"
        cmd = candidates[0]["command"]
        assert cmd.startswith("specdev canon-accept")
        # err.file must appear in the command, not a literal <spec-file> placeholder
        assert "spec/01_capabilities.json" in cmd
        assert "<spec-file>" not in cmd
        assert "cn:project:foo" in r["owner_story"]
        assert "references" in r["parameters"]

    def test_e110_remediation_falls_back_to_placeholder_when_file_is_none(self) -> None:
        err = SpecError(code="E110", message="test", subcode="UNKNOWN_CANONICAL_ID", value="cn:project:bar")
        r = _make_remediation(err)
        assert r is not None
        assert "<spec-file>" in r["parameters"]["candidates"][0]["command"]

    def test_e530_invented_enum_command_prefix_shape(self) -> None:
        err = SpecError(
            code="E530",
            message="INVENTED_ENUM_OR_ID spec/12.json:jobs[0].steps[0].command=frobulate",
            subcode="INVENTED_ENUM_OR_ID",
            file="spec/12_ci_gates.json",
            jq_path=".jobs[0].steps[0].command",
            value="frobulate",
        )
        r = _make_remediation(err)
        assert r is not None
        assert r["guide_code"] == "E530-INVENTED_ENUM_OR_ID"
        assert r["parameters"]["fix_kind"] == "ALLOWLIST_OR_REF"
        candidates = r["parameters"]["candidates"]
        assert len(candidates) == 2
        kinds = {c["kind"] for c in candidates}
        assert "extend_prefixes" in kinds
        assert "attach_command_ref" in kinds
        for c in candidates:
            assert c["command"].startswith("specdev ")
            assert "frobulate" in c["command"]
        # extend_prefixes must include --create-schema flag for first-use bootstrap (WS4)
        extend_cmd = next(c["command"] for c in candidates if c["kind"] == "extend_prefixes")
        assert "--create-schema vc:canon:command-prefixes" in extend_cmd
        assert "frobulate" in r["owner_story"]

    def test_e530_invented_enum_non_command_returns_none(self) -> None:
        # Stage/unit/pr_rules variants don't get remediation yet
        err = SpecError(
            code="E530",
            message="INVENTED_ENUM_OR_ID spec/12.json:jobs[0].stage=hyperspace",
            subcode="INVENTED_ENUM_OR_ID",
            file="spec/12_ci_gates.json",
            jq_path=".jobs[0].stage",
            value="hyperspace",
        )
        assert _make_remediation(err) is None

    def test_linked_test_file_not_found_subcode_no_longer_special_cased(self) -> None:
        err = SpecError(
            code="E530",
            message="LINKED_TEST_FILE_NOT_FOUND 09_impl_plan.json:linked_test_expectation path=tests/unit/missing.py",
            subcode="LINKED_TEST_FILE_NOT_FOUND",
            file="09_impl_plan.json",
            jq_path=".linked_test_expectation",
            value="tests/unit/missing.py",
        )
        assert _make_remediation(err) is None

    def test_remediation_candidates_commands_start_with_specdev(self) -> None:
        errs = [
            SpecError(code="E110", message="test", subcode="UNKNOWN_CANONICAL_ID", value="cn:project:foo"),
            SpecError(code="E530", message="test", subcode="INVENTED_ENUM_OR_ID", jq_path=".jobs[0].steps[0].command", value="frobulate"),
        ]
        for err in errs:
            r = _make_remediation(err)
            assert r is not None, f"expected remediation for {err.subcode}"
            for candidate in r["parameters"]["candidates"]:
                assert candidate["command"].startswith("specdev "), (
                    f"candidate command must start with 'specdev', got: {candidate['command']!r}"
                )

    def test_remediation_included_in_error_to_dict(self) -> None:
        err = SpecError(
            code="E530",
            message="test",
            subcode="INVENTED_ENUM_OR_ID",
            jq_path=".steps[0].command",
            value="frobnicate",
        )
        d = error_to_dict(err)
        assert "remediation" in d
        assert d["remediation"]["guide_code"] == "E530-INVENTED_ENUM_OR_ID"

    def test_no_remediation_for_unhandled_subcode(self) -> None:
        err = SpecError(code="E530", message="test", subcode="UNRESOLVED_NFR_REF", value="nfr-123")
        d = error_to_dict(err)
        assert "remediation" not in d


# --- the E110 canon-accept command from the host root (DEVSPEC-336, the lead's Decision 2) -------------------------

_E110 = dict(code="E110", message="UNKNOWN_CANONICAL_ID cn:project:capability:x 04_fr_list.json:canonical_refs_used[1]",
             subcode="UNKNOWN_CANONICAL_ID", file="04_fr_list.json", jq_path=".canonical_refs_used[1]", value="cn:project:capability:x")


def test_an_e110_without_host_roots_gives_the_dict_of_before() -> None:
    entry = error_to_dict(SpecError(**_E110))
    assert entry == {
        "code": "E110", "message": _E110["message"], "severity": "error", "subcode": "UNKNOWN_CANONICAL_ID",
        "file": "04_fr_list.json", "jq_path": ".canonical_refs_used[1]", "value": "cn:project:capability:x",
        "remediation": {
            "guide_code": "E110-UNKNOWN_CANONICAL_ID",
            "parameters": {
                "fix_kind": "REGISTER_CANON_ENTRY",
                "candidates": [{
                    "kind": "canon_accept",
                    "command": 'specdev canon-accept --from "04_fr_list.json" --repo-root ./devspec_toolkit --git-root . --namespace cn:project: --owner product',
                    "rationale": "Add 'cn:project:capability:x' to canonical_proposals in the artifact, then run canon-accept to promote it into spec/canon/",
                }],
                "references": [],
            },
            "owner_story": "Canonical ID 'cn:project:capability:x' is not registered — declare it in canonical_proposals then run specdev canon-accept",
        },
    }


def test_an_e110_with_host_roots_names_the_file_and_the_toolkit_from_the_host_root() -> None:
    entry = error_to_dict(SpecError(**_E110, host_roots=("sub/spec", "./devspec_toolkit")))
    (candidate,) = entry["remediation"]["parameters"]["candidates"]
    assert candidate["command"] == (
        "specdev canon-accept --from sub/spec/04_fr_list.json --repo-root ./devspec_toolkit --git-root . --namespace cn:project: --owner product"
    )
    assert "host_roots" not in entry and "sub/spec" not in json.dumps({k: v for k, v in entry.items() if k != "remediation"})


def test_a_path_with_a_space_is_quoted_for_the_shell() -> None:
    entry = error_to_dict(SpecError(**_E110, host_roots=("my spec", "/opt/the toolkit")))
    (candidate,) = entry["remediation"]["parameters"]["candidates"]
    assert "--from 'my spec/04_fr_list.json' --repo-root '/opt/the toolkit' --git-root ." in candidate["command"], candidate


def test_the_host_roots_are_no_part_of_what_a_finding_is() -> None:
    plain, rooted = SpecError(**_E110), SpecError(**_E110, host_roots=("spec", "."))
    assert plain == rooted and hash(plain) == hash(rooted) and len({plain, rooted}) == 1
    assert "host_roots" not in repr(rooted) and plain.render() == rooted.render()
