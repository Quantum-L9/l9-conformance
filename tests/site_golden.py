"""A small compiled website, sealed the way the compiler seals one (ADR-004)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from l9_conformance.digests import sha256_bytes, sha256_canonical, sha256_file

PRODUCT = "example.site/acme"
ARCHETYPE = "l9.website-archetype/static-client-site@1"
CANDIDATE_REVISION = "Quantum-L9/.github@" + "3" * 40
ADMITTED_REVISION = "Quantum-L9/.github@bd9cf6641f8cd11837c5abce220381539e862227"
ADMITTED_BINDING = "l9.binding/astro-static-website@1"  # what that release admits
ORIGIN = "https://www.acme.example"


def package_json(more: dict[str, str]) -> str:
    return json.dumps(
        {"scripts": {"build": "astro build"}, "dependencies": {"astro": "7.4.14", **more}}
    )


FILES: dict[str, str] = {
    "package.json": package_json({}),
    "astro.config.mjs": 'export default { site: "https://www.acme.example", output: "static" };\n',
    "vercel.json": json.dumps({"cleanUrls": True}),
    "src/pages/index.astro": "<h1>Acme</h1>\n",
    "src/pages/about.astro": "<h1>About</h1>\n",
    "src/pages/404.astro": "<h1>Gone</h1>\n",
    "src/pages/robots.txt.ts": 'export const GET = () => new Response("User-agent: *");\n',
    "public/logo.svg": "<svg/>\n",
}
ROUTES = {
    "/": "src/pages/index.astro",
    "/about": "src/pages/about.astro",
    "/404": "src/pages/404.astro",
    "/robots.txt": "src/pages/robots.txt.ts",
}
OUTPUT = {
    "index.html": "home",
    "about/index.html": "about",
    "404.html": "gone",
    "robots.txt": "User-agent: *",
    "logo.svg": FILES["public/logo.svg"],
    "_astro/page.css": "css",
}


def seal_receipt(manifest: dict[str, Any]) -> dict[str, Any]:
    receipt: dict[str, Any] = {
        "schema": "l9.compiler-receipt/v1",
        "receipt_type": "l9.receipt/compilation@1",
        "operation": "target_artifacts",
        "exact_subject_ref": manifest["product_ref"],
        "output": {"digest": sha256_canonical(manifest)},
        "receipt_identity": "pending",
    }
    identity = sha256_canonical(receipt).removeprefix("sha256:")
    receipt["receipt_identity"] = "l9.receipt-instance/" + identity
    receipt["receipt_digest"] = sha256_canonical(receipt)
    return receipt


def manifest_of(files: dict[str, str], admitted: bool) -> dict[str, Any]:
    source = sha256_bytes(b"template")
    return {
        "schema": "l9.semantic-compiler.package-artifact-manifest/v1",
        "product_ref": PRODUCT,
        "authority_revision": ADMITTED_REVISION if admitted else CANDIDATE_REVISION,
        "binding_admission": "admitted" if admitted else "pending_admission",
        "target_binding": (ADMITTED_BINDING if admitted else "l9.binding/astro-static-website@2"),
        "residual_obligations": {"document_digest": sha256_bytes(b"residuals"), "total": 2},
        "emission": {
            "schema": "l9.semantic-compiler.static-site-source/v1",
            "routes": [{"path": p, "output": o} for p, o in ROUTES.items()],
            "semantic_inputs": [
                {
                    "ref": "example.copy/acme",
                    "path": "copy.json",
                    "digest": sha256_bytes(b"copy"),
                    "revision": "copy@1",
                    "semantic_owner": "Example/Copy",
                }
            ],
            "site_realization_contract": {
                "ref": PRODUCT + ".contract/site-realization@1",
                "digest": sha256_bytes(b"contract"),
            },
            "artifacts": [
                {
                    "path": path,
                    "digest": sha256_bytes(text.encode()),
                    "read_from": {
                        "role": "asset" if path.startswith("public/") else "template",
                        "digest": sha256_bytes(text.encode())
                        if path.startswith("public/")
                        else source,
                        "semantic_inputs": ["example.copy/acme"],
                    },
                }
                for path, text in files.items()
            ],
        },
    }


def write_package(package: Path, files: dict[str, str], manifest: dict[str, Any]) -> str:
    for path, text in files.items():
        (package / path).parent.mkdir(parents=True, exist_ok=True)
        (package / path).write_text(text, encoding="utf-8")
    evidence = package / "evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / "artifact-manifest.yaml").write_text(yaml.safe_dump(manifest), encoding="utf-8")
    (evidence / "compilation-receipt.yaml").write_text(
        yaml.safe_dump(seal_receipt(manifest)), encoding="utf-8"
    )
    return sha256_canonical(manifest)


def closure_of(manifest: dict[str, Any]) -> dict[str, Any]:
    admitted = manifest["binding_admission"] == "admitted"
    return {
        "schema": "l9.conformance-closure/v4",
        "product_ref": manifest["product_ref"],
        "source_revision": "Example/acme@" + "1" * 40,
        "subject": {"kind": "website", "archetype_ref": ARCHETYPE},
        "package": {"dir": "package", "manifest_digest": sha256_canonical(manifest)},
        "profile_refs": ["l9.fixture-profile/core@3"],
        "authority_revision": manifest["authority_revision"],
        "authority_status": "admitted" if admitted else "candidate_not_admitted",
        "compiler": {"name": "test", "version": "1"},
    }


def write_closure(root: Path, closure: dict[str, Any]) -> Path:
    path = root / "closure.json"
    path.write_text(json.dumps(closure), encoding="utf-8")
    return path


def build_site(
    root: Path, *, changed: dict[str, str | None] | None = None, admitted: bool = False
) -> Path:
    """A closure over the small site; ``changed`` replaces, adds or (None) drops a file."""
    merged = {**FILES, **(changed or {})}
    files = {path: text for path, text in merged.items() if text is not None}
    manifest = manifest_of(files, admitted)
    write_package(root / "package", files, manifest)
    return write_closure(root, closure_of(manifest))


def observation() -> dict[str, Any]:
    build = {
        "exit_code": 0,
        "detail": "built",
        "files": [{"path": p, "sha256": sha256_bytes(t.encode())} for p, t in OUTPUT.items()],
    }
    return {
        "builds": [build, json.loads(json.dumps(build))],
        "pages": [
            {"path": "index.html", "canonical_urls": [ORIGIN + "/"]},
            {"path": "about/index.html", "canonical_urls": [ORIGIN + "/about"]},
            {"path": "404.html", "canonical_urls": []},
        ],
    }


def write_evidence(closure: Path, observed: dict[str, Any], **subject: str) -> tuple[Path, str]:
    stated = json.loads(closure.read_text(encoding="utf-8"))
    document = {
        "schema": "l9-conformance/site-build-evidence@1",
        "subject": {
            "product_ref": stated["product_ref"],
            "package_manifest_digest": stated["package"]["manifest_digest"],
            **subject,
        },
        "producer": {"id": "test", "code_digest": sha256_bytes(b"probe")},
        "toolchain": {"node": "v22", "lockfile_sha256": sha256_bytes(b"lock")},
        "observation": observed,
    }
    path = closure.parent / "runtime-evidence.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path, sha256_file(path)
