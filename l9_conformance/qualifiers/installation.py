"""Installation qualifier: does the compiled package install, as itself (ADR-003).

``kinds.dependency.requires: installable_artifact`` is not evidenced by running bound source on
the import path. It is judged here from an ``l9-conformance/installation-evidence@1`` document:
what :mod:`l9_conformance.composed.install_probe` observed, outside the fixture harness, when it
built the package and everything it consumes into wheels and installed them into an empty
environment.

The document states observations only. What they must equal comes from the receipt's own subject
block (:func:`expected`), so the same comparison is made when the run qualifies and when a
receipt is verified later. Reading, binding and refusing evidence is
:func:`runtime_evidence.load_bound`: absent or unbound is ``unqualified``, tampered or malformed is
``error``.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, Final, cast

from l9_conformance.digests import sha256_canonical
from l9_conformance.node_artifact import distribution_key
from l9_conformance.qualifiers import (
    PACKAGE_DIR,
    QualificationInvalid,
    code_digest,
    derive_status,
    evidence_digest,
)
from l9_conformance.qualifiers.runtime_evidence import (
    Criteria,
    CriteriaInvalid,
    EvidenceInput,
    LoadedEvidence,
    load_bound,
    read_criteria,
)

QUALIFIER_ID: Final = "l9-conformance/qualifier/installation@1"
CRITERIA_SCHEMA: Final = "l9-conformance/installation-criteria@1"
VERIFICATION_CLASS: Final = "external_runtime_evidence"
INPUT_SCHEMA_REF: Final = "l9-conformance/installation-evidence@1"
INPUT_SCHEMA_PATH: Final = PACKAGE_DIR.parent / "schemas" / "installation-evidence-1.schema.json"

# product kind -> (criteria ref, package-relative path, pinned sha256 of the file bytes).
CRITERIA: Final[Mapping[str, tuple[str, str, str]]] = {
    "dependency": (
        "l9-conformance/installation-criteria/dependency@1",
        "criteria/installation-dependency-1.yaml",
        "sha256:916023769b9bc31aecf5df4f858d01f7d42583acffea28d152ed6e70e4dbc7b6",
    ),
}


def load_input(evidence: EvidenceInput | None) -> LoadedEvidence:
    return load_bound(evidence, INPUT_SCHEMA_REF, INPUT_SCHEMA_PATH)


def load_criteria(product_kind: str) -> Criteria | None:
    entry = CRITERIA.get(product_kind)
    if entry is None:
        return None
    return read_criteria(entry, CRITERIA_SCHEMA, ("product_kind", product_kind), frozenset(_JUDGES))


_VERSION: Final = re.compile(
    r"v?(?P<release>(?:\d+!)?\d+(?:\.\d+)*)"
    r"(?:[-_.]?(?P<pre>alpha|a|beta|b|preview|pre|c|rc)[-_.]?(?P<pre_n>\d*))?"
    r"(?:[-_.]?(?:post|rev|r)[-_.]?(?P<post>\d*)|-(?P<post_n>\d+))?"
    r"(?:[-_.]?dev[-_.]?(?P<dev>\d*))?"
    r"(?:\+(?P<local>[a-z0-9]+(?:[-_.][a-z0-9]+)*))?"
)
_PRE: Final = {"alpha": "a", "beta": "b", "preview": "rc", "pre": "rc", "c": "rc"}


def normalized_version(declared: str) -> str:
    """The normalized spelling a build tool gives a version: ``1.0.0-rc.1`` is ``1.0.0rc1``.
    Text that is not a version stays as it is, and so equals only itself."""
    found = _VERSION.fullmatch(declared.strip().lower())
    if found is None:
        return declared
    number = [str(int(n)) for n in re.findall(r"\d+", found["release"])]
    epoch = f"{number.pop(0)}!" if "!" in found["release"] else ""
    out = epoch + ".".join(number)
    if found["pre"]:
        out += f"{_PRE.get(found['pre'], found['pre'])}{int(found['pre_n'] or 0)}"
    post = found["post"] if found["post"] is not None else found["post_n"]
    out += "" if post is None else f".post{int(post or 0)}"
    out += "" if found["dev"] is None else f".dev{int(found['dev'] or 0)}"
    return out + (f"+{re.sub(r'[-_]', '.', found['local'])}" if found["local"] else "")


def expected(subject: Mapping[str, Any]) -> dict[str, Any]:
    """What an installation of the receipt's subject must show, from its own blocks."""
    package = cast(Mapping[str, Any], subject["package"])
    consumed = cast(list[Mapping[str, Any]], subject["consumed_packages"])
    everything = [package, *consumed]
    return {
        "distributions": sorted(
            (
                distribution_key(str(p["distribution"]["name"])),
                normalized_version(str(p["distribution"]["version"])),
            )
            for p in everything
        ),
        "packages": {
            (str(p["product_ref"]), str(p["manifest_digest"])): {
                str(m["path"]): str(m["sha256"])
                for m in cast(list[Mapping[str, Any]], p["modules"])
            }
            for p in everything
        },
        "surfaces": sorted(str(s) for s in cast(list[Any], package["public_surfaces"])),
    }


