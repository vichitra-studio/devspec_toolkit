"""``STEP_JSON_RE``: the one rule for "a root spec file of a step"."""
from __future__ import annotations

import pytest

from specdev_tools.core.step_paths import STEP_JSON_RE, spec_folder_of


@pytest.mark.parametrize(("name", "step"), [("05_x.json", "05"), ("02a_x.json", "02a"), ("05_.json", "05")])
def test_a_root_spec_file_name_gives_its_step(name: str, step: str) -> None:
    match = STEP_JSON_RE.match(name)
    assert match is not None and match.group(1) == step


@pytest.mark.parametrize("name", ["5_x.json", "05_x.txt", "13A_x.json", "impl_context/ms_a_plan.json", "05x.json"])
def test_other_names_are_no_root_spec_file(name: str) -> None:
    assert STEP_JSON_RE.match(name) is None


@pytest.mark.parametrize(("path", "spec"), [
    ("/h/spec/04_fr_list.json", "/h/spec"),
    ("/h/spec/common/seed_manifest.json", "/h/spec"),
    ("/h/spec/impl_context/ms_a_plan.json", "/h/spec"),
    ("/h/spec/extensions/x.json", "/h/spec"),
    ("/h/spec/canon/manifest.json", "/h/spec"),
    ("/h/spec/canon/kinds/x.json", "/h/spec"),
    ("/h/spec/extras/trace.lock.json", "/h/spec"),
    ("/h/spec/extras/verification/ver-a.json", "/h/spec"),
    # a folder above the spec folder that happens to carry one of those names is not walked past
    ("/common/spec/04_fr_list.json", "/common/spec"),
    ("/canon/spec/04_fr_list.json", "/canon/spec"),
    # one subfolder level only: a spec folder that itself carries such a name is the folder above extensions
    # (``host_schemas.spec_root_of`` reads an extension file through this walk)
    ("/h/common/extensions/x.json", "/h/common"),
    ("/h/extras/extensions/x.json", "/h/extras"),
    ("/h/extensions/extensions/x.json", "/h/extensions"),
    ("/h/spec/sub/extensions/x.json", "/h/spec/sub"),
])
def test_spec_folder_of_walks_up_from_a_file_of_a_subfolder(path: str, spec: str) -> None:
    """RR5 #6: the spec folder of a file handed alone (``validate <file>``), from its path."""
    assert spec_folder_of(path) == spec
