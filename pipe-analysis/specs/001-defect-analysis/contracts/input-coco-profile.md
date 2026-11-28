# Input: COCO profile

We read a standard COCO "results with images" file. Only the fields below are used; anything
else is ignored.

```json
{
  "images": [
    { "id": 1, "file_name": "frame_000120.jpg", "width": 1280, "height": 720 }
  ],
  "categories": [
    { "id": 1, "name": "crack" }
  ],
  "annotations": [
    {
      "id": 17,
      "image_id": 1,
      "category_id": 1,
      "segmentation": [[612.0, 210.5, 640.2, 215.0, 655.0, 240.1, 630.0, 238.0]],
      "score": 0.83
    }
  ]
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `images[].id`, `file_name`, `width`, `height` | yes | `file_name` is the join key |
| `categories[].id`, `name` | yes | `"crack"` is assessed; any other name is escalated as "unknown defect class" |
| `annotations[].id`, `image_id`, `category_id` | yes | |
| `annotations[].segmentation` | yes | **polygons** (list of flat `[x, y, …]` lists) or **uncompressed RLE** (`{"size": [h, w], "counts": [int, …]}`). Compressed RLE (string `counts`) is rejected; please export polygons |
| `annotations[].score` | no | raw model score; missing → `null` |
| `annotations[].bbox`, `area`, `iscrowd` | no | ignored (recomputed from the mask) |

- Coordinates are pixels of the original image named in `file_name`. If the model ran on resized
  images, `width`/`height` must describe the resized image **and** the image files we receive must
  be the same size.
- One annotation should be one crack. If an annotation contains several separate pieces, each
  piece is treated as its own crack.
- Images with no annotations must still be listed in `images`, because they count as "looked,
  found nothing" for coverage.
- Detections below the model's own cut-off (currently 0.5) are expected to be already removed.

## Fallback: metadata inside COCO

If a separate `run.json` is inconvenient, the same per-frame fields (`timestamp_s`,
`distance_m`, `distance_source`, `view`) may be added directly to `images[]`, and run-level
fields to a top-level `"run": {…}` object. `run.json` wins if both are given.
