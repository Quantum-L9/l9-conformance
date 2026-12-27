"""Website qualifier: does a compiled static site keep the law of its kind (ADR-004).

Two kinds of evidence, one record shape. ``static_inspection`` rules read the site's own source,
already verified byte for byte against the package. ``external_runtime_evidence`` rules judge an
``l9-conformance/site-build-evidence@1`` document: what
:mod:`l9_conformance.site.build_probe` observed when it built those files twice.

The document states observations only. What they must equal comes from the receipt's own subject
block, so the same comparison is made when the run qualifies and when a receipt is verified
later. Reading, binding and refusing evidence is :func:`runtime_evidence.load_bound`: absent or
unbound is ``unqualified``, tampered or malformed is ``error``.

The source rules allow what a static site is made of and find everything else: a file, a host
setting or a dependency source the criteria do not name is a finding, because nobody showed what
it does.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any, Final, cast
from urllib.parse import urlsplit

from l9_conformance.digests import sha256_canonical
from l9_conformance.qualifiers import (
    PACKAGE_DIR,
    QualificationInvalid,
    code_digest,
    derive_status,
    evidence_digest,
)
from l9_conformance.qualifiers.runtime_evidence import (
    Criteria,
    EvidenceInput,
    LoadedEvidence,
    load_bound,
    read_criteria,
)

QUALIFIER_ID: Final = "l9-conformance/qualifier/site@1"
CRITERIA_SCHEMA: Final = "l9-conformance/site-criteria@1"
INPUT_SCHEMA_REF: Final = "l9-conformance/site-build-evidence@1"
INPUT_SCHEMA_PATH: Final = PACKAGE_DIR.parent / "schemas" / "site-build-evidence-1.schema.json"
STATIC: Final = "static_inspection"
EXTERNAL: Final = "external_runtime_evidence"
BUILDS: Final = 2
LINK: Final = "link"
PUBLIC: Final = "public/"
DEPENDENCY_SECTIONS: Final = (
    *("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"),
)
TEXT_SUFFIXES: Final = (
    *(".astro", ".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs", ".vue", ".svelte"),
    *(".json", ".html", ".css", ".svg", ".md", ".mdx", ".yaml", ".yml", ".toml", ".xml", ".txt"),
    *(".htm", ".webmanifest"),
)
# A version of the package index: nothing fetched from another place or under another name.
REGISTRY_VERSION: Final = re.compile(r"[~^]?\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.+-]+)?")
PUBLIC_HOST: Final = re.compile(
    r"(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*[a-z0-9]"
)
CRITERIA: Final = (
    "l9-conformance/site-criteria/website@1",
    "criteria/site-website-1.yaml",
    "sha256:dbc5602e92e9ecaadca0dc699576b272b723a65b90eb1b1a60bccae595020ca8",
)

Subject = Mapping[str, Any]
Rule = Mapping[str, Any]


def load_input(evidence: EvidenceInput | None) -> LoadedEvidence:
    return load_bound(evidence, INPUT_SCHEMA_REF, INPUT_SCHEMA_PATH)


# ── the site's source ────────────────────────────────────────────────────────


def _inspected(files: list[dict[str, str]]) -> list[dict[str, str]]:
    return [f for f in files if f["path"].lower().endswith(TEXT_SUFFIXES)]


def _matches(path: str, patterns: list[str]) -> bool:
    """Shell patterns over the whole path; ``*`` crosses directories."""
    return any(fnmatchcase(path, p) for p in patterns)


def _allowed_path(rule: Rule, paths: list[str], sources: Mapping[str, str]) -> list[str]:
    """``paths`` map a directory (``""``: the root) to the names or suffixes it may hold."""
    allowed = cast(Mapping[str, list[str]], rule["paths"])
    return [
        f"{path} is not a file a static site is made of"
        for path in paths
        if not any(
            (path == name if directory == "" else path.lower().endswith(name))
            for directory, names in allowed.items()
            if path.startswith(directory)
            for name in names
        )
    ]


def _forbidden_path(rule: Rule, paths: list[str], sources: Mapping[str, str]) -> list[str]:
    return [f"{path} is present" for path in paths if _matches(path.lower(), rule["paths"])]


def _package_json(sources: Mapping[str, str]) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(sources["package.json"]))


def _dependencies(sources: Mapping[str, str]) -> list[tuple[str, str, str]]:
    """Every (section, name, source) package.json states."""
    manifest = _package_json(sources)
    return [
        (section, str(name), str(source))
        for section in DEPENDENCY_SECTIONS
        for name, source in cast(dict[str, Any], manifest.get(section) or {}).items()
    ]


def _forbidden_package(rule: Rule, paths: list[str], sources: Mapping[str, str]) -> list[str]:
    return [
        f"package.json {section} names {name} {source}"
        for section, name, source in _dependencies(sources)
        if _matches(name.lower(), rule["packages"]) or _matches(source.lower(), rule["packages"])
    ]


def _registry_package(rule: Rule, paths: list[str], sources: Mapping[str, str]) -> list[str]:
    return [
        f"package.json {section} takes {name} from {source!r}, not a version of the package index"
        for section, name, source in _dependencies(sources)
        if not REGISTRY_VERSION.fullmatch(source)
    ]


def _known_script(rule: Rule, paths: list[str], sources: Mapping[str, str]) -> list[str]:
    scripts = cast(dict[str, Any], _package_json(sources).get("scripts") or {})
    findings = [f"package.json runs {n} around the build" for n in rule["absent"] if n in scripts]
    if scripts.get("build") not in rule["build"]:
        findings.append(f"package.json builds with {scripts.get('build')!r}")
    return findings


def _forbidden_pattern(rule: Rule, paths: list[str], sources: Mapping[str, str]) -> list[str]:
    pattern = re.compile(rule["pattern"], re.IGNORECASE)
    return [
        f"{path}:{text.count(chr(10), 0, found.start()) + 1}: {found.group()[:80]}"
        for path, text in sources.items()
        if _matches(path, rule["include"])
        for found in pattern.finditer(text)
    ]


def _known_settings(rule: Rule, paths: list[str], sources: Mapping[str, str]) -> list[str]:
    """A host's settings file states only the listed keys, at a listed value where one is."""
    text = sources.get(rule["file"])
    if text is None:
        return []
    settings = cast(dict[str, Any], json.loads(text))
    values = cast(Mapping[str, list[Any]], rule["values"])
    return [
        f"{rule['file']} states {key}"
        for key in settings
        if key not in rule["keys"] and settings[key] not in values.get(key, [])
    ]


