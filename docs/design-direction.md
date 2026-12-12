# Transmute art direction: "Cloud edge"

This is the binding spec for both the web app and the desktop app. Product facts are in `../PRODUCT.md`.

## Thesis
Water changes form, from vapour to cloud to rain, without ever being lost. So do your files, and they never leave your sky. The world is **the bright edge of a cloud on a clear day**:
- calm, airy and white
- the only colour is an **iridescent fringe at edges** (mint, rose and violet), where something is *changing*

Colour means "transformation is happening here". Everything else stays achromatic slate on cloud-white.

## Must NOT feel
- corporate or SaaS-template
- busy
- dark, techy or neon
- childish

## Bans
- no eyebrow/kicker labels above headings
- no 01/02/03 section numbers
- no gradient text
- no glass or blur as decoration
- no rows of identical icon+heading+text cards as page structure
- no emoji or unicode used as icons
- no hard offset shadows
- no coloured thick left borders

## Palette (each colour has one job)
| Token | Hex | Job |
|---|---|---|
| `--sky` | `#F3F7FB` | page ground (top of a gentle vertical fade to `#FFFFFF`) |
| `--cloud` | `#FFFFFF` | surfaces, the converter "cloud" |
| `--haze` | `#E7EEF5` | hairlines, quiet fills, track of progress bars, chip backgrounds |
| `--ink` | `#1E2A38` | text (13.5:1 on sky) |
| `--ink-2` | `#526173` | secondary text (≥5.8:1 on sky and cloud) |
| `--act` | `#5B47E0` | the ONE action colour: primary buttons, links, active selection (6.1:1 on white; white text on it 6.1:1) |
| `--act-soft` | `#EEEBFD` | selected-chip fill; text on it uses `--act` (5.2:1) |
| `--mint` | `#6FD9BC` | fringe hue 1 (decorative only, never text) |
| `--rose` | `#F29BBB` | fringe hue 2 (decorative only) |
| `--violet` | `#7B6CF0` | fringe hue 3 (decorative only) |
| `--ok` / `--ok-soft` | `#0B7458` / `#E6F7F1` | done state (text on soft passes AA) |
| `--bad` / `--bad-soft` | `#BE2F64` / `#FCEAF1` | failed/error state |
| `--warn` | `#9A5B00` | "desktop app needed" / too big |

**The fringe** is `conic-gradient(from var(--a), var(--mint), var(--rose), var(--violet), var(--mint))`, used only as:
- a 1–2px rim (mask or padding-box/border-box trick) on the drop zone and the active format chip
- the fill of progress bars
- the 2px rule under the active nav item

Never use it as a background fill of large areas, and never on text.

Category colours from the catalog are **retired** in the UI. Categories are told apart by label and drawn icon, not hue; there is one colour story.

## Type
- **Instrument Sans** (OFL), self-hosted.
  - Web: `@fontsource-variable/instrument-sans` (installed; `wght` axis 400–700; it has a `wdth` axis too).
  - Desktop: static TTFs.
- **Display:** weight 500, tracking -0.03em, `text-wrap: balance`. Body 400. Labels and buttons 600. No mono except real code blocks.
- **Scale (px):** 13 · 15 · 17 (body) · 20 · 24 · 32 · 48 · 64 (hero on desktop; 40 on phones). Line heights snap to the 8-pt grid (body 17/24, 24/32, 32/40, 48/56, 64/72).
- Measure 60–72ch. Numbers use `font-variant-numeric: tabular-nums` (sizes, %, ETA).

## Space, radius, depth (rule of 8)
- **Spacing tokens:** 4 · 8 · 16 · 24 · 32 · 48 · 64 · 96 · 128. Every margin, padding and gap uses them. Section rhythm: 96 desktop / 64 phone. More space above a heading than below it.
- **Radius:** 8 (chips, inputs), 16 (buttons, rows), 24 (cards), 32 (the main converter cloud). Pills are 999px only for chips and badges.
- **Depth:** one soft cloud shadow, `0 1px 2px rgba(30,42,56,.04), 0 12px 32px -8px rgba(30,42,56,.10)`. Surfaces are separated by shadow and space, not borders. Hairlines are `--haze` 1px where a divider is needed.
- **Tap targets:** ≥ 48px (8×6). Focus ring: 2px `--act` with a 3px offset on every interactive element.
- **Layout:** 12-column, 1200px max, 24px gutters; phone 16px side padding.

