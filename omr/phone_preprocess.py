"""Praproses khusus foto HP: normalisasi pencahayaan (anti-bayangan) & binarisasi adaptif.

Jalur scan flatbed 1-bit TIDAK melewati modul ini sehingga hasil flatbed 100% tetap sama.
"""

from __future__ import annotations

import cv2
import numpy as np


def is_binary_scan(gray: np.ndarray) -> bool:
    """Deteksi apakah gambar berasal dari scan 1-bit/biner (flatbed/ADF) vs foto kamera."""
    sample = gray[::16, ::16]
    uniq = np.unique(sample)
    return 2 <= len(uniq) <= 4 and int(uniq[0]) <= 10 and int(uniq[-1]) >= 245


def normalize_illumination(gray: np.ndarray) -> np.ndarray:
    """Hilangkan bayangan & pencahayaan tidak merata pada foto HP dengan pembagian latar belakang."""
    h, w = gray.shape
    # Ukuran kernel latar belakang sekitar ~1/18 lebar gambar (harus ganjil, minimal 31)
    k = max(31, int(min(h, w) / 18) | 1)
    if k > 151:
        k = 151
    # Estimasi warna kertas (background) dengan dilasi ringan + Gaussian blur besar
    bg = cv2.GaussianBlur(gray, (k, k), 0)
    bg_safe = np.maximum(bg.astype(np.float32), 1.0)
    norm = np.clip((gray.astype(np.float32) / bg_safe) * 245.0, 0, 255).astype(np.uint8)

    # Kontras lokal halus agar arsiran pensil tetap jelas
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    return clahe.apply(norm)


def binarize_phone_photo(gray: np.ndarray) -> np.ndarray:
    """Binarisasi adaptif tahan bayangan untuk foto kamera HP (hasil: tinta = 255, kertas = 0)."""
    norm = normalize_illumination(gray)
    blur = cv2.GaussianBlur(norm, (3, 3), 0)
    h, w = gray.shape
    block = max(25, (int(min(h, w) / 45) | 1))
    if block > 61:
        block = 61
    inv = cv2.adaptiveThreshold(
        blur,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV,
        block,
        14,
    )
    return inv
