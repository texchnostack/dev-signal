 #!/usr/bin/env python3
"""
Resize and compress local image files without modifying originals.

Examples:
  python3 resize_images.py ~/Pictures/iPhone --max-width 1600 --quality 82
  python3 resize_images.py ~/Pictures/iPhone --target-kb 500
  python3 resize_images.py ~/Pictures/iPhone -o ~/Desktop/resized --max-width 1200

For iPhone HEIC/HEIF files, install optional local support first:
  python3 -m pip install pillow pillow-heif
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Iterable

try:
    from PIL import Image, ImageOps
except ImportError:
    print(
        "Missing dependency: Pillow\n"
        "Install it locally with: python3 -m pip install pillow\n"
        "For iPhone HEIC/HEIF: python3 -m pip install pillow pillow-heif",
        file=sys.stderr,
    )
    raise SystemExit(1)

try:
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:
    register_heif_opener = None


SUPPORTED_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".tif",
    ".tiff",
    ".bmp",
    ".heic",
    ".heif",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Resize and reduce local image file sizes. Originals are left unchanged."
    )
    parser.add_argument("input", type=Path, help="Image file or folder of images to process.")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("resized_images"),
        help="Output folder. Default: resized_images",
    )
    parser.add_argument(
        "--max-width",
        type=int,
        default=1600,
        help="Maximum output width in pixels. Default: 1600",
    )
    parser.add_argument(
        "--max-height",
        type=int,
        default=1600,
        help="Maximum output height in pixels. Default: 1600",
    )
    parser.add_argument(
        "--quality",
        type=int,
        default=82,
        help="JPEG quality, 1-95. Lower means smaller files. Default: 82",
    )
    parser.add_argument(
        "--target-kb",
        type=int,
        default=None,
        help="Optional approximate maximum file size per image in KB.",
    )
    parser.add_argument(
        "--recursive",
        action="store_true",
        help="Process images in subfolders too.",
    )
    parser.add_argument(
        "--keep-metadata",
        action="store_true",
        help="Keep EXIF metadata. Default removes metadata to reduce file size and location leakage.",
    )
    return parser.parse_args()


def is_supported_image(path: Path) -> bool:
    return path.suffix.lower() in SUPPORTED_EXTENSIONS


def iter_image_paths(input_path: Path, recursive: bool) -> Iterable[Path]:
    if input_path.is_file():
        if is_supported_image(input_path):
            yield input_path
        return

    if not input_path.is_dir():
        return

    pattern = "**/*" if recursive else "*"
    for path in input_path.glob(pattern):
        if path.is_file() and is_supported_image(path):
            yield path


def get_output_path(input_path: Path, input_root: Path, output_root: Path) -> Path:
    if input_root.is_file():
        relative_path = Path(input_path.name)
    else:
        relative_path = input_path.relative_to(input_root)

    if input_path.suffix.lower() in {".heic", ".heif"}:
        relative_path = relative_path.with_suffix(".jpg")

    return output_root / relative_path


def resize_image(image: Image.Image, max_width: int, max_height: int) -> Image.Image:
    target_size = (max_width, max_height)
    try:
        resample = Image.Resampling.LANCZOS
    except AttributeError:
        resample = Image.LANCZOS
    return ImageOps.contain(image, target_size, resample)


def save_image(
    image: Image.Image,
    output_path: Path,
    original_format: str | None,
    quality: int,
    target_kb: int | None,
    keep_metadata: bool,
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_format = original_format or output_path.suffix.lstrip(".").upper()

    if output_format.lower() in {"jpg", "jpeg"}:
        output_format = "JPEG"
    elif output_format.lower() == "tif":
        output_format = "TIFF"
    elif output_format.lower() in {"heic", "heif"}:
        output_format = "JPEG"

    save_params: dict[str, object] = {}
    if output_format == "JPEG":
        image = image.convert("RGB")
        save_params["quality"] = quality
        save_params["optimize"] = True
        if keep_metadata and image.info.get("exif"):
            save_params["exif"] = image.info["exif"]
    elif output_format == "WEBP":
        save_params["quality"] = quality
        save_params["method"] = 6
    elif output_format == "PNG":
        save_params["optimize"] = True
    elif output_format in {"TIFF", "BMP", "HEIC", "HEIF"}:
        pass

    if target_kb and output_format in {"JPEG", "WEBP"}:
        from io import BytesIO

        target_bytes = target_kb * 1024
        best_quality = quality
        for attempt_quality in range(quality, 29, -5):
            buffer = BytesIO()
            save_params["quality"] = attempt_quality
            image.save(buffer, format=output_format, **save_params)
            if buffer.tell() <= target_bytes:
                best_quality = attempt_quality
                break
        save_params["quality"] = best_quality

    image.save(output_path, format=output_format, **save_params)


def process_image(
    input_path: Path,
    output_path: Path,
    max_width: int,
    max_height: int,
    quality: int,
    target_kb: int | None,
    keep_metadata: bool,
) -> None:
    try:
        with Image.open(input_path) as image:
            image = ImageOps.exif_transpose(image)
            resized = resize_image(image, max_width, max_height)
            save_image(
                resized,
                output_path,
                original_format=image.format,
                quality=quality,
                target_kb=target_kb,
                keep_metadata=keep_metadata,
            )
        print(f"Saved: {output_path}")
    except Exception as exc:
        print(f"Failed: {input_path} ({exc})", file=sys.stderr)


def main() -> None:
    args = parse_args()
    if not args.input.exists():
        print(f"Input not found: {args.input}", file=sys.stderr)
        raise SystemExit(1)

    image_paths = list(iter_image_paths(args.input, args.recursive))
    if not image_paths:
        print("No supported images found.")
        raise SystemExit(0)

    if any(path.suffix.lower() in {".heic", ".heif"} for path in image_paths) and register_heif_opener is None:
        print(
            "Found HEIC/HEIF files, but pillow-heif is not installed.\n"
            "Install it locally with: python3 -m pip install pillow-heif",
            file=sys.stderr,
        )
        raise SystemExit(1)

    output_root = args.output
    for image_path in image_paths:
        target_path = get_output_path(image_path, args.input, output_root)
        process_image(
            image_path,
            target_path,
            max_width=args.max_width,
            max_height=args.max_height,
            quality=args.quality,
            target_kb=args.target_kb,
            keep_metadata=args.keep_metadata,
        )


if __name__ == "__main__":
    main()
