
import os
import re
import cv2
import json
import argparse
import numpy as np

from pathlib import Path
from getpass import getpass
from collections import defaultdict
from datetime import timedelta
from openai import OpenAI
from tqdm import tqdm
from meta_sam_parser import (
    SegmentationMask,
    decode_mask_to_raster
)


def main():

    # -----------------------------------------
    # 1. Arguments
    # -----------------------------------------

    parser = argparse.ArgumentParser()

    parser.add_argument("--input", required=True)
    parser.add_argument("--prompt", default="crack")
    parser.add_argument("--output", default="outputs")
    parser.add_argument("--api-key", default=None)

    args = parser.parse_args()

    video_path = Path(args.input)
    output_dir = Path(args.output)

    output_dir.mkdir(parents=True, exist_ok=True)

    if not video_path.is_file():
        raise FileNotFoundError(video_path)

    api_key = (
        args.api_key
        or os.getenv("META_API_KEY")
        or getpass("Meta API key: ")
    )

    client = OpenAI(
        api_key=api_key,
        base_url="https://api.meta.ai/v1",
        timeout=600.0,
        max_retries=0
    )

    MODEL = "sam-3.1"

    # -----------------------------------------
    # 2. Read video information
    # -----------------------------------------

    cap = cv2.VideoCapture(str(video_path))

    if not cap.isOpened():
        raise RuntimeError("Cannot open input video")

    fps = cap.get(cv2.CAP_PROP_FPS)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    cap.release()

    if fps <= 0:
        raise RuntimeError("Invalid video FPS")

    print(f"Video: {video_path}")
    print(f"Resolution: {width}x{height}")
    print(f"FPS: {fps}")
    print(f"Frames: {total_frames}")
    print(f"Prompt: {args.prompt}")

    # -----------------------------------------
    # 3. Upload video to Meta
    # -----------------------------------------

    print("\nUploading video...")

    with open(video_path, "rb") as f:
        uploaded = client.files.create(
            file=f,
            purpose="user_data"
        )

    print("File ID:", uploaded.id)

    # -----------------------------------------
    # 4. SAM 3.1 API inference
    # -----------------------------------------

    print("\nRunning SAM 3.1 inference...")

    chunks = []
    completed = False

    with client.responses.stream(
        model=MODEL,
        input=[
            {
                "type": "message",
                "role": "user",
                "content": [
                    {
                        "type": "input_text",
                        "text": args.prompt
                    },
                    {
                        "type": "input_video",
                        "file_id": uploaded.id
                    }
                ]
            }
        ],
        metadata={
            "include_confidence": "true",
            "mask_encoding": "one_bit"
        }
    ) as stream:

        for event in stream:

            if event.type == "response.output_text.delta":
                chunks.append(event.delta)

            elif event.type == "response.completed":
                completed = True

            elif event.type in (
                "response.failed",
                "response.incomplete",
                "error"
            ):
                raise RuntimeError(str(event))

    raw_output = "".join(chunks)

    raw_path = output_dir / "raw_api_output.txt"
    raw_path.write_text(raw_output, encoding="utf-8")

    if not completed:
        raise RuntimeError("API response incomplete")

    print("Inference completed")

    # -----------------------------------------
    # 5. Parse API predictions
    # -----------------------------------------

    predictions = defaultdict(list)

    pattern = re.compile(
        r"(\d+)<\|box;([^|]+)\|>"
        r"<\|mask;([^|]+)\|>"
    )

    def parse_fields(text):
        return dict(
            item.split("=", 1)
            for item in text.split(";")
            if "=" in item
        )

    def get_score(fields):
        try:
            value = float(fields["c"])
            return value if 0 <= value <= 1 else None
        except (KeyError, ValueError):
            return None

    frame_blocks = re.split(r"<(\d+)f>", raw_output)

    for i in range(1, len(frame_blocks), 2):

        frame_idx = int(frame_blocks[i])
        frame_text = frame_blocks[i + 1]

        for match in pattern.finditer(frame_text):

            object_id = int(match.group(1))

            box_fields = parse_fields(match.group(2))
            mask_fields = parse_fields(match.group(3))

            bbox = [
                int(box_fields["x1"]),
                int(box_fields["y1"]),
                int(box_fields["x2"]),
                int(box_fields["y2"])
            ]

            mask_h, mask_w, payload = (
                mask_fields["data"].split(",", 2)
            )

            mask_h = int(mask_h)
            mask_w = int(mask_w)

            encoding = (
                "one_bit"
                if payload.startswith("!")
                else "lossless"
            )

            encoded_mask = SegmentationMask(
                encoding=encoding,
                payload=payload,
                width=mask_w,
                height=mask_h
            )

            raster = decode_mask_to_raster(encoded_mask)

            mask = np.asarray(
                raster, dtype=np.uint8
            ) if not isinstance(raster, bytes) else np.frombuffer(
                raster, dtype=np.uint8
            )

            mask = mask.reshape(mask_h, mask_w)

            predictions[frame_idx].append({
                "object_id": object_id,
                "bbox": bbox,
                "bbox_score": get_score(box_fields),
                "mask_score": get_score(mask_fields),
                "mask": mask,
                "source_width": int(box_fields["w"]),
                "source_height": int(box_fields["h"])
            })

    if raw_output.strip() and not predictions:
        raise RuntimeError(
            "Nonempty API response but no parsed predictions. "
            "Inspect raw_api_output.txt."
        )

    print("Frames with predictions:", len(predictions))

    # -----------------------------------------
    # 6. Initialize output video and JSON
    # -----------------------------------------

    overlay_path = output_dir / "overlay.mp4"
    json_path = output_dir / "annotations.json"

    cap = cv2.VideoCapture(str(video_path))

    writer = cv2.VideoWriter(
        str(overlay_path),
        cv2.VideoWriter_fourcc(*"mp4v"),
        fps,
        (width, height)
    )

    if not writer.isOpened():
        cap.release()
        raise RuntimeError("Cannot create output video")

    results = {
        "model": MODEL,
        "prompt": args.prompt,
        "video": video_path.name,
        "fps": fps,
        "width": width,
        "height": height,
        "bbox_format": "xyxy_inclusive",
        "frames": [],
        "objects": []
    }

    tracks = defaultdict(list)

    ALPHA = 0.9
    CONFIDENCE_THRESHOLD = 0.3
    COLORS = [
        (0, 255, 0),     # Lime green
        (255, 255, 0),   # Cyan
        (255, 0, 255),   # Magenta
        (0, 255, 255),   # Yellow
        (0, 100, 255),   # Orange
        (255, 100, 0),   # Electric blue
        (100, 0, 255),   # Pink-red
        (255, 0, 150),   # Purple
    ]

    def get_color(object_id):
        return COLORS[object_id % len(COLORS)]

    # -----------------------------------------
    # 7. Generate overlays and annotations
    # -----------------------------------------

    print("\nGenerating overlay video...")

    for frame_idx in tqdm(range(total_frames)):

        ret, frame = cap.read()

        if not ret:
            break

        timestamp = frame_idx / fps

        frame_data = {
            "frame_index": frame_idx,
            "timestamp_seconds": round(timestamp, 3),
            "timestamp": str(
                timedelta(seconds=timestamp)
            ),
            "objects": []
        }

        for obj in predictions.get(frame_idx, []):

            score = obj["mask_score"]

            if score is None:
                score = obj["bbox_score"]

            if score is not None and score < CONFIDENCE_THRESHOLD:
                continue

            object_id = obj["object_id"]
            color = get_color(object_id)

            sx = width / obj["source_width"]
            sy = height / obj["source_height"]

            bx1, by1, bx2, by2 = obj["bbox"]

            x1 = max(0, int(bx1 * sx))
            y1 = max(0, int(by1 * sy))

            x2 = min(
                width - 1,
                int(np.ceil((bx2 + 1) * sx)) - 1
            )

            y2 = min(
                height - 1,
                int(np.ceil((by2 + 1) * sy)) - 1
            )

            if x2 < x1 or y2 < y1:
                continue

            mask = cv2.resize(
                obj["mask"],
                (x2 - x1 + 1, y2 - y1 + 1),
                interpolation=cv2.INTER_NEAREST
            ).astype(bool)

            full_mask = np.zeros(
                (height, width),
                dtype=np.uint8
            )

            full_mask[
                y1:y2 + 1,
                x1:x2 + 1
            ] = mask

            selected = full_mask.astype(bool)

            # Draw segmentation overlay
            frame[selected] = (
                frame[selected] * (1 - ALPHA)
                + np.array(color) * ALPHA
            ).astype(np.uint8)

            # Extract segmentation polygons
            contours, _ = cv2.findContours(
                full_mask,
                cv2.RETR_EXTERNAL,
                cv2.CHAIN_APPROX_SIMPLE
            )

            polygons = [
                contour.reshape(-1, 2).tolist()
                for contour in contours
            ]

            score = obj["mask_score"]

            if score is None:
                score = obj["bbox_score"]

            # Draw bounding box
            cv2.rectangle(
                frame,
                (x1, y1),
                (x2, y2),
                color,
                2
            )

            label = f"{args.prompt} #{object_id}"

            if score is not None:
                label += f" {score:.2f}"

            cv2.putText(
                frame,
                label,
                (x1, max(20, y1 - 8)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                color,
                2
            )

            # Save frame-level object information
            annotation = {
                "object_id": object_id,
                "label": args.prompt,
                "score": score,
                "bbox_score": obj["bbox_score"],
                "mask_score": obj["mask_score"],
                "bbox": [x1, y1, x2, y2],
                "segmentation": polygons,
                "area_pixels": int(full_mask.sum())
            }

            frame_data["objects"].append(annotation)

            tracks[object_id].append({
                "frame_index": frame_idx,
                "timestamp_seconds": round(timestamp, 3),
                "score": score
            })

        frame_data["object_count"] = len(
            frame_data["objects"]
        )

        results["frames"].append(frame_data)

        # Draw timestamp
        cv2.putText(
            frame,
            f"Time: {timestamp:.2f}s",
            (10, 25),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (255, 255, 255),
            2
        )

        # Draw object count
        cv2.putText(
            frame,
            f"Objects: {frame_data['object_count']}",
            (10, 50),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (255, 255, 255),
            2
        )

        writer.write(frame)

    cap.release()
    writer.release()

    # -----------------------------------------
    # 8. Generate object-level summaries
    # -----------------------------------------

    for object_id, observations in sorted(tracks.items()):

        scores = [
            obs["score"]
            for obs in observations
            if obs["score"] is not None
        ]

        results["objects"].append({
            "object_id": object_id,
            "label": args.prompt,
            "first_seen_seconds":
                observations[0]["timestamp_seconds"],
            "last_seen_seconds":
                observations[-1]["timestamp_seconds"],
            "frames_detected": len(observations),
            "mean_score":
                float(np.mean(scores)) if scores else None,
            "max_score":
                float(max(scores)) if scores else None,
            "min_score":
                float(min(scores)) if scores else None,
            "observations": observations
        })

    results["total_frames"] = len(results["frames"])
    results["total_unique_objects"] = len(tracks)
    results["frames_with_detections"] = sum(
        f["object_count"] > 0
        for f in results["frames"]
    )

    # -----------------------------------------
    # 9. Save JSON
    # -----------------------------------------

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print("\nProcessing completed")
    print("Overlay:", overlay_path)
    print("Annotations:", json_path)
    print("Raw API output:", raw_path)
    print("Unique objects:", len(tracks))

    for obj in results["objects"]:
        print(
            f"Object {obj['object_id']} | "
            f"Start: {obj['first_seen_seconds']}s | "
            f"End: {obj['last_seen_seconds']}s | "
            f"Mean score: {obj['mean_score']}"
        )


if __name__ == "__main__":
    main()
