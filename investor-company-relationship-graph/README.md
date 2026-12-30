# Investor–Company Relationship Graph

Updated from the supplied EV dashboard. The fixed HTML preserves its single graph, four KPIs, header, legend, styling and hover/selection behavior. The browser graph renders with native SVG without an external JavaScript dependency. Both profiles show available firmographics, logos and latest evidenced transaction type/date for each connected entity with graceful fallback. No extra dashboard sections.

`SKILL.md` is the execution entrypoint. `references/` explains retrieval and normalized data. `scripts/derive_investors.py` and `scripts/synthesize_edges.py` reconcile coverage and build evidence-backed links. `scripts/render_graph.py` injects the data into the fixed asset. `scripts/verify.js` validates the rendered HTML. The skill uses the existing akta connector for actual enrichment and investment evidence. A live logo provider or internet access is needed for non-embedded image URLs; initials remain available offline.
