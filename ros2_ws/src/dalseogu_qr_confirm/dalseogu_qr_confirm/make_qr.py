from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np

from dalseogu_qr_confirm.qr_payload import make_escort_qr_payload


def make_qr_image(payload: str, scale: int, border: int) -> np.ndarray:
    encoder = cv2.QRCodeEncoder_create()
    qr = encoder.encode(payload)
    if len(qr.shape) == 3:
        qr = cv2.cvtColor(qr, cv2.COLOR_BGR2GRAY)
    qr = cv2.resize(
        qr,
        None,
        fx=scale,
        fy=scale,
        interpolation=cv2.INTER_NEAREST,
    )
    qr = cv2.copyMakeBorder(
        qr,
        border,
        border,
        border,
        border,
        cv2.BORDER_CONSTANT,
        value=255,
    )
    return qr


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate UAV escort QR image.")
    parser.add_argument("--request-id", default=None)
    parser.add_argument("--user-id", default=None)
    parser.add_argument("--code", default=None)
    parser.add_argument("--output", required=True)
    parser.add_argument("--scale", type=int, default=12)
    parser.add_argument("--border", type=int, default=48)
    args = parser.parse_args()

    if not args.request_id and not args.code:
        raise SystemExit("--request-id or --code is required")
    payload = make_escort_qr_payload(args.request_id, args.user_id, args.code)
    image = make_qr_image(payload, scale=args.scale, border=args.border)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(output), image):
        raise RuntimeError(f"failed to write QR image: {output}")
    print(payload)
    print(output)


if __name__ == "__main__":
    main()
