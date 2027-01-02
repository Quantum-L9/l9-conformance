# CONF-FIX-PORT: audit findings in the proof of a consumed package's port
Brief-SHA256: a32ad42f107e47fb28843100e3e441f5bc11d22d9c6a16095334719301d8f216

Two findings of the audits after the merge of #60 and #63. What is decided stands in
[ADR-006](../../../adr/ADR-006-proof-of-a-consumed-package-port.md), with an amendment at its end.

## F60-5: a port stated in two ways

`l9_conformance/composed/ports.py`. The last of two statements won, and nobody noticed the first. Now the port is not stated, with the
reason "its contract states it, or an operation of it, in two ways", when its behavior contract

- lists the port twice,
- lists one of its operations twice, in the same or in other words,
- lists an outcome of an operation twice,
- or gives one name twice in one mapping, anywhere in the file. Its digest is over what was read, and reading keeps the last of the two.

Every other port keeps what the contract says once. No adapter is then known for the port, so the case is not watched and runs as before.

## F63-1: a case is as it would be unwatched

`l9_conformance/local_call/composition_guard.py`. Each place where the watcher met something of a case:

| Place | Was | Is |
| --- | --- | --- |
| `on_start`, the body of the package's function | `==` of two code objects, which asks every text, name and table in them | `_same`: part by part, and only values of one built-in type are compared |
| `on_start`, the body of an operation | the same | the same |
| `_globals`, the module of the function | a lookup in `sys.modules`, which asks a name of the case's own class | the modules are gone through, and only names that are plain text are compared |
| every function of the file | `any`, `type`, `len` and others were taken from `builtins` when called | the file keeps its own copy, made before the case begins |
| `pytest_sessionfinish` | `contextlib.suppress(Exception)`, looked up when used | `except BaseException`. What `pytest.fail`, `pytest.exit` or `sys.exit` raise is no `Exception` |

The fourth was not in the verdict; it belongs to the same class. What else the watcher reads of a case is a type, an identity, or a member of a
built-in type: `operation`, `on_call`, `on_return` and `resume` were gone through and left as they were. The form of the record is unchanged.

## Acceptance

| | Met by |
| --- | --- |
| **AC-1** | `test_a_port_its_contract_states_in_two_ways_is_not_stated`, `test_a_contract_that_gives_one_name_twice_states_no_port` |
| **AC-2** | `test_a_case_has_the_verdict_it_would_have_unwatched`, each case once watched and once not: the five of the verdict, and the rest of the class. `test_two_bodies_are_the_same_when_python_says_so`, `test_bodies_that_differ_in_one_part_are_two` and `test_constants_that_differ_make_two_bodies` compare `_same` with `==` |
| **AC-3** | no test that existed is edited |
| **AC-4** | each of 38 checks and parts of a check was taken out or turned once, and a test failed each time. Nine had survived at first: seven have their tests now, and two said nothing and were removed |
| **AC-5** | **not in this pull request.** It needs `strict_json`, which reaches main with #65, and follows as its own |

## Run by hand

| | Result |
| --- | --- |
| `tests/test_composed_ports.py`, `tests/test_composed_ports_audit.py`, Python 3.12.16 | 199 passed |
| the same, Python 3.13.18 | 199 passed |
| `tests/test_composed_tools.py`, `tests/test_composed_closure.py`, `tests/test_repo_test_paths.py` | 106 passed |
| `tests/test_packaging.py`, `tests/test_receipt_golden.py` | 23 passed |

`make check` and `make validate` pass.

## For the changelog

Another open pull request edits it, so the lines stand here:

- Fixed: a port that its behavior contract states in two ways is not stated, and its proof is not `qualified` (ADR-006).
- Fixed: a watched case keeps its verdict when it gives a body, a module name or a built-in function of its own, or leaves an audit
  listener that raises (ADR-006).

## Parked

None of these can give a false `qualified` today that the contract's own check would have caught, or a false pass.

- `l9_conformance/node_artifact.py`, `load_yaml_mapping`: a name given twice in the package manifest itself is read as its last value.
  Witness: two `supplied_by` lines for one port.
- `l9_conformance/local_call/composition_guard.py`: a listener that ends the process with `os._exit` when the watcher takes its callbacks back
  ends it in a watched case only. The event cannot be avoided.