_STATIC_JUDGES: Final[Mapping[str, Callable[[Rule, list[str], Mapping[str, str]], list[str]]]] = {
    "allowed_path": _allowed_path,
    "forbidden_path": _forbidden_path,
    "forbidden_package": _forbidden_package,
    "registry_package": _registry_package,
    "known_script": _known_script,
    "forbidden_pattern": _forbidden_pattern,
    "known_settings": _known_settings,
}
# Judged from the names of the files alone, so a receipt is enough to judge them again.
_BY_NAME: Final = frozenset({"allowed_path", "forbidden_path"})


# ── the site's build ─────────────────────────────────────────────────────────


def _output(observed: Mapping[str, Any]) -> dict[str, str]:
    return {f["path"]: f["sha256"] for f in observed["builds"][0]["files"]}


def _served_as(route: str, output: Mapping[str, str]) -> list[str]:
    """The built files a static host serves at ``route``."""
    name = route.strip("/")
    names = [name, f"{name}/index.html", f"{name}.html"] if name else ["index.html"]
    return [n for n in names if n in output]


def _builds_complete(rule: Rule, observed: Mapping[str, Any], subject: Subject) -> list[str]:
    builds = cast(list[Mapping[str, Any]], observed["builds"])
    failed = [f"a build exited {b['exit_code']}: {b['detail']}" for b in builds if b["exit_code"]]
    if not failed and len(builds) != BUILDS:
        return [f"{len(builds)} build(s) observed, {BUILDS} are required"]
    return failed