def _completes(observed: Mapping[str, Any], want: Mapping[str, Any]) -> list[str]:
    code = observed["install_exit_code"]
    return [] if code == 0 else [f"installation exited {code}"]


def _distributions(observed: Mapping[str, Any], want: Mapping[str, Any]) -> list[str]:
    found = sorted(
        (distribution_key(d["name"]), normalized_version(d["version"]))
        for d in observed["distributions"]
    )
    if found == want["distributions"]:
        return []
    return [f"environment holds {found}, the bound packages are {want['distributions']}"]


def _bytes(observed: Mapping[str, Any], want: Mapping[str, Any]) -> list[str]:
    found: dict[tuple[str, str], dict[str, str]] = {}
    for package in observed["packages"]:
        key = (str(package["product_ref"]), str(package["package_manifest_digest"]))
        if key in found:
            return [f"{key[0]} is observed twice"]
        found[key] = {str(f["path"]): str(f["sha256"]) for f in package["installed_files"]}
    problems = [
        f"{ref} at {digest} was not installed"
        for ref, digest in want["packages"].keys() - found.keys()
    ]
    problems += [
        f"{ref} at {digest} is not a bound package"
        for ref, digest in found.keys() - want["packages"].keys()
    ]
    for key in want["packages"].keys() & found.keys():
        bound, installed = want["packages"][key], found[key]
        differ = sorted(
            p for p in bound.keys() | installed.keys() if bound.get(p) != installed.get(p)
        )
        if differ:
            problems.append(f"{key[0]}: installed files differ from the bound ones: {differ}")
    return sorted(problems)


def _surfaces(observed: Mapping[str, Any], want: Mapping[str, Any]) -> list[str]:
    outcomes = {str(s["exported_as"]): str(s["outcome"]) for s in observed["surfaces"]}
    if not want["surfaces"]:
        return ["the package exports no public surface"]
    return [
        f"{surface}: {outcomes.get(surface, 'not observed')}"
        for surface in want["surfaces"]
        if outcomes.get(surface) != "callable"
    ]


_JUDGES: Final = {
    "installation_completes": _completes,
    "exactly_the_bound_distributions": _distributions,
    "installed_bytes_are_the_bound_bytes": _bytes,
    "every_public_surface_is_callable": _surfaces,
}


def _findings(
    law: Mapping[str, Any], observed: Mapping[str, Any], subject: Mapping[str, Any]
) -> list[dict[str, str]]:
    want = expected(subject)
    return [
        {"rule_id": str(rule["id"]), "detail": detail}
        for rule in cast(list[Mapping[str, Any]], law["rules"])
        for detail in _JUDGES[str(rule["kind"])](observed, want)
    ]


def _rules(law: Mapping[str, Any]) -> list[dict[str, str]]:
    return [
        {"id": str(r["id"]), "kind": str(r["kind"])}
        for r in cast(list[Mapping[str, Any]], law["rules"])
    ]


def _evidence(
    statement: str | None, loaded: LoadedEvidence, errors: list[str] | None = None
) -> dict[str, Any]:
    document = loaded.document
    return {
        "statement_digest": sha256_canonical(statement) if statement is not None else None,
        "input": dict(loaded.coordinates) if loaded.coordinates else None,
        "producer": dict(cast(Mapping[str, Any], document["producer"])) if document else None,
        "toolchain": dict(cast(Mapping[str, Any], document["toolchain"])) if document else None,
        "observation": None,
        "rules": [],
        "findings": [],
        "errors": list(errors or []),
    }


def _judge(
    ref: str,
    statement: str | None,
    law: Mapping[str, Any],
    subject: Mapping[str, Any],
    loaded: LoadedEvidence,
) -> tuple[dict[str, Any], str]:
    problem: str | None = None
    if statement != law["statement"]:
        problem = f"{ref}: law statement is not the statement the criteria bind"
    elif loaded.errors:
        problem = "; ".join(loaded.errors)
    if problem is not None:
        return _evidence(statement, loaded, [problem]), problem
    if loaded.document is None:
        return _evidence(statement, loaded), loaded.unqualified_reason or "no evidence"
    about = cast(Mapping[str, Any], loaded.document["subject"])
    bound = cast(Mapping[str, Any], subject["package"])
    if (about["product_ref"], about["package_manifest_digest"]) != (
        bound["product_ref"],
        bound["manifest_digest"],
    ):
        problem = "installation evidence is about a different package"
        return _evidence(statement, loaded, [problem]), problem
    observed = cast(Mapping[str, Any], loaded.document["observation"])
    findings = _findings(law, observed, subject)
    evidence = {
        **_evidence(statement, loaded),
        "observation": dict(observed),
        "rules": _rules(law),
        "findings": findings,
    }
    detail = f"{len(evidence['rules'])} rule(s) judged; {len(findings) or 'no'} finding(s)"
    return evidence, detail


