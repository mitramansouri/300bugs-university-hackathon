import json
import re
from pathlib import Path
from PIL import Image, ImageDraw

src = Path("dataset_multidefect/train")
out = Path("video_test_dataset")

selected = ["PI005299", "PI015757"]

data = json.loads(
    (src / "_annotations.coco.json").read_text()
)

for video_id in selected:
    frames_dir = out / video_id / "frames"
    masks_dir = out / video_id / "masks"

    frames_dir.mkdir(parents=True, exist_ok=True)
    masks_dir.mkdir(parents=True, exist_ok=True)

    frames = []

    for img in data["images"]:
        match = re.match(
            r"(.+?)_f(\d+)_", img["file_name"]
        )

        if match and match.group(1) == video_id:
            frames.append((int(match.group(2)), img))

    frames.sort(key=lambda x: x[0])

    for frame_number, img in frames:
        image = Image.open(
            src / img["file_name"]
        ).convert("RGB")

        name = f"{frame_number:06d}"

        image.save(frames_dir / f"{name}.jpg")

        mask = Image.new("L", image.size, 0)
        draw = ImageDraw.Draw(mask)

        for ann in data["annotations"]:
            if ann["image_id"] != img["id"]:
                continue

            if ann["category_id"] != 1:
                continue

            for polygon in ann["segmentation"]:
                if len(polygon) >= 6:
                    points = list(zip(
                        polygon[0::2],
                        polygon[1::2]
                    ))
                    draw.polygon(points, fill=255)

        mask.save(masks_dir / f"{name}.png")

    print(f"{video_id}: exported {len(frames)} frames")