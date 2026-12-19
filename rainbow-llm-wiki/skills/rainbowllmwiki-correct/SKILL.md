---
name: rainbowllmwiki-correct
version: 3.0.0
description: Protocol for immediately applying direct user fact corrections, overriding epistemic inferences, and propagating changes across linked wiki pages
author: Rainbowbreeze
metadata:
  hermes:
    category: rainbowskills
    tags: [wiki, llm-wiki, correction, epistemic, truth]
required_environment_variables:
  - name: RAINBOW_WIKI_PATH
    prompt: Where are the wiki files stored?
    help: Full path to the dedicated wiki directory (e.g. /path/to/brain/wiki)
    required_for: full functionality
---

# User Fact Correction Protocol

Direct user corrections take absolute primacy over any previous inference, self-described bio, or second-hand source. Execute this exact protocol whenever the user corrects a fact or assessment.

---

## 1. Step-by-Step Correction Procedure

1. **Locate Target Entity**:
   - Resolve the canonical entity page using the query CLI:
     ```bash
     python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py --lookup "<entity-name>" --json
     ```
2. **Update Compiled Truth Immediately (Above `---`)**:
   - Replace the inaccurate or outdated statement in YAML frontmatter (if applicable) and in the body above `---` (Executive Summary, `## State`, domain sections, `## Open Threads`).
   - Update `updated_at` to today's ISO date (`YYYY-MM-DD`).
   - For subjective or contextual assertions, immediately override the epistemic citation and set confidence to `high`:
     `— observed: [User Correction, YYYY-MM-DD], confidence: high`
3. **Prepend Immutable Timeline Entry (Below `---`)**:
   - Never delete or edit past Timeline entries.
   - **Prepend** a new entry at the **top** of `## Timeline` documenting what changed:
     `- **YYYY-MM-DD** | [User Correction] — Corrected <field/fact> from "<old>" to "<new>".`
4. **Propagate Across Connected Pages**:
   - Discover directly linked entities that may repeat the outdated fact:
     ```bash
     python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py --neighbors "<dir>/<slug>" --json
     ```
   - Inspect inbound and outbound neighbor pages; if any quote the superseded fact (e.g., an outdated role, company, or school leadership contact), update their Compiled Truth and prepend a matching `[User Correction]` entry to their `## Timeline` as well.
5. **Rebuild Indexes, Validate & Log**:
   ```bash
   python3 ${RAINBOW_WIKI_PATH}/.scripts/index.py
   python3 ${RAINBOW_WIKI_PATH}/.scripts/graph.py
   python3 ${RAINBOW_WIKI_PATH}/.scripts/lint.py
   ```
   - Append a `CORRECT` entry to `${RAINBOW_WIKI_PATH}/log.md`:
     `- **YYYY-MM-DD** | \`CORRECT\` | \`<dir>/<slug>.md\` — Applied user correction: <brief description>.`