def qualify_obligation(
    obligation: Mapping[str, Any],
    *,
    product_kind: str,
    subject: Mapping[str, Any],
    loaded: LoadedEvidence,
    law_statements: Mapping[str, str],
) -> list[dict[str, Any]]:
    """One record per governing law. ``subject`` is the receipt's ``exact_subject_ref``."""
    oid = str(obligation["obligation_id"])
    laws = cast(list[Mapping[str, Any]], obligation.get("governing_laws") or [])
    criteria: Criteria | None = None
    broken: str | None = None
    try:
        criteria = load_criteria(product_kind)
    except CriteriaInvalid as exc:
        broken = str(exc)
    out: list[dict[str, Any]] = []
    for ref in [str(law["law_ref"]) for law in laws] or [None]:
        statement = law_statements.get(ref) if ref else None
        entry = criteria.laws.get(ref) if criteria and ref else None
        if broken is not None and ref is not None:
            evidence, detail = _evidence(statement, loaded, [broken]), broken
        elif ref is None:
            evidence, detail = _evidence(None, loaded), "obligation is not mapped to a law"
        elif entry is None:
            evidence = _evidence(statement, loaded)
            detail = f"l9-conformance publishes no {product_kind} criteria for {ref}"
        else:
            evidence, detail = _judge(ref, statement, entry, subject, loaded)
        cited = criteria if ref is not None else None
        out.append(
            {
                "obligation_id": oid,
                "law_ref": ref,
                "verification_class": VERIFICATION_CLASS,
                "qualifier": {
                    "id": QUALIFIER_ID,
                    "code_digest": code_digest(),
                    "criteria_ref": cited.ref if cited else None,
                    "criteria_digest": cited.digest if cited else None,
                },
                "status": derive_status(evidence),
                "detail": detail,
                "evidence": evidence,
                "evidence_digest": evidence_digest(evidence),
            }
        )
    return out


def check_record(
    record: Mapping[str, Any], obligation: Mapping[str, Any], receipt: Mapping[str, Any]
) -> None:
    """Judge the recorded observation again, against the receipt's own subject."""
    oid = str(record["obligation_id"])
    evidence = cast(Mapping[str, Any], record["evidence"])
    qualifier = cast(Mapping[str, Any], record["qualifier"])
    if qualifier["id"] != QUALIFIER_ID:
        raise QualificationInvalid(f"{oid}: unknown qualifier {qualifier['id']}")
    if record["status"] != derive_status(evidence):
        raise QualificationInvalid(f"{oid}: recorded status is not derived from its evidence")
    coordinates = cast(Mapping[str, Any], receipt["governing_coordinates"])
    if evidence["input"] != coordinates.get("runtime_evidence"):
        raise QualificationInvalid(f"{oid}: evidence input is not the receipt's coordinate")
    laws = cast(list[Mapping[str, Any]], obligation.get("governing_laws") or [])
    ref = cast(str | None, record["law_ref"])
    if (ref is None and laws) or (ref is not None and ref not in {law["law_ref"] for law in laws}):
        raise QualificationInvalid(f"{oid}: {ref} is not a governing law of the obligation")
    if not evidence["rules"]:
        # Nothing judged: it claims no more than unqualified or error.
        if evidence["observation"] is not None or evidence["findings"]:
            raise QualificationInvalid(f"{oid}: an observation is recorded but was not judged")
        return
    subject = cast(Mapping[str, Any], receipt["exact_subject_ref"])
    try:
        criteria = load_criteria(str(cast(Mapping[str, Any], subject["subject"])["kind"]))
    except CriteriaInvalid as exc:
        raise QualificationInvalid(f"{oid}: {exc}") from exc
    entry = criteria.laws.get(str(ref)) if criteria else None
    if criteria is None or entry is None:
        raise QualificationInvalid(f"{oid}: rules recorded for a law without criteria")
    if (qualifier["criteria_ref"], qualifier["criteria_digest"]) != (criteria.ref, criteria.digest):
        raise QualificationInvalid(f"{oid}: criteria ref/digest is not the pinned {criteria.ref}")
    if evidence["statement_digest"] != sha256_canonical(str(entry["statement"])):
        raise QualificationInvalid(f"{oid}: statement digest is not the criteria's statement")
    if evidence["input"] is None or cast(Mapping[str, Any], evidence["input"])["digest"] is None:
        raise QualificationInvalid(f"{oid}: rules executed without bound evidence bytes")
    if evidence["input"]["bound_digest"] != evidence["input"]["digest"]:
        raise QualificationInvalid(f"{oid}: the evidence judged is not the evidence bound")
    if evidence["rules"] != _rules(entry) or evidence["findings"] != _findings(
        entry, cast(Mapping[str, Any], evidence["observation"]), subject
    ):
        raise QualificationInvalid(f"{oid}: rules or findings do not re-derive from the receipt")
