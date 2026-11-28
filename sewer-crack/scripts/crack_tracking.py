
import argparse
import cv2
import torch
import numpy as np

from pathlib import Path
from tqdm import tqdm
from sam3.model_builder import build_sam3_video_predictor


# Configuration
ALPHA = 0.45
MASK_COLOR = (0, 0, 255)  # Red
BOX_COLOR = (0, 255, 0)   # Green


def draw_predictions(frame, outputs):

    masks = outputs["out_binary_masks"]
    object_ids = outputs["out_obj_ids"]

    overlay = frame.copy()
    h, w = frame.shape[:2]
    boxes = []

    for mask, obj_id in zip(masks, object_ids):

        if isinstance(mask, torch.Tensor):
            mask = mask.detach().cpu().numpy()

        mask = np.asarray(mask).squeeze().astype(bool)

        if mask.shape != (h, w):
            mask = cv2.resize(
                mask.astype(np.uint8),
                (w, h),
                interpolation=cv2.INTER_NEAREST
            ).astype(bool)

        if not mask.any():
            continue

        # Segmentation mask
        overlay[mask] = MASK_COLOR

        # Bounding box
        ys, xs = np.where(mask)

        boxes.append((
            int(xs.min()),
            int(ys.min()),
            int(xs.max()),
            int(ys.max()),
            int(obj_id)
        ))

    frame = cv2.addWeighted(
        overlay, ALPHA,
        frame, 1 - ALPHA,
        0
    )

    # Draw bounding boxes and tracking IDs
    for x1, y1, x2, y2, obj_id in boxes:

        cv2.rectangle(
            frame,
            (x1, y1),
            (x2, y2),
            BOX_COLOR,
            2
        )

        cv2.putText(
            frame,
            f"Crack ID: {obj_id}",
            (x1, max(20, y1 - 8)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            BOX_COLOR,
            2
        )

    return frame


def process_video(video_path, output_path, prompt):

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU is not available.")

    if not Path(video_path).is_file():
        raise FileNotFoundError(video_path)

    Path(output_path).parent.mkdir(
        parents=True, exist_ok=True
    )

    print("Loading pretrained SAM 3...")

    predictor = build_sam3_video_predictor()

    print("Starting video session...")

    response = predictor.handle_request(
        request=dict(
            type="start_session",
            resource_path=video_path
        )
    )

    session_id = response["session_id"]

    cap = cv2.VideoCapture(video_path)
    writer = None

    try:

        if not cap.isOpened():
            raise RuntimeError("Cannot open input video.")

        # Add text prompt
        response = predictor.handle_request(
            request=dict(
                type="add_prompt",
                session_id=session_id,
                frame_index=0,
                text=prompt
            )
        )

        outputs = response["outputs"]

        print("Output keys:", outputs.keys())
        print("Detected objects:", outputs["out_obj_ids"])
        print("Number of masks:", len(outputs["out_binary_masks"]))
        print("Confidence scores:", outputs.get("out_probs"))

        # Video properties
        fps = cap.get(cv2.CAP_PROP_FPS)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        total_frames = int(
            cap.get(cv2.CAP_PROP_FRAME_COUNT)
        )

        writer = cv2.VideoWriter(
            output_path,
            cv2.VideoWriter_fourcc(*"mp4v"),
            fps,
            (width, height)
        )

        if not writer.isOpened():
            raise RuntimeError("Cannot create output video.")

        print(f"Prompt: {prompt}")
        print(f"Resolution: {width} x {height}")
        print(f"FPS: {fps}")
        print(f"Total frames: {total_frames}")

        # Run video tracking
        predictions = predictor.handle_stream_request(
            request=dict(
                type="propagate_in_video",
                session_id=session_id,
                propagation_direction="forward"
            )
        )

        next_frame = 0

        for response in tqdm(
            predictions,
            total=total_frames,
            desc="Tracking cracks"
        ):

            frame_idx = response["frame_index"]

            if frame_idx < next_frame:
                continue

            while next_frame <= frame_idx:

                success, frame = cap.read()

                if not success:
                    break

                if next_frame == frame_idx:
                    frame = draw_predictions(
                        frame,
                        response["outputs"]
                    )

                writer.write(frame)
                next_frame += 1

            if not success:
                break

        # Preserve remaining frames
        while True:
            success, frame = cap.read()

            if not success:
                break

            writer.write(frame)

    finally:

        cap.release()

        if writer is not None:
            writer.release()

        predictor.handle_request(
            request=dict(
                type="close_session",
                session_id=session_id
            )
        )

    print(f"Output saved to: {output_path}")


if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="Zero-shot crack tracking with SAM 3"
    )

    parser.add_argument(
        "--input",
        required=True,
        help="Path to input video"
    )

    parser.add_argument(
        "--output",
        default=None,
        help="Path to output video"
    )

    parser.add_argument(
        "--prompt",
        default="crack",
        help="SAM 3 text prompt"
    )

    args = parser.parse_args()

    if args.output is None:
        args.output = (
            f"outputs/{Path(args.input).stem}_tracked.mp4"
        )

    process_video(
        args.input,
        args.output,
        args.prompt
    )