def _builds_identical(rule: Rule, observed: Mapping[str, Any], subject: Subject) -> list[str]:
    builds = cast(list[Mapping[str, Any]], observed["builds"])
    first, last = ({f["path"]: f["sha256"] for f in b["files"]} for b in (builds[0], builds[-1]))
    differ = sorted(p for p in first.keys() | last.keys() if first.get(p) != last.get(p))
    return [f"the builds differ in {differ}"] if differ else []


def _static_files(rule: Rule, observed: Mapping[str, Any], subject: Subject) -> list[str]:
    files = cast(list[Mapping[str, str]], [f for b in observed["builds"] for f in b["files"]])
    if not files:
        return ["the build produced no file"]
    findings = {f"{f['path']} is a link, not a file" for f in files if f["sha256"] == LINK}
    if any(len({f["path"] for f in b["files"]}) != len(b["files"]) for b in observed["builds"]):
        findings.add("the evidence lists one built file twice")
    return sorted(findings)


def _routes_served(rule: Rule, observed: Mapping[str, Any], subject: Subject) -> list[str]:
    output = _output(observed)
    served = {r["path"]: _served_as(r["path"], output) for r in subject["subject"]["routes"]}
    return [
        f"route {route} is served by {files or 'no file'}"
        for route, files in served.items()
        if len(files) != 1
    ]


def _output_declared(rule: Rule, observed: Mapping[str, Any], subject: Subject) -> list[str]:
    output, block = _output(observed), subject["subject"]
    pages = {f for r in block["routes"] for f in _served_as(r["path"], output)}
    public = {
        f["path"].removeprefix(PUBLIC): f["sha256"]
        for f in block["files"]
        if f["path"].startswith(PUBLIC)
    }
    unexplained = [
        path
        for path, digest in output.items()
        if path not in pages
        and public.get(path) != digest
        and not path.startswith(tuple(rule["asset_directories"]))
    ]
    hidden = [p for p in output if p not in pages and p.lower().endswith((".html", ".htm"))]
    return [f"{p} is published and no route declares it" for p in sorted({*unexplained, *hidden})]


def _public_address(address: str) -> tuple[str | None, str]:
    """(host, path) of a bare https address at a public host name; the host is None otherwise."""
    try:
        url = urlsplit(address)
    except ValueError:
        return None, ""
    host = url.netloc.lower()
    if url.scheme != "https" or "?" in address or "#" in address or not PUBLIC_HOST.fullmatch(host):
        return None, ""
    return host, url.path


def _one_origin(rule: Rule, observed: Mapping[str, Any], subject: Subject) -> list[str]:
    output = _output(observed)
    stated = {p["path"]: p["canonical_urls"] for p in observed["pages"]}
    findings: list[str] = []
    origins: set[str] = set()
    for route in (r["path"] for r in subject["subject"]["routes"]):
        for page in _served_as(route, output):
            if not page.endswith(".html") or route in rule["pages_without_an_address"]:
                continue
            urls = cast(list[str], stated.get(page) or [])
            if len(urls) != 1:
                findings.append(f"{route} states {len(urls)} canonical addresses")
                continue
            origin, path = _public_address(urls[0])
            if origin is None:
                findings.append(f"{route} states {urls[0]!r}, not a public https address")
                continue
            origins.add(origin)
            if (path.rstrip("/") or "/") != (route.rstrip("/") or "/"):
                findings.append(f"{route} states the address of {path}")
    if len(origins) != 1:
        findings.append(f"the pages state {len(origins)} origins: {sorted(origins)}")
    return findings


_BUILD_JUDGES: Final[Mapping[str, Callable[[Rule, Mapping[str, Any], Subject], list[str]]]] = {
    "builds_complete": _builds_complete,
    "builds_are_identical": _builds_identical,
    "output_is_static_files": _static_files,
    "every_route_is_served_once": _routes_served,
    "every_published_file_is_declared": _output_declared,
    "every_page_states_its_address_at_one_origin": _one_origin,
}


