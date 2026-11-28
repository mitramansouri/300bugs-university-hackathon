"""Evaluate the sewer-crack LoRA model on the COCO test split."""

import json
import argparse
import sys
from pathlib import Path
from collections import defaultdict

import torch
import numpy as np
from PIL import Image, ImageDraw

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from sam3.model_builder import build_sam3_image_model
from sam3.model.sam3_image_processor import Sam3Processor
from sam3_lora.lora_layers import LoRAConfig, apply_lora_to_model

DEFAULT_LORA_CHECKPOINT = (
    PROJECT_ROOT / "outputs/sewer_crack_lora/best_lora_weights.pt"
)
BPE_VOCAB = PROJECT_ROOT / "sam3/assets/bpe_simple_vocab_16e6.txt.gz"

parser = argparse.ArgumentParser()
parser.add_argument("--limit", type=int, default=106)
parser.add_argument("--threshold", type=float, default=0.3)
parser.add_argument("--prompt", default="crack")
parser.add_argument(
    "--checkpoint",
    type=Path,
    default=DEFAULT_LORA_CHECKPOINT,
    help="Path to LoRA weights (default: trained sewer-crack checkpoint)",
)
parser.add_argument(
    "--output-dir",
    type=Path,
    default=PROJECT_ROOT / "lora_results",
    help="Directory for comparison images and metrics",
)
args = parser.parse_args()

TEST_DIR = PROJECT_ROOT / "dataset/test"
OUTPUT_DIR = args.output_dir

# Load annotations
with open(TEST_DIR / "_annotations.coco.json") as f:
    coco = json.load(f)

annotations = defaultdict(list)
for ann in coco["annotations"]:
    annotations[ann["image_id"]].append(ann)

# Load pretrained SAM 3 and add the trained LoRA adapters.
if not args.checkpoint.is_file():
    raise FileNotFoundError(f"LoRA checkpoint not found: {args.checkpoint}")
if not BPE_VOCAB.is_file():
    raise FileNotFoundError(f"SAM 3 vocabulary not found: {BPE_VOCAB}")

device = "cuda" if torch.cuda.is_available() else "cpu"
print("Loading pretrained SAM 3...")
model = build_sam3_image_model(bpe_path=str(BPE_VOCAB), device="cpu")

# These settings must match sam3_lora/configs/sewer_crack.yaml, which was
# used to produce best_lora_weights.pt.
lora_config = LoRAConfig(
    rank=16,
    alpha=32,
    dropout=0.0,
    target_modules=["q_proj", "k_proj", "v_proj", "out_proj"],
    apply_to_vision_encoder=False,
    apply_to_text_encoder=False,
    apply_to_geometry_encoder=False,
    apply_to_detr_encoder=True,
    apply_to_detr_decoder=True,
    apply_to_mask_decoder=True,
)
model = apply_lora_to_model(model, lora_config)
weights = torch.load(args.checkpoint, map_location="cpu", weights_only=True)
adapter_keys = {
    name for name, _ in model.named_parameters()
    if name.endswith((".lora_A", ".lora_B"))
}
missing = sorted(adapter_keys - weights.keys())
unexpected = sorted(weights.keys() - adapter_keys)
if not adapter_keys or missing or unexpected:
    raise ValueError(
        f"Incompatible LoRA checkpoint {args.checkpoint}: "
        f"{len(missing)} missing adapter keys {missing[:5]}, "
        f"{len(unexpected)} unexpected keys {unexpected[:5]}"
    )
model.load_state_dict(weights, strict=False)
print(f"Loaded {len(adapter_keys)} LoRA tensors from {args.checkpoint}")
model.to(device).eval()

processor = Sam3Processor(
    model,
    device=device,
    confidence_threshold=args.threshold
)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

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
        device_type=device, dtype=torch.bfloat16, enabled=device == "cuda"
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
        f"SAM 3 + LoRA | IoU: {iou:.3f}",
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

print("\nLORA RESULTS")
print(json.dumps(metrics, indent=4))
print(f"\nSaved results to {OUTPUT_DIR.resolve()}")
