"""정보형 카드뉴스 모던 테마 렌더러 (magazine_note · chat_ui, 순수 Pillow / $0)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from schemas.comic import CardLayout, ComicPanel
from scripts.config import FONTS_DIR
from scripts.step4_audio import HIGHLIGHT_PATTERN

INK = (24, 26, 32, 255)
MUTED = (98, 104, 118, 255)
CREAM_BG = (250, 248, 242, 255)
PAPER_WHITE = (255, 255, 255, 255)
GRID_DOT = (224, 219, 206, 255)
CORAL = (232, 69, 90, 255)
CORAL_SOFT = (255, 241, 243, 255)
MINT = (16, 163, 110, 255)
MINT_SOFT = (237, 251, 245, 255)
YELLOW_HL = (255, 232, 92, 255)
YELLOW_SOFT = (255, 249, 214, 255)
BLUE_SOFT = (238, 244, 255, 255)
CHAT_BG = (186, 206, 224, 255)
KAKAO_YELLOW = (254, 229, 0, 255)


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
    raise RuntimeError(f"한글 폰트를 찾을 수 없습니다: {fonts_dir}")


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


def _safe_display(text: str) -> str:
    return text.replace("·", " / ")


def _text_size(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> tuple[int, int, int, int]:
    return draw.textbbox((0, 0), text, font=font)


def _draw_highlighted_runs(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    font: ImageFont.FreeTypeFont,
    base_fill: tuple[int, int, int, int],
    hl_text_fill: tuple[int, int, int, int],
    hl_bg_fill: tuple[int, int, int, int] | None = None,
) -> None:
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
        tw = draw.textlength(token, font=font)
        if hl_bg_fill is not None:
            bb = draw.textbbox((x, y), token, font=font)
            draw.rounded_rectangle([bb[0] - 4, bb[3] - 13, bb[2] + 4, bb[3] + 2], radius=4, fill=hl_bg_fill)
        draw.text((x, y), token, font=font, fill=hl_text_fill)
        x += tw
        cursor = match.end()
    if cursor < len(text):
        draw.text((x, y), text[cursor:], font=font, fill=base_fill)


def _draw_dot_paper(canvas: Image.Image) -> None:
    draw = ImageDraw.Draw(canvas)
    w, h = canvas.size
    step = 44
    for y in range(28, h, step):
        for x in range(28, w, step):
            draw.ellipse([x - 1, y - 1, x + 1, y + 1], fill=GRID_DOT)


def _draw_stamp(canvas: Image.Image, text: str, xy: tuple[int, int], color: tuple[int, int, int, int], font: ImageFont.FreeTypeFont, angle: int = -10) -> None:
    tmp = Image.new("RGBA", (220, 120), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    bb = td.textbbox((0, 0), text, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    bw, bh = tw + 34, th + 22
    bx0, by0 = (220 - bw) // 2, (120 - bh) // 2
    td.rounded_rectangle([bx0, by0, bx0 + bw, by0 + bh], radius=12, fill=(255, 255, 255, 225), outline=color, width=5)
    td.text((bx0 + 17 - bb[0], by0 + 11 - bb[1]), text, font=font, fill=color)
    rot = tmp.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    canvas.alpha_composite(rot, xy)


def _draw_receipt_card(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    title: str,
    subtitle: str,
    panel: ComicPanel,
    fonts_dir: Path,
) -> None:
    x0, y0, x1, y1 = box
    w = x1 - x0
    tooth = 18
    tooth_h = 14

    font_title = _load_font(fonts_dir, ("BlackHanSans-Regular.ttf", "Pretendard-Bold.otf"), 44)
    font_meta = _load_font(fonts_dir, ("Pretendard-Bold.otf",), 24)
    font_item = _load_font(fonts_dir, ("Pretendard-Bold.otf",), 30)
    font_val = _load_font(fonts_dir, ("Pretendard-Bold.otf",), 30)
    font_det = _load_font(fonts_dir, ("Pretendard-Bold.otf",), 24)

    # 그림자 + 톱니형 영수증 실루엣
    poly: list[tuple[int, int]] = []
    cur_x = x0
    up = True
    while cur_x < x1:
        poly.append((cur_x, y0 if up else y0 + tooth_h))
        cur_x = min(x1, cur_x + tooth)
        up = not up
    poly.append((x1, y0 if up else y0 + tooth_h))
    cur_x = x1
    down = True
    while cur_x > x0:
        poly.append((cur_x, y1 if down else y1 - tooth_h))
        cur_x = max(x0, cur_x - tooth)
        down = not down
    poly.append((x0, y1 if down else y1 - tooth_h))

    shadow = [(px + 6, py + 8) for px, py in poly]
    draw.polygon(shadow, fill=(20, 24, 34, 38))
    draw.polygon(poly, fill=PAPER_WHITE, outline=(198, 202, 210, 255))

    pad_x = 46
    cy = y0 + 50
    label = "TAX CHECK RECEIPT"
    lb = _text_size(draw, label, font_meta)
    draw.text((x0 + (w - (lb[2] - lb[0])) // 2 - lb[0], cy - lb[1]), label, font=font_meta, fill=MUTED)
    cy += (lb[3] - lb[1]) + 16

    tb = _text_size(draw, _safe_display(title), font_title)
    draw.text((x0 + (w - (tb[2] - tb[0])) // 2 - tb[0], cy - tb[1]), _safe_display(title), font=font_title, fill=INK)
    cy += (tb[3] - tb[1]) + 14

    if subtitle.strip():
        sb = _text_size(draw, subtitle, font_meta)
        draw.text((x0 + (w - (sb[2] - sb[0])) // 2 - sb[0], cy - sb[1]), subtitle, font=font_meta, fill=MUTED)
        cy += (sb[3] - sb[1]) + 20

    def _dashed(yy: int) -> None:
        dx = x0 + pad_x
        while dx < x1 - pad_x:
            draw.line([(dx, yy), (min(dx + 12, x1 - pad_x), yy)], fill=(170, 174, 184, 255), width=2)
            dx += 20

    _dashed(cy)
    cy += 26

    # 컬럼 헤더
    draw.text((x0 + pad_x, cy), "항목 / 체크 내용", font=font_meta, fill=MUTED)
    rh = _text_size(draw, "구분 / 한도", font_meta)
    draw.text((x1 - pad_x - (rh[2] - rh[0]), cy), "구분 / 한도", font=font_meta, fill=MUTED)
    cy += 42
    _dashed(cy)
    cy += 26

    max_rows = max(1, len(panel.info_rows))
    barcode_zone = 152
    avail_rows_h = max(180, (y1 - barcode_zone) - cy)
    row_step = min(140, avail_rows_h // max_rows)

    for row in panel.info_rows:
        right_val = row.after_text.strip() or row.tag.strip() or "필수"
        rvb = _text_size(draw, right_val, font_val)
        rx = x1 - pad_x - (rvb[2] - rvb[0]) - rvb[0]
        val_color = CORAL if any(k in right_val for k in ("-", "주의", "누락", "X", "0원")) else (MINT if any(k in right_val for k in ("5년", "O", "공제", "환급")) else INK)
        draw.text((rx, cy), right_val, font=font_val, fill=val_color)

        max_title_w = (x1 - pad_x - (rvb[2] - rvb[0]) - 24) - (x0 + pad_x)
        t_lines = _wrap_text(draw, row.title, font_item, max_title_w)
        ty = cy
        for ln in t_lines[:2]:
            draw.text((x0 + pad_x, ty), ln, font=font_item, fill=INK)
            lb2 = _text_size(draw, ln, font_item)
            ty += (lb2[3] - lb2[1]) + 8

        if row.detail.strip():
            d_lines = _wrap_text(draw, row.detail, font_det, (x1 - pad_x) - (x0 + pad_x))
            for ln in d_lines[:2]:
                draw.text((x0 + pad_x, ty + 2), ln, font=font_det, fill=MUTED)
                db = _text_size(draw, ln, font_det)
                ty += (db[3] - db[1]) + 6
        cy += row_step
        _dashed(cy - 18)

    # 하단 합계 배지 + 바코드
    total_y = y1 - 146
    draw.rectangle([x0 + pad_x, total_y, x1 - pad_x, total_y + 58], fill=YELLOW_SOFT, outline=INK, width=2)
    summary_left = panel.big_stat_label.strip() or "핵심 결론"
    summary_right = panel.big_stat_value.strip() or "직접 제출 필수!"
    slb = _text_size(draw, summary_left, font_meta)
    srb = _text_size(draw, summary_right, font_item)
    draw.text((x0 + pad_x + 18, total_y + (58 - (slb[3] - slb[1])) // 2 - slb[1]), summary_left, font=font_meta, fill=INK)
    draw.text((x1 - pad_x - 18 - (srb[2] - srb[0]) - srb[0], total_y + (58 - (srb[3] - srb[1])) // 2 - srb[1]), summary_right, font=font_item, fill=CORAL)

    # 미니 바코드
    bc_y0, bc_y1 = y1 - 74, y1 - 36
    bx = x0 + 130
    pattern = [4, 2, 6, 3, 2, 5, 4, 2, 3, 6, 2, 4, 5, 2, 3, 4, 2, 6, 3, 2, 5, 2, 4, 3, 6, 2, 4, 2, 5, 3]
    idx = 0
    while bx < x1 - 130:
        bw = pattern[idx % len(pattern)]
        if idx % 2 == 0:
            draw.rectangle([bx, bc_y0, bx + bw, bc_y1], fill=INK)
        bx += bw + 4
        idx += 1


def _draw_cheat_sheet_grid(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    panel: ComicPanel,
    fonts_dir: Path,
) -> None:
    x0, y0, x1, y1 = box
    cols, rows_n = 2, 2
    gap = 22
    cw = (x1 - x0 - gap) // cols
    ch = (y1 - y0 - gap) // rows_n
    washes = [MINT_SOFT, YELLOW_SOFT, CORAL_SOFT, BLUE_SOFT]
    accents = [MINT, (217, 155, 0, 255), CORAL, (37, 99, 235, 255)]

    font_num = _load_font(fonts_dir, ("BlackHanSans-Regular.ttf", "Pretendard-Bold.otf"), 44)
    font_title = _load_font(fonts_dir, ("Pretendard-Bold.otf",), 32)
    font_det = _load_font(fonts_dir, ("Pretendard-Bold.otf",), 25)
    font_tag = _load_font(fonts_dir, ("Pretendard-Bold.otf",), 22)

    for i, row in enumerate(panel.info_rows[:4]):
        r, c = divmod(i, 2)
        cx0 = x0 + c * (cw + gap)
        cy0 = y0 + r * (ch + gap)
        cx1, cy1 = cx0 + cw, cy0 + ch

        draw.rounded_rectangle([cx0 + 5, cy0 + 6, cx1 + 5, cy1 + 6], radius=22, fill=(24, 26, 32, 22))
        draw.rounded_rectangle([cx0, cy0, cx1, cy1], radius=22, fill=washes[i % 4], outline=INK, width=4)

        num_txt = f"{i + 1:02d}"
        nb = _text_size(draw, num_txt, font_num)
        draw.text((cx0 + 28 - nb[0], cy0 + 24 - nb[1]), num_txt, font=font_num, fill=accents[i % 4])

        if row.tag.strip():
            tb = _text_size(draw, row.tag, font_tag)
            tw, th = (tb[2] - tb[0]) + 22, (tb[3] - tb[1]) + 12
            tx0 = cx1 - 24 - tw
            draw.rounded_rectangle([tx0, cy0 + 28, tx0 + tw, cy0 + 28 + th], radius=999, fill=PAPER_WHITE, outline=accents[i % 4], width=2)
            draw.text((tx0 + 11 - tb[0], cy0 + 28 + 6 - tb[1]), row.tag, font=font_tag, fill=accents[i % 4])

        cur_y = cy0 + 96
        for ln in _wrap_text(draw, row.title, font_title, cw - 52)[:2]:
            draw.text((cx0 + 26, cur_y), ln, font=font_title, fill=INK)
            lb = _text_size(draw, ln, font_title)
            cur_y += (lb[3] - lb[1]) + 10

        cur_y += 10
        draw.line([(cx0 + 26, cur_y), (cx1 - 26, cur_y)], fill=(195, 198, 206, 255), width=2)
        cur_y += 18

        if row.detail.strip():
            for ln in _wrap_text(draw, row.detail, font_det, cw - 52)[:4]:
                _draw_highlighted_runs(draw, (cx0 + 26, cur_y), ln, font_det, (58, 64, 78, 255), INK, YELLOW_HL if i != 2 else None)
                db = _text_size(draw, ln, font_det)
                cur_y += (db[3] - db[1]) + 10


def render_magazine_note_panel(
    panel: ComicPanel,
    *,
    canvas_size: tuple[int, int] = (1080, 1350),
    accent_hex: str = "#FFE64C",
    page_idx: int = 1,
    total_pages: int = 7,
    out_path: Path,
    fonts_dir: Path = FONTS_DIR,
) -> Path:
    """방안 1: 밝은 크림 종이 · 매거진 그리드 · 형광펜 · 스탬프 · 영수증 · 2×2 치트시트 테마."""
    w, h = canvas_size
    accent_rgb = _hex_to_rgb(panel.panel_accent_hex or accent_hex)
    accent_rgba = (*accent_rgb, 255)
    canvas = Image.new("RGBA", (w, h), CREAM_BG)
    _draw_dot_paper(canvas)
    draw = ImageDraw.Draw(canvas)

    font_mast = _load_font(fonts_dir, ("Pretendard-Bold.otf",), 24)
    font_h1 = _load_font(fonts_dir, ("BlackHanSans-Regular.ttf", "Pretendard-Bold.otf"), 98)
    font_h2 = _load_font(fonts_dir, ("BlackHanSans-Regular.ttf", "Pretendard-Bold.otf"), 88)
    font_hero = _load_font(fonts_dir, ("BlackHanSans-Regular.ttf", "Pretendard-Bold.otf"), 66)
    font_big = _load_font(fonts_dir, ("BlackHanSans-Regular.ttf", "Pretendard-Bold.otf"), 102)
    font_sub = _load_font(fonts_dir, ("Pretendard-Bold.otf",), 30)
    font_title = _load_font(fonts_dir, ("Pretendard-Bold.otf",), 34)
    font_det = _load_font(fonts_dir, ("Pretendard-Bold.otf",), 27)
    font_stamp = _load_font(fonts_dir, ("BlackHanSans-Regular.ttf", "Pretendard-Bold.otf"), 38)

    pad = 54
    # 상단 매거진 마스트헤드
    left_mast = panel.badge_text.strip() or "MONEY CLINIC · NOTE"
    right_mast = f"{page_idx:02d} / {total_pages:02d}"
    draw.text((pad, 44), left_mast, font=font_mast, fill=INK)
    rmb = _text_size(draw, right_mast, font_mast)
    draw.text((w - pad - (rmb[2] - rmb[0]), 44), right_mast, font=font_mast, fill=MUTED)
    draw.line([(pad, 88), (w - pad, 88)], fill=INK, width=3)

    if panel.is_cover:
        # 커버 에디토리얼 타이포그래피
        tag = "EDITOR'S SUMMARY NOTE"
        tb = _text_size(draw, tag, font_mast)
        tag_w = (tb[2] - tb[0]) + 44
        draw.rounded_rectangle([pad, 136, pad + tag_w, 184], radius=999, fill=INK)
        draw.text((pad + 22 - tb[0], 136 + (48 - (tb[3] - tb[1])) // 2 - tb[1]), tag, font=font_mast, fill=PAPER_WHITE)

        _draw_stamp(canvas, "필독!", (w - pad - 185, 114), CORAL, font_stamp, angle=11)
        draw = ImageDraw.Draw(canvas)

        y_cur = 250
        l1 = _safe_display(panel.headline_line1)
        if l1:
            b1 = _text_size(draw, l1, font_h1)
            draw.text((pad - b1[0], y_cur - b1[1]), l1, font=font_h1, fill=INK)
            y_cur += (b1[3] - b1[1]) + 28

        l2 = _safe_display(panel.headline_line2)
        if l2:
            b2 = _text_size(draw, l2, font_h2)
            hl_w = min(w - pad * 2, (b2[2] - b2[0]) + 28)
            draw.rounded_rectangle([pad - 6, y_cur + 46, pad + hl_w, y_cur + (b2[3] - b2[1]) + 10], radius=10, fill=YELLOW_HL)
            draw.text((pad - b2[0], y_cur - b2[1]), l2, font=font_h2, fill=INK)
            y_cur += (b2[3] - b2[1]) + 66

        # 에디토리얼 메모 카드 (네오 브루탈리즘 그림자)
        note_h = 260
        nbox = (pad, y_cur, w - pad, y_cur + note_h)
        draw.rounded_rectangle([nbox[0] + 9, nbox[1] + 10, nbox[2] + 9, nbox[3] + 10], radius=24, fill=INK)
        draw.rounded_rectangle(nbox, radius=24, fill=PAPER_WHITE, outline=INK, width=4)
        # 마스킹 테이프 장식
        tape_x = (nbox[0] + nbox[2]) // 2 - 80
        draw.rectangle([tape_x, nbox[1] - 18, tape_x + 160, nbox[1] + 20], fill=(255, 232, 92, 210), outline=INK, width=2)

        draw.text((nbox[0] + 40, nbox[1] + 46), "오늘 정리할 핵심 포인트", font=font_mast, fill=CORAL)
        cap_lines = _wrap_text(draw, panel.caption_text, font_title, (nbox[2] - nbox[0]) - 80)
        cy = nbox[1] + 96
        for ln in cap_lines[:3]:
            _draw_highlighted_runs(draw, (nbox[0] + 40, cy), ln, font_title, INK, INK, YELLOW_HL)
            lb = _text_size(draw, ln, font_title)
            cy += (lb[3] - lb[1]) + 14

        # 표지 미니 목차 미리보기 칩 (info_rows가 있을 때만 동적 렌더링 — 하드코딩 방지)
        if panel.info_rows:
            chip_y = nbox[3] + 54
            chips = [
                ((row.tag.strip() or f"{i + 1:02d}"), row.title.strip())
                for i, row in enumerate(panel.info_rows[:4])
            ]
            chip_w = (w - pad * 2 - 36) // 2
            for i, (num, label) in enumerate(chips):
                r, c = divmod(i, 2)
                cx0 = pad + c * (chip_w + 36)
                cy0 = chip_y + r * 86
                draw.rounded_rectangle([cx0, cy0, cx0 + chip_w, cy0 + 66], radius=14, fill=PAPER_WHITE, outline=(196, 192, 180, 255), width=2)
                draw.rounded_rectangle([cx0 + 12, cy0 + 12, cx0 + 64, cy0 + 54], radius=10, fill=YELLOW_SOFT, outline=INK, width=2)
                nb = _text_size(draw, num, font_mast)
                draw.text((cx0 + 38 - (nb[2] - nb[0]) // 2 - nb[0], cy0 + 33 - (nb[3] - nb[1]) // 2 - nb[1]), num, font=font_mast, fill=INK)
                draw.text((cx0 + 82, cy0 + 18), label, font=font_det, fill=INK)
    else:
        # 본문 섹션 헤더
        y_cur = 118
        hero_txt = _safe_display(panel.hero_stat or panel.caption_text)
        hb = _text_size(draw, hero_txt, font_hero)
        hl_w = min(w - pad * 2, (hb[2] - hb[0]) + 18)
        draw.rounded_rectangle([pad - 4, y_cur + (hb[3] - hb[1]) - 18, pad + hl_w, y_cur + (hb[3] - hb[1]) + 8], radius=8, fill=YELLOW_HL if panel.card_layout != CardLayout.warning_ox else (255, 208, 214, 255))
        draw.text((pad - hb[0], y_cur - hb[1]), hero_txt, font=font_hero, fill=INK)
        y_cur += (hb[3] - hb[1]) + 22
        if panel.hero_stat and panel.caption_text.strip():
            draw.text((pad, y_cur), panel.caption_text, font=font_sub, fill=MUTED)
            y_cur += 52
        else:
            y_cur += 16

        area_bottom = h - 122

        if panel.card_layout == CardLayout.receipt:
            _draw_receipt_card(draw, (pad + 34, y_cur + 6, w - pad - 34, area_bottom - 8), panel.hero_stat, panel.caption_text, panel, fonts_dir)
        elif panel.card_layout == CardLayout.cheat_sheet:
            _draw_cheat_sheet_grid(draw, (pad, y_cur + 12, w - pad, area_bottom - 12), panel, fonts_dir)
        else:
            if panel.card_layout == CardLayout.big_stat and panel.big_stat_value.strip():
                sbox = (pad, y_cur + 8, w - pad, y_cur + 286)
                draw.rounded_rectangle([sbox[0] + 7, sbox[1] + 8, sbox[2] + 7, sbox[3] + 8], radius=24, fill=INK)
                draw.rounded_rectangle(sbox, radius=24, fill=YELLOW_SOFT, outline=INK, width=4)
                val_txt = _safe_display(panel.big_stat_value)
                vb = _text_size(draw, val_txt, font_big)
                draw.text((sbox[0] + ((sbox[2] - sbox[0]) - (vb[2] - vb[0])) // 2 - vb[0], sbox[1] + 54 - vb[1]), val_txt, font=font_big, fill=INK)
                if panel.big_stat_label.strip():
                    lb = _text_size(draw, panel.big_stat_label, font_title)
                    draw.text((sbox[0] + ((sbox[2] - sbox[0]) - (lb[2] - lb[0])) // 2 - lb[0], sbox[3] - 58 - (lb[3] - lb[1]) - lb[1]), panel.big_stat_label, font=font_title, fill=CORAL)
                y_cur = sbox[3] + 34

            n_rows = max(1, len(panel.info_rows))
            avail_h = max(180, area_bottom - y_cur)
            gap = 24
            row_h = min(260, (avail_h - gap * (n_rows - 1)) // n_rows)
            cur_y = y_cur + max(0, (avail_h - (row_h * n_rows + gap * (n_rows - 1))) // 2)

            for idx, row in enumerate(panel.info_rows):
                rbox = (pad, cur_y, w - pad, cur_y + row_h)
                tag_raw = row.tag.strip()
                is_warn = panel.card_layout == CardLayout.warning_ox and any(tag_raw.startswith(k) for k in ("X", "함정", "주의", "탈락"))
                is_ok = panel.card_layout == CardLayout.warning_ox and any(tag_raw.startswith(k) for k in ("O", "정답", "필수", "혜택"))

                bg = CORAL_SOFT if is_warn else (MINT_SOFT if is_ok else PAPER_WHITE)
                border = CORAL if is_warn else (MINT if is_ok else INK)
                draw.rounded_rectangle([rbox[0] + 6, rbox[1] + 7, rbox[2] + 6, rbox[3] + 7], radius=20, fill=(24, 26, 32, 26))
                draw.rounded_rectangle(rbox, radius=20, fill=bg, outline=border, width=3)

                if row.before_text.strip() and row.after_text.strip():
                    draw.text((rbox[0] + 34, rbox[1] + 28), row.title, font=font_title, fill=INK)
                    mid_y = rbox[1] + row_h // 2 + 10
                    draw.rounded_rectangle([rbox[0] + 34, mid_y - 34, rbox[0] + 370, mid_y + 34], radius=12, fill=(238, 236, 230, 255))
                    bb1 = _text_size(draw, row.before_text, font_sub)
                    draw.text((rbox[0] + 202 - (bb1[2] - bb1[0]) // 2 - bb1[0], mid_y - (bb1[3] - bb1[1]) // 2 - bb1[1]), row.before_text, font=font_sub, fill=MUTED)
                    ar = _text_size(draw, "->", font_title)
                    draw.text((rbox[0] + 394, mid_y - (ar[3] - ar[1]) // 2 - ar[1]), "->", font=font_title, fill=INK)
                    draw.rounded_rectangle([rbox[0] + 458, mid_y - 38, rbox[2] - 32, mid_y + 38], radius=12, fill=YELLOW_HL, outline=INK, width=3)
                    ab = _text_size(draw, row.after_text, font_title)
                    draw.text((rbox[0] + 458 + (rbox[2] - 32 - (rbox[0] + 458) - (ab[2] - ab[0])) // 2 - ab[0], mid_y - (ab[3] - ab[1]) // 2 - ab[1]), row.after_text, font=font_title, fill=INK)
                    if row.detail.strip():
                        _draw_highlighted_runs(draw, (rbox[0] + 34, rbox[3] - 54), row.detail, font_det, MUTED, INK, YELLOW_HL)
                else:
                    left_x = rbox[0] + 32
                    if panel.card_layout == CardLayout.checklist:
                        # 벡터 체크박스
                        cb_y = rbox[1] + (row_h - 46) // 2
                        draw.rounded_rectangle([left_x, cb_y, left_x + 46, cb_y + 46], radius=10, fill=YELLOW_HL, outline=INK, width=3)
                        draw.line([(left_x + 11, cb_y + 24), (left_x + 20, cb_y + 34), (left_x + 36, cb_y + 13)], fill=INK, width=5)
                        tx = left_x + 70
                    elif is_warn or is_ok:
                        _draw_stamp(canvas, "함정 X" if is_warn else "정답 O", (left_x - 4, rbox[1] + (row_h - 90) // 2), CORAL if is_warn else MINT, _load_font(fonts_dir, ("BlackHanSans-Regular.ttf",), 28), angle=-8 if is_warn else 6)
                        draw = ImageDraw.Draw(canvas)
                        tx = left_x + 168
                    else:
                        badge_txt = tag_raw or f"{idx + 1:02d}"
                        draw.rounded_rectangle([left_x, rbox[1] + (row_h - 62) // 2, left_x + 104, rbox[1] + (row_h + 62) // 2], radius=14, fill=YELLOW_HL, outline=INK, width=3)
                        bb = _text_size(draw, badge_txt, font_sub)
                        draw.text((left_x + 52 - (bb[2] - bb[0]) // 2 - bb[0], rbox[1] + row_h // 2 - (bb[3] - bb[1]) // 2 - bb[1]), badge_txt, font=font_sub, fill=INK)
                        tx = left_x + 128

                    max_tx_w = rbox[2] - 32 - tx
                    t_lines = _wrap_text(draw, row.title, font_title, max_tx_w)
                    d_lines = _wrap_text(draw, row.detail, font_det, max_tx_w) if row.detail.strip() else []
                    t_h = len(t_lines) * 44
                    d_h = (len(d_lines) * 36 + 10) if d_lines else 0
                    ty = rbox[1] + (row_h - (t_h + d_h)) // 2
                    for ln in t_lines[:2]:
                        _draw_highlighted_runs(draw, (tx, ty), ln, font_title, INK, INK, YELLOW_HL if not is_warn else None)
                        ty += 44
                    if d_lines:
                        ty += 8
                        for ln in d_lines[:2]:
                            _draw_highlighted_runs(draw, (tx, ty), ln, font_det, MUTED, INK, YELLOW_HL if is_ok else None)
                            ty += 36
                cur_y += row_h + gap

    # 하단 에디토리얼 푸터
    fy = h - 92
    draw.line([(pad, fy), (w - pad, fy)], fill=INK, width=3)
    action_label = "NEXT ->" if page_idx < total_pages else "SAVE!"
    ab = _text_size(draw, action_label, font_mast)
    aw = (ab[2] - ab[0]) + 30
    draw.rounded_rectangle([pad, fy + 18, pad + aw, fy + 58], radius=999, fill=INK)
    draw.text((pad + 15 - ab[0], fy + 38 - (ab[3] - ab[1]) // 2 - ab[1]), action_label, font=font_mast, fill=accent_rgba)

    hook_txt = (panel.next_hook.strip() or panel.footer_note.strip()).rstrip(">").strip()
    if hook_txt:
        hb = _text_size(draw, hook_txt, font_det)
        draw.text((pad + aw + 18, fy + 38 - (hb[3] - hb[1]) // 2 - hb[1]), hook_txt, font=font_det, fill=INK)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_path, format="PNG")
    return out_path


def _paste_circle_avatar(
    canvas: Image.Image,
    center: tuple[int, int],
    radius: int,
    avatar_path: Path | None,
    fallback_text: str,
    fallback_bg: tuple[int, int, int, int],
    font: ImageFont.FreeTypeFont,
) -> None:
    cx, cy = center
    size = radius * 2
    if avatar_path is not None and avatar_path.is_file():
        with Image.open(avatar_path) as img:
            fitted = ImageOps.fit(img.convert("RGB"), (size, size), Image.Resampling.LANCZOS)
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, size - 1, size - 1], fill=255)
        canvas.paste(fitted, (cx - radius, cy - radius), mask)
        ImageDraw.Draw(canvas).ellipse([cx - radius, cy - radius, cx + radius, cy + radius], outline=(255, 255, 255, 220), width=3)
    else:
        draw = ImageDraw.Draw(canvas)
        draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=fallback_bg, outline=INK, width=2)
        fb = _text_size(draw, fallback_text, font)
        draw.text((cx - (fb[2] - fb[0]) // 2 - fb[0], cy - (fb[3] - fb[1]) // 2 - fb[1]), fallback_text, font=font, fill=INK)


def render_chat_ui_panel(
    panel: ComicPanel,
    *,
    canvas_size: tuple[int, int] = (1080, 1350),
    accent_hex: str = "#FEE500",
    page_idx: int = 1,
    total_pages: int = 7,
    out_path: Path,
    fonts_dir: Path = FONTS_DIR,
    avatar_left_path: Path | None = None,
    avatar_right_path: Path | None = None,
) -> Path:
    """방안 2: 아이폰 잠금화면 알림 표지 + 민수/김세무 카톡방 UI + 알림톡/영수증/2×2 치트시트 테마."""
    w, h = canvas_size
    _ = _hex_to_rgb(panel.panel_accent_hex or accent_hex)
    canvas = Image.new("RGBA", (w, h), CHAT_BG)
    draw = ImageDraw.Draw(canvas)

    font_clock = _load_font(fonts_dir, ("Pretendard-Bold.otf",), 156)
    font_nav = _load_font(fonts_dir, ("Pretendard-Bold.otf",), 32)
    font_name = _load_font(fonts_dir, ("Pretendard-Bold.otf",), 24)
    font_msg = _load_font(fonts_dir, ("Pretendard-Bold.otf",), 30)
    font_det = _load_font(fonts_dir, ("Pretendard-Bold.otf",), 25)
    font_time = _load_font(fonts_dir, ("Pretendard-Bold.otf",), 20)
    font_h1 = _load_font(fonts_dir, ("Pretendard-Bold.otf",), 42)
    font_big = _load_font(fonts_dir, ("BlackHanSans-Regular.ttf", "Pretendard-Bold.otf"), 88)

    if panel.is_cover:
        # iOS 잠금화면 그라데이션 배경
        top_c, mid_c, bot_c = (17, 25, 46), (30, 49, 86), (48, 72, 114)
        for y in range(h):
            t = y / max(1, h - 1)
            if t < 0.55:
                u = t / 0.55
                col = tuple(int(top_c[i] * (1 - u) + mid_c[i] * u) for i in range(3))
            else:
                u = (t - 0.55) / 0.45
                col = tuple(int(mid_c[i] * (1 - u) + bot_c[i] * u) for i in range(3))
            draw.line([(0, y), (w, y)], fill=(*col, 255))

        # 상단 상태바
        draw.text((48, 28), "9:41", font=font_name, fill=(255, 255, 255, 235))
        # 벡터 신호 바 + 배터리
        for i in range(4):
            bh = 8 + i * 4
            bx = w - 134 + i * 10
            draw.rounded_rectangle([bx, 50 - bh, bx + 6, 50], radius=2, fill=(255, 255, 255, 235))
        draw.rounded_rectangle([w - 86, 33, w - 46, 51], radius=5, outline=(255, 255, 255, 220), width=2)
        draw.rounded_rectangle([w - 82, 37, w - 54, 47], radius=2, fill=(255, 255, 255, 235))
        draw.rectangle([w - 45, 39, w - 41, 45], fill=(255, 255, 255, 220))

        # 날짜 + 대형 시계
        date_txt = panel.badge_text.strip() or "1월 15일 금요일"
        db = _text_size(draw, date_txt, font_nav)
        draw.text(((w - (db[2] - db[0])) // 2 - db[0], 116 - db[1]), date_txt, font=font_nav, fill=(224, 234, 255, 240))
        cb = _text_size(draw, "09:00", font_clock)
        draw.text(((w - (cb[2] - cb[0])) // 2 - cb[0], 162 - cb[1]), "09:00", font=font_clock, fill=(255, 255, 255, 250))

        # 메인 알림 카드 (프로스트 글래스)
        ny = 378
        main_card = (46, ny, w - 46, ny + 320)
        draw.rounded_rectangle([main_card[0], main_card[1] + 8, main_card[2], main_card[3] + 8], radius=34, fill=(8, 12, 24, 90))
        draw.rounded_rectangle(main_card, radius=34, fill=(255, 255, 255, 246))
        _paste_circle_avatar(canvas, (main_card[0] + 74, main_card[1] + 74), 40, avatar_right_path, "김", KAKAO_YELLOW, font_nav)
        draw = ImageDraw.Draw(canvas)
        draw.text((main_card[0] + 132, main_card[1] + 44), "김세무의 월급 클리닉", font=font_nav, fill=INK)
        draw.text((main_card[2] - 110, main_card[1] + 50), "방금 전", font=font_time, fill=MUTED)
        draw.rounded_rectangle([main_card[0] + 132, main_card[1] + 90, main_card[0] + 292, main_card[1] + 124], radius=999, fill=CORAL_SOFT)
        draw.text((main_card[0] + 150, main_card[1] + 96), "긴급 팩트체크", font=font_time, fill=CORAL)

        headline = f"{panel.headline_line1} / {panel.headline_line2}".strip(" /")
        draw.text((main_card[0] + 40, main_card[1] + 154), _safe_display(panel.headline_line1), font=font_h1, fill=INK)
        draw.text((main_card[0] + 40, main_card[1] + 208), _safe_display(panel.headline_line2), font=font_h1, fill=CORAL)
        if panel.caption_text.strip():
            draw.text((main_card[0] + 40, main_card[1] + 266), panel.caption_text, font=font_det, fill=MUTED)

        # 미리보기 서브 알림 2장
        py = main_card[3] + 26
        for i, row in enumerate(panel.info_rows[:2]):
            card = (46, py, w - 46, py + 148)
            draw.rounded_rectangle([card[0], card[1] + 6, card[2], card[3] + 6], radius=28, fill=(8, 12, 24, 70))
            draw.rounded_rectangle(card, radius=28, fill=(242, 245, 250, 232))
            is_left = row.speaker.strip() in {"민수", "나", "질문"}
            av_path = avatar_left_path if is_left else avatar_right_path
            _paste_circle_avatar(canvas, (card[0] + 66, card[1] + 74), 34, av_path, "민" if is_left else "김", BLUE_SOFT if is_left else KAKAO_YELLOW, font_name)
            draw = ImageDraw.Draw(canvas)
            draw.text((card[0] + 118, card[1] + 32), row.speaker.strip() or ("민수" if is_left else "김세무"), font=font_name, fill=INK)
            draw.text((card[2] - 96, card[1] + 36), f"{i + 1}분 전", font=font_time, fill=MUTED)
            draw.text((card[0] + 118, card[1] + 72), row.title, font=font_msg, fill=INK)
            py += 172

        # 하단 스와이프 필
        cta = panel.next_hook.strip() or "밀어서 톡방 열기  ->"
        cb2 = _text_size(draw, cta, font_nav)
        pw = (cb2[2] - cb2[0]) + 84
        px0 = (w - pw) // 2
        draw.rounded_rectangle([px0, h - 134, px0 + pw, h - 62], radius=999, fill=(255, 255, 255, 44), outline=(255, 255, 255, 130), width=2)
        draw.text((px0 + 42 - cb2[0], h - 98 - (cb2[3] - cb2[1]) // 2 - cb2[1]), cta, font=font_nav, fill=(255, 255, 255, 245))
    else:
        # 카톡방 상단 내비게이션 바
        draw.rectangle([0, 0, w, 108], fill=(169, 189, 206, 255))
        draw.text((34, 34), "<", font=font_nav, fill=INK)
        room_title = panel.badge_text.strip() or "김세무의 월급 클리닉"
        draw.text((82, 36), room_title, font=font_nav, fill=INK)
        rtb = _text_size(draw, room_title, font_nav)
        draw.text((96 + (rtb[2] - rtb[0]), 40), "2", font=font_name, fill=(84, 96, 112, 255))
        pg_txt = f"{page_idx:02d}/{total_pages:02d}"
        pgb = _text_size(draw, pg_txt, font_name)
        draw.rounded_rectangle([w - 38 - (pgb[2] - pgb[0]) - 28, 34, w - 34, 74], radius=999, fill=(24, 32, 46, 200))
        draw.text((w - 52 - (pgb[2] - pgb[0]), 41), pg_txt, font=font_name, fill=KAKAO_YELLOW)

        # 중앙 토픽 알약 (날짜 구분선 스타일)
        topic = _safe_display(panel.hero_stat or panel.caption_text)
        tb = _text_size(draw, topic, font_name)
        tw = min(w - 80, (tb[2] - tb[0]) + 48)
        tx0 = (w - tw) // 2
        draw.rounded_rectangle([tx0, 132, tx0 + tw, 180], radius=999, fill=(66, 82, 99, 175))
        draw.text((tx0 + (tw - (tb[2] - tb[0])) // 2 - tb[0], 156 - (tb[3] - tb[1]) // 2 - tb[1]), topic, font=font_name, fill=(255, 255, 255, 255))

        area_top = 204
        area_bottom = h - 122

        if panel.card_layout == CardLayout.receipt:
            _draw_receipt_card(draw, (88, area_top + 6, w - 88, area_bottom - 14), panel.hero_stat, panel.caption_text, panel, fonts_dir)
        elif panel.card_layout == CardLayout.cheat_sheet:
            draw.rounded_rectangle([42, area_top + 8, w - 42, area_bottom - 12], radius=28, fill=PAPER_WHITE, outline=(160, 175, 192, 255), width=2)
            draw.rounded_rectangle([42, area_top + 8, w - 42, area_top + 78], radius=28, fill=KAKAO_YELLOW)
            draw.rectangle([42, area_top + 50, w - 42, area_top + 78], fill=KAKAO_YELLOW)
            draw.text((74, area_top + 28), "김세무가 보낸 캡처용 1장 요약표", font=font_nav, fill=INK)
            _draw_cheat_sheet_grid(draw, (64, area_top + 100, w - 64, area_bottom - 36), panel, fonts_dir)
        else:
            cur_y = area_top + 12
            if panel.card_layout == CardLayout.big_stat and panel.big_stat_value.strip():
                card = (120, cur_y, w - 42, cur_y + 220)
                draw.rounded_rectangle(card, radius=24, fill=PAPER_WHITE, outline=(180, 190, 205, 255), width=2)
                draw.rounded_rectangle([card[0], card[1], card[2], card[1] + 54], radius=24, fill=KAKAO_YELLOW)
                draw.rectangle([card[0], card[1] + 32, card[2], card[1] + 54], fill=KAKAO_YELLOW)
                draw.text((card[0] + 28, card[1] + 14), "김세무 팩트 알림", font=font_name, fill=INK)
                vb = _text_size(draw, _safe_display(panel.big_stat_value), font_big)
                draw.text((card[0] + ((card[2] - card[0]) - (vb[2] - vb[0])) // 2 - vb[0], card[1] + 74 - vb[1]), _safe_display(panel.big_stat_value), font=font_big, fill=INK)
                lb = _text_size(draw, panel.big_stat_label, font_det)
                draw.text((card[0] + ((card[2] - card[0]) - (lb[2] - lb[0])) // 2 - lb[0], card[3] - 44), panel.big_stat_label, font=font_det, fill=CORAL)
                cur_y = card[3] + 26

            for idx, row in enumerate(panel.info_rows):
                sp = row.speaker.strip()
                tag_raw = row.tag.strip()
                is_left = (sp in {"민수", "나", "질문"}) or (not sp and (tag_raw.startswith("Q") or (panel.card_layout != CardLayout.checklist and idx == 0 and not (row.before_text and row.after_text))))
                is_warn = panel.card_layout == CardLayout.warning_ox and any(tag_raw.startswith(k) for k in ("X", "함정", "주의", "탈락"))
                is_compare = bool(row.before_text.strip() and row.after_text.strip())
                t_str = f"오전 9:{idx + 1:02d}"

                if is_compare or is_warn:
                    # 알림톡형 카드 말풍선 (우측 김세무 발송)
                    cw = 760
                    cx1 = w - 108
                    cx0 = cx1 - cw
                    ch = 210 if is_compare else 198
                    if cur_y + ch > area_bottom:
                        ch = max(140, area_bottom - cur_y)
                    hdr_col = CORAL if is_warn else KAKAO_YELLOW
                    hdr_txt_col = PAPER_WHITE if is_warn else INK
                    hdr_label = "주의 · 가산세 경고 알림" if is_warn else (row.speaker.strip() or "김세무 비교 알림톡")
                    _paste_circle_avatar(canvas, (w - 58, cur_y + 38), 32, avatar_right_path, "김", KAKAO_YELLOW, font_name)
                    draw = ImageDraw.Draw(canvas)
                    draw.rounded_rectangle([cx0, cur_y, cx1, cur_y + ch], radius=24, fill=PAPER_WHITE, outline=(190, 198, 210, 255), width=2)
                    draw.rounded_rectangle([cx0, cur_y, cx1, cur_y + 52], radius=24, fill=hdr_col)
                    draw.rectangle([cx0, cur_y + 28, cx1, cur_y + 52], fill=hdr_col)
                    draw.text((cx0 + 26, cur_y + 14), hdr_label, font=font_name, fill=hdr_txt_col)
                    draw.text((cx0 - 88, cur_y + ch - 28), t_str, font=font_time, fill=(68, 82, 98, 255))

                    if is_compare:
                        draw.text((cx0 + 26, cur_y + 68), row.title, font=font_msg, fill=INK)
                        my = cur_y + 136
                        draw.rounded_rectangle([cx0 + 26, my - 24, cx0 + 298, my + 24], radius=10, fill=(238, 241, 246, 255))
                        bb1 = _text_size(draw, row.before_text, font_det)
                        draw.text((cx0 + 162 - (bb1[2] - bb1[0]) // 2 - bb1[0], my - (bb1[3] - bb1[1]) // 2 - bb1[1]), row.before_text, font=font_det, fill=MUTED)
                        draw.text((cx0 + 314, my - 16), "->", font=font_det, fill=INK)
                        draw.rounded_rectangle([cx0 + 362, my - 26, cx1 - 26, my + 26], radius=10, fill=YELLOW_SOFT, outline=INK, width=2)
                        ab = _text_size(draw, row.after_text, font_msg)
                        draw.text((cx0 + 362 + ((cx1 - 26 - (cx0 + 362)) - (ab[2] - ab[0])) // 2 - ab[0], my - (ab[3] - ab[1]) // 2 - ab[1]), row.after_text, font=font_msg, fill=INK)
                        if row.detail.strip() and ch >= 195:
                            draw.text((cx0 + 26, cur_y + 170), row.detail, font=font_time, fill=MUTED)
                    else:
                        t_lines = _wrap_text(draw, row.title, font_msg, cw - 52)
                        ty = cur_y + 68
                        for ln in t_lines[:2]:
                            draw.text((cx0 + 26, ty), ln, font=font_msg, fill=INK)
                            ty += 38
                        if row.detail.strip():
                            for ln in _wrap_text(draw, row.detail, font_det, cw - 52)[:2]:
                                draw.text((cx0 + 26, ty + 4), ln, font=font_det, fill=CORAL if is_warn else MUTED)
                                ty += 32
                    cur_y += ch + 22
                else:
                    # 일반 좌/우 카톡 말풍선
                    max_bw = 700
                    t_lines = _wrap_text(draw, row.title, font_msg, max_bw - 56)
                    d_lines = _wrap_text(draw, row.detail, font_det, max_bw - 56) if row.detail.strip() else []
                    content_w = max(
                        [draw.textlength(ln, font=font_msg) for ln in t_lines]
                        + [draw.textlength(ln, font=font_det) for ln in d_lines]
                        + [160]
                    )
                    bw = min(max_bw, int(content_w) + 58)
                    bh = len(t_lines) * 40 + (len(d_lines) * 34 + 10 if d_lines else 0) + 42

                    if is_left:
                        _paste_circle_avatar(canvas, (62, cur_y + 38), 32, avatar_left_path, "민", BLUE_SOFT, font_name)
                        draw = ImageDraw.Draw(canvas)
                        draw.text((112, cur_y), sp or "민수", font=font_name, fill=(44, 54, 68, 255))
                        bx0, by0 = 112, cur_y + 34
                        draw.rounded_rectangle([bx0, by0, bx0 + bw, by0 + bh], radius=24, fill=PAPER_WHITE)
                        draw.text((bx0 + bw + 12, by0 + bh - 26), t_str, font=font_time, fill=(68, 82, 98, 255))
                    else:
                        _paste_circle_avatar(canvas, (w - 58, cur_y + 38), 32, avatar_right_path, "김", KAKAO_YELLOW, font_name)
                        draw = ImageDraw.Draw(canvas)
                        nb = _text_size(draw, sp or "김세무", font_name)
                        draw.text((w - 108 - (nb[2] - nb[0]), cur_y), sp or "김세무", font=font_name, fill=(44, 54, 68, 255))
                        bx0, by0 = w - 108 - bw, cur_y + 34
                        draw.rounded_rectangle([bx0, by0, bx0 + bw, by0 + bh], radius=24, fill=KAKAO_YELLOW)
                        draw.text((bx0 - 92, by0 + bh - 26), t_str, font=font_time, fill=(68, 82, 98, 255))

                    ty = by0 + 21
                    for ln in t_lines:
                        draw.text((bx0 + 28, ty), ln, font=font_msg, fill=INK)
                        ty += 40
                    if d_lines:
                        ty += 8
                        for ln in d_lines:
                            draw.text((bx0 + 28, ty), ln, font=font_det, fill=(62, 68, 80, 255))
                            ty += 34
                    cur_y += 34 + bh + 24

        # 하단 카톡 입력 바 (다음 장 훅!)
        bar_y = h - 104
        draw.rectangle([0, bar_y, w, h], fill=PAPER_WHITE)
        draw.line([(0, bar_y), (w, bar_y)], fill=(214, 218, 226, 255), width=2)
        draw.rounded_rectangle([24, bar_y + 20, 82, bar_y + 82], radius=999, fill=(238, 240, 244, 255))
        draw.text((42, bar_y + 30), "+", font=font_nav, fill=MUTED)

        hook_txt = (panel.next_hook.strip() or panel.footer_note.strip()).rstrip(">").strip()
        draw.rounded_rectangle([100, bar_y + 18, w - 134, bar_y + 84], radius=999, fill=(242, 244, 248, 255))
        if hook_txt:
            draw.text((130, bar_y + 34), hook_txt, font=font_det, fill=INK)

        send_label = "다음" if page_idx < total_pages else "저장"
        draw.rounded_rectangle([w - 118, bar_y + 18, w - 24, bar_y + 84], radius=22, fill=KAKAO_YELLOW)
        sb = _text_size(draw, send_label, font_name)
        draw.text((w - 71 - (sb[2] - sb[0]) // 2 - sb[0], bar_y + 51 - (sb[3] - sb[1]) // 2 - sb[1]), send_label, font=font_name, fill=INK)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_path, format="PNG")
    return out_path