# ── records ──────────────────────────────────────────────────────────────────


def load_criteria() -> Criteria:
    kinds = frozenset({*_STATIC_JUDGES, *_BUILD_JUDGES})
    return read_criteria(CRITERIA, CRITERIA_SCHEMA, ("product_kind", "website"), kinds)


def _about(subject: Subject) -> dict[str, str]:
    return {
        "product_ref": subject["product_ref"],
        "package_manifest_digest": subject["package"]["manifest_digest"],
    }


def _rules(law: Mapping[str, Any]) -> list[dict[str, str]]:
    return [{"id": str(r["id"]), "kind": str(r["kind"])} for r in law["rules"]]


def _judge_build(
    law: Mapping[str, Any], observed: Mapping[str, Any], subject: Subject
) -> list[dict[str, str]]:
    return [
        {"rule_id": str(rule["id"]), "detail": detail}
        for rule in cast(list[Rule], law["rules"])
        for detail in _BUILD_JUDGES[str(rule["kind"])](rule, observed, subject)
    ]


def _inspect(
    law: Mapping[str, Any], package_dir: Path, files: list[dict[str, str]]
) -> tuple[list[dict[str, str]], list[str]]:
    """(findings, errors) of one law's static rules over the site's source."""
    paths = [f["path"] for f in files]
    findings: list[dict[str, str]] = []
    try:
        sources = {
            f["path"]: (package_dir / f["path"]).read_text(encoding="utf-8")
            for f in _inspected(files)
        }
        findings = [
            {"rule_id": str(rule["id"]), "detail": detail}
            for rule in cast(list[Rule], law["rules"])
            for detail in _STATIC_JUDGES[str(rule["kind"])](rule, paths, sources)
        ]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return [], [f"the source could not be inspected: {type(exc).__name__}: {exc}"]
    return findings, []


def _detail(evidence: Mapping[str, Any]) -> str:
    judged = f"{len(evidence['rules'])} rule(s) judged; {len(evidence['findings'])} finding(s)"
    return "; ".join(evidence["errors"]) or judged


def qualify_obligation(
    obligation: Mapping[str, Any],
    *,
    statement: str,
    package_dir: Path,
    subject: Subject,
    loaded: LoadedEvidence,
) -> dict[str, Any]:
    """The record of an obligation's one governing law."""
    vclass = str(obligation["verification_class"])
    ref = str(obligation["governing_laws"][0]["law_ref"])
    criteria = load_criteria()
    law = criteria.laws.get(ref)
    files = cast(list[dict[str, str]], subject["subject"]["files"])
    evidence: dict[str, Any] = {
        "statement_digest": sha256_canonical(statement),
        "input": dict(loaded.coordinates) if vclass == EXTERNAL and loaded.coordinates else None,
        "inspected_files": [],
        "rules": [],
        "findings": [],
        "errors": [],
    }
    reason = ""
    if law is None or law["verification_class"] != vclass:
        reason = f"l9-conformance publishes no website criteria for {ref} by {vclass}"
    elif law["statement"] != statement:
        evidence["errors"] = [f"{ref}: law statement is not the statement the criteria bind"]
    elif vclass == STATIC:
        findings, errors = _inspect(law, package_dir, files)
        evidence.update(
            inspected_files=_inspected(files), rules=_rules(law), findings=findings, errors=errors
        )
    elif loaded.errors:
        evidence["errors"] = list(loaded.errors)
    elif loaded.document is None:
        reason = loaded.unqualified_reason or "no evidence"
    elif loaded.document["subject"] != _about(subject):
        evidence["errors"] = ["the build evidence is about a different package"]
    else:
        findings = _judge_build(law, loaded.document["observation"], subject)
        evidence.update(rules=_rules(law), findings=findings)
    return {
        "obligation_id": obligation["obligation_id"],
        "law_ref": ref,
        "verification_class": vclass,
        "qualifier": {
            "id": QUALIFIER_ID,
            "code_digest": code_digest(),
            "criteria_ref": criteria.ref,
            "criteria_digest": criteria.digest,
        },
        "status": derive_status(evidence),
        "detail": reason or _detail(evidence),
        "evidence": evidence,
        "evidence_digest": evidence_digest(evidence),
    }


