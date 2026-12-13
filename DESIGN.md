---
name: audi-service
description: Local status page for the R8 diagnostics tool, built as a live gate board.
colors:
  ink-board: "#0B0D10"
  slate-row: "#1C2127"
  slate-selected: "#262C34"
  steel: "#6B7178"
  steel-light: "#9AA0A7"
  graphite-text: "#4A5057"
  label-grey: "#5E646B"
  board-text: "#F1F2F3"
  panel-grey: "#E6E8EB"
  panel-rule: "#D5D8DC"
  perforation: "#B7BCC2"
  pass-white: "#FFFFFF"
  alert-yellow: "#FFD400"
  alert-yellow-hover: "#FFE14D"
  changed-row: "#2A2600"
  signal-red: "#E5484D"
  signal-red-deep: "#B4232A"
  signal-red-press: "#9A1B22"
  lane-wash: "#FFF7F7"
  lane-rule: "#F1CFD1"
  lane-text: "#5A2A2C"
  ok-green-on-ink: "#CFE8C0"
  ok-green-on-white: "#2F5E22"
typography:
  display-id:
    fontFamily: "Roboto Mono, ui-monospace, monospace"
    fontSize: "56px"
    fontWeight: 700
    lineHeight: 1
    letterSpacing: "-0.02em"
  numeral:
    fontFamily: "Roboto Mono, ui-monospace, monospace"
    fontSize: "34px"
    fontWeight: 700
    lineHeight: 1.05
    letterSpacing: "-0.01em"
  data:
    fontFamily: "Roboto Mono, ui-monospace, monospace"
    fontSize: "24px"
    fontWeight: 700
    lineHeight: 1.2
  headline:
    fontFamily: "Roboto Condensed, Arial Narrow, sans-serif"
    fontSize: "20px"
    fontWeight: 700
    letterSpacing: "0.18em"
  title:
    fontFamily: "Roboto Condensed, Arial Narrow, sans-serif"
    fontSize: "17px"
    fontWeight: 600
    letterSpacing: "0.06em"
  body:
    fontFamily: "Roboto Condensed, Arial Narrow, sans-serif"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: 1.45
  data-row:
    fontFamily: "Roboto Mono, ui-monospace, monospace"
    fontSize: "15px"
    fontWeight: 500
  label:
    fontFamily: "Roboto Condensed, Arial Narrow, sans-serif"
    fontSize: "12px"
    fontWeight: 600
    letterSpacing: "0.16em"
rounded:
  none: "0px"
  notch: "50%"
spacing:
  xs: "8px"
  sm: "12px"
  md: "16px"
  lg: "24px"
  xl: "32px"
  row: "52px"
components:
  button-primary:
    backgroundColor: "{colors.alert-yellow}"
    textColor: "{colors.ink-board}"
    typography: "{typography.label}"
    rounded: "{rounded.none}"
    padding: "0 18px"
    height: "44px"
  button-primary-hover:
    backgroundColor: "{colors.alert-yellow-hover}"
  button-ghost:
    backgroundColor: "transparent"
    rounded: "{rounded.none}"
    padding: "0 18px"
    height: "44px"
  button-warn:
    backgroundColor: "transparent"
    textColor: "{colors.signal-red-deep}"
    rounded: "{rounded.none}"
    padding: "0 18px"
    height: "44px"
  button-danger:
    backgroundColor: "{colors.signal-red-deep}"
    textColor: "{colors.pass-white}"
    rounded: "{rounded.none}"
    padding: "0 18px"
    height: "44px"
  button-danger-hover:
    backgroundColor: "{colors.signal-red-press}"
  button-disabled:
    backgroundColor: "{colors.panel-rule}"
    textColor: "{colors.graphite-text}"
    rounded: "{rounded.none}"
  input-confirm:
    backgroundColor: "{colors.pass-white}"
    typography: "{typography.data-row}"
    rounded: "{rounded.none}"
    padding: "0 10px"
    height: "44px"
  board-row:
    backgroundColor: "{colors.ink-board}"
    textColor: "{colors.board-text}"
    height: "{spacing.row}"
    padding: "6px 10px"
  board-row-hover:
    backgroundColor: "{colors.slate-row}"
  board-row-selected:
    backgroundColor: "{colors.slate-selected}"
  board-row-changed:
    backgroundColor: "{colors.changed-row}"
    textColor: "{colors.alert-yellow}"
  flap-tile:
    backgroundColor: "{colors.slate-row}"
    textColor: "{colors.board-text}"
    typography: "{typography.data}"
    width: "26px"
    height: "34px"
  blocked-banner:
    backgroundColor: "{colors.alert-yellow}"
    textColor: "{colors.ink-board}"
    padding: "10px 20px"
  write-lane:
    backgroundColor: "{colors.lane-wash}"
    textColor: "{colors.lane-text}"
    padding: "16px 16px 6px"
