# CLI contract

Entry point: `python -m pipe_analysis <command> [options]`, run from `pipe-analysis/` inside the
venv.

## `analyze`

```text
python -m pipe_analysis analyze \
    --coco PATH            # required: COCO json from the model
    --images DIR           # required: folder with the frame images (file_name lookup)
    [--run PATH]           # optional: run.json → run mode; omitted → still-image mode
    [--previous PATH]      # optional: previous defects.json of the same pipe → comparison
    [--config PATH]        # default: config/thresholds.toml
    [--out DIR]            # default: out/<pipe_id>_<run_label>/
```

- **Exit 0**: outputs written. The last stdout lines are the pipe status, its reason and the
  output folder.
- **Exit 2**: invalid input. stderr lists every problem as `<file>: <json path>: <message>`,
  e.g. `run.json: frames[3].distance_m: must be ≥ 0, got -1.2`.
- **Exit 3**: `--previous` has a different `pipe_id` or `schema_version` major.
- Output is deterministic: the same inputs and config give identical `defects.json`.

## `fake`

```text
python -m pipe_analysis fake [--out data/fake] [--seed 42]
```

Writes `data/fake/run_A/`, `run_B/`, `run_C/` and `stills/`. Each contains `images/`,
`coco.json`, `run.json` (except `stills`) and `expected.json`.

## `demo`

```text
python -m pipe_analysis demo [--out out/demo]
```

1. `fake` (seed 42).
2. `analyze` run A.
3. `analyze` run B `--previous` A.
4. `analyze` run C.
5. `analyze` stills (still-image mode).

At the end it prints a 5-line overview per run and the paths of `unrolled.png` and
`summary.txt`. It must finish in < 60 s on a laptop.
