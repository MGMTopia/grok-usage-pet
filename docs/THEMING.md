# Theme manifests

Every skin keeps animation metadata and UI presentation in the same
`skins/<id>/pet.json` manifest. The optional `theme` object is resolved over a
built-in preset, so older third-party skins remain compatible.

```json
{
  "theme": {
    "preset": "tech",
    "bubbleStyle": "rounded",
    "barStyle": "rounded",
    "tipStyle": "rounded",
    "decoration": "circuit",
    "bubbleDecoration": "pcb",
    "accent": "#45DFF2",
    "bubbleFill": "#10243A"
  }
}
```

Built-in presets are `tech`, `soft`, and the compatibility-only `classic`.
Supported shape values are `rounded`/`classic` for `bubbleStyle`,
`rounded`/`square` for bars and tips, and `none`/`bow`/`circuit` for decoration.
`bubbleDecoration` controls the small emblem above the quota, clock, and usage panels.
It accepts `none`, `bow`, `circuit`, `paw`, `beret`, `pcb`, `crt`, or `bamboo`. When omitted or
invalid, it follows `decoration` for backward compatibility. The main
`decoration` token still controls menu marks; changing the
quota emblem does not alter those surfaces.

`clockStyle` selects the alarm clock drawn in the clock panel: `plain`,
`circuit`, `bow`, `crt`, `paw`, or `bamboo`. When omitted or invalid, `circuit` and
`bow` decorations keep their matching clocks and every other skin uses
`plain`. Every shipped skin sets its own clock; `plain` is the fallback for
third-party skins.

Pick interface colors from the character's own sprite rather than generic
greys: the background from a large light area of the character (or a dark one
for a dark character), text from its darkest outline or hair colour, muted text
from a middle shade of the same hue, and `accent` from its signature saturated
colour. Use white text only on a dark background. See the
[UI design language](design/UI-LANGUAGE.zh-CN.md#311-从角色取色) for the full rule.
Colors must use `#RRGGBB`; invalid presets, colors, or enum values safely fall
back to the soft preset. `radius` is clamped to 0–28.

Available color tokens include `bubbleFill`, `bubbleOutline`, `bubbleShadow`,
`label`, `labelHot`, `barTrack`, `barOk`, `barMid`, `barLow`, `barLayerLight`,
`barLayerDark`, `percentage`, `tipFill`, `tipOutline`, `tipTitle`, `tipText`,
`spinner`, `accent`, `accentFill`, `inner`, `muted`, and the
`settingsBackground`/`settingsForeground`/`settingsMuted` family.

Set `accentFill` to choose a separate background for selected controls and primary buttons. `accent` remains the color for focus outlines and other highlights.

Themes change colors, radius, bar/tip shape, and the decorative mark. Every
quota row shows the same content (name, period, remaining, reset on hover).
Single bars use `barOk` / `barMid` / `barLow` for remaining `>= 50` / `>= 20` /
`< 20`. The Codex and Claude 5-hour layers use that exact fill. The week layer uses the
same remaining bands, then darkens slightly. They do not affect quota fetching
or credential access.

## Pack-ready skins

`pack-windows.ps1` copies the whole `skins/` tree into the zip. Only finished
themes belong there:

- `crt-crab` — default CRT Crab
- `original` — Classic Pip
- `megumi-kato` — optional fan theme
- `chujiu` — 布偶猫初九
- `lizhu` — 栗竹 / Lizhu

All five skins keep the standard 8×11 atlas in `spritesheet.webp`.
The optional `motions.webp` uses the same cell dimensions and four fixed
rows (`peek`, `settle`, `alarm`, `budget`, in that order). All five skins
declare all four clips. Peek reverses on pointer exit. Settle plays after a drag. Optional `frameMs` lists one duration per frame in playback order, reversed on exit. Invalid lists fall back to `ms`. For settle, `mirrorOn` (left or right) flips the two opening side poses for the specified drag direction.
The manifest's `extensionAnimations` supplies the frame count and duration
per frame in milliseconds for each declared row. Windows packaging checks
the sheet dimensions, timing and presence of artwork in every declared cell.
If the extra sheet is absent or invalid, the app uses its standard animations.

Megumi opts into `directionalTransitions`. Its optional `turns.webp` has six
columns and seventeen rows. The first sixteen rows are the intermediate poses
between a neutral stance and each gaze, in the standard clockwise order.
Row seventeen supplies the first six poses when coming to rest facing left.
The ordinary eight-frame peek and settle clips remain usable without this file.
Rebuild with `node docs/art/motion-parity/build.cjs megumi-kato`.

Older 初九 drafts (legacy / v3 / archive copies of v4) and experiments live
in `skins-archive/` or `work/` and are not packed. Copy a finished skin into
`skins/<id>/` only when it should ship.

`skins/<id>/app.ico` and `app.png` are the character portrait for that theme.
Appearance cards, the Settings title bar, and new desktop shortcuts use this
portrait. The panel emblem (`bubbleDecoration`) stays decorative and
can be disabled independently.

Use `displayNames` with `zh-CN` and `en` keys to localize the appearance card,
active appearance label, and switch feedback. Existing manifests continue to
work with `displayName` as a fallback.