---

# Design System: audi-service

## Overview

**Creative North Star: "The Gate Board"**

The car's state reads like an airport departure board beside a boarding pass. Panel-grey ground carries two materials: a white boarding pass, cut into segments by dashed perforations with punched notches, and a black ink board whose rows are the car's modules, ranked by what needs attention. Everything is square-cornered, uppercase-labelled and tabular. Density is high but legible from a laptop on the passenger seat.

Colour is signal, not decoration. The ground is neutral grey, white and ink. Alert yellow appears only where something changed or needs the owner's attention. Signal red appears only where a fault is stored, something failed, or a write could change the car. When neither is on screen, the page is calm, and that calm means the car is fine.

Motion carries identity: a module that changes state slides to its new rank in one 280 ms ease-out move, its ID tiles flap once, and it stays lit yellow until acknowledged. With reduced motion, nothing moves; the yellow still holds.

**Key Characteristics:**
- Boarding pass segments split by 2px dashed perforations with half-circle notches.
- Ink departure board with split-flap ID tiles and ranked rows.
- Condensed uppercase tracked labels; mono only for data.
- Yellow means "look here"; red means "fault, failure, or write".
- Zero radius everywhere except the perforation notches.

## Colors

A neutral grey/white/ink ground with two scarce signal colours that each mean one thing.

### Primary
- **Alert Yellow** (alert-yellow): changed-not-yet-seen rows, needs-attention values in the pass, the blocked-reason banner, the one primary action (CHECK NOW), the focus ring and text selection. The changed row sits on **Changed Row Umber** (changed-row) with yellow name, flap digits and status.

### Secondary
- **Signal Red** (signal-red, signal-red-deep): stored faults (FAULTS status chip, fault code text), the fenced write lane (3px border, danger and warn buttons, confirm input border and caret), and failed outcomes (job error chip, failed history result, error toast, "page server stopped" chip). The lane carries its own tints: **Lane Wash**, **Lane Rule**, **Lane Text**.

### Neutral
- **Ink Board** (ink-board): the live board ground and all body text on light surfaces.
- **Slate Row / Slate Selected** (slate-row, slate-selected): hover row, flap tile ground, adapter console; selected row.
- **Steel** (steel): stale "last known" values, disabled-button dashed border, inset ring on the selected row.
- **Steel Light** (steel-light): column heads, unread and secondary text on ink.
- **Graphite Text / Label Grey** (graphite-text, label-grey): sub-text and field labels on white.
- **Panel Grey / Panel Rule** (panel-grey, panel-rule): page ground; internal pass perforations, list dividers, disabled fill.
- **Perforation** (perforation): the dashed cut between top-pass segments.
- **Pass White** (pass-white): boarding pass, module pass, history table.
- **OK Green** (ok-green-on-ink, ok-green-on-white): the OK status word and "no faults" line. Text only, never a fill.

### Named Rules
**The Yellow Means Look Rule.** Alert yellow marks only "changed, not yet acknowledged", "needs attention" (low voltage, adapter busy or missing, failed car read, a module with faults) and the reason an action is blocked. Plus the single primary button and focus. It never decorates.

**The Red Means Risk Rule.** Signal red marks only stored faults, the write lane, and things that failed. It never marks "changed" or "attention"; those are yellow.

**The Last Known Rule.** A value the page could not refresh stays visible, set in steel, with its label suffixed "· last known". Never blank it, never colour it as a fault.

