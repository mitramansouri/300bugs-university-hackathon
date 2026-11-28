
import json
from pathlib import Path

for split in ["train", "valid", "test"]:
    path = Path("dataset") / split / "_annotations.coco.json"
    data = json.loads(path.read_text())

    data["categories"] = [
        {"id": 1, "name": "crack", "supercategory": "defect"}
    ]

    output = path.with_name("_annotations.clean.coco.json")
    output.write_text(json.dumps(data))
    print(f"Saved: {output}")
