
import json
import argparse
from pathlib import Path
from collections import defaultdict

import torch
import numpy as np
from PIL import Image, ImageDraw

from sam3.model_builder import build_sam3_image_model
from sam3.model.sam3_image_processor import Sam3Processor

parser = argparse.ArgumentParser()
parser.add_argument("--limit", type=int, default=106)
parser.add_argument("--threshold", type=float, default=0.3)
parser.add_argument("--prompt", default="crack")
parser.add_argument("--checkpoint", default=None)
args = parser.parse_args()

TEST_DIR = Path("dataset/test")
OUTPUT_DIR = Path("baseline_results")
OUTPUT_DIR.mkdir(exist_ok=True)

# Load annotations
with open(TEST_DIR / "_annotations.coco.json") as f:
    coco = json.load(f)

annotations = defaultdict(list)
for ann in coco["annotations"]:
    annotations[ann["image_id"]].append(ann)

# Load pretrained SAM 3
print("Loading SAM 3...")

kwargs = {}
if args.checkpoint:
    kwargs["checkpoint_path"] = args.checkpoint

model = build_sam3_image_model(**kwargs)
model.eval()

processor = Sam3Processor(
    model,
    confidence_threshold=args.threshold
)

def overlay(image, mask, color, alpha=0.45):
    arr = np.array(image).astype(np.float32)
    arr[mask] = (
        arr[mask] * (1 - alpha)
        + np.array(color) * alpha
    )
    return Image.fromarray(arr.astype(np.uint8))

total_tp = total_fp = total_fn = 0

images = coco["images"][:args.limit]

for idx, info in enumerate(images):
    image = Image.open(
        TEST_DIR / info["file_name"]
    ).convert("RGB")

    w, h = image.size

    # Generate predictions
    with torch.inference_mode(), torch.autocast(
        device_type="cuda", dtype=torch.bfloat16
    ):
        state = processor.set_image(image)
        result = processor.set_text_prompt(
            state=state,
            prompt=args.prompt
        )
    masks = result["masks"].detach().cpu().numpy()
    boxes = result["boxes"].detach().float().cpu().numpy()
    scores = result["scores"].detach().float().cpu().numpy()

    # Prediction visualization
    pred_union = np.zeros((h, w), dtype=bool)

    for mask in masks:
        pred_union |= mask.reshape(h, w) > 0.5

    prediction = overlay(
        image, pred_union, (255, 0, 0)
    )

    draw = ImageDraw.Draw(prediction)

    for box, score in zip(boxes, scores):
        x1, y1, x2, y2 = map(float, box)
        draw.rectangle(
            [x1, y1, x2, y2],
            outline="lime",
            width=2
        )
        draw.text(
            (x1, max(0, y1 - 12)),
            f"crack {score:.2f}",
            fill="lime"
        )

    # Ground truth masks
    gt_mask = Image.new("L", (w, h), 0)
    gt_draw = ImageDraw.Draw(gt_mask)

    for ann in annotations[info["id"]]:
        segmentation = ann["segmentation"]

        if not isinstance(segmentation, list):
            raise ValueError("Expected polygon annotations")

        for polygon in segmentation:
            if len(polygon) >= 6:
                points = list(zip(
                    polygon[0::2], polygon[1::2]
                ))
                gt_draw.polygon(points, fill=255)

    gt_union = np.array(gt_mask) > 0
    ground_truth = overlay(
        image, gt_union, (0, 180, 255)
    )

    gt_draw = ImageDraw.Draw(ground_truth)

    for ann in annotations[info["id"]]:
        x, y, bw, bh = ann["bbox"]
        gt_draw.rectangle(
            [x, y, x + bw, y + bh],
            outline="cyan",
            width=2
        )

    # Pixel-level evaluation
    tp = int((pred_union & gt_union).sum())
    fp = int((pred_union & ~gt_union).sum())
    fn = int((~pred_union & gt_union).sum())

    total_tp += tp
    total_fp += fp
    total_fn += fn

    union = tp + fp + fn
    iou = tp / union if union else 1.0

    # Create side-by-side comparison
    comparison = Image.new("RGB", (w * 3, h + 30))
    comparison.paste(image, (0, 30))
    comparison.paste(ground_truth, (w, 30))
    comparison.paste(prediction, (w * 2, 30))

    header = ImageDraw.Draw(comparison)
    header.text((10, 9), "Original", fill="white")
    header.text((w + 10, 9), "Ground Truth", fill="white")
    header.text(
        (w * 2 + 10, 9),
        f"SAM 3 | IoU: {iou:.3f}",
        fill="white"
    )

    comparison.save(
        OUTPUT_DIR / f"{Path(info['file_name']).stem}.png"
    )

    print(
        f"[{idx+1}/{len(images)}] "
        f"Predictions: {len(scores)} | "
        f"IoU: {iou:.3f}",
        flush=True
    )

# Final metrics
eps = 1e-8

metrics = {
    "images": len(images),
    "prompt": args.prompt,
    "confidence_threshold": args.threshold,
    "iou": total_tp / (
        total_tp + total_fp + total_fn + eps
    ),
    "dice": 2 * total_tp / (
        2 * total_tp + total_fp + total_fn + eps
    ),
    "precision": total_tp / (
        total_tp + total_fp + eps
    ),
    "recall": total_tp / (
        total_tp + total_fn + eps
    )
}

with open(OUTPUT_DIR / "metrics.json", "w") as f:
    json.dump(metrics, f, indent=4)

print("\nBASELINE RESULTS")
print(json.dumps(metrics, indent=4))
print(f"\nSaved results to {OUTPUT_DIR.resolve()}")

