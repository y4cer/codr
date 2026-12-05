# Little Coder · quiet desktop workspace

## Scope and source

Applied [UI/UX Pro Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill),
157,954 GitHub stars verified on 2026-12-03 through the GitHub API.
[Read skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill/blob/main/.claude/skills/ui-ux-pro-max/SKILL.md).
Skill blob: `64366d50b96911a3d9f29d898371fa4b29d28c3e`.
The selected skill and its search data were read locally; no installer, npm package,
startup hook, binary, or runtime dependency was added to Little Coder.

This is a GTK3/Cairo desktop utility for a developer working in another application.
The illustration is a small companion; the interface should be readable at a glance
and should never demand keyboard focus during typing or a layout switch.

## Applied guidance

The skill's search was run with `productivity desktop companion calm`, followed by
one narrower query, `productivity focus timer dark`. Both design-system results
included website landing-page patterns. Those sections were rejected as unsuitable
for a native utility. The second result's high-contrast hierarchy, restrained
surfaces and one primary action fit this app. UX searches confirmed readable text
and a 4.5:1 normal-text contrast goal. GTK/Cairo has no dedicated stack in the skill;
implementation uses its general quick-reference rules and the existing GTK model.

- The fox/room remains the visual identity, with no stock imagery or new network fonts.
- Timer numerals are the strongest functional element. Start/Pause/Resume is the
  one filled accent action. Tool upgrades and navigation are quieter.
- Content follows room → focus timer → current project → long-term goal → tools.
- Current-project pitch/details live in the catalog and hover description;
  the main surface prioritizes title, current step and exact progress.
- Display uses Cantarell with the system font fallback; numbers use monospace.
- A small Cairo line-icon family replaces ambiguous text glyphs for window controls,
  timer settings and skipping breaks. Controls have descriptive hover labels.
- Colors are semantic and shared with GTK dialogs in `codr/design.py`.
  Midnight, forest and plum now color the whole interface as well as the room.
- Native settings/catalog preserve native buttons, focus outlines and keyboard behavior.

## Constraints that override generic skill defaults

- Full window remains 336×512; compact remains 300×280. Both show progress and timer.
- Minimum default icon target is approximately 24 screen pixels for mouse use;
  mobile 44-point target and 375px viewport rules do not apply to this desktop widget.
- Main window stays non-focusable. No global shortcuts or automatic activation.
  Explicitly opened settings/catalog are focusable. Main Cairo controls are not a
  complete keyboard/screen-reader interface; this is a retained limitation, not an
  accessibility conformance claim.
- User explicitly wants immediate labels and discrete progress. No interpolation,
  animated counters, transitions, or delayed button feedback are introduced.
- Existing pixel-art animation is retained; no additional attention-grabbing motion.
- The CLI `--scale` option remains available. Default sizes are the primary design
  targets; at 0.5x text is intentionally smaller and below the default readability target.

## Verification

Review rendered full/compact at their actual sizes, all three palettes, long titles,
large counters, running/paused focus and both breaks. Measure text/accent contrast.
Run existing GUI and Pomodoro integration tests on a disposable X11 server, plus
focus regression after remap/resize and Alt+Shift. Never inject test input into the
user's working display.

## Sound controls · 0.6

Reapplied the installed UI/UX Pro Max skill for this component. Two targeted UX
searches for progressive disclosure returned unrelated typography/carousel rows;
those matches were rejected. The decision uses the skill's general quick-reference
rules (`primary-action`, `progressive-disclosure`, `modal-escape`) instead.

- One speaker button shares the top-right controls in both sizes. Its speaker/mute
  shape, indicator and tooltip expose state without competing with Pomodoro.
- Explicitly opening it reveals a native panel with a play switch, three named radio
  choices and a labelled volume slider. Close/Escape dismiss it; GTK handles focus
  and keyboard input. The main window remains non-focusable.
- Sound is independent of typing and Pomodoro. Choosing a preset while off does not
  start it. Only preset and volume persist; reopening the app stays silent.
- PCM is generated outside GTK. Switching fades between fresh procedural textures;
  volume changes are smoothed. The approved sine frequencies and calibrated gain
  are preserved. No recordings or downloaded sounds ship with the application.

## Native audio · 0.7

NumPy and SciPy are no longer needed, including for tests and previews. Native
GStreamer sources, FIR filters, mixers and volume controls replace per-sample
Python work. The small FIR design step uses libgstfft, already shipped with the
base libraries; no replacement package, compiler or media asset is required.

Noise spectra, stereo correlation and calibrated sine levels are preserved.
Rain uses a statistical variance envelope for rounded Gaussian splashes. The
generators fill the output buffer before playback starts so the device can supply
the playback clock. Preset fades run at the mixer, and each filtered rain buffer
gets its drop envelope for its own sample timestamps.

The runtime packages remain GTK3/PyGObject/Cairo, X11/Xi and GStreamer Base/Good.
Gio handles notifications; desktop cache utilities are optional. Arch's
[base-libs file list](https://archlinux.org/packages/extra/x86_64/gst-plugins-base-libs/files/)
and [Good file list](https://archlinux.org/packages/extra/x86_64/gst-plugins-good/files/)
cover synthesis and output; `gst-plugins-base` and `python-gst` are not needed.
Debian's [Pulse package](https://packages.debian.org/bookworm/gstreamer1.0-pulseaudio)
is transitional, so the install command omits it. The shorter commands rely on
normal package-manager dependencies; they do not remove required shared libraries.
