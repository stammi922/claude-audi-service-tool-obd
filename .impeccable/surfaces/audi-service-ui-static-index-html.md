---
version: 1
slug: "audi-service-ui-static-index-html"
primary_target: "audi_service/ui/static/index.html"
related_targets: []
---

---
version: 1
slug: "audi-service-ui-static-index-html"
primary_target: "audi_service/ui/static/index.html"
related_targets: []
---

# Status page (audi-service ui)

Scope: the single local page served by `audi-service ui`. Mode: Operate.
Audience and job: the owner in the R8 with the laptop on the seat. At a glance they see whether the adapter, battery and car are ready, and which modules need attention. They run reads, and the two guarded writes, without retyping CLI commands.
Content: real values from the adapter and data/audi_service.sqlite. No invented module data.
Constraints:
- Only one process may hold the serial port. The page holds it only while an action runs, and shows a busy port as a state.
- Writes keep the CLI safeguards: typed confirmation, a voltage floor, read-back, and an audit entry.
- Works offline: fonts are vendored.
Memorable moment: a module whose state changed slides to its new rank and stays lit yellow until the owner acknowledges it.
Open: continuous live polling of measuring groups (not in this build).

## Direction contract

THESIS: the car's state as a live departure board. Every module is a row ranked by what needs attention. A changed value moves and stays lit until it is acknowledged. It refuses the KPI card grid every diagnostics dashboard ships.

OWN-WORLD:
- Colours:
  - panel-grey ground (#E6E8EB) with a white boarding-pass strip;
  - one ink board (#0B0D10) with slate rows (#1C2127) and steel labels (#6B7178);
  - alert yellow (#FFD400) only for "changed, not yet seen" and "needs attention";
  - signal red (#E5484D) only for stored faults and the write lane.
- Type: condensed uppercase tracked labels (Roboto Condensed) and tabular mono data (Roboto Mono).
- Pass segments are split by dashed perforations.

STORY: the owner sees adapter, battery and car in the pass. They see modules ranked: changed and faults first, then modules with a known fault memory, then those whose fault memory was never read (agent decision after the first render: 16 of 20 modules are unread, and ranking them above OK buried the read modules such as 29; not a user answer). They select a row to see its identity and faults, run a read, and acknowledge changes. Writes happen in a separate, fenced lane with a typed confirmation.

FIRST VIEWPORT:
- **Top:** a full-width segmented pass: vehicle, adapter, battery (large numeral plus 24h sparkline), car/gateway, and last check with the primary yellow CHECK NOW button.
- **Left, 2/3:** the ink live board: ID, module, part, coding, faults, last read, status. Below it, a "scan modules" bar.
- **Right, 1/3:** the selected module's pass (identity, fault codes, read actions), with the red-ruled write lane at its foot.
- **Below the fold:** the activity log (recent sessions).

FORM: Gate Board (dealt challenger vernacular-ephemera-boarding-pass-and-gate-board, chosen over the assigned direction); seed:f90028f4576c34d0.
- Signature interaction: rows rerank in place with FLIP motion that keeps their identity; changed cells hold yellow until acknowledged.
- Motion grammar: one 280 ms ease-out slide, and a short flap on a changed value. Under reduced motion, no movement.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
