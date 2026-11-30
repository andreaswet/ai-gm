# D-009 · Versioned prompt files

**Date:** 2026-11-30

**Decision:** Each `prompts/<name>.v<version>.md` file contains system instructions followed by the user message, separated by a standalone `---` line. The loader selects an explicit revision, and callers pass text into the user message through `string.Template` slots. The same Markdown files are packaged under `aigm.llm` for installed copies. The loader and turn pipeline share `aigm.llm.PromptTemplate`.

**Why:** The pipeline can pin a prompt revision and send campaign content in a user message while package installs use the same templates as the source checkout.
**Status:** proposed
