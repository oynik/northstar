# UI, provenance, and language-layer rules

These rules govern `web/`, `api/`, and user-facing copy.

1. **One screen, low friction**: Input box, editable assumption chips, one recommended plan, side panel (what you give up, what could prove it wrong, price of caution), why-not controls, pushback chat with visible before/after diff, click-to-inspect source receipts, approve button, and downloadable approval record.
2. **Provenance badges**: Every numeric figure displayed to the user is clickable and badged as one of `MODEL`, `DATA`, `MANAGER`, or `SIMULATED`.
3. **Simulated disclosure**: All model-generated prices are labelled `SIMULATED`. Manager-entered quote overrides are labelled `MANAGER`.
4. **Number firewall**: The LLM emits `{{f1}}`-style placeholders only; backend code fills values from the ledger. Reject responses containing stray digits, number words (e.g. "double", "half", "twice"), or unknown ledger IDs, and fall back to deterministic templates.
5. **Plain language for uncertainty**: Express conformal intervals plainly (for example "8 times in 10"), never add up P10s across posts, and note in fast-forward views: "These are organic uploads, not sponsored posts."
6. **Non-accusatory flags**: Auditor flags always say "worth checking" with the reason — never "fake", "fraud", or "bot".
7. **Required UI states**: Loading, empty, error, infeasible (explain which rule conflicts), slow-server notice (for Render cold start), mobile layout, keyboard navigation, and accessible contrast.
8. **Browser persistence**: Store approval records in the browser with JSON download so free-host restarts never lose them.
9. **Footer disclosures**: Always display the YouNiverse CC BY 4.0 citation, "data ends 2019", and "prices simulated".
10. **Offline fallback**: The entire flow from goal to approval must work cleanly with `DEMO_OFFLINE=1` and the LLM disabled.
