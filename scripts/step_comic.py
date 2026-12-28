"""SNS 인스타툰/웹툰·카드뉴스 하이브리드 생성기 (Gemini 순수 그림 + Pillow 편집형 표지/말풍선/SFX/세로 스크롤본)."""

from __future__ import annotations

import argparse
import json
import math
import shutil
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

from schemas.comic import BubblePosition, BubbleStyle, CardLayout, CardTheme, ComicPanel, ComicStoryboard, ComicTrack
from schemas.storyboard import AudioStrategy, Cut, Storyboard
from scripts.character_forge import resolve_anchor_image
from scripts.comic_themes import render_chat_ui_panel, render_magazine_note_panel
from scripts.config import (
    CUT_MAX_SCHEMA_SEC,
    CUT_MIN_SCHEMA_SEC,
    FONTS_DIR,
    SHORTS_MAX_DURATION_SEC,
    SHORTS_MIN_DURATION_SEC,
    SUBTITLE_MAX_CHARS_PER_LINE,
    SUBTITLE_MAX_LINES,
    ContentStyle,
    get_run_dir,
    load_config,
    resolve_visual_style_bible,
)
from scripts.step4_audio import HIGHLIGHT_PATTERN
from scripts.step4_image import ImageGenError, generate_cut_image

RAW_PANELS_REL = Path("01_raw_panels")
FINAL_PANELS_REL = Path("02_final_panels")
NAVY_DARK = (20, 25, 38, 255)
INK_BLACK = (18, 20, 28, 255)


class ComicError(RuntimeError):
    """SNS 만화 생성/합성 실패."""


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    digits = hex_color.strip().lstrip("#")
    return (int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16))


def _load_font(fonts_dir: Path, preferred: tuple[str, ...], size: int) -> ImageFont.FreeTypeFont:
    for name in preferred:
        candidate = fonts_dir / name
        if candidate.is_file():
            return ImageFont.truetype(str(candidate), size)
    for candidate in sorted(fonts_dir.iterdir()):
        if candidate.is_file() and candidate.suffix.lower() in {".otf", ".ttf", ".ttc"}:
            return ImageFont.truetype(str(candidate), size)
    raise ComicError(f"한글 폰트를 찾을 수 없습니다: {fonts_dir}")


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    lines: list[str] = []
    for raw_line in text.splitlines():
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        words = raw_line.split(" ")
        cur = ""
        for word in words:
            trial = word if not cur else f"{cur} {word}"
            bbox = draw.textbbox((0, 0), trial, font=font)
            if bbox[2] - bbox[0] <= max_width or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = word
        if cur:
            lines.append(cur)
    return lines


def _draw_cover_gradient(canvas: Image.Image, box: tuple[int, int, int, int]) -> None:
    x0, y0, x1, y1 = box
    h = y1 - y0
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    top_h = int(h * 0.48)
    for dy in range(top_h):
        alpha = int(225 * (1.0 - dy / max(1, top_h)) ** 1.15)
        od.line([(x0, y0 + dy), (x1, y0 + dy)], fill=(15, 20, 34, alpha))
    bot_h = int(h * 0.19)
    for dy in range(bot_h):
        alpha = int(210 * (dy / max(1, bot_h)) ** 1.1)
        od.line([(x0, y1 - bot_h + dy), (x1, y1 - bot_h + dy)], fill=(15, 20, 34, alpha))
    canvas.alpha_composite(overlay)


def _bubble_box(
    panel_box: tuple[int, int, int, int],
    bw: int,
    bh: int,
    position: BubblePosition,
    *,
    margin: int = 26,
) -> tuple[int, int, int, int]:
    px0, py0, px1, py1 = panel_box
    pw = px1 - px0
    if position == BubblePosition.top_left:
        bx0, by0 = px0 + margin, py0 + margin
    elif position == BubblePosition.top_right:
        bx0, by0 = px1 - bw - margin, py0 + margin
    elif position == BubblePosition.bottom_left:
        bx0, by0 = px0 + margin, py1 - bh - margin - 20
    elif position == BubblePosition.bottom_right:
        bx0, by0 = px1 - bw - margin, py1 - bh - margin - 20
    else:
        bx0, by0 = px0 + (pw - bw) // 2, py1 - bh - margin - 18
    return (bx0, by0, bx0 + bw, by0 + bh)


def _draw_speech_bubble(
    draw: ImageDraw.ImageDraw,
    panel_box: tuple[int, int, int, int],
    text: str,
    position: BubblePosition,
    style: BubbleStyle,
    font: ImageFont.FreeTypeFont,
) -> None:
    if not text.strip():
        return
    px0, py0, px1, py1 = panel_box
    pw = px1 - px0
    max_text_w = int(pw * 0.56)
    lines = _wrap_text(draw, text, font, max_text_w)
    if not lines:
        return

    line_bboxes = [draw.textbbox((0, 0), ln, font=font) for ln in lines]
    line_heights = [b[3] - b[1] for b in line_bboxes]
    line_widths = [b[2] - b[0] for b in line_bboxes]
    line_gap = 12
    pad_x = 46 if style == BubbleStyle.shout else 38
    pad_y = 34 if style == BubbleStyle.shout else 28
    bw = max(line_widths) + pad_x * 2
    bh = sum(line_heights) + line_gap * (len(lines) - 1) + pad_y * 2
    bx0, by0, bx1, by1 = _bubble_box(panel_box, bw, bh, position)
    cx, cy = (bx0 + bx1) / 2.0, (by0 + by1) / 2.0

    text_color = (20, 22, 30, 255)
    if style == BubbleStyle.shout:
        pts: list[tuple[float, float]] = []
        spikes = 18
        rx_out, ry_out = bw * 0.60, bh * 0.66
        rx_in, ry_in = bw * 0.45, bh * 0.50
        for i in range(spikes * 2):
            ang = math.pi * i / spikes
            rx = rx_out if i % 2 == 0 else rx_in
            ry = ry_out if i % 2 == 0 else ry_in
            pts.append((cx + rx * math.cos(ang), cy + ry * math.sin(ang)))
        shadow_pts = [(x + 6, y + 7) for x, y in pts]
        draw.polygon(shadow_pts, fill=(0, 0, 0, 110))
        draw.polygon(pts, fill=(255, 252, 232, 255), outline=INK_BLACK)
        # 굵은 외곽선 보강
        for i in range(len(pts)):
            draw.line([pts[i], pts[(i + 1) % len(pts)]], fill=INK_BLACK, width=5)
        text_color = (205, 24, 64, 255)
    elif style == BubbleStyle.thought:
        draw.ellipse([bx0 + 6, by0 + 7, bx1 + 6, by1 + 7], fill=(0, 0, 0, 95))
        draw.ellipse([bx0, by0, bx1, by1], fill=(255, 255, 255, 255), outline=INK_BLACK, width=5)
        # 구름 외곽 범프
        bump_r = 22
        for ang_deg in range(0, 360, 45):
            rad = math.radians(ang_deg)
            ox = cx + (bw * 0.44) * math.cos(rad)
            oy = cy + (bh * 0.44) * math.sin(rad)
            draw.ellipse([ox - bump_r, oy - bump_r, ox + bump_r, oy + bump_r], fill=(255, 255, 255, 255), outline=INK_BLACK, width=4)
        draw.ellipse([bx0 + 6, by0 + 6, bx1 - 6, by1 - 6], fill=(255, 255, 255, 255))
        dir_sign = 1 if position in {BubblePosition.top_left, BubblePosition.bottom_left} else -1
        for k, r in enumerate((13, 8)):
            ox = cx + dir_sign * (bw * 0.25 + k * 28)
            oy = by1 + 16 + k * 24
            draw.ellipse([ox - r, oy - r, ox + r, oy + r], fill=(255, 255, 255, 255), outline=INK_BLACK, width=4)
    else:
        if position in {BubblePosition.top_left, BubblePosition.bottom_left}:
            tail_pts = [(bx0 + bw * 0.56, by1 - 8), (bx0 + bw * 0.72, by1 - 8), (bx0 + bw * 0.80, by1 + 38)]
        elif position in {BubblePosition.top_right, BubblePosition.bottom_right}:
            tail_pts = [(bx0 + bw * 0.28, by1 - 8), (bx0 + bw * 0.44, by1 - 8), (bx0 + bw * 0.20, by1 + 38)]
        else:
            tail_pts = [(cx - 18, by0 + 6), (cx + 18, by0 + 6), (cx, by0 - 32)]

        draw.rounded_rectangle([bx0 + 6, by0 + 7, bx1 + 6, by1 + 7], radius=46, fill=(0, 0, 0, 105))
        draw.polygon(tail_pts, fill=(255, 255, 255, 255), outline=INK_BLACK)
        draw.line([tail_pts[0], tail_pts[2], tail_pts[1]], fill=INK_BLACK, width=5)
        draw.rounded_rectangle([bx0, by0, bx1, by1], radius=46, fill=(255, 255, 255, 255), outline=INK_BLACK, width=6)
        # 꼬리 접합선 제거
        draw.line([(tail_pts[0][0] + 4, tail_pts[0][1] + 5), (tail_pts[1][0] - 4, tail_pts[1][1] + 5)], fill=(255, 255, 255, 255), width=10)

    cur_y = by0 + pad_y
    for ln, b, lh in zip(lines, line_bboxes, line_heights, strict=True):
        lw = b[2] - b[0]
        tx = bx0 + (bw - lw) // 2 - b[0]
        ty = cur_y - b[1]
        draw.text((tx, ty), ln, font=font, fill=text_color)
        cur_y += lh + line_gap