## Signature moment (the one authored motion)
**The fringe wakes up when something changes.**
- **At rest:** the drop zone shows a faint, slowly rotating fringe rim (one turn per 24s, `@property --a` animated angle).
- **Dragging files over it:** the rim brightens to full and speeds to 4s per turn; the cloud lifts 4px with a deeper shadow.
- **While converting:** each row's progress bar fills with the fringe, and the overall bar's fringe slides along its length.
- **On done:** a single soft shimmer passes across the finished row once (600ms), then the colour settles to a ✓ mark drawn as an SVG icon.

## Background motion (quiet, behind everything)
- 3–4 large soft cloud shapes, drawn as SVG paths with an feGaussianBlur baked in or pre-rendered, in `--cloud` on the `--sky` ground. A tiny hint of fringe colour sits at one edge of one cloud (opacity ≤ .25).
- They drift horizontally at 120–240s per cycle, on `transform` only, `will-change: transform`, positioned fixed behind content at `z-index: -1`.
- This is the hero area only on the web (it fades out by the second section). The desktop app has no background motion: a static cloud wash in the empty state only.
- `prefers-reduced-motion: reduce` → everything static (no rotation, no drift, no shimmer). The fringe stays as a static rim.
- Easing is `cubic-bezier(.16,1,.3,1)` (expo-out) for UI transitions at 160–240ms. Nothing bounces.

## Icons
One drawn set: 24px grid, 1.75 stroke, round caps and joins, `currentColor`. Covers upload/cloud-arrow, folder, video, audio, image, pdf, doc, check, minus, alert, download, lock, close and arrow. Inline SVG on the web; SVG files plus `Gtk.Image` on desktop.

## States (marks, not only hues)
| State | Mark | Colour |
|---|---|---|
| Ready | hollow circle | `--ink-2` |
| Converting | fringe progress | |
| Done | check | `--ok` |
| Skipped | minus | `--ink-2` |
| Failed | alert | `--bad` |
| Can't convert / desktop needed | slashed circle | `--warn` text |

Each state also carries a text label.

## Surface notes
**Web home (Persuade):**
- The first viewport IS the working converter: H1 plus one line, then the converter cloud, all above the fold on a 1280×800 screen.
- **H1:** "Change any file into the one you need." The privacy line sits under the drop zone with a lock icon.
- **Below the fold:**
  - "What it converts": one wide, asymmetrical band listing the categories as large text links with their formats in `--ink-2`. Not a card grid.
  - Popular conversions: a flowing inline list of links, separated by thin dots.
  - The privacy story as one strong typographic statement with a small diagram (file → your device → new file, with the cloud boundary).
  - Desktop app teaser with the real screenshot.
  - FAQ.
- Pair, hub and article pages reuse the same tokens with quieter compositions (Read/Operate).

**Desktop (Operate):**
- Same palette, type, radii, icons and marks.
- The header is plain cloud-white with the wordmark.
- The format picker is a tidy row of chips; the active one has a `--act-soft` fill, `--act` text and the fringe rim. Categories use a segmented control with a haze track and a white active segment.
- The empty state is a big drop cloud with a static fringe rim and a cloud-arrow icon. **No people illustrations** (Notionists are retired).
- The bottom bar has a fringe progress bar. The primary button is `--act`.

## Brand mark
A rounded-square "cloud tile", 24px with 8px radius, in `--ink`. Inside it, a small white droplet/cloud glyph whose lower-right edge carries a 2px fringe arc. Wordmark "Transmute" in Instrument Sans 600, tracking -0.01em. Used for the favicon, PWA icons, OG image and desktop app icon.
