# WalmAI — Attribution & License Ledger

WalmAI is a commercial-friendly product built by integrating third-party open
source projects. This ledger records every upstream contribution, its license,
and how it is used. **Constitution VI requires this file to stay complete.**

| Upstream | License | Version/Date | Usage in WalmAI |
|---|---|---|---|
| [OpenJarvis](https://github.com/openjarvis) | Apache-2.0 | v0.x (2026-12) | **The brain.** Consumed as a Python path dependency (`src/openjarvis` via uv). WalmAI mounts its `create_app` FastAPI factory and adds its own router. Not modified in-tree. |
| [OpenUltron](https://github.com/openultron) | Apache-2.0 | v0.x (2026-12) | **Interface + voice layer.** The Ultron frontend (React 19/Vite/Tailwind 4) in `frontend/` is the shipped WalmAI interface, rebranded at the seam (NameSetupGate, `lib/walmai.ts`, analytics neutralized). Orb mesh visuals ported from `ultron_desktop.py` into `src/walmai/orb_widget.py`. Apache-2.0 NOTICE obligations: retain license/copyright in redistributed source; see `frontend/LICENSE-upstream` notes. |
| [unslop](https://github.com/heydamir/unslop) (Damir Sokolovsky) | CC BY 4.0 | 2026-12 | Design **methodology** only (tokens, layout discipline) applied to the retired prototype in `app/`. No code copied into shipped editions. |
| [GitHub Spec Kit](https://github.com/github/spec-kit) | MIT | v0.1.x (2026-12) | Process templates in `.specify/templates/` (constitution/spec/plan/tasks). |
| [REA — Reverse Engineer Anything](https://github.com/morluto/rea) | MIT | 7.0.0 (2026-12) | Development tool (reverse engineering of closed targets when a feature must be rebuilt). Not shipped inside WalmAI. |
| voicestudio | **AGPL-3.0** ⚠ | 2026-12 | **Integration decision pending (spec 003).** AGPL is copyleft: bundling its code into a sold product would obligation the whole. Safe pattern = run as a separate process/service behind an HTTP/subprocess boundary, or use its underlying engines directly under their own licenses. Decision recorded in `specs/003-voice-pipeline/`. |
| paperclip-master | MIT | 2025 | Reference only (not integrated). |
| walmcode | MIT | — | Reference only (not integrated). |
| locally-uncensored | **AGPL-3.0** ⚠ | — | Not integrated. If ever used as a model source, models are separate works from code; legal review before bundling. |

## WalmAI's own license
TBD before first sale. Recommended: proprietary EULA for the shipped
editions + Apache-2.0 for the WalmAI-written glue code, OR fully proprietary
with third-party notices bundled (Apache-2.0 requires retaining notices;
AGPL components must stay process-separated). **Do not ship AGPL-linked code.**

## Redistribution obligations checklist (before selling)
- [ ] Bundle Apache-2.0 LICENSE + NOTICE text for OpenJarvis/OpenUltron code in installers and APK assets.
- [ ] Keep upstream copyright headers in ported files (orb widget, frontend seam edits).
- [ ] voicestudio: process-separation boundary documented, or engine replaced by permissively-licensed alternative.
- [ ] Changelog entry per release; semver tags.
- [ ] Android release signing key stored offline; never the debug key.