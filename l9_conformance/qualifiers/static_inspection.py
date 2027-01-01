"""Static-inspection qualifier: inspect bound node-artifact files, never run them.

Quantum-L9/.github v3.48.0 ``semantics/fixture_ir.schema.yaml`` ``verification_classes``:
``static_inspection`` — "The law is proven by inspecting the product's declared artifacts
without running it." This qualifier reads the bytes of the node artifact files the receipt
already binds (``exact_subject_ref.node_artifact.files``), re-hashes each one as it reads it,
parses Python source with :mod:`ast` (no import, no execution), and applies the criteria
l9-conformance publishes for the product (``criteria/*.yaml``). The product never supplies
the criteria, and the criteria bind the exact law statement they inspect.

The qualification record's ``status`` is derived from its evidence alone
(:func:`derive_status`), so a verifier re-checks it from the receipt (:func:`check_record`)
and re-derives it from the bytes (``qualifiers.rederive``).
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path, PurePosixPath
from typing import Any, Final, cast

import yaml

from l9_conformance.digests import sha256_bytes, sha256_canonical
from l9_conformance.qualifiers import (
    PACKAGE_DIR,
    QualificationInvalid,
    code_digest,
    derive_status,
)

QUALIFIER_ID: Final = "l9-conformance/qualifier/static-inspection@1"
CRITERIA_SCHEMA: Final = "l9-conformance/static-inspection-criteria@1"
VERIFICATION_CLASS: Final = "static_inspection"
RULE_KINDS: Final = frozenset(
    {
        "forbidden_name_components",
        "forbidden_string_patterns",
        "forbidden_imports",
        "forbidden_path_components",
        "forbidden_references",
    }
)
MATCH_LIMIT: Final = 160

# Key of the criteria that apply to every product of a kind (a v3 closure's subject).
KIND_KEY: Final = "kind:"
# product_ref, or kind:<product kind> -> (criteria ref, package-relative path, pinned sha256 of
# the file bytes).
# A criteria file is immutable once a receipt cites it; change means a new @N entry.
CRITERIA: Final[Mapping[str, tuple[str, str, str]]] = {
    "l9.state": (
        "l9-conformance/static-inspection-criteria/authoritative-state@1",
        "criteria/static-inspection-authoritative-state-1.yaml",
        "sha256:6a17b49ad77e9dfe61d4809a9b8c366d01126e4e6a17c3dbe145d5d8bb798b70",
    ),
    "kind:dependency": (
        "l9-conformance/static-inspection-criteria/dependency@1",
        "criteria/static-inspection-dependency-1.yaml",
        "sha256:c44226cef6dd59b396d740ce14f70737c89c215fcfba17fa2964800eb1dcb6b0",
    ),
    "kind:service": (
        "l9-conformance/static-inspection-criteria/service@1",
        "criteria/static-inspection-service-1.yaml",
        "sha256:ea4e67b7c5c0351edb65a2ce4680447b9b194a89fd73ca526c4912dd905f13e4",
    ),
}


class CriteriaInvalid(ValueError):
    """A packaged criteria file does not match its pin or is malformed."""


@dataclass(frozen=True)
class Criteria:
    ref: str
    digest: str
    laws: Mapping[str, Mapping[str, Any]]


@cache
def load_criteria(key: str) -> Criteria | None:
    """The pinned criteria under ``key``; None when l9-conformance publishes none."""
    entry = CRITERIA.get(key)
    if entry is None:
        return None
    ref, rel, pinned = entry
    path = PACKAGE_DIR.joinpath(*rel.split("/"))
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise CriteriaInvalid(f"criteria {ref} unreadable: {exc}") from exc
    if sha256_bytes(data) != pinned:
        raise CriteriaInvalid(f"criteria {ref} bytes do not match the pinned digest {pinned}")
    document = yaml.safe_load(data)
    if not isinstance(document, Mapping):
        raise CriteriaInvalid(f"criteria {ref} is not a mapping")
    doc = cast(Mapping[str, Any], document)
    if doc.get("schema") != CRITERIA_SCHEMA or doc.get("id") != ref:
        raise CriteriaInvalid(f"criteria {ref}: schema/id mismatch")
    field, wanted = ("product_ref", key)
    if key.startswith(KIND_KEY):
        field, wanted = ("product_kind", key.removeprefix(KIND_KEY))
    if doc.get(field) != wanted:
        raise CriteriaInvalid(f"criteria {ref}: {field} is not {wanted}")
    laws: dict[str, Mapping[str, Any]] = {}
    for raw in cast(list[Any], doc.get("laws") or []):
        law = _check_law_entry(ref, raw)
        if law["law_ref"] in laws:
            raise CriteriaInvalid(f"criteria {ref}: duplicate law {law['law_ref']}")
        laws[str(law["law_ref"])] = law
    return Criteria(ref=ref, digest=pinned, laws=laws)


def _check_law_entry(ref: str, raw: Any) -> Mapping[str, Any]:
    if not isinstance(raw, Mapping):
        raise CriteriaInvalid(f"criteria {ref}: law entry is not a mapping")
    law = cast(Mapping[str, Any], raw)
    if not isinstance(law.get("law_ref"), str) or not isinstance(law.get("statement"), str):
        raise CriteriaInvalid(f"criteria {ref}: law entry needs law_ref and statement")
    scope = law.get("scope")
    if not isinstance(scope, Mapping) or not cast(Mapping[str, Any], scope).get("include"):
        raise CriteriaInvalid(f"criteria {ref} {law['law_ref']}: scope.include is required")
    rules = law.get("rules")
    if not isinstance(rules, list) or not rules:
        raise CriteriaInvalid(f"criteria {ref} {law['law_ref']}: at least one rule is required")
    for rule in cast(list[Any], rules):
        if not isinstance(rule, Mapping):
            raise CriteriaInvalid(f"criteria {ref} {law['law_ref']}: rule is not a mapping")
        kind = cast(Mapping[str, Any], rule).get("kind")
        if kind not in RULE_KINDS:
            raise CriteriaInvalid(f"criteria {ref} {law['law_ref']}: unknown rule kind {kind!r}")
        for pattern in cast(list[Any], cast(Mapping[str, Any], rule).get("patterns") or []):
            re.compile(str(pattern))
    return law


# ── scope ──────────────────────────────────────────────────────────────────


def _glob_regex(glob: str) -> re.Pattern[str]:
    out: list[str] = []
    i = 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif glob.startswith("**", i):
            out.append(".*")
            i += 2
        elif glob[i] == "*":
            out.append("[^/]*")
            i += 1
        elif glob[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(glob[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def scope_of(law: Mapping[str, Any]) -> dict[str, list[str]]:
    scope = cast(Mapping[str, Any], law["scope"])
    return {
        "include": [str(g) for g in cast(list[Any], scope.get("include") or [])],
        "exclude": [str(g) for g in cast(list[Any], scope.get("exclude") or [])],
    }


def select(
    scope: Mapping[str, list[str]], files: Iterable[Mapping[str, str]]
) -> list[dict[str, str]]:
    """The bound files inside ``scope``, sorted by path."""
    include = [_glob_regex(g) for g in scope["include"]]
    exclude = [_glob_regex(g) for g in scope["exclude"]]
    chosen = [
        {"path": f["path"], "sha256": f["sha256"]}
        for f in files
        if any(p.match(f["path"]) for p in include) and not any(p.match(f["path"]) for p in exclude)
    ]
    return sorted(chosen, key=lambda f: f["path"])


# ── word components ────────────────────────────────────────────────────────

_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")


def words(text: str) -> list[str]:
    """Lower-case word components of an identifier or text (snake, kebab, Camel, digits)."""
    return [w.lower() for w in _WORD.findall(text)]


def _contains(components: list[str], term: list[str]) -> bool:
    n = len(term)
    return any(components[i : i + n] == term for i in range(len(components) - n + 1))


def _terms(rule: Mapping[str, Any]) -> list[list[str]]:
    raw = cast(list[Any], rule.get("terms") or [])
    return [[str(w).lower() for w in cast(list[Any], t)] for t in raw]


# ── syntax-tree facts ──────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Facts:
    names: list[tuple[int, str]]
    strings: list[tuple[int, str]]
    imports: list[tuple[int, str]]
    # every name with the attributes taken from it, as written: ``a.b.c``, and ``a`` alone
    references: list[tuple[int, str]]


def _references(tree: ast.AST) -> list[tuple[int, str]]:
    """The longest dotted chains. A chain on anything but a name keeps its attributes."""
    inner = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute | ast.Name) or id(node) in inner:
            continue
        parts: list[str] = []
        at: ast.AST = node
        while isinstance(at, ast.Attribute):
            parts.append(at.attr)
            at = at.value
        if isinstance(at, ast.Name):
            parts.append(at.id)
        found.append((node.lineno, ".".join(reversed(parts))))
    return found


def _docstring_ids(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                ids.add(id(body[0].value))
    return ids


def _facts(tree: ast.AST) -> _Facts:
    docstrings = _docstring_ids(tree)
    names: list[tuple[int, str]] = []
    strings: list[tuple[int, str]] = []
    imports: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        line = int(getattr(node, "lineno", 0) or 0)
        if isinstance(node, ast.Name):
            names.append((line, node.id))
        elif isinstance(node, ast.Attribute):
            names.append((line, node.attr))
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            names.append((line, node.name))
        elif isinstance(node, ast.arg | ast.keyword):
            if node.arg is not None:
                names.append((line, node.arg))
        elif isinstance(node, ast.alias):
            names.append((line, node.name))
            if node.asname:
                names.append((line, node.asname))
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
        ):
            strings.append((line, node.value))
        if isinstance(node, ast.Import):
            imports.extend((line, a.name) for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            # Relative imports are inspected like absolute ones (audit F1): the dotted name
            # keeps its leading dots, and ``from . import x`` imports the module ``.x``.
            prefix = "." * node.level
            if node.module:
                imports.append((line, prefix + node.module))
                names.append((line, node.module))
            else:
                imports.extend((line, prefix + a.name) for a in node.names)
        elif isinstance(node, ast.JoinedStr) and id(node) not in docstrings:
            # An f-string is inspected as the whole literal it spells (audit F2), with each
            # interpolated value standing in as ``{}``; its constant fragments are also
            # inspected as Constant nodes.
            strings.append((line, _joined_text(node)))
    return _Facts(names=names, strings=strings, imports=imports, references=_references(tree))


def _joined_text(node: ast.JoinedStr) -> str:
    parts: list[str] = []
    for value in node.values:
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            parts.append(value.value)
        else:
            parts.append("{}")
    return "".join(parts)


def _statement_forms(text: str) -> tuple[str, ...]:
    """The literal as written and with its whitespace runs collapsed to single spaces.

    A statement split one clause or column per line is the same statement (audit F3);
    collapsing lets the criteria's single-line patterns see it.
    """
    collapsed = " ".join(text.split())
    return (text,) if collapsed == text else (text, collapsed)


def _clip(text: str) -> str:
    return text if len(text) <= MATCH_LIMIT else text[: MATCH_LIMIT - 1] + "…"


def _apply(
    rule: Mapping[str, Any], path: str, facts: _Facts | None
) -> list[tuple[str, str, int, str]]:
    rid, kind = str(rule["id"]), str(rule["kind"])
    found: list[tuple[str, str, int, str]] = []
    if kind == "forbidden_path_components":
        parts = [w for part in PurePosixPath(path).with_suffix("").parts for w in words(part)]
        if any(_contains(parts, t) for t in _terms(rule)):
            found.append((rid, path, 0, path))
        return found
    if facts is None:
        return found
    if kind == "forbidden_name_components":
        for line, text in [*facts.names, *facts.strings]:
            components = words(text)
            if any(_contains(components, t) for t in _terms(rule)):
                found.append((rid, path, line, _clip(text)))
    elif kind == "forbidden_string_patterns":
        patterns = [re.compile(str(p)) for p in cast(list[Any], rule.get("patterns") or [])]
        for line, text in facts.strings:
            if any(p.search(form) for p in patterns for form in _statement_forms(text)):
                found.append((rid, path, line, _clip(text)))
    elif kind == "forbidden_imports":
        modules = [str(m) for m in cast(list[Any], rule.get("modules") or [])]
        allowed = [str(m) for m in cast(list[Any], rule.get("except_modules") or [])]
        for line, module in facts.imports:
            if any(module == m or module.startswith(m + ".") for m in allowed):
                continue
            components = [w for part in module.split(".") if part for w in words(part)]
            if any(module == m or module.startswith(m + ".") for m in modules) or any(
                _contains(components, t) for t in _terms(rule)
            ):
                found.append((rid, path, line, _clip(module)))
    elif kind == "forbidden_references":
        found.extend((rid, path, line, _clip(text)) for line, text in _referred(rule, facts))
    return found


def _referred(rule: Mapping[str, Any], facts: _Facts) -> list[tuple[int, str]]:
    """Exact spellings, unlike the word components of the other rules. ``names`` are found as an
    identifier, attribute, imported name or whole string literal. ``modules`` are found wherever a
    dotted reference reaches one, or a whole string literal names it, unless the reference goes on
    into one of ``except_modules``."""
    names = {str(n) for n in cast(list[Any], rule.get("names") or [])}
    modules = {str(m) for m in cast(list[Any], rule.get("modules") or [])}
    allowed = [str(m) for m in cast(list[Any], rule.get("except_modules") or [])]
    found = [(line, text) for line, text in facts.names if text in names]
    found += [(line, text) for line, text in facts.strings if text in names | modules]
    for line, text in facts.references:
        parts = text.split(".")
        for i, part in enumerate(parts):
            rest = ".".join(parts[i:])
            if part in modules and not any(rest == a or rest.startswith(a + ".") for a in allowed):
                found.append((line, text))
    return found


# ── inspection ─────────────────────────────────────────────────────────────


def _safe_rel(rel: str) -> bool:
    p = PurePosixPath(rel)
    return bool(rel) and not p.is_absolute() and ".." not in p.parts


def inspect(
    law: Mapping[str, Any], artifact_dir: Path, artifact_files: Iterable[Mapping[str, str]]
) -> dict[str, Any]:
    """Execute every rule of ``law`` over the in-scope bound files. Returns the evidence."""
    scope = scope_of(law)
    selected = select(scope, artifact_files)
    rules = [cast(Mapping[str, Any], r) for r in cast(list[Any], law["rules"])]
    errors: list[str] = []
    findings: set[tuple[str, str, int, str]] = set()
    if not selected:
        errors.append("no bound node-artifact file is inside the inspection scope")
    root = artifact_dir.resolve()
    for bound in selected:
        rel = bound["path"]
        if not _safe_rel(rel):
            errors.append(f"{rel}: bound path is not contained in the artifact")
            continue
        target = root / rel
        if target.is_symlink() or not target.is_file():
            errors.append(f"{rel}: bound file is missing or a symlink")
            continue
        data = target.read_bytes()
        if sha256_bytes(data) != bound["sha256"]:
            errors.append(f"{rel}: bytes do not match the bound digest {bound['sha256']}")
            continue
        try:
            tree = ast.parse(data, filename=rel)
        except (SyntaxError, ValueError) as exc:
            errors.append(f"{rel}: unparseable Python source: {exc.__class__.__name__}")
            continue
        facts = _facts(tree)
        for rule in rules:
            findings.update(_apply(rule, rel, facts))
    return {
        "statement_digest": sha256_canonical(str(law["statement"])),
        "scope": scope,
        "inspected_files": selected,
        "rules": [{"id": str(r["id"]), "kind": str(r["kind"])} for r in rules],
        "findings": [
            {"rule_id": rid, "path": path, "line": line, "match": match}
            for rid, path, line, match in sorted(findings)
        ],
        "errors": errors,
    }


def empty_evidence(statement: str | None, errors: list[str] | None = None) -> dict[str, Any]:
    return {
        "statement_digest": sha256_canonical(statement) if statement is not None else None,
        "scope": None,
        "inspected_files": [],
        "rules": [],
        "findings": [],
        "errors": list(errors or []),
    }


def _record(
    obligation_id: str,
    law_ref: str | None,
    criteria: Criteria | None,
    evidence: dict[str, Any],
    detail: str,
) -> dict[str, Any]:
    from l9_conformance.qualifiers import evidence_digest

    return {
        "obligation_id": obligation_id,
        "law_ref": law_ref,
        "verification_class": VERIFICATION_CLASS,
        "qualifier": {
            "id": QUALIFIER_ID,
            "code_digest": code_digest(),
            "criteria_ref": criteria.ref if criteria else None,
            "criteria_digest": criteria.digest if criteria else None,
        },
        "status": derive_status(evidence),
        "detail": detail,
        "evidence": evidence,
        "evidence_digest": evidence_digest(evidence),
    }


def _detail(evidence: Mapping[str, Any]) -> str:
    status = derive_status(evidence)
    if status == "qualified":
        return (
            f"{len(evidence['rules'])} rule(s) executed over "
            f"{len(evidence['inspected_files'])} bound file(s); no finding"
        )
    if status == "failed":
        return f"{len(evidence['findings'])} finding(s)"
    return "; ".join(cast(list[str], evidence["errors"]))


def qualify_obligation(
    obligation: Mapping[str, Any],
    *,
    product_ref: str,
    artifact_dir: Path,
    artifact_files: list[dict[str, str]],
    law_statements: Mapping[str, str],
    product_kind: str | None = None,
) -> list[dict[str, Any]]:
    oid = str(obligation["obligation_id"])
    laws = cast(list[Mapping[str, Any]], obligation.get("governing_laws") or [])
    if not laws:
        return [
            _record(
                oid,
                None,
                None,
                empty_evidence(None),
                "obligation is not mapped to a law of the law index; nothing to inspect",
            )
        ]
    criteria_key = product_ref if product_kind is None else KIND_KEY + product_kind
    try:
        criteria = load_criteria(criteria_key)
    except CriteriaInvalid as exc:
        return [
            _record(oid, str(law["law_ref"]), None, empty_evidence(None, [str(exc)]), str(exc))
            for law in laws
        ]
    out: list[dict[str, Any]] = []
    for law in laws:
        ref = str(law["law_ref"])
        statement = law_statements.get(ref)
        if criteria is None:
            out.append(
                _record(
                    oid,
                    ref,
                    None,
                    empty_evidence(statement),
                    f"l9-conformance publishes no static-inspection criteria for {criteria_key}",
                )
            )
            continue
        entry = criteria.laws.get(ref)
        if entry is None:
            out.append(
                _record(
                    oid,
                    ref,
                    criteria,
                    empty_evidence(statement),
                    f"criteria {criteria.ref} has no entry for {ref}",
                )
            )
            continue
        if statement is None:
            evidence = empty_evidence(
                None, [f"{ref}: statement absent from the fixture IR law_index"]
            )
        elif statement != entry["statement"]:
            evidence = empty_evidence(
                statement,
                [f"{ref}: law statement differs from the statement the criteria bind"],
            )
        else:
            evidence = inspect(entry, artifact_dir, artifact_files)
        out.append(_record(oid, ref, criteria, evidence, _detail(evidence)))
    return out


def criteria_key_of(subject: Mapping[str, Any]) -> str:
    """The criteria key of a receipt's ``exact_subject_ref``: the product of a node, the kind of
    a subject stated by kind."""
    if "subject" in subject:
        return KIND_KEY + str(cast(Mapping[str, Any], subject["subject"])["kind"])
    return str(subject["product_ref"])


# ── verification ───────────────────────────────────────────────────────────


def check_record(
    record: Mapping[str, Any], obligation: Mapping[str, Any], receipt: Mapping[str, Any]
) -> None:
    """Re-check one record against the receipt alone (no artifact bytes)."""
    oid = str(record["obligation_id"])
    evidence = cast(Mapping[str, Any], record["evidence"])
    qualifier = cast(Mapping[str, Any], record["qualifier"])
    if qualifier["id"] != QUALIFIER_ID:
        raise QualificationInvalid(f"{oid}: unknown qualifier {qualifier['id']}")
    if record["status"] != derive_status(evidence):
        raise QualificationInvalid(
            f"{oid}: recorded status {record['status']}, derived {derive_status(evidence)}"
        )
    laws = cast(list[Mapping[str, Any]], obligation.get("governing_laws") or [])
    law_ref = cast(str | None, record["law_ref"])
    if law_ref is None:
        if laws or evidence["rules"] or qualifier["criteria_ref"] is not None:
            raise QualificationInvalid(f"{oid}: a law-less record must be an empty unqualified one")
        return
    if not any(law["law_ref"] == law_ref for law in laws):
        raise QualificationInvalid(f"{oid}: {law_ref} is not a governing law of the obligation")
    subject = cast(Mapping[str, Any], receipt["exact_subject_ref"])
    try:
        criteria = load_criteria(criteria_key_of(subject))
    except CriteriaInvalid as exc:
        if qualifier["criteria_ref"] is None and record["status"] == "error":
            return
        raise QualificationInvalid(f"{oid}: {exc}") from exc
    if criteria is None:
        if qualifier["criteria_ref"] is not None or evidence["rules"]:
            raise QualificationInvalid(f"{oid}: cites criteria l9-conformance does not publish")
        return
    if qualifier["criteria_ref"] != criteria.ref or qualifier["criteria_digest"] != criteria.digest:
        raise QualificationInvalid(f"{oid}: criteria ref/digest is not the pinned {criteria.ref}")
    entry = criteria.laws.get(law_ref)
    if entry is None:
        if evidence["rules"]:
            raise QualificationInvalid(f"{oid}: rules recorded for a law the criteria lack")
        return
    if not evidence["rules"]:
        # Only an inapplicable law statement may leave a law the criteria cover uninspected.
        if not evidence["errors"]:
            raise QualificationInvalid(f"{oid}: {law_ref} has criteria but nothing was inspected")
        return
    expected_rules = [
        {"id": str(r["id"]), "kind": str(r["kind"])} for r in cast(list[Any], entry["rules"])
    ]
    if evidence["rules"] != expected_rules:
        raise QualificationInvalid(f"{oid}: executed rules are not the criteria's rules")
    if evidence["statement_digest"] != sha256_canonical(str(entry["statement"])):
        raise QualificationInvalid(f"{oid}: statement digest is not the criteria's statement")
    scope = scope_of(entry)
    if evidence["scope"] != scope:
        raise QualificationInvalid(f"{oid}: inspection scope is not the criteria's scope")
    artifact = cast(Mapping[str, Any], subject.get("node_artifact") or subject["subject"])
    expected_files = select(scope, cast(list[dict[str, str]], artifact["files"]))
    if evidence["inspected_files"] != expected_files:
        raise QualificationInvalid(
            f"{oid}: inspected files are not the in-scope bound node-artifact files"
        )
    paths = {f["path"] for f in expected_files}
    rule_ids = {r["id"] for r in expected_rules}
    for finding in cast(list[Mapping[str, Any]], evidence["findings"]):
        if finding["rule_id"] not in rule_ids or finding["path"] not in paths:
            raise QualificationInvalid(f"{oid}: finding outside the executed rules or scope")


def statement_digests(records: Iterable[Mapping[str, Any]]) -> dict[tuple[str, str], str | None]:
    """(obligation, law) -> recorded statement digest, for input re-checks."""
    return {
        (str(r["obligation_id"]), str(r["law_ref"])): cast(Mapping[str, Any], r["evidence"]).get(
            "statement_digest"
        )
        for r in records
        if r["verification_class"] == VERIFICATION_CLASS and r["law_ref"] is not None
    }