def _judge_names(law: Mapping[str, Any], files: list[dict[str, str]]) -> list[dict[str, str]]:
    paths = [f["path"] for f in files]
    return [
        {"rule_id": str(rule["id"]), "detail": detail}
        for rule in cast(list[Rule], law["rules"])
        if rule["kind"] in _BY_NAME
        for detail in _STATIC_JUDGES[str(rule["kind"])](rule, paths, {})
    ]


def _named(findings: list[dict[str, str]], law: Mapping[str, Any]) -> list[dict[str, str]]:
    ids = {r["id"] for r in law["rules"] if r["kind"] in _BY_NAME}
    return [f for f in findings if f["rule_id"] in ids]


def check_record(
    record: Mapping[str, Any], obligation: Mapping[str, Any], receipt: Mapping[str, Any]
) -> None:
    """Re-check a record from the receipt alone: a build is judged again; an inspection must
    have read exactly the source files the receipt binds, and what follows from their names is
    judged again."""
    oid = str(record["obligation_id"])
    evidence = cast(Mapping[str, Any], record["evidence"])
    qualifier = cast(Mapping[str, Any], record["qualifier"])

    def require(holds: bool, problem: str) -> None:
        if not holds:
            raise QualificationInvalid(f"{oid}: {problem}")

    criteria = load_criteria()
    pinned = (criteria.ref, criteria.digest)
    require(qualifier["id"] == QUALIFIER_ID, f"unknown qualifier {qualifier['id']}")
    require(
        (qualifier["criteria_ref"], qualifier["criteria_digest"]) == pinned,
        f"criteria ref/digest is not the pinned {criteria.ref}",
    )
    require(record["status"] == derive_status(evidence), "status is not derived from its evidence")
    if evidence["rules"] or evidence["errors"]:
        require(record["detail"] == _detail(evidence), "detail is not its evidence's")
    laws = {law["law_ref"] for law in obligation["governing_laws"]}
    require(record["law_ref"] in laws, f"{record['law_ref']} is not its governing law")
    external = record["verification_class"] == EXTERNAL
    bound = receipt["governing_coordinates"]["site_build_evidence"]
    require(
        evidence["input"] == (bound if external else None), "input is not the receipt's coordinate"
    )
    build = receipt["observation_or_outcome"]["site_build"]
    if not evidence["rules"]:
        require(not evidence["findings"], "findings are recorded but no rule was judged")
        return
    law = criteria.laws.get(str(record["law_ref"]))
    if law is None:
        raise QualificationInvalid(f"{oid}: rules recorded for a law without criteria")
    require(law["verification_class"] == record["verification_class"], "judged by another class")
    require(
        evidence["statement_digest"] == sha256_canonical(law["statement"]),
        "statement digest is not the criteria's statement",
    )
    require(evidence["rules"] == _rules(law), "rules are not the criteria's rules")
    subject = cast(Subject, receipt["exact_subject_ref"])
    if not external:
        files = cast(list[dict[str, str]], subject["subject"]["files"])
        require(evidence["inspected_files"] == _inspected(files), "inspected files are not bound")
        if not evidence["errors"]:
            require(
                _named(evidence["findings"], law) == _judge_names(law, files),
                "findings about the files are not theirs",
            )
        return
    if build is None or bound is None:
        raise QualificationInvalid(f"{oid}: rules executed without bound evidence")
    require(build["subject"] == _about(subject), "the builds are about a different package")
    require(bound["bound_digest"] == bound["digest"], "the evidence judged is not the one bound")
    require(
        evidence["findings"] == _judge_build(law, build["observation"], subject),
        "findings are not what the recorded build shows",
    )
