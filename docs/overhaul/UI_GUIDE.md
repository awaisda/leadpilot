# UI guide — tokens, shell, components

## Visual language

- Neutral zinc surfaces, one indigo accent, 1 px hairlines, 10 px radii, almost no shadow.
- Type: `Inter, "Segoe UI", system-ui` at 14/20 px; tabular numerals for KPIs and tables.
- Urdu content uses `dir="auto"` and the Nastaliq/Naskh stack with 2.05 line-height.
- Light/dark themes share semantic tokens. Explicit choice is stored in
  `localStorage` (`lp-theme`) and applied before first paint by `static/theme-init.js`.
- All assets are self-hosted. No CDN, inline `<style>`, `style=`, inline script or `on*=` handler.

## Tokens (`static/app.css`)

| Token | Purpose |
|---|---|
| `--bg`, `--surface`, `--surface-2` | page, card, subtle fill |
| `--border`, `--border-strong` | hairlines, input borders |
| `--text`, `--muted`, `--faint` | primary, secondary, metadata |
| `--accent`, `--accent-hover`, `--accent-soft` | primary action, hover, selected nav |
| `--hot`, `--warm`, `--cold` | lead labels |
| `--good`, `--bad`, `--admin` | success, danger, admin role |
| `--radius`, `--radius-sm`, `--shadow` | 10 px cards, 7 px controls, hairline shadow |
| `--sidebar`, `--topbar` | shell dimensions |

## Shell

- 240 px fixed sidebar; collapses to a 64 px icon rail below 1100 px and becomes an
  off-canvas drawer below 760 px (hamburger button in the topbar).
- Workspace nav: Dashboard, Leads, Ask AI. Admin nav: Overview, Team, Automation, Settings.
- Topbar: breadcrumb, global search (GET `/leads?q=`), theme toggle; sign out in the footer.
- Content column: max 1180 px, 22 px gutters (14 px on mobile).

## Components

| Class | Use |
|---|---|
| `.card` | surface with hairline border |
| `.grid`, `.grid-2`, `.admin-grid` | responsive card grids |
| `.stat-card`, `.kpi` | metric tiles |
| `.table-wrap` | horizontal scroll wrapper (never scrolls the page) |
| `.badge.hot/.warm/.cold/.review/.wait` | labels and review state |
| `.btn`, `.btn.secondary`, `.btn.sm`, `.danger` | actions |
| `.filters` | server-driven filter bar |
| `.kv` | label/value metadata grid |
| `.timeline` | activities and notes |
| `.chat-wrap`, `.chat-msg` | Ask AI history |
| `.auth-wrap`, `.auth-card` | standalone login/signup |
| `.error-page` | 403/404 shell |

## Adding a page

1. Extend `base.html`; put content in `{% block body %}`.
2. Use existing tokens/components. Do not add `style=` or inline scripts.
3. Add a nav link only if the page is a top-level destination.
4. Verify at 1440 / 1024 / 768 / 500 px in light and dark.
5. Add the route to `tests/test_ui_csp.py::PAGES`.

## Screenshots

`docs/overhaul/screens/after/` contains local headless-Chrome captures rendered
from the real Flask templates with the seeded DB: 1440 px dark/light, 1024, 768
and 500 px light. `before/` is empty because no baseline browser existed.

## Known gaps

- No `<dialog>` drawers/modals, charts, skeleton rows or toasts yet.
- Leads are still a table, not the planned drawer + saved views.
- No Pipeline, Model or Chat-audit page.
- No self-hosted Inter/Nastaliq WOFF2 files; system fallbacks are used.