## Typography

**Display Font:** Roboto Condensed (with Arial Narrow, sans-serif), vendored variable woff2.
**Data Font:** Roboto Mono (with ui-monospace), vendored variable woff2.

**Character:** Condensed uppercase with wide tracking is the board's signage; tabular mono is what the board displays. Body numerals are tabular throughout.

### Hierarchy
- **Display ID** (700, 56px, 1): the selected module's address in its pass.
- **Numeral** (700, 34px, 1.05): battery voltage.
- **Data** (700, 24px mono): pass values; vehicle, adapter and car words switch to condensed uppercase at 22-24px because they are words, not data.
- **Headline** (700, 20px, 0.18em, uppercase): board title; section heads 13-18px at 0.08-0.16em.
- **Title** (600, 17px, 0.06em, uppercase): module names in rows.
- **Body** (400, 16px, 1.45): prose, notes, banners (600, 15px).
- **Data row** (500, 15px mono): part numbers, coding, fault codes, history cells (14px), log (13px).
- **Label** (600, 12px, 0.14-0.16em, uppercase): segment labels, column heads, field terms.

### Named Rules
**The Mono Is Data Rule.** Roboto Mono sets only data: values, codes, part numbers, coding, timestamps, commands, logs. Any sentence, empty state or explanation inside a mono slot switches to Roboto Condensed.

## Layout

Top line (brand, vehicle, page-live chip, clock) over a full-width pass of five segments (1.25fr 1.25fr 1fr 1.25fr auto), then a 2:1 grid (board, min 340px side column) with 24px gap and 32px gutters, history spanning full width below. Board rows are a fixed 7-column grid at 52px minimum height. The board is a size container: below 780px it drops Part; below 640px it keeps ID, Module, Status only. At 1180px the pass becomes 2 columns with the action segment full width and the grid stacks to one column; at 760px the pass becomes 1 column and gutters drop to 16px. Spacing steps: 8, 12, 16, 24, 32.

## Elevation & Depth

Mostly flat, with one physical cue: paper sits on the panel. Board, console and history are flat.

### Shadow Vocabulary
- **Pass lift** (`box-shadow: 0 1px 2px rgb(11 13 16 / .08), 0 8px 24px -12px rgb(11 13 16 / .25)`): the top pass and the module pass only.
- **Toast** (`box-shadow: 0 10px 30px -10px rgb(0 0 0 / .5)`): the transient toast.
- **Selected row** (`box-shadow: inset 0 0 0 2px #6B7178`): an inset ring, not a lift.

## Shapes

Square corners everywhere (0 radius). Borders are structural: 2px solid buttons, 2px dashed perforations, 1px row rules, a 3px solid red fence around the write lane. The only curve is the punched notch: 14px half-circles in panel grey at the top and bottom of each pass perforation. Flap tiles carry a 1px ink hinge line across their middle.

## Components

### Buttons
Square, 44px minimum height, 0 18px padding, 2px border in currentColor, condensed 700 15px uppercase at 0.12em, 1px press-down.
- **Primary:** alert yellow fill, ink text; hover lighter yellow. One per screen (CHECK NOW).
- **Ghost:** transparent, border in text colour; hover is 10% white on the board, panel grey on the pass.
- **Warn:** deep red outline and text (dry run), lane only.
- **Danger:** deep red fill, white text, lane only, disabled until the typed word matches.
- **Disabled:** solid panel-rule fill, 2px dashed steel border, graphite text (slate fill and light steel text on the board). Never faded opacity.
- **Busy:** label hidden, "running" blinks in its place.

### Chips
Status chips are mono 700 14px uppercase: OK in green text, UNREAD in steel, FAULTS on red fill, CHANGED on yellow fill, followed by an outlined yellow ACK button. Condensed 12px outlined chips mark page-live and job state (running yellow and blinking, ok green, error red fill).

### Inputs / Fields
2px ink border, white fill, mono 500 16px, 44px tall, square; in the lane the border turns deep red and the caret is red. Focus is the global 3px yellow outline at 2px offset.

