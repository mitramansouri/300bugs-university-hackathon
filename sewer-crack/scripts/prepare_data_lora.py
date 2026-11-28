
import json
import yaml
from pathlib import Path

root = Path.cwd()

# Prepare clean dataset
for split in ["train", "valid"]:
    src = root / "dataset" / split
    dst = root / "dataset_lora" / split
    dst.mkdir(parents=True, exist_ok=True)

    data = json.loads(
        (src / "_annotations.coco.json").read_text()
    )

    data["categories"] = [
        {"id": 1, "name": "crack", "supercategory": "defect"}
    ]

    for img in data["images"]:
        target = dst / img["file_name"]
        if not target.exists():
            target.symlink_to(src / img["file_name"])

    (dst / "_annotations.coco.json").write_text(
        json.dumps(data)
    )

    print(f"Prepared {split}: {len(data['images'])} images")

# Load existing LoRA configuration
config_path = root / "sam3_lora/configs/light_lora_config.yaml"

with open(config_path) as f:
    cfg = yaml.safe_load(f)

cfg["lora"].update({
    "rank": 16,
    "alpha": 32,
    "dropout": 0.05,
    "apply_to_vision_encoder": False,
    "apply_to_text_encoder": False,
    "apply_to_geometry_encoder": False,
    "apply_to_detr_encoder": True,
    "apply_to_detr_decoder": True,
    "apply_to_mask_decoder": True,
})

cfg["training"].update({
    "data_dir": str(root / "dataset_lora"),
    "batch_size": 1,
    "num_workers": 2,
    "num_epochs": 10,
    "learning_rate": 1e-4,
    "gradient_accumulation_steps": 4,
    "warmup_steps": 50,
    "mixed_precision": "bf16",
    "logging_steps": 10,
    "eval_steps": 200,
    "save_steps": 200,
    "num_negatives": 1,
})

cfg["output"].update({
    "output_dir": str(root / "outputs/sewer_crack_lora"),
    "logging_dir": str(root / "logs"),
    "save_lora_only": True,
    "push_to_hub": False,
})

output = root / "sam3_lora/configs/sewer_crack.yaml"

with open(output, "w") as f:
    yaml.safe_dump(cfg, f, sort_keys=False)

print(f"Configuration saved: {output}")
