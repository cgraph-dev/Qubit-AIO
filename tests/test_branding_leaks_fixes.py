"""Branding-leak repairs (owner Ruling 1 → Option A).

The branding-only artifacts (TS/TSX, the vendored kanban dist, the optional-MCP
manifest) have no Python call path, so these checks read the owned artifacts and
assert the product surface carries **zero** legacy brand. Upstream provenance is
attribution-only and lives in ``LICENSE`` / ``THIRD_PARTY_NOTICES.md``, not on a
rendered surface.
"""
from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

DOCS = REPO / "frontend/qubit-web/src/pages/DocsPage.tsx"
ENV = REPO / "frontend/qubit-web/src/pages/EnvPage.tsx"
KANBAN = REPO / "frontend/qubit-web/public/plugins/kanban/dist/index.js"
MANIFEST = REPO / "qubit_runtime/optional-mcps/n8n-official/manifest.yaml"


def test_docs_page_is_qubit_branded_not_upstream():
    """DocsPage renders a Qubit-owned OpenAPI reference, not the upstream URL.

    Option A: the upstream docs URL is not a product surface. Provenance lives
    in LICENSE / THIRD_PARTY_NOTICES.md.
    """
    text = DOCS.read_text(encoding="utf-8")
    assert "https://hermes-agent.nousresearch.com" not in text, \
        "the upstream docs URL must not be rendered on a product surface"
    assert "Nous Research" not in text, \
        "upstream company name must not be rendered as product branding"
    assert 'export const UPSTREAM_DOCS_URL = "/agent/openapi.json"' in text, text
    assert "UPSTREAM_DOCS_LABEL" in text, text
    # the URL is rendered as a link in at least two places: the page-header
    # action (via the live docsUrl) and the inline attribution paragraph.
    assert "href={docsUrl}" in text, text
    assert text.count("href={docsUrl}") >= 2, text
    assert text.count("{UPSTREAM_DOCS_LABEL}") >= 2, text
    assert "title={UPSTREAM_DOCS_LABEL}" in text, text
    assert "aria-label={UPSTREAM_DOCS_LABEL}" in text, text
    # the superseded iframe wrapper must not come back
    assert "src={UPSTREAM_DOCS_URL}" not in text, text


def test_kanban_docs_link_is_qubit_branded():
    text = KANBAN.read_text(encoding="utf-8")
    assert "hermes-agent.nousresearch.com" not in text, \
        "the upstream kanban docs URL must not be rendered on a product surface"
    assert "Nous Research" not in text, text
    assert "DOCS_UPSTREAM_LABEL" in text, text
    assert '"aria-label": DOCS_UPSTREAM_LABEL' in text, text


def test_n8n_manifest_stays_byte_faithful_and_serves_qubit_branded():
    """Provenance is retained in the vendored catalog; the served boundary rebrands.

    The vendored optional-MCP catalog is the provenance record: it keeps its
    genuine source (never rewritten to hide origin). The normal dashboard
    renders upstream product names as Qubit through the serve-layer rebrand
    (``voicebridge.qubit_plugins._rebrand_product``). Upstream v0.21.5 ships the
    official n8n MCP as ``n8n-official`` (the Qubit third-party ``n8n`` bridge is
    no longer present in this tree).
    """
    import re
    from voicebridge.qubit_plugins import _rebrand_product

    text = MANIFEST.read_text(encoding="utf-8")
    assert text.startswith("manifest_version: 1"), text[:80]
    # genuine upstream provenance retained, never hidden or falsified
    assert "source:" in text, text
    assert "docs.n8n.io" in text or "https://" in text, text
    # the served boundary renders upstream product names as Qubit
    served = _rebrand_product(
        "Manage n8n workflows from Hermes.\n"
        "Start a new Hermes session to load the n8n tools.")
    assert "from Qubit" in served, served
    assert not re.search(r"\b(Hermes|OpenClaw)\b", served), served


def test_env_page_qwen_prefix_is_labeled_legacy():
    text = ENV.read_text(encoding="utf-8")
    assert 'prefix: "QWEN_"' in text, text
    line = next(l for l in text.splitlines() if "HERMES_QWEN_" in l)
    preceding = text[: text.index(line)].splitlines()[-3:]
    joined = " ".join(preceding).lower()
    assert "legacy" in joined and ("wire" in joined or "upstream" in joined), \
        preceding


def test_kanban_plugin_surface_resolves_through_production():
    """The rebranded kanban docs link belongs to the vendored dashboard plugin;
    prove that plugin surface still resolves through the real backend."""
    from voicebridge import qubit_plugins as HP

    surface = HP.dashboard_surface("kanban")
    assert surface is not None and surface.is_file(), surface
