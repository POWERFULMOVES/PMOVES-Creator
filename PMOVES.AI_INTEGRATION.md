# PMOVES.AI Integration Dossier

_Last updated: 2026-04-04_

## Module
- Name: PMOVES-Creator
- Path: PMOVES-Creator

## Purpose in PMOVES.AI
- ComfyUI-based creative render pipeline for image/video generation and render callback handling.

## PMOVES Overlay Surface
- pmoves-integrations/ overlay path (if used): _TBD_
- Compose/profile wiring: _TBD_
- Env/secret inputs: _TBD_
- Auth/JWT requirements: _TBD_

## Contracts and Topics
- NATS subjects (if any): _TBD_
- Supabase schema/tables touched (if any): _TBD_
- MCP endpoints/skills (if any): _TBD_

## Boot Order and Health
- Bring-up dependency order: _TBD_
- Health endpoints: _TBD_
- Smoke targets: _TBD_

## Hardening Notes
- Image pinning / provenance: _TBD_
- Secrets source (*_FILE / vault / GH env): _TBD_
- Network/security policy constraints: _TBD_

## Source Documentation
- Upstream docs entrypoint: README.md
- PMOVES docs index reference: pmoves/docs/SUBMODULE_DOCS_DOSSIER.md

## Owner / Audit
- Owning lane: _TBD_
- Last integration audit run: 2026-04-04


## CHIT sonic geometry → CONCH / Creator render request (v1)

The PMOVES overlay `pmoves_common.sonic_geometry.prepare_sonic_render` is
a pure server-side adapter, not a ComfyUI core node or remote client. The
CONCH/Creator orchestrator can use an explicitly selected audio point to
supply measured timing, key and bounded cymatic geometry to its render
workflow, alongside (not replacing) existing CONCH text grounding.

```python
from pmoves_common.sonic_geometry import prepare_sonic_render

# These are trusted orchestration inputs, NOT client-supplied authorization.
metadata = prepare_sonic_render(
    original_geometry_event,
    locator={"super_node_id": sn_id, "constellation_id": constellation_id,
             "point_id": audio_point_id},
    context_id=authorized_conch_context_id,
    derivative_modality="video",
    verify_and_authorize=server_chit_and_request_gate,
)
# Pass metadata as render-request context using the existing orchestration
# seam. The result is not an event, a signature or a render submission.
```

The server gate must check the original CGP signature/kid policy with
PMOVES.AI's CHIT verifier and authorize the requesting principal for the
specific source, context, and requested derivative. Never use a truthy
verification-result object or a client-supplied callback. Use normal
request size limits before parsing. Catalogs and unsigned geometry are
only suitable for local previews; they cannot enter this adapter.

The validated projection's canonical SHA-256 must match the producer's
v1 digest. The source locator is used in full (not only a point ID):
no paths, producer signatures, embeddings or arbitrary metadata are
copied into derivative context. The normal media completion callback
must construct and sign the derivative's own CGP, with separate
authorization for publication. This module does not connect to NATS,
start a workflow, or emit artifacts. Live parent callback wiring and
cross-repository pinning require a follow-up after review.

Test: `python -m unittest discover -s tests-unit/pmoves_common -p '*_test.py'`.
The synthetic fixture matches the Hyperdimensions consumer byte-for-byte and
was generated with the PMOVES.AI producer in parent draft PR #3699.

The focused draft-PR contract check uses a GitHub-hosted Linux runner with
read-only permissions, no secrets, and no GPU or media downloads.
