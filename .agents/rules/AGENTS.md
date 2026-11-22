# Impeccable UI/UX Quality & Anti-Slop Directives

Whenever designing, modifying, auditing, or implementing frontend user interfaces (web, dashboards, mobile, landing pages, components):

1. **Activate Impeccable Design Standards:**
   - Eliminate generic "AI slop":
     - NO gratuitous purple-to-blue / cyan-on-dark neon gradients (`ai-color-palette`).
     - NO decorative gradient text on headings/metrics (`gradient-text`).
     - NO reflexively chosen cream/beige backgrounds unless explicitly requested by the brand brief (`cream-palette`).
     - NO repetitive overused fonts (Inter, Roboto, Plus Jakarta Sans, Geist) without distinct brand typographic rationale (`overused-font`).
     - NO nested cards within cards (`nested-cards`) or thick accent border on one side of a card (`side-tab`).
     - NO cookie-cutter 56x56 icon-tile stacks directly above headings (`icon-tile-stack`).
     - NO dark zero-offset halo glows (`dark-glow`).
   - Adhere strictly to WCAG AA contrast (minimum 4.5:1 for body text, 3:1 for large text).
   - Maintain typographic scale hierarchy (minimum 1.25x step between heading levels and body).

2. **Respect the 4 Surface Modes:**
   - **Persuade** (Landing pages, marketing, pricing): Bold, distinctive world, high point of view, intentional typography and imagery.
   - **Operate** (Dashboards, admin, tools, app UI): Restraint, scanability, precise spacing rhythm, keyboard affordances, zero visual clutter.
   - **Read** (Documentation, articles, changelogs): Clear typographic hierarchy, comfortable reading width (60-75ch), distraction-free.
   - **Experience** (Portfolios, showcases, interactive art): Artifact leads, UI recedes into the canvas.

3. **Deterministic Quality Verification (`impeccable detect`):**
   - Run the local detector CLI on UI source files or local dev server URLs:
     ```bash
     impeccable detect <target-directory-or-file>
     ```
   - Resolve any reported blocking errors and design drift.

4. **Available Slash Commands & Vocabulary:**
   - `/impeccable init`: Capture durable product context into `PRODUCT.md`.
   - `/impeccable document`: Extract design tokens into `DESIGN.md`.
   - `/impeccable critique [target]`: Scored UX review with heuristic evaluation.
   - `/impeccable audit [target]`: Technical quality checks (a11y, performance, responsiveness).
   - `/impeccable polish [target]`: Final polish pass before shipping.
   - `/impeccable bolder [target]` / `/impeccable quieter [target]`: Calibrate visual weight.
