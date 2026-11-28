# Notes on real images (pitch material: "honest limits")

**Data**: Roboflow Universe "Annotation" v1 (computer-vision-oxufd/annotation-g13c2, CC BY 4.0),
593 CCTV sewer frames, 640×640, hand-drawn polygon labels. Classes: Crack, Obstruction,
Joint Displacement, Damage, Deformation, Water Infiltration, buckling. Downloaded to
`pipe-analysis/Annotation.v1i.coco/` (git-ignored, not ours to commit).

These are **human labels, not model predictions**. Model output (pixel masks) should behave
better on width and branching, see below.

## How to reproduce

```bash
# 18 hand-picked frames
.venv/bin/python -m pipe_analysis analyze --coco Annotation.v1i.coco/selected18.json \
    --images Annotation.v1i.coco/train --out out/real18 --coarse-masks
# all 593 frames (~3-4 min)
.venv/bin/python -m pipe_analysis analyze --coco Annotation.v1i.coco/train/_annotations.coco.json \
    --images Annotation.v1i.coco/train --out out/real_all --coarse-masks
```

`selected18.json` = the 18 frames picked in the Roboflow browser (PI012138_f4560, PI005299_f6300, …).

## What works

- **No crashes** on all 593 frames; all frames pass the dark/blur quality check.
- **Pipe centre (far end) is found on 13 of 18 picked frames.** Clock positions look right by eye
  (e.g. a crack on the left wall is reported at 9 o'clock and correctly as *longitudinal*).
- **Non-crack classes are escalated with a clear reason** ("'Obstruction' is not a crack: outside
  the crack rules, needs human review"), configured in `[classes] crack_names`.
- With `--coarse-masks` the status mix on the 18 frames is plausible: 3 ok, 4 monitor, 0 urgent
  (before: all 7 cracks "urgent" because of fake width).

## What does not (yet)

- **Width and branching are meaningless on hand-drawn polygons.** A polygon drawn loosely around a
  hairline crack is 10–40× wider than the crack (relative width 0.15–0.45 vs. urgent threshold
  0.06), and a V-shaped outline grows a false third "arm". → `--coarse-masks` switches both rules
  off and says so in `limitations`. Needs re-checking on real model masks.
- **Centre sits slightly low when the pipe floor is dark** (debris, water, sediment): the darkest
  region merges with the floor. Tuned `dark_percentile` 5 → 2 and only blobs in the central region
  count; the centre moved up ~20 px but is still ~30–40 px low on such frames.
- **Pipe centre not found** on side views, flooded/brown scenes, heavy debris and frames at the
  manhole entrance ("0 ft") → those cracks are escalated ("position on pipe unknown"), which is
  the honest answer.
- **Cracks running from the far end along the floor** are reported as *mixed* (span 30–45°)
  rather than longitudinal: near the vanishing point a small sideways wobble is a big angle.
- **Burned-in text** (USMH/DSMH ids, "38.8 ft.", dates, defect codes like "CL Crack
  Longitudinal") sits on the image. It does not break detection, but it is an opportunity:
  the distance counter could be read by OCR to fill `run.json` (`distance_source: counter_ocr`).
- **Speed**: ~0.4 s per frame, dominated by the pure-numpy skeleton; fine for a demo.

## Full dataset (593 frames, `--coarse-masks`)

| | Result |
| --- | --- |
| Crashes | none (exit 0) |
| Pipe centre found (tunnel view) | 425 / 593 frames (72%); was 269 (45%) before the centre tuning |
| Centre not found | 123 "darkest blob not near the centre", 28 "far-end contrast too low", 16 "dark blob too small/large" |
| Labels | 365 Crack, 486 Obstruction, 324 Joint Displacement, 141 Damage, 12 Deformation, 1 Water Infiltration |
| Crack statuses | 138 ok, 185 monitor, 13 plan_repair, 0 urgent, 29 escalate (no pipe centre) |
| Crack orientation | 267 mixed, 45 longitudinal, 24 circumferential, 29 n/a |
| Time | ~4 min CPU for 593 frames (~0.4 s per frame) |

Reading: with width and branching off, statuses come from span and orientation only, so the mix
leans to ok/monitor. "Mixed" dominates because coarse polygons are blob-shaped (neither a thin arc
nor a thin radial line); pixel masks from the model should separate orientations better.
