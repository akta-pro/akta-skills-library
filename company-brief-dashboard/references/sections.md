# Fixed Transocean-style dashboard

Use the original cream background, dark left navigation, section order, serif headings, KPI strip, cards, tables, Chart.js and bounded news feeds. Do not regenerate CSS/HTML for individual companies. The builder and renderer are the only normal output path.

- Company: Overview; Financial research (if sourced); Products; Technology stack; Partnerships; Funding & valuation/M&A; Founders & leadership; Why customers buy; Strategic signals; Company assessment; Trust & recognition; Additional company details (only otherwise-unmapped fields).
- Operations: Headcount; Traffic; Employee reviews; Product reviews; Hiring.
- Signals: Company news; Industry news; LinkedIn; Research insights (only supported).
- Methodology: Three equal-height 240px cards with fixed headings and independently scrolling content, showing actual scope, retrieval and selection, and coverage/access limits. Always last. Actual plan-restricted data is identified here, not shown as empty content elsewhere. No coverage table.

Each content section, chart, table column, KPI, card and corresponding sidebar entry is conditional on data. Keep missing values blank or omit them; zero is valid only if returned or computed from a valid denominator. No fabricated generic or sector-specific content. Keep social and company news separate; display every retained record through scrolling or filters. Preserve official source links and distinguish provider estimates from reported values.

All chart-bearing cards use a consistent 270px height. Chart canvases fill the remaining card space; retain labels, legends and sources.
