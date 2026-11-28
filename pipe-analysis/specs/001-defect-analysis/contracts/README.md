# Contracts — what goes in, what comes out

Short guide for teammates. Contract version: **1.0**.

```text
 Mitra (segmentation)          Egor (camera tracking)
   coco.json + images            run.json  (distance per frame)
            \                        /
             \                      /
              ▼                    ▼
           pipe_analysis analyze  (this module)
                       │
                       ▼
        defects.json  +  unrolled.png  +  annotated/*.png  +  summary.txt
                       │
                       ▼
                  UI — Sveta (reads defects.json, shows PNGs)
```

| File | Who produces it | Spec |
| --- | --- | --- |
| `coco.json` | Model team (Mitra) | [input-coco-profile.md](input-coco-profile.md) |
| images | Same frames the model ran on | file names must match COCO `file_name` |
| `run.json` | Distance provider (Egor) or written by hand | [run.schema.json](run.schema.json), example: [examples/run.example.json](examples/run.example.json) |
| `defects.json` | This module → consumed by UI (Sveta) | [defects.schema.json](defects.schema.json), example: [examples/defects.example.json](examples/defects.example.json) |
| CLI | This module | [cli.md](cli.md) |

## Rules

- **`run.json` is optional.** Without it, every image is assessed on its own (no metres, no pipe
  map, no comparison).
- **Joining key = image file name.** COCO `images[].file_name` must equal
  `run.json` `frames[].file_name`.
- **Versioning.** `defects.json` carries `schema_version`. Adding fields is a minor bump
  (1.0 → 1.1), and readers must ignore unknown fields. Renaming or removing fields is a major
  bump (2.0).
- **Model score is never a probability.** It is passed through as `model_score` with a note.