def _draw_sfx(
    canvas: Image.Image,
    panel_box: tuple[int, int, int, int],
    sfx_text: str,
    position: BubblePosition,
    accent_rgb: tuple[int, int, int],
    font: ImageFont.FreeTypeFont,
) -> None:
    if not sfx_text.strip():
        return
    tmp = Image.new("RGBA", (420, 180), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    bbox = td.textbbox((0, 0), sfx_text, font=font, stroke_width=12)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx = (420 - tw) // 2 - bbox[0]
    ty = (180 - th) // 2 - bbox[1]
    td.text((tx, ty), sfx_text, font=font, fill=(255, 255, 255, 255), stroke_width=12, stroke_fill=(255, 255, 255, 255))
    td.text((tx, ty), sfx_text, font=font, fill=(*accent_rgb, 255), stroke_width=5, stroke_fill=INK_BLACK)

    angle = -11 if position in {BubblePosition.top_left, BubblePosition.bottom_left} else 10
    rotated = tmp.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    px0, py0, px1, py1 = panel_box
    rw, rh = rotated.size
    if position == BubblePosition.top_left:
        x, y = px0 + 14, py0 + 24
    elif position == BubblePosition.top_right:
        x, y = px1 - rw - 14, py0 + 24
    elif position == BubblePosition.bottom_left:
        x, y = px0 + 14, py1 - rh - 24
    elif position == BubblePosition.bottom_right:
        x, y = px1 - rw - 14, py1 - rh - 24
    else:
        x, y = px0 + (px1 - px0 - rw) // 2, py0 + 24
    canvas.alpha_composite(rotated, (int(x), int(y)))


def _draw_progress_dots(
    draw: ImageDraw.ImageDraw,
    right_x: int,
    center_y: int,
    page_idx: int,
    total_pages: int,
    accent_rgb: tuple[int, int, int],
) -> None:
    dot_r = 7
    gap = 12
    total_w = total_pages * (dot_r * 2) + max(0, total_pages - 1) * gap
    start_x = right_x - total_w
    for i in range(1, total_pages + 1):
        cx = start_x + (i - 1) * (dot_r * 2 + gap) + dot_r
        color = (*accent_rgb, 255) if i == page_idx else (95, 106, 128, 255)
        if i == page_idx:
            draw.rounded_rectangle([cx - dot_r - 3, center_y - dot_r, cx + dot_r + 3, center_y + dot_r], radius=dot_r, fill=color)
        else:
            draw.ellipse([cx - dot_r, center_y - dot_r, cx + dot_r, center_y + dot_r], fill=color)


def render_comic_panel(
    raw_image_path: Path,
    panel: ComicPanel,
    *,
    canvas_size: tuple[int, int] = (1080, 1350),
    accent_hex: str = "#FFE64C",
    page_idx: int = 1,
    total_pages: int = 6,
    out_path: Path,
    fonts_dir: Path = FONTS_DIR,
) -> Path:
    """인기 웹툰·카드뉴스 하이브리드 규격(상단 히어로 카드 + 대형 말풍선/효과음 + 하단 떡밥 브릿지)으로 합성한다."""
    w, h = canvas_size
    accent_rgb = _hex_to_rgb(panel.panel_accent_hex or accent_hex)
    canvas = Image.new("RGBA", (w, h), (247, 248, 251, 255))
    draw = ImageDraw.Draw(canvas)

    font_headline = _load_font(fonts_dir, ("BlackHanSans-Regular.ttf", "DoHyeon-Regular.ttf", "Pretendard-Bold.otf"), 92)
    font_headline_sub = _load_font(fonts_dir, ("BlackHanSans-Regular.ttf", "DoHyeon-Regular.ttf", "Pretendard-Bold.otf"), 86)
    font_hero = _load_font(fonts_dir, ("BlackHanSans-Regular.ttf", "Pretendard-Bold.otf"), 70)
    font_badge = _load_font(fonts_dir, ("Pretendard-Bold.otf", "DoHyeon-Regular.ttf"), 27)
    font_caption = _load_font(fonts_dir, ("Pretendard-Bold.otf", "DoHyeon-Regular.ttf"), 30)
    font_bubble = _load_font(fonts_dir, ("Pretendard-Bold.otf", "DoHyeon-Regular.ttf"), 42)
    font_sfx = _load_font(fonts_dir, ("BlackHanSans-Regular.ttf", "DoHyeon-Regular.ttf"), 68)
    font_bridge = _load_font(fonts_dir, ("Pretendard-Bold.otf", "DoHyeon-Regular.ttf"), 28)

    outer_pad = 24
    if panel.is_cover:
        box = (outer_pad, outer_pad, w - outer_pad, h - outer_pad)
        with Image.open(raw_image_path) as raw_img:
            fitted = ImageOps.fit(raw_img.convert("RGB"), (box[2] - box[0], box[3] - box[1]), Image.Resampling.LANCZOS)
        canvas.paste(fitted, (box[0], box[1]))
        _draw_cover_gradient(canvas, box)
        draw = ImageDraw.Draw(canvas)
        draw.rectangle(box, outline=INK_BLACK, width=6)

        y_cursor = box[1] + 58
        if panel.badge_text.strip():
            bb = draw.textbbox((0, 0), panel.badge_text, font=font_badge)
            bw, bh = (bb[2] - bb[0]) + 46, (bb[3] - bb[1]) + 22
            bx0 = (w - bw) // 2
            draw.rounded_rectangle([bx0, y_cursor, bx0 + bw, y_cursor + bh], radius=999, fill=(*accent_rgb, 255), outline=INK_BLACK, width=4)
            draw.text((bx0 + 23 - bb[0], y_cursor + 11 - bb[1]), panel.badge_text, font=font_badge, fill=INK_BLACK)
            y_cursor += bh + 34

        if panel.headline_line1.strip():
            b1 = draw.textbbox((0, 0), panel.headline_line1, font=font_headline)
            tx1 = (w - (b1[2] - b1[0])) // 2 - b1[0]
            draw.text((tx1, y_cursor - b1[1]), panel.headline_line1, font=font_headline, fill=(*accent_rgb, 255), stroke_width=9, stroke_fill=INK_BLACK)
            y_cursor += (b1[3] - b1[1]) + 20

        if panel.headline_line2.strip():
            b2 = draw.textbbox((0, 0), panel.headline_line2, font=font_headline_sub)
            tx2 = (w - (b2[2] - b2[0])) // 2 - b2[0]
            draw.text((tx2, y_cursor - b2[1]), panel.headline_line2, font=font_headline_sub, fill=(255, 255, 255, 255), stroke_width=9, stroke_fill=INK_BLACK)
            y_cursor += (b2[3] - b2[1]) + 30

        if panel.caption_text.strip():
            sb = draw.textbbox((0, 0), panel.caption_text, font=font_caption)
            sw, sh = (sb[2] - sb[0]) + 44, (sb[3] - sb[1]) + 22
            sx0 = (w - sw) // 2
            draw.rounded_rectangle([sx0, y_cursor, sx0 + sw, y_cursor + sh], radius=14, fill=(15, 20, 34, 215), outline=(*accent_rgb, 255), width=3)
            draw.text((sx0 + 22 - sb[0], y_cursor + 11 - sb[1]), panel.caption_text, font=font_caption, fill=(255, 255, 255, 255))

        cta_text = panel.next_hook.strip() or panel.footer_note.strip()
        if cta_text:
            fb = draw.textbbox((0, 0), cta_text, font=font_caption)
            cw, ch = (fb[2] - fb[0]) + 60, (fb[3] - fb[1]) + 30
            cx0 = (w - cw) // 2
            cy0 = box[3] - ch - 42
            draw.rounded_rectangle([cx0, cy0, cx0 + cw, cy0 + ch], radius=999, fill=(*accent_rgb, 255), outline=INK_BLACK, width=5)
            draw.text((cx0 + 30 - fb[0], cy0 + 15 - fb[1]), cta_text, font=font_caption, fill=INK_BLACK)
    else:
        has_hero = bool(panel.hero_stat.strip() or panel.caption_text.strip())
        hero_h = 228 if (panel.hero_stat.strip() and has_hero) else (120 if has_hero else 0)
        footer_h = 74
        top_y = outer_pad

        if hero_h:
            hdr_box = (outer_pad, top_y, w - outer_pad, top_y + hero_h)
            draw.rounded_rectangle(hdr_box, radius=24, fill=NAVY_DARK)
            # 좌측 액센트 바
            draw.rounded_rectangle([hdr_box[0], hdr_box[1], hdr_box[0] + 14, hdr_box[3]], radius=8, fill=(*accent_rgb, 255))

            if panel.hero_stat.strip():
                badge_label = panel.badge_text.strip() or f"POINT {page_idx - 1:02d}"
                bb = draw.textbbox((0, 0), badge_label, font=font_badge)
                bw, bh = (bb[2] - bb[0]) + 32, (bb[3] - bb[1]) + 16
                bx0, by0 = hdr_box[0] + 38, hdr_box[1] + 24
                draw.rounded_rectangle([bx0, by0, bx0 + bw, by0 + bh], radius=999, fill=(*accent_rgb, 255))
                draw.text((bx0 + 16 - bb[0], by0 + 8 - bb[1]), badge_label, font=font_badge, fill=INK_BLACK)

                _draw_progress_dots(draw, hdr_box[2] - 34, by0 + bh // 2, page_idx, total_pages, accent_rgb)

                # 초대형 핵심 수치/키워드
                hb = draw.textbbox((0, 0), panel.hero_stat, font=font_hero)
                hy = hdr_box[1] + 82 - hb[1]
                draw.text((hdr_box[0] + 38 - hb[0], hy), panel.hero_stat, font=font_hero, fill=(*accent_rgb, 255))

                if panel.caption_text.strip():
                    cb = draw.textbbox((0, 0), panel.caption_text, font=font_caption)
                    cy = hdr_box[3] - 34 - (cb[3] - cb[1]) - cb[1]
                    draw.text((hdr_box[0] + 38 - cb[0], cy), panel.caption_text, font=font_caption, fill=(232, 238, 248, 255))
            else:
                cb = draw.textbbox((0, 0), panel.caption_text, font=font_caption)
                draw.text((hdr_box[0] + 38 - cb[0], hdr_box[1] + (hero_h - (cb[3] - cb[1])) // 2 - cb[1]), panel.caption_text, font=font_caption, fill=(255, 255, 255, 255))
                _draw_progress_dots(draw, hdr_box[2] - 34, hdr_box[1] + hero_h // 2, page_idx, total_pages, accent_rgb)
            top_y += hero_h + 18

        art_box = (outer_pad, top_y, w - outer_pad, h - outer_pad - footer_h)
        with Image.open(raw_image_path) as raw_img:
            fitted = ImageOps.fit(raw_img.convert("RGB"), (art_box[2] - art_box[0], art_box[3] - art_box[1]), Image.Resampling.LANCZOS)
        canvas.paste(fitted, (art_box[0], art_box[1]))
        draw = ImageDraw.Draw(canvas)
        draw.rectangle(art_box, outline=INK_BLACK, width=5)

        if panel.sfx_text.strip():
            _draw_sfx(canvas, art_box, panel.sfx_text, panel.sfx_position, accent_rgb, font_sfx)
            draw = ImageDraw.Draw(canvas)

        if panel.speech_bubble.strip():
            _draw_speech_bubble(draw, art_box, panel.speech_bubble, panel.bubble_position, panel.bubble_style, font_bubble)

        # 하단 호기심 브릿지 / 떡밥 바
        bar_box = (outer_pad, art_box[3] + 12, w - outer_pad, h - outer_pad)
        bridge_text = panel.next_hook.strip() or panel.footer_note.strip()
        is_hook = bool(panel.next_hook.strip())
        draw.rounded_rectangle(bar_box, radius=14, fill=NAVY_DARK if is_hook else (232, 236, 244, 255))
        if bridge_text:
            fb = draw.textbbox((0, 0), bridge_text, font=font_bridge)
            fy = bar_box[1] + (bar_box[3] - bar_box[1] - (fb[3] - fb[1])) // 2 - fb[1]
            draw.text((bar_box[0] + 24 - fb[0], fy), bridge_text, font=font_bridge, fill=(*accent_rgb, 255) if is_hook else (55, 62, 74, 255))

        page_label = f"{page_idx}/{total_pages}"
        pb = draw.textbbox((0, 0), page_label, font=font_badge)
        py = bar_box[1] + (bar_box[3] - bar_box[1] - (pb[3] - pb[1])) // 2 - pb[1]
        draw.text((bar_box[2] - 24 - (pb[2] - pb[0]) - pb[0], py), page_label, font=font_badge, fill=(255, 255, 255, 255) if is_hook else INK_BLACK)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_path, format="PNG")
    return out_path


def _build_contact_sheet(panel_paths: list[Path], out_path: Path, canvas_size: tuple[int, int]) -> Path:
    cols = 3
    rows = max(1, math.ceil(len(panel_paths) / cols))
    tw = 360
    th = int(round(tw * canvas_size[1] / canvas_size[0]))
    gap = 14
    sheet = Image.new("RGB", (cols * tw + (cols + 1) * gap, rows * th + (rows + 1) * gap), (20, 24, 34))
    for idx, p in enumerate(panel_paths):
        with Image.open(p) as img:
            thumb = img.convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
        x = gap + (idx % cols) * (tw + gap)
        y = gap + (idx // cols) * (th + gap)
        sheet.paste(thumb, (x, y))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="JPEG", quality=92)
    return out_path


def _build_webtoon_scroll(panel_paths: list[Path], panels: list[ComicPanel], out_path: Path) -> Path:
    """네이버/카카오 웹툰식 세로 스크롤 합본(컷별 여백 호흡 조절)을 생성한다."""
    images: list[Image.Image] = []
    gaps: list[int] = []
    width = 1080
    total_h = 0
    for idx, (path, panel) in enumerate(zip(panel_paths, panels, strict=False)):
        img = Image.open(path).convert("RGB")
        if img.width != width:
            new_h = int(round(img.height * width / img.width))
            img = img.resize((width, new_h), Image.Resampling.LANCZOS)
        gap = 0 if idx == 0 else max(0, int(panel.scroll_gap_before_px))
        gaps.append(gap)
        total_h += gap + img.height
        images.append(img)

    scroll = Image.new("RGB", (width, max(1, total_h)), (255, 255, 255))
    y = 0
    for img, gap in zip(images, gaps, strict=True):
        y += gap
        scroll.paste(img, (0, y))
        y += img.height
        img.close()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    scroll.save(out_path, format="JPEG", quality=88)
    return out_path


def _render_split_webtoon_panel(
    sub_raw_paths: list[Path],
    panel: ComicPanel,
    *,
    canvas_size: tuple[int, int] = (1080, 1350),
    accent_hex: str = "#FFE64C",
    page_idx: int = 1,
    total_pages: int = 4,
    out_path: Path,
    fonts_dir: Path = FONTS_DIR,
) -> Path:
    """트랙 A: 1페이지 2컷 수직 분할 스토리 웹툰(카드뉴스 헤더 제거)."""
    w, h = canvas_size
    accent_rgb = _hex_to_rgb(panel.panel_accent_hex or accent_hex)
    canvas = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    draw = ImageDraw.Draw(canvas)

    font_bubble = _load_font(fonts_dir, ("Pretendard-Bold.otf", "DoHyeon-Regular.ttf"), 38)
    font_narr = _load_font(fonts_dir, ("Pretendard-Bold.otf", "DoHyeon-Regular.ttf"), 28)
    font_sfx = _load_font(fonts_dir, ("BlackHanSans-Regular.ttf", "DoHyeon-Regular.ttf"), 62)
    font_footer = _load_font(fonts_dir, ("Pretendard-Bold.otf", "DoHyeon-Regular.ttf"), 25)

    pad = 24
    gutter = 22
    footer_h = 72
    n_subs = max(1, len(panel.sub_panels))
    avail_h = h - pad * 2 - footer_h - 14 - gutter * (n_subs - 1)
    cut_h = avail_h // n_subs

    for i, sub in enumerate(panel.sub_panels):
        y0 = pad + i * (cut_h + gutter)
        art_box = (pad, y0, w - pad, y0 + cut_h)
        raw_p = sub_raw_paths[i]
        with Image.open(raw_p) as raw_img:
            fitted = ImageOps.fit(raw_img.convert("RGB"), (art_box[2] - art_box[0], art_box[3] - art_box[1]), Image.Resampling.LANCZOS)
        canvas.paste(fitted, (art_box[0], art_box[1]))
        draw = ImageDraw.Draw(canvas)
        draw.rectangle(art_box, outline=INK_BLACK, width=5)

        if sub.narration_box.strip():
            nb = draw.textbbox((0, 0), sub.narration_box, font=font_narr)
            nw, nh = (nb[2] - nb[0]) + 34, (nb[3] - nb[1]) + 20
            nx0 = (art_box[2] - nw - 18) if sub.bubble_position == BubblePosition.top_left else (art_box[0] + 18)
            ny0 = art_box[1] + 18
            draw.rectangle([nx0, ny0, nx0 + nw, ny0 + nh], fill=(255, 252, 238, 245), outline=INK_BLACK, width=4)
            draw.text((nx0 + 17 - nb[0], ny0 + 10 - nb[1]), sub.narration_box, font=font_narr, fill=INK_BLACK)

        if sub.sfx_text.strip():
            _draw_sfx(canvas, art_box, sub.sfx_text, sub.sfx_position, accent_rgb, font_sfx)
            draw = ImageDraw.Draw(canvas)

        if sub.speech_bubble.strip():
            _draw_speech_bubble(draw, art_box, sub.speech_bubble, sub.bubble_position, sub.bubble_style, font_bubble)

    # 고대비 하단 다음 장 예고 티저 바
    bar_box = (pad, h - pad - footer_h, w - pad, h - pad)
    draw.rounded_rectangle(bar_box, radius=16, fill=NAVY_DARK)
    badge_label = "NEXT >" if page_idx < total_pages else "SAVE!"
    font_badge = _load_font(fonts_dir, ("Pretendard-Bold.otf", "DoHyeon-Regular.ttf"), 24)
    font_hook = _load_font(fonts_dir, ("Pretendard-Bold.otf", "DoHyeon-Regular.ttf"), 29)
    bb = draw.textbbox((0, 0), badge_label, font=font_badge)
    bw, bh = (bb[2] - bb[0]) + 30, (bb[3] - bb[1]) + 16
    bx0 = bar_box[0] + 18
    by0 = bar_box[1] + (footer_h - bh) // 2
    draw.rounded_rectangle([bx0, by0, bx0 + bw, by0 + bh], radius=999, fill=(*accent_rgb, 255))
    draw.text((bx0 + 15 - bb[0], by0 + 8 - bb[1]), badge_label, font=font_badge, fill=INK_BLACK)

    hook_txt = (panel.next_hook.strip() or panel.footer_note.strip()).rstrip(">").strip()
    if hook_txt:
        hb = draw.textbbox((0, 0), hook_txt, font=font_hook)
        draw.text(
            (bx0 + bw + 20 - hb[0], bar_box[1] + (footer_h - (hb[3] - hb[1])) // 2 - hb[1]),
            hook_txt,
            font=font_hook,
            fill=(255, 255, 255, 255),
        )
    page_label = f"{page_idx}/{total_pages}"
    pb = draw.textbbox((0, 0), page_label, font=font_footer)
    draw.text(
        (bar_box[2] - 24 - (pb[2] - pb[0]) - pb[0], bar_box[1] + (footer_h - (pb[3] - pb[1])) // 2 - pb[1]),
        page_label,
        font=font_footer,
        fill=(*accent_rgb, 255),
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_path, format="PNG")
    return out_path


def _draw_highlighted_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    base_fill: tuple[int, int, int, int],
    accent_fill: tuple[int, int, int, int],
) -> None:
    """숫자+단위 및 작은따옴표 강조어를 포인트 컬러로 인라인 강조 렌더링한다."""
    x, y = xy
    cursor = 0
    for match in HIGHLIGHT_PATTERN.finditer(text):
        if match.start() > cursor:
            plain = text[cursor : match.start()]
            draw.text((x, y), plain, font=font, fill=base_fill)
            x += draw.textlength(plain, font=font)
        token = match.group(0)
        if len(token) >= 2 and token[0] in {"'", "‘"} and token[-1] in {"'", "’"}:
            token = token[1:-1]
        draw.text((x, y), token, font=font, fill=accent_fill)
        x += draw.textlength(token, font=font)
        cursor = match.end()
    if cursor < len(text):
        draw.text((x, y), text[cursor:], font=font, fill=base_fill)


def _render_info_card_panel(
    raw_image_path: Path | None,
    panel: ComicPanel,
    *,
    canvas_size: tuple[int, int] = (1080, 1350),
    accent_hex: str = "#2EE59D",
    page_idx: int = 1,
    total_pages: int = 4,
    out_path: Path,
    fonts_dir: Path = FONTS_DIR,
) -> Path:
    """트랙 B: 토스 스타일 4종 동적 레이아웃 카드뉴스(big_stat/compare/warning_ox/checklist) + 인라인 키워드 강조."""
    w, h = canvas_size
    accent_rgb = _hex_to_rgb(panel.panel_accent_hex or accent_hex)
    accent_text_rgb = (210, 42, 76, 255) if (panel.panel_accent_hex or "").upper() == "#FF3B6B" else (14, 138, 92, 255)
    canvas = Image.new("RGBA", (w, h), (244, 246, 251, 255))
    draw = ImageDraw.Draw(canvas)

    font_hero = _load_font(fonts_dir, ("BlackHanSans-Regular.ttf", "Pretendard-Bold.otf"), 64)
    font_big_stat = _load_font(fonts_dir, ("BlackHanSans-Regular.ttf", "Pretendard-Bold.otf"), 96)
    font_badge = _load_font(fonts_dir, ("Pretendard-Bold.otf", "DoHyeon-Regular.ttf"), 25)
    font_sub = _load_font(fonts_dir, ("Pretendard-Bold.otf", "DoHyeon-Regular.ttf"), 29)
    font_row_title = _load_font(fonts_dir, ("Pretendard-Bold.otf", "DoHyeon-Regular.ttf"), 34)
    font_row_val = _load_font(fonts_dir, ("BlackHanSans-Regular.ttf", "Pretendard-Bold.otf"), 44)
    font_row_detail = _load_font(fonts_dir, ("Pretendard-Bold.otf", "DoHyeon-Regular.ttf"), 27)
    font_ox = _load_font(fonts_dir, ("BlackHanSans-Regular.ttf", "Pretendard-Bold.otf"), 46)

    pad = 28
    hero_h = 206
    hdr_box = (pad, pad, w - pad, pad + hero_h)
    draw.rounded_rectangle(hdr_box, radius=26, fill=NAVY_DARK)
    draw.rounded_rectangle([hdr_box[0], hdr_box[1], hdr_box[0] + 14, hdr_box[3]], radius=8, fill=(*accent_rgb, 255))

    badge_label = panel.badge_text.strip() or f"GUIDE {page_idx - 1:02d}"
    bb = draw.textbbox((0, 0), badge_label, font=font_badge)
    bw, bh = (bb[2] - bb[0]) + 32, (bb[3] - bb[1]) + 16
    bx0, by0 = hdr_box[0] + 40, hdr_box[1] + 22
    draw.rounded_rectangle([bx0, by0, bx0 + bw, by0 + bh], radius=999, fill=(*accent_rgb, 255))
    draw.text((bx0 + 16 - bb[0], by0 + 8 - bb[1]), badge_label, font=font_badge, fill=INK_BLACK)
    _draw_progress_dots(draw, hdr_box[2] - 32, by0 + bh // 2, page_idx, total_pages, accent_rgb)

    hb = draw.textbbox((0, 0), panel.hero_stat or panel.caption_text, font=font_hero)
    draw.text((hdr_box[0] + 40 - hb[0], hdr_box[1] + 78 - hb[1]), panel.hero_stat or panel.caption_text, font=font_hero, fill=(*accent_rgb, 255))
    if panel.hero_stat and panel.caption_text.strip():
        cb = draw.textbbox((0, 0), panel.caption_text, font=font_sub)
        draw.text((hdr_box[0] + 40 - cb[0], hdr_box[3] - 28 - (cb[3] - cb[1]) - cb[1]), panel.caption_text, font=font_sub, fill=(226, 232, 245, 255))

    cur_top = hdr_box[3] + 22
    if panel.show_visual_banner and raw_image_path is not None and raw_image_path.is_file():
        vis_h = 240
        vis_box = (pad, cur_top, w - pad, cur_top + vis_h)
        with Image.open(raw_image_path) as raw_img:
            fitted = ImageOps.fit(raw_img.convert("RGB"), (vis_box[2] - vis_box[0], vis_box[3] - vis_box[1]), Image.Resampling.LANCZOS)
        mask = Image.new("L", (vis_box[2] - vis_box[0], vis_box[3] - vis_box[1]), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, vis_box[2] - vis_box[0], vis_box[3] - vis_box[1]], radius=22, fill=255)
        canvas.paste(fitted, (vis_box[0], vis_box[1]), mask)
        draw = ImageDraw.Draw(canvas)
        draw.rounded_rectangle(vis_box, radius=22, outline=INK_BLACK, width=4)
        cur_top = vis_box[3] + 22

    footer_h = 74
    area_bottom = h - pad - footer_h - 18

    # big_stat 레이아웃: 상단 초대형 숫자 히어로 카드
    if panel.card_layout == CardLayout.big_stat and panel.big_stat_value.strip():
        stat_h = 290
        sbox = (pad, cur_top, w - pad, cur_top + stat_h)
        draw.rounded_rectangle(sbox, radius=28, fill=(255, 255, 255, 255), outline=(*accent_rgb, 255), width=5)
        vb = draw.textbbox((0, 0), panel.big_stat_value, font=font_big_stat)
        vx = sbox[0] + ((sbox[2] - sbox[0]) - (vb[2] - vb[0])) // 2 - vb[0]
        vy = sbox[1] + 58 - vb[1]
        draw.text((vx, vy), panel.big_stat_value, font=font_big_stat, fill=NAVY_DARK)
        if panel.big_stat_label.strip():
            lb = draw.textbbox((0, 0), panel.big_stat_label, font=font_row_title)
            lx = sbox[0] + ((sbox[2] - sbox[0]) - (lb[2] - lb[0])) // 2 - lb[0]
            draw.text((lx, sbox[3] - 60 - (lb[3] - lb[1]) - lb[1]), panel.big_stat_label, font=font_row_title, fill=(*accent_text_rgb[:3], 255))
        cur_top = sbox[3] + 26

    # 정보 카드 목록 영역
    avail_h = max(120, area_bottom - cur_top)
    n_rows = max(1, len(panel.info_rows))
    row_gap = 22
    row_h = min(285, (avail_h - row_gap * (n_rows - 1)) // n_rows)
    total_cards_h = row_h * n_rows + row_gap * (n_rows - 1)
    cur_y = cur_top + max(0, (avail_h - total_cards_h) // 2)

    for row in panel.info_rows:
        row_rgb = _hex_to_rgb(row.highlight_hex) if row.highlight_hex else accent_rgb
        rbox = (pad, cur_y, w - pad, cur_y + row_h)
        tag_raw = row.tag.strip()
        is_warn = panel.card_layout == CardLayout.warning_ox and any(tag_raw.startswith(k) for k in ("X", "함정", "주의", "탈락", "예외"))
        is_ok = panel.card_layout == CardLayout.warning_ox and any(tag_raw.startswith(k) for k in ("O", "방어", "정답", "필수", "혜택", "확대"))

        if is_warn:
            card_bg, card_outline, bar_rgb, hl_rgba = (255, 245, 247, 255), (255, 179, 196, 255), (255, 59, 107), (205, 24, 64, 255)
        elif is_ok:
            card_bg, card_outline, bar_rgb, hl_rgba = (240, 253, 247, 255), (134, 239, 195, 255), (22, 163, 106), (12, 128, 82, 255)
        else:
            card_bg, card_outline, bar_rgb, hl_rgba = (255, 255, 255, 255), (212, 220, 234, 255), row_rgb, (*accent_text_rgb[:3], 255)

        draw.rounded_rectangle([rbox[0] + 4, rbox[1] + 5, rbox[2] + 4, rbox[3] + 5], radius=24, fill=(18, 22, 34, 24))
        draw.rounded_rectangle(rbox, radius=24, fill=card_bg, outline=card_outline, width=4)
        draw.rounded_rectangle([rbox[0], rbox[1], rbox[0] + 14, rbox[3]], radius=8, fill=(*bar_rgb, 255))

        if row.before_text.strip() and row.after_text.strip():
            tb = draw.textbbox((0, 0), row.title, font=font_row_title)
            draw.text((rbox[0] + 40 - tb[0], rbox[1] + 30 - tb[1]), row.title, font=font_row_title, fill=NAVY_DARK)

            mid_y = rbox[1] + row_h // 2 + 8
            bef_box = (rbox[0] + 40, mid_y - 40, rbox[0] + 392, mid_y + 40)
            aft_box = (rbox[0] + 476, mid_y - 42, rbox[2] - 34, mid_y + 42)
            draw.rounded_rectangle(bef_box, radius=16, fill=(230, 235, 244, 255))
            bb1 = draw.textbbox((0, 0), row.before_text.strip(), font=font_row_title)
            draw.text((bef_box[0] + (bef_box[2] - bef_box[0] - (bb1[2] - bb1[0])) // 2 - bb1[0], mid_y - (bb1[3] - bb1[1]) // 2 - bb1[1]), row.before_text.strip(), font=font_row_title, fill=(92, 100, 118, 255))

            arw = draw.textbbox((0, 0), ">>>", font=font_badge)
            draw.text((rbox[0] + 408, mid_y - (arw[3] - arw[1]) // 2 - arw[1]), ">>>", font=font_badge, fill=(*bar_rgb, 255))

            draw.rounded_rectangle(aft_box, radius=16, fill=NAVY_DARK)
            ab = draw.textbbox((0, 0), row.after_text.strip(), font=font_row_val)
            draw.text((aft_box[0] + (aft_box[2] - aft_box[0] - (ab[2] - ab[0])) // 2 - ab[0], mid_y - (ab[3] - ab[1]) // 2 - ab[1]), row.after_text.strip(), font=font_row_val, fill=(*bar_rgb, 255))

            if row.detail.strip():
                db = draw.textbbox((0, 0), row.detail, font=font_row_detail)
                _draw_highlighted_text(draw, (rbox[0] + 40 - db[0], rbox[3] - 28 - (db[3] - db[1]) - db[1]), row.detail, font_row_detail, (78, 86, 102, 255), hl_rgba)
        else:
            badge_w = 102
            tag_label = ("X" if is_warn else ("O" if is_ok else (tag_raw or "V"))) if panel.card_layout == CardLayout.warning_ox else (tag_raw or "V")
            tag_font = font_ox if (is_warn or is_ok) else font_row_val
            tag_text_fill = (255, 255, 255, 255) if (is_warn or is_ok) else INK_BLACK
            tag_box = (rbox[0] + 36, rbox[1] + (row_h - badge_w) // 2, rbox[0] + 36 + badge_w, rbox[1] + (row_h + badge_w) // 2)
            draw.rounded_rectangle(tag_box, radius=22, fill=(*bar_rgb, 255))
            gb = draw.textbbox((0, 0), tag_label, font=tag_font)
            draw.text((tag_box[0] + (badge_w - (gb[2] - gb[0])) // 2 - gb[0], tag_box[1] + (badge_w - (gb[3] - gb[1])) // 2 - gb[1]), tag_label, font=tag_font, fill=tag_text_fill)

            tx = tag_box[2] + 34
            max_tx_w = rbox[2] - 32 - tx
            title_lines = _wrap_text(draw, row.title, font_row_title, max_tx_w)
            detail_lines = _wrap_text(draw, row.detail, font_row_detail, max_tx_w) if row.detail.strip() else []
            title_h = sum(draw.textbbox((0, 0), ln, font=font_row_title)[3] - draw.textbbox((0, 0), ln, font=font_row_title)[1] for ln in title_lines) + 8 * max(0, len(title_lines) - 1)
            detail_h = sum(draw.textbbox((0, 0), ln, font=font_row_detail)[3] - draw.textbbox((0, 0), ln, font=font_row_detail)[1] for ln in detail_lines) + 8 * max(0, len(detail_lines) - 1)
            block_h = title_h + (16 + detail_h if detail_lines else 0)
            ty = rbox[1] + (row_h - block_h) // 2
            for ln in title_lines:
                lb = draw.textbbox((0, 0), ln, font=font_row_title)
                _draw_highlighted_text(draw, (tx - lb[0], ty - lb[1]), ln, font_row_title, NAVY_DARK, hl_rgba)
                ty += (lb[3] - lb[1]) + 8
            if detail_lines:
                ty += 8
                for ln in detail_lines:
                    db = draw.textbbox((0, 0), ln, font=font_row_detail)
                    _draw_highlighted_text(draw, (tx - db[0], ty - db[1]), ln, font_row_detail, (72, 80, 96, 255), hl_rgba)
                    ty += (db[3] - db[1]) + 8
        cur_y += row_h + row_gap

    # 하단 액션 바
    bar_box = (pad, h - pad - footer_h, w - pad, h - pad)
    draw.rounded_rectangle(bar_box, radius=16, fill=NAVY_DARK)
    badge_txt = "NEXT >" if page_idx < total_pages else "SAVE!"
    b2 = draw.textbbox((0, 0), badge_txt, font=font_badge)
    b2w, b2h = (b2[2] - b2[0]) + 28, (b2[3] - b2[1]) + 14
    b2x = bar_box[0] + 18
    b2y = bar_box[1] + (footer_h - b2h) // 2
    draw.rounded_rectangle([b2x, b2y, b2x + b2w, b2y + b2h], radius=999, fill=(*accent_rgb, 255))
    draw.text((b2x + 14 - b2[0], b2y + 7 - b2[1]), badge_txt, font=font_badge, fill=INK_BLACK)

    hook_txt = (panel.next_hook.strip() or panel.footer_note.strip()).rstrip(">").strip()
    if hook_txt:
        fb = draw.textbbox((0, 0), hook_txt, font=font_sub)
        draw.text((b2x + b2w + 20 - fb[0], bar_box[1] + (footer_h - (fb[3] - fb[1])) // 2 - fb[1]), hook_txt, font=font_sub, fill=(255, 255, 255, 255))
    page_label = f"{page_idx}/{total_pages}"
    pb = draw.textbbox((0, 0), page_label, font=font_badge)
    draw.text((bar_box[2] - 24 - (pb[2] - pb[0]) - pb[0], bar_box[1] + (footer_h - (pb[3] - pb[1])) // 2 - pb[1]), page_label, font=font_badge, fill=(*accent_rgb, 255))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_path, format="PNG")
    return out_path


def _resolve_cast_ref_paths(anchor_ids: list[str], *, fallback: Path | None = None) -> list[Path]:
    """캐릭터 ID 목록을 중복 제거된 참조 이미지 경로 목록으로 변환한다."""
    paths: list[Path] = []
    seen: set[Path] = set()
    for aid in anchor_ids:
        resolved = resolve_anchor_image(aid)
        if resolved is not None and resolved.is_file():
            key = resolved.resolve()
            if key not in seen:
                paths.append(resolved)
                seen.add(key)
    if not paths and fallback is not None and fallback.is_file():
        paths.append(fallback)
    return paths


def _generate_raw_if_needed(
    *,
    raw_path: Path,
    prompt: str,
    need_gen: bool,
    aspect_ratio: str,
    ref_image_path: Path | None = None,
    ref_image_paths: list[Path] | None = None,
    resolved_key: str,
    resolved_model: str,
    client: Any | None,
    label: str,
) -> None:
    if need_gen:
        try:
            generate_cut_image(
                prompt,
                raw_path,
                api_key=resolved_key,
                model_name=resolved_model,
                aspect_ratio=aspect_ratio,
                ref_image_path=ref_image_path,
                ref_image_paths=ref_image_paths,
                client=client,
            )
        except ImageGenError as exc:
            raise ComicError(f"만화 컷 생성 실패({label}): {exc}") from exc
        print(f"[OK] {label} 원화 생성 완료: {raw_path}")
    elif raw_path.is_file():
        print(f"[SKIP] {label} 기존 원화 재사용")


def generate_comic(
    run_id: str,
    *,
    runs_dir: Path | None = None,
    only_panels: list[str] | None = None,
    force: bool = False,
    api_key: str | None = None,
    model_name: str | None = None,
    fonts_dir: Path = FONTS_DIR,
    client: Any | None = None,
) -> dict[str, Any]:
    """comic_storyboard.json 기반으로 원화 생성·편집형 합성·콘택트 시트·세로 스크롤본을 출력한다."""
    cfg = load_config()
    resolved_key = (cfg.gemini_api_key if api_key is None else api_key).strip()
    resolved_model = (cfg.gemini_image_model if model_name is None else model_name).strip()
    target_set = {p.strip() for p in only_panels if p.strip()} if only_panels else None

    run_dir = get_run_dir(run_id, runs_dir=runs_dir)
    board_path = run_dir / "comic_storyboard.json"
    if not board_path.is_file():
        raise ComicError(f"만화 스토리보드 파일이 없습니다: {board_path}")
    board = ComicStoryboard.model_validate(json.loads(board_path.read_text(encoding="utf-8")))

    raw_dir = run_dir / RAW_PANELS_REL
    final_dir = run_dir / FINAL_PANELS_REL
    raw_dir.mkdir(parents=True, exist_ok=True)
    final_dir.mkdir(parents=True, exist_ok=True)

    style_bible = board.visual_style_bible.strip() or resolve_visual_style_bible(board.visual_style)
    default_anchor_ids = board.effective_anchor_ids()
    first_raw_path: Path | None = None
    if default_anchor_ids:
        first_raw_path = resolve_anchor_image(default_anchor_ids[0])
    final_paths: list[Path] = []
    rendered_panels: list[ComicPanel] = []
    total = len(board.panels)

    use_char_ref = board.track != ComicTrack.info_cardnews
    avatar_left = raw_dir / "avatar_left.png"
    avatar_right = raw_dir / "avatar_right.png"
    if first_raw_path is not None and default_anchor_ids:
        anchor_dir = first_raw_path.parent
        if not avatar_left.is_file() and (anchor_dir / "avatar_left.png").is_file():
            avatar_left = anchor_dir / "avatar_left.png"
        if not avatar_right.is_file() and (anchor_dir / "avatar_right.png").is_file():
            avatar_right = anchor_dir / "avatar_right.png"
    for idx, panel in enumerate(board.panels, start=1):
        out_png = final_dir / f"{panel.panel_id}.png"
        if board.card_theme in {CardTheme.magazine_note, CardTheme.chat_ui}:
            if board.card_theme == CardTheme.magazine_note:
                render_magazine_note_panel(
                    panel,
                    canvas_size=board.aspect.canvas_size,
                    accent_hex=board.accent_color_hex,
                    page_idx=idx,
                    total_pages=total,
                    out_path=out_png,
                    fonts_dir=fonts_dir,
                )
            else:
                render_chat_ui_panel(
                    panel,
                    canvas_size=board.aspect.canvas_size,
                    accent_hex=board.accent_color_hex,
                    page_idx=idx,
                    total_pages=total,
                    out_path=out_png,
                    fonts_dir=fonts_dir,
                    avatar_left_path=avatar_left if avatar_left.is_file() else None,
                    avatar_right_path=avatar_right if avatar_right.is_file() else None,
                )
            final_paths.append(out_png)
            rendered_panels.append(panel)
            continue
        if panel.sub_panels:
            sub_raw_paths: list[Path] = []
            for sub in panel.sub_panels:
                sub_raw = raw_dir / f"{panel.panel_id}_{sub.sub_id}.jpg"
                need_gen = (target_set is None or panel.panel_id in target_set) and (
                    force or not sub_raw.is_file()
                ) and not (panel.locked and sub_raw.is_file())
                prompt_parts = [style_bible, sub.visual_prompt.strip(), "no text, no Korean text, no speech bubbles, no watermarks"]
                cut_cast_ids = board.effective_anchor_ids(sub.cast_anchor_ids or panel.cast_anchor_ids)
                ref_paths = _resolve_cast_ref_paths(cut_cast_ids, fallback=first_raw_path) if use_char_ref else []
                if ref_paths:
                    prompt_parts.append("Keep the exact same characters, faces, and outfits as the reference image.")
                _generate_raw_if_needed(
                    raw_path=sub_raw,
                    prompt=" ".join(p for p in prompt_parts if p),
                    need_gen=need_gen,
                    aspect_ratio="16:9",
                    ref_image_paths=ref_paths or None,
                    resolved_key=resolved_key,
                    resolved_model=resolved_model,
                    client=client,
                    label=f"{panel.panel_id}_{sub.sub_id}",
                )
                sub_raw_paths.append(sub_raw)
            if all(p.is_file() for p in sub_raw_paths):
                _render_split_webtoon_panel(
                    sub_raw_paths,
                    panel,
                    canvas_size=board.aspect.canvas_size,
                    accent_hex=board.accent_color_hex,
                    page_idx=idx,
                    total_pages=total,
                    out_path=out_png,
                    fonts_dir=fonts_dir,
                )
                final_paths.append(out_png)
                rendered_panels.append(panel)
            continue

        if panel.info_rows and not panel.show_visual_banner:
            _render_info_card_panel(
                None,
                panel,
                canvas_size=board.aspect.canvas_size,
                accent_hex=board.accent_color_hex,
                page_idx=idx,
                total_pages=total,
                out_path=out_png,
                fonts_dir=fonts_dir,
            )
            final_paths.append(out_png)
            rendered_panels.append(panel)
            continue

        raw_path = raw_dir / f"{panel.panel_id}.jpg"
        need_gen = (target_set is None or panel.panel_id in target_set) and (
            force or not raw_path.is_file()
        ) and not (panel.locked and raw_path.is_file())
        prompt_parts = [style_bible, panel.visual_prompt.strip(), "no text, no Korean text, no speech bubbles, no watermarks"]
        panel_cast_ids = board.effective_anchor_ids(panel.cast_anchor_ids)
        ref_paths = _resolve_cast_ref_paths(panel_cast_ids, fallback=first_raw_path) if use_char_ref else []
        if ref_paths:
            prompt_parts.append("Keep the exact same protagonist character design, hair, face, and outfit as the reference image.")
        _generate_raw_if_needed(
            raw_path=raw_path,
            prompt=" ".join(p for p in prompt_parts if p),
            need_gen=need_gen,
            aspect_ratio=("16:9" if panel.info_rows else board.aspect.gemini_aspect_ratio),
            ref_image_paths=ref_paths or None,
            resolved_key=resolved_key,
            resolved_model=resolved_model,
            client=client,
            label=panel.panel_id,
        )

        if first_raw_path is None and raw_path.is_file():
            first_raw_path = raw_path

        if raw_path.is_file():
            if panel.info_rows:
                _render_info_card_panel(
                    raw_path,
                    panel,
                    canvas_size=board.aspect.canvas_size,
                    accent_hex=board.accent_color_hex,
                    page_idx=idx,
                    total_pages=total,
                    out_path=out_png,
                    fonts_dir=fonts_dir,
                )
            else:
                render_comic_panel(
                    raw_path,
                    panel,
                    canvas_size=board.aspect.canvas_size,
                    accent_hex=board.accent_color_hex,
                    page_idx=idx,
                    total_pages=total,
                    out_path=out_png,
                    fonts_dir=fonts_dir,
                )
            final_paths.append(out_png)
            rendered_panels.append(panel)

    contact_sheet = _build_contact_sheet(final_paths, final_dir / "contact_sheet.jpg", board.aspect.canvas_size)
    webtoon_scroll = _build_webtoon_scroll(final_paths, rendered_panels, final_dir / "webtoon_scroll.jpg")
    return {
        "final_panels": [str(p) for p in final_paths],
        "contact_sheet": str(contact_sheet),
        "webtoon_scroll": str(webtoon_scroll),
    }


def _wrap_subtitle_lines(text: str) -> list[str]:
    cleaned = " ".join(text.replace("\n", " ").split())
    if not cleaned:
        return []
    lines: list[str] = []
    cur = ""
    for word in cleaned.split(" "):
        trial = word if not cur else f"{cur} {word}"
        if len(trial) <= SUBTITLE_MAX_CHARS_PER_LINE:
            cur = trial
        else:
            if cur:
                lines.append(cur)
                if len(lines) >= SUBTITLE_MAX_LINES:
                    return lines
            cur = word[:SUBTITLE_MAX_CHARS_PER_LINE]
    if cur and len(lines) < SUBTITLE_MAX_LINES:
        lines.append(cur)
    return lines


def export_shorts_storyboard(run_id: str, *, runs_dir: Path | None = None) -> Path:
    """comic_storyboard.json을 9:16 쇼츠용 03_storyboard.json으로 변환하고 기존 원화를 images/로 재사용 복사한다 ($0)."""
    run_dir = get_run_dir(run_id, runs_dir=runs_dir)
    board_path = run_dir / "comic_storyboard.json"
    if not board_path.is_file():
        raise ComicError(f"만화 스토리보드 파일이 없습니다: {board_path}")
    board = ComicStoryboard.model_validate(json.loads(board_path.read_text(encoding="utf-8")))

    raw_dir = run_dir / RAW_PANELS_REL
    images_dir = run_dir / "04_assets" / "images"
    images_dir.mkdir(parents=True, exist_ok=True)

    raw_items: list[tuple[str, str, str, list[str], Path]] = []
    for panel in board.panels:
        if panel.sub_panels:
            for sub in panel.sub_panels:
                narration = " ".join(
                    p.strip() for p in (sub.narration_box, sub.speech_bubble.replace("\n", " ")) if p and p.strip()
                )
                cast_ids = board.effective_anchor_ids(sub.cast_anchor_ids or panel.cast_anchor_ids)
                raw_items.append(
                    (f"{panel.panel_id}_{sub.sub_id}", narration, sub.visual_prompt.strip(), cast_ids, raw_dir / f"{panel.panel_id}_{sub.sub_id}.jpg")
                )
        else:
            narration = " ".join(
                p.strip()
                for p in (
                    panel.headline_line1,
                    panel.headline_line2,
                    panel.caption_text,
                    panel.speech_bubble.replace("\n", " "),
                )
                if p and p.strip()
            )
            cast_ids = board.effective_anchor_ids(panel.cast_anchor_ids)
            raw_items.append((panel.panel_id, narration, panel.visual_prompt.strip(), cast_ids, raw_dir / f"{panel.panel_id}.jpg"))

    if not raw_items:
        raise ComicError("쇼츠로 변환할 컷이 없습니다.")

    target_total = max(SHORTS_MIN_DURATION_SEC + 2.0, min(SHORTS_MAX_DURATION_SEC - 2.0, len(raw_items) * 3.5))
    per_cut = round(max(CUT_MIN_SCHEMA_SEC, min(CUT_MAX_SCHEMA_SEC, target_total / len(raw_items))), 2)

    cuts: list[Cut] = []
    for idx, (_src_id, narration, prompt, cast_ids, src_img) in enumerate(raw_items, start=1):
        cut_id = f"cut_{idx:02d}"
        if src_img.is_file():
            shutil.copy2(src_img, images_dir / f"{cut_id}.jpg")
        cuts.append(
            Cut(
                cut_id=cut_id,
                duration_sec=per_cut,
                narration=narration or board.title,
                subtitle_lines=_wrap_subtitle_lines(narration or board.title),
                visual_prompt=prompt or "korean webtoon scene, no text",
                anchor_ids=cast_ids,
            )
        )

    hook = " ".join(p.strip() for p in (board.panels[0].headline_line1, board.panels[0].headline_line2) if p and p.strip()) or board.title
    sb = Storyboard(
        run_id=board.run_id,
        title=board.title,
        hook_text=hook,
        audio_strategy=AudioStrategy.local_tts,
        content_style=ContentStyle.story,
        visual_style_bible=board.visual_style_bible.strip() or resolve_visual_style_bible(board.visual_style),
        cuts=cuts,
    )
    out_path = run_dir / "03_storyboard.json"
    tmp_path = out_path.with_suffix(".json.tmp")
    tmp_path.write_text(sb.model_dump_json(indent=2) + "\n", encoding="utf-8")
    tmp_path.replace(out_path)
    return out_path


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="SNS 인스타툰/웹툰·캐러셀 만화 생성기")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--panels", help="쉼표로 구분된 panel_id 목록 (예: panel_02,panel_03)")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--model", help="이미지 생성 모델명 오버라이드")
    parser.add_argument("--export-shorts", action="store_true", help="기존 원화를 재사용해 03_storyboard.json(쇼츠용)으로 자동 변환")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    only_panels = [p.strip() for p in args.panels.split(",") if p.strip()] if args.panels else None
    try:
        if args.export_shorts:
            out_sb = export_shorts_storyboard(args.run_id)
            print(f"[ALL PASS] 쇼츠 스토리보드 변환 완료: {out_sb}")
            return 0
        result = generate_comic(args.run_id, only_panels=only_panels, force=args.force, model_name=args.model)
        print(f"[ALL PASS] 인스타툰 {len(result['final_panels'])}컷 생성 완료")
        print(f"[OK] 콘택트 시트: {result['contact_sheet']}")
        print(f"[OK] 세로 스크롤본: {result['webtoon_scroll']}")
        return 0
    except (ComicError, ValueError, OSError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