### Blocked Banner
A full-width alert-yellow strip with ink text stating why actions are blocked (adapter missing, port held, job running), shown once in the module pass, above its Read now button.

### Split-flap ID
Each hex digit of a module address is its own 26x34px slate tile with a 1px ink hinge line, mono 700 22px. Digits turn yellow when the row changed or holds faults. On a state change the tiles flap once (rotateX, 320ms).

### Live Board Row
Ink row, slate on hover, slate-selected with inset steel ring when selected. A changed row gets the umber ground and yellow text until acknowledged. Rows rerank with FLIP: each row slides from its old position over 280ms on cubic-bezier(.16,1,.3,1). Under reduced motion the reorder is instant and all animation is off.

### Module Pass
Answers first, raw data last, in this order: the module's plain-language name (its self-reported German name in the sub-line), one sentence on what it is for, a module-specific summary when the project understands the module (module 29: "N of 4 sensors learned", the four stored sensor IDs, the last pressure heard as a 40px mono figure, and the targets decoded from its coding), fault codes with descriptions and the owner's own last clears/recodes, then one primary **Read now** button that reads exactly what the pass shows. Engine 01 gets an Oil level summary instead: the latest group 009 field 1 value as a 40px mono figure with its coolant temperature, a short readings table, and a plain caveat that it is most likely the oil level and not yet checked against the dipstick. Closed disclosures follow: Repair actions (the write lane), What we found out (findings whose topic belongs to this module) and Technical details (part, software, coding, CAN address, raw measuring groups, read-by-number). Plain names and purposes come from a fixed map of modules this project has worked with; unknown modules say so instead of guessing.

### Findings
Below Recent sessions, every finding grouped by topic on white panels. Each is a `<details>` row: a condensed uppercase status word (Confirmed in green, Likely in steel, Open question on alert yellow) and the title; opening it shows the recorded evidence on a panel-grey block, max 75ch.

### Setup (first run)
Shown in place of the board until `.env` records a finished setup (or the visitor skips it); "Run setup again" under the Vehicle segment brings it back. One ink panel in two halves: left, the heading, what setup does (read-only, about ten minutes), a "Before you start" checklist that updates live from the port state, Start setup (primary yellow) and Skip for now (ghost); right, on a slightly lighter ink, the six steps setup runs. Each step has a 26px square mark: dashed steel while pending, yellow pulse while running, white with an ink check when done, yellow with an ink bar on a warning, red with a white cross on failure. Found values (port, voltage, masked VIN, module ids) are mono. Under the Modules step a yellow progress rule and split-flap chips fill in as modules answer; chips of recognised modules (engine, tyres, gateway, instruments) are named in yellow. A yellow rule above the result line closes the run with "Open the status page".

### Write Lane
The only fenced zone: a `<details>` closed by default, 3px deep red border around a pale red wash, lock icon summary "Repair actions". Each write states its effect in one sentence before its button (what it resets, what to do afterwards). Module 29 adds the four-step wheel-change procedure. Re-send coding always runs a dry run first, then reveals the typed confirmation; Clear fault codes shows "nothing to clear" and no form when none are stored.

## Do's and Don'ts

### Do:
- **Do** keep yellow for changed, needs-attention and blocked reasons, plus the single primary action and focus.
- **Do** keep red for stored faults, the write lane and failed outcomes.
- **Do** lead every module pass with what the module is and what its numbers mean; keep raw groups and addresses behind Technical details.
- **Do** set stale values in steel with "· last known" on the label.
- **Do** set data in Roboto Mono and every word or sentence in Roboto Condensed.
- **Do** split pass segments with 2px dashed perforations and notches.
- **Do** render disabled buttons as solid panel fill with a dashed steel border.
- **Do** move reranked rows with one 280ms ease-out slide and turn all motion off under reduced motion.

### Don't:
- **Don't** use KPI card grids; module state lives in ranked board rows.
- **Don't** round corners.
- **Don't** fade disabled controls with opacity.
- **Don't** use yellow or red as decoration, section colour or brand colour.
- **Don't** put a write control outside the fenced lane.
- **Don't** blank a value the page could not refresh.
