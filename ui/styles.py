"""CSS mobile-first (360-430 px), tombol >=48 px, kontras WCAG AA, dan kartu status."""

from __future__ import annotations

import streamlit as st

PENCIL_PRESETS: dict[str, float] = {
    "Pensil tipis": 1.15,
    "Normal": 1.00,
    "Pensil tebal": 0.85,
}


def inject_mobile_css() -> None:
    """Suntikkan gaya antarmuka ramah HP dan desktop berstandar kontras WCAG AA."""
    st.markdown(
        """
        <style>
        /* Tata letak rapi tanpa scroll horizontal pada layar HP 360-430 px */
        .block-container {
            max-width: 960px;
            padding-top: 1.25rem;
            padding-bottom: 3rem;
            padding-left: 1rem;
            padding-right: 1rem;
        }
        /* Subjudul dengan kontras tinggi (WCAG AA >= 7:1 di atas putih) */
        .omr-subtitle {
            color: #374151;
            font-size: 0.98rem;
            line-height: 1.45;
            margin-top: -0.4rem;
            margin-bottom: 1rem;
        }
        /* Tombol ramah jari tinggi minimal 48px */
        div.stButton > button,
        div.stDownloadButton > button,
        div.stFormSubmitButton > button {
            min-height: 48px !important;
            border-radius: 10px !important;
            font-weight: 600 !important;
            font-size: 0.95rem !important;
        }
        /* Kartu status utama */
        .omr-card {
            background: #f8fafc;
            border: 1px solid #cbd5e1;
            border-radius: 12px;
            padding: 0.9rem 1rem;
            margin-bottom: 0.9rem;
            color: #111827;
        }
        .omr-card-warn {
            background: #fef2f2;
            border: 1px solid #fca5a5;
            color: #7f1d1d;
        }
        .omr-card-ok {
            background: #f0fdf4;
            border: 1px solid #86efac;
            color: #14532d;
        }
        .omr-badge {
            display: inline-block;
            padding: 0.2rem 0.55rem;
            border-radius: 999px;
            font-size: 0.82rem;
            font-weight: 600;
            background: #e2e8f0;
            color: #1e293b;
            margin-right: 0.35rem;
            margin-bottom: 0.25rem;
        }
        .omr-step-bar {
            display: flex;
            gap: 0.4rem;
            margin-bottom: 0.75rem;
        }
        .omr-step-pill {
            flex: 1;
            text-align: center;
            padding: 0.55rem 0.4rem;
            border-radius: 10px;
            font-weight: 600;
            font-size: 0.88rem;
            border: 1px solid #cbd5e1;
            background: #f8fafc;
            color: #334155;
        }
        .omr-step-active {
            background: #dc2626;
            border-color: #dc2626;
            color: #ffffff;
        }
        .omr-step-done {
            background: #ecfdf5;
            border-color: #6ee7b7;
            color: #065f46;
        }
        .omr-guide-box {
            background: #f8fafc;
            border: 1px dashed #94a3b8;
            border-radius: 12px;
            padding: 1rem;
            color: #1f2937;
            font-size: 0.92rem;
            line-height: 1.55;
        }
        @media (max-width: 640px) {
            .block-container {
                padding-left: 0.65rem;
                padding-right: 0.65rem;
            }
            .omr-step-pill {
                font-size: 0.82rem;
                padding: 0.5rem 0.25rem;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
