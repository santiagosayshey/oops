#!/usr/bin/env python3
"""Author ReStock 1.25m Science Jr. Dark variant texture matching FL-T200 Dark,
and render 3D studio preview + texture comparison sheet."""
from __future__ import annotations

from pathlib import Path
import sys
import time
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mu_uv_reader import parse_mu_full, collect_meshes, load_ksp_dds
from renderer3d import (
    RenderPart,
    collect_part_meshes,
    decode_dxt5nm,
    prepare_texture_rgba,
    render_view,
)

KSP_RESTOCK = Path("/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/ReStock/Assets")
OUT_DIR = Path(__file__).resolve().parent


def load_font(size: int, bold: bool = False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for c in candidates:
        if Path(c).exists():
            return ImageFont.truetype(c, size)
    return ImageFont.load_default()


def build_region_masks(model) -> dict[str, np.ndarray]:
    """Rasterize exact 1024x1024 UV masks per 3D geometric region of Science Jr. Mat[0]."""
    model.root.local_pos = (0.0, 0.0, 0.0)
    meshes = collect_meshes(model)
    H, W = 1024, 1024
    masks = {
        "outer_wall": np.zeros((H, W), dtype=np.uint8),
        "door_outer": np.zeros((H, W), dtype=np.uint8),
        "door_bezel_ring": np.zeros((H, W), dtype=np.uint8),
        "door_inner_edge": np.zeros((H, W), dtype=np.uint8),
        "handles": np.zeros((H, W), dtype=np.uint8),
        "endcap_rim_lip": np.zeros((H, W), dtype=np.uint8),
        "endcap_flat": np.zeros((H, W), dtype=np.uint8),
        "interior_bay": np.zeros((H, W), dtype=np.uint8),
        "body_seam_jamb": np.zeros((H, W), dtype=np.uint8),
    }
    for mesh in meshes:
        if 0 not in mesh["material_indices"]:
            continue
        v = mesh["verts"]
        n = mesh["normals"]
        uv = mesh["uvs"]
        mname = mesh["name"]
        for sm_i, tris in enumerate(mesh["submeshes"]):
            if mesh["material_indices"][sm_i] != 0:
                continue
            for t in tris:
                tri_v = v[t]
                tri_n = n[t]
                tri_uv = uv[t]
                c = tri_v.mean(axis=0)
                cn = tri_n.mean(axis=0)
                cn_len = np.linalg.norm(cn)
                if cn_len > 1e-8:
                    cn = cn / cn_len
                r = np.hypot(c[0], c[2])
                rad = np.array([c[0], 0.0, c[2]])
                rad_len = np.linalg.norm(rad)
                rad_dir = rad / rad_len if rad_len > 1e-8 else np.zeros(3)
                outward = float(np.dot(cn, rad_dir))

                u_mean = float(tri_uv[:, 0].mean())
                v_mean = float(tri_uv[:, 1].mean())

                if "handle" in mname.lower():
                    reg = "handles"
                elif "door" in mname.lower():
                    if u_mean > 0.96 and v_mean > 0.30:
                        reg = "door_bezel_ring"
                    elif outward > 0.35 and r > 0.56:
                        reg = "door_outer"
                    else:
                        reg = "door_inner_edge"
                else:
                    if c[1] > 0.54 or c[1] < -0.44:
                        if u_mean > 0.54 and v_mean < 0.27:
                            reg = "endcap_rim_lip"
                        else:
                            reg = "endcap_flat"
                    elif r > 0.57 and abs(cn[1]) < 0.7 and outward > 0.25:
                        reg = "outer_wall"
                    elif r < 0.55 or outward < -0.15:
                        reg = "interior_bay"
                    else:
                        reg = "body_seam_jamb"

                pts = np.round(np.stack([tri_uv[:, 0] * (W - 1), tri_uv[:, 1] * (H - 1)], axis=-1)).astype(np.int32)
                cv2.fillConvexPoly(masks[reg], pts, 255)
    return masks


def nertea_white_to_dark_lut() -> np.ndarray:
    """Empirical piecewise curve measured directly from ReStock FL-T200 White -> Dark.

    Maps white painted hull luminance [0..255] to Nertea's Dark charcoal [0..255]:
      - Deep seam/AO (<=60) -> 14..16
      - Shaded bevel (100..155) -> 22..35
      - Flat painted white (189..192) -> 43..44 (exact FL-T200 Dark smooth charcoal)
      - Subtle worn panel edges (195..225) -> 51..72 (preserves/enhances ReStock edge wear)
    """
    xp = np.array([0, 45, 75, 115, 145, 172, 188, 193, 199, 210, 228, 255], dtype=np.float32)
    yp = np.array([8, 13, 17,  25,  33,  40,  43,  45,  52,  62,  74,  88], dtype=np.float32)
    x = np.arange(256, dtype=np.float32)
    return np.interp(x, xp, yp)


def author_dark_science_texture(
    sci1_rgba: np.ndarray,
    sci1_norm_img: Image.Image,
    masks: dict[str, np.ndarray],
) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Craft the Dark variant texture for Science Jr. with surgical per-region handling."""
    out = sci1_rgba.astype(np.float32).copy()
    rgb_orig = sci1_rgba[:, :, :3].astype(np.float32)
    a_orig = sci1_rgba[:, :, 3].astype(np.float32)
    lum = 0.299 * rgb_orig[:, :, 0] + 0.587 * rgb_orig[:, :, 1] + 0.114 * rgb_orig[:, :, 2]

    # Normal map curvature / edge-bevel cue (DXT5nm: A=nx, G=ny)
    nm = decode_dxt5nm(sci1_norm_img)
    dnx = cv2.Sobel(nm[:, :, 0], cv2.CV_32F, 1, 0, ksize=3) + cv2.Sobel(nm[:, :, 1], cv2.CV_32F, 0, 1, ksize=3)
    # Tight sigma=2.2 high-pass catches crisp panel bevel highlights without amplifying broad panel noise
    lum_blur = cv2.GaussianBlur(lum, (0, 0), sigmaX=2.2)
    hi_pass = np.clip(lum - lum_blur, 0.0, 22.0)
    lo_pass = np.clip(lum_blur - lum, 0.0, 60.0)

    # Interior bay protection mask (guaranteed 0 pixel diff on all interior bay triangles!)
    interior_protect = masks["interior_bay"] > 0

    # 1) Build clean dilated mask for WHITE EXTERIOR PAINTED PANELS:
    k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))

    m_outer_hull = cv2.dilate(masks["outer_wall"], k5)
    m_rim_lip = cv2.dilate(masks["endcap_rim_lip"], k3)
    m_door_face = masks["door_outer"].copy()
    m_door_face[:, 992:] = 0  # exclude thin dark door side-edge strip
    m_door_face = cv2.dilate(m_door_face, k5)

    # Combine painted white exterior islands; strictly protect interior & lower atlas
    m_paint = np.maximum(np.maximum(m_outer_hull, m_door_face), m_rim_lip)
    m_paint[:, :542] = 0
    m_paint[270:, :] = 0
    m_paint[interior_protect] = 0
    paint_w = (m_paint > 0).astype(np.float32)

    yy, xx = np.mgrid[0:1024, 0:1024]

    # 2) Detect the ReStock Blue Science / Caution Stripe (x in [680, 728], y in [10, 265])
    in_stripe_box = (xx >= 680) & (xx <= 728) & (yy >= 10) & (yy <= 265)
    b_minus_r = rgb_orig[:, :, 2] - rgb_orig[:, :, 0]
    blue_w = np.where(in_stripe_box, np.clip((b_minus_r - 7.0) / 26.0, 0.0, 1.0), 0.0)

    # 3) Map painted white exterior -> ReStock Dark charcoal (exact FL-T200 Dark value & sheen)
    lut = nertea_white_to_dark_lut()
    lum_idx = np.clip(np.round(lum), 0, 255).astype(np.int32)
    dark_base = lut[lum_idx]

    # Delicate metallic edge-wear highlight on raised panel bevels & clean seam grooves
    # Gate by lum_blur > 172 so dark cutouts (latch socket) never trigger a bright halo ring!
    edge_wear = np.clip(hi_pass * 0.90 + np.clip(-dnx, 0.0, 1.4) * 3.0, 0.0, 15.0) * ((lum > 175.0) & (lum_blur > 172.0))
    groove_darken = np.clip(lo_pass * 0.14, 0.0, 9.0)
    dark_val = np.clip(dark_base + edge_wear - groove_darken, 10.0, 88.0)

    # Neutral FL-T200 Dark charcoal (R=G=B with tiny micro-variation preserved from original)
    chroma_resid = (rgb_orig - lum[:, :, None]) * 0.14
    dark_hull_rgb = np.clip(dark_val[:, :, None] + chroma_resid, 10.0, 92.0)

    # 4) Craft the Blue Science / Caution Stripe on Dark Hull:
    #    Crisp ReStock science blue hue (~201 deg), balanced vibrancy on dark charcoal (~[79, 130, 161])
    rel_l = np.clip(lum / 126.0, 0.45, 1.25)
    blue_base = np.zeros_like(rgb_orig)
    blue_base[:, :, 0] = 79.0 * rel_l
    blue_base[:, :, 1] = 130.0 * rel_l
    blue_base[:, :, 2] = 161.0 * rel_l
    blue_final = np.clip(blue_base * 0.80 + (rgb_orig * 0.85) * 0.20, 18.0, 200.0)

    # Combine dark charcoal hull + crisp anti-aliased blue science stripe
    painted_rgb = dark_hull_rgb * (1.0 - blue_w[:, :, None]) + blue_final * blue_w[:, :, None]

    # Specular Alpha for painted hull (_SpecColor 0.500 -> 0.753 matched: 46 * 1.506 = 69.3)
    # Dark socket shadow (lum < 120 on door) keeps naturally low matte specular
    socket_atten = np.clip((lum - 45.0) / 110.0, 0.35, 1.0)
    hull_alpha = np.clip((a_orig * 1.50 + edge_wear * 1.3 - groove_darken * 1.8) * socket_atten, 14.0, 110.0)
    blue_alpha = np.clip(a_orig * 1.18, 38.0, 64.0)
    painted_alpha = hull_alpha * (1.0 - blue_w) + blue_alpha * blue_w

    # Apply painted hull & doors onto output
    out[:, :, :3] = out[:, :, :3] * (1.0 - paint_w[:, :, None]) + painted_rgb * paint_w[:, :, None]
    out[:, :, 3] = out[:, :, 3] * (1.0 - paint_w) + painted_alpha * paint_w

    # 5) Harmonize Top & Bottom Mounting Rim Collars & Endcap Flanges (endcap_flat)
    m_endcap = cv2.dilate(masks["endcap_flat"], k3)
    m_endcap[:, :585] = 0
    m_endcap[:266, :] = 0
    m_endcap[418:, :] = 0
    m_endcap[interior_protect] = 0
    ec_w = (m_endcap > 0).astype(np.float32)

    ec_rgb = np.clip(rgb_orig * 1.03 + np.clip(hi_pass * 0.85, 0.0, 9.0)[:, :, None], 16.0, 92.0)
    ec_alpha = np.clip(a_orig * 2.85 + 14.0 + np.clip(hi_pass * 1.5, 0.0, 20.0), 32.0, 128.0)
    out[:, :, :3] = out[:, :, :3] * (1.0 - ec_w[:, :, None]) + ec_rgb * ec_w[:, :, None]
    out[:, :, 3] = out[:, :, 3] * (1.0 - ec_w) + ec_alpha * ec_w

    # 6) Surgical 3-Zone Door Latch Hardware (Bezel Ring / Crossbar Handle / Recessed Bowl)
    #    - Outer raised bezel ring (x>=982, y=348..424): satin dark gunmetal RGB ~72-86, A ~145
    #    - Raised crossbar handle & rim (x<993, y=348..470): machined titanium/gunmetal RGB ~76-94, A ~155
    #    - Recessed inner bowl (x>=993, y=424..470): deep dark steel RGB ~26-40, A ~52 (recedes behind crossbar!)
    m_bezel = cv2.dilate(masks["door_bezel_ring"], k3)
    m_bezel[:, :981] = 0
    m_bezel[:346, :] = 0
    m_bezel[425:, :] = 0
    m_bezel[interior_protect] = 0

    m_handle_all = cv2.dilate(masks["handles"], k3)
    m_handle_all[:, :962] = 0
    m_handle_all[:346, :] = 0
    m_handle_all[474:, :] = 0
    m_handle_all[interior_protect] = 0

    # Split handle into proud crossbar/rim vs recessed inner half-disk bowl (x>=993, y>=425)
    m_bowl = m_handle_all.copy()
    m_bowl[:, :993] = 0
    m_bowl[:424, :] = 0

    m_bar = m_handle_all.copy()
    m_bar[m_bowl > 0] = 0
    m_bar[m_bezel > 0] = 0

    # Zone 6a: Outer raised circular bezel ring
    bz_w = (m_bezel > 0).astype(np.float32)
    bz_val = np.interp(lum, [0, 18, 28, 36, 46, 70], [18, 36, 66, 78, 88, 102])
    bz_rgb = np.stack([bz_val * 0.99, bz_val * 1.00, bz_val * 1.02], axis=-1)
    bz_alpha = np.clip(np.interp(lum, [15, 28, 42, 65], [55, 130, 158, 180]), 45.0, 190.0)
    out[:, :, :3] = out[:, :, :3] * (1.0 - bz_w[:, :, None]) + bz_rgb * bz_w[:, :, None]
    out[:, :, 3] = out[:, :, 3] * (1.0 - bz_w) + bz_alpha * bz_w

    # Zone 6b: Proud horizontal crossbar turn-handle & outer rim
    bar_w = (m_bar > 0).astype(np.float32)
    bar_val = np.interp(lum, [0, 18, 32, 48, 65, 95], [18, 34, 68, 84, 96, 112])
    bar_rgb = np.stack([bar_val * 0.99, bar_val * 1.00, bar_val * 1.02], axis=-1)
    bar_alpha = np.clip(np.interp(lum, [15, 32, 50, 75], [55, 135, 168, 195]), 45.0, 200.0)
    out[:, :, :3] = out[:, :, :3] * (1.0 - bar_w[:, :, None]) + bar_rgb * bar_w[:, :, None]
    out[:, :, 3] = out[:, :, 3] * (1.0 - bar_w) + bar_alpha * bar_w

    # Zone 6c: Recessed inner circular bowl behind the crossbar (stays dark for crisp 3D depth!)
    bowl_w = (m_bowl > 0).astype(np.float32)
    bowl_val = np.interp(lum, [0, 20, 45, 70, 100], [14, 22, 34, 42, 52])
    bowl_rgb = np.stack([bowl_val, bowl_val, bowl_val * 1.01], axis=-1)
    bowl_alpha = np.clip(np.interp(lum, [15, 45, 75], [32, 52, 68]), 28.0, 78.0)
    out[:, :, :3] = out[:, :, :3] * (1.0 - bowl_w[:, :, None]) + bowl_rgb * bowl_w[:, :, None]
    out[:, :, 3] = out[:, :, 3] * (1.0 - bowl_w) + bowl_alpha * bowl_w

    hw_w = np.maximum(np.maximum(bz_w, bar_w), bowl_w)

    # 7) Door Inner Edges & Jamb (already dark charcoal; gently match specular alpha; protect interior!)
    m_jamb = np.maximum(cv2.dilate(masks["door_inner_edge"], k3), cv2.dilate(masks["body_seam_jamb"], k3))
    m_jamb[:, :542] = 0
    m_jamb[interior_protect] = 0
    m_jamb = np.where((paint_w > 0) | (ec_w > 0) | (hw_w > 0), 0, m_jamb).astype(np.uint8)
    jb_w = (m_jamb > 0).astype(np.float32)
    jb_alpha = np.clip(a_orig * 1.45, 24.0, 90.0)
    out[:, :, 3] = out[:, :, 3] * (1.0 - jb_w) + jb_alpha * jb_w

    final_u8 = np.clip(np.round(out), 0, 255).astype(np.uint8)
    debug_masks = {
        "paint_w": paint_w,
        "blue_w": blue_w,
        "ec_w": ec_w,
        "hw_w": hw_w,
        "jb_w": jb_w,
    }
    return final_u8, debug_masks


def build_stack(sci_tex_img: Image.Image, yaw_deg: float) -> list[RenderPart]:
    _, sci_meshes = collect_part_meshes(KSP_RESTOCK / "Science/restock-materialbay-125-1.mu", y_offset=0.0, yaw_deg=yaw_deg)
    _, ft_meshes = collect_part_meshes(KSP_RESTOCK / "FuelTank/restock-fueltank-125-3.mu", y_offset=1.19375, yaw_deg=yaw_deg)

    sci1_rgb, sci1_a = prepare_texture_rgba(sci_tex_img)
    sci1_n = decode_dxt5nm(load_ksp_dds(KSP_RESTOCK / "Science/restock-science-1-n.dds"))
    sci2_rgb, sci2_a = prepare_texture_rgba(load_ksp_dds(KSP_RESTOCK / "Science/restock-science-2.dds"))
    sci2_n = decode_dxt5nm(load_ksp_dds(KSP_RESTOCK / "Science/restock-science-2-n.dds"))

    ft_rgb, ft_a = prepare_texture_rgba(load_ksp_dds(KSP_RESTOCK / "FuelTank/restock-fueltank-125-1-dark.dds"))
    ft_n = decode_dxt5nm(load_ksp_dds(KSP_RESTOCK / "FuelTank/restock-fueltank-125-1-n.dds"))

    # Use EXACT KSP .mu shader _SpecColor & _Shininess values so specular match is physically honest!
    sci_mats = {
        0: {"rgb_lin": sci1_rgb, "alpha": sci1_a, "norm_map": sci1_n, "spec_color": (0.50, 0.50, 0.50), "shininess": 0.30},
        1: {"rgb_lin": sci2_rgb, "alpha": sci2_a, "norm_map": sci2_n, "spec_color": (0.10, 0.10, 0.10), "shininess": 0.08},
        2: {"skip": True},
        3: {"rgb_lin": sci2_rgb, "alpha": sci2_a, "spec_color": (0.11, 0.11, 0.11), "shininess": 0.03},
        4: {"rgb_lin": sci2_rgb, "alpha": sci2_a, "spec_color": (0.05, 0.05, 0.05), "shininess": 0.05},
        5: {"skip": True},
    }
    ft_mats = {
        0: {"rgb_lin": ft_rgb, "alpha": ft_a, "norm_map": ft_n, "spec_color": (0.753, 0.753, 0.753), "shininess": 0.30},
    }
    return [RenderPart(sci_meshes, sci_mats), RenderPart(ft_meshes, ft_mats)]


def render_preview_3d(sci_orig_img: Image.Image, sci_dark_img: Image.Image, out_path: Path) -> None:
    """Render 3-panel high-res 1800x980 studio comparison sheet."""
    pw, ph = 600, 860
    cam_pos = (0.0, 0.90, -3.72)
    cam_tgt = (0.0, 0.63, 0.0)
    fov = 40.0

    # Panel 1: BEFORE (Front 3/4 showing doors + right-side blue stripe at yaw=+42 deg)
    # Wait: let's check yaw=+38 deg vs +44 deg so both doors AND edge of blue stripe are visible!
    p1 = render_view(build_stack(sci_orig_img, yaw_deg=38.0), width=pw, height=ph, ssaa=2,
                     cam_pos=cam_pos, cam_target=cam_tgt, fov_deg=fov)
    # Panel 2: AFTER (Front 3/4 — exact same angle showing doors, gunmetal handles, blue stripe & seam)
    p2 = render_view(build_stack(sci_dark_img, yaw_deg=38.0), width=pw, height=ph, ssaa=2,
                     cam_pos=cam_pos, cam_target=cam_tgt, fov_deg=fov)
    # Panel 3: AFTER (Rear 3/4 rotated 142 deg — showing blue hazard stripe & back hull panels)
    p3 = render_view(build_stack(sci_dark_img, yaw_deg=142.0), width=pw, height=ph, ssaa=2,
                     cam_pos=cam_pos, cam_target=cam_tgt, fov_deg=fov)

    header_h = 74
    footer_h = 46
    total_w = pw * 3
    total_h = header_h + ph + footer_h
    canvas = Image.new("RGB", (total_w, total_h), (24, 26, 30))
    canvas.paste(p1, (0, header_h))
    canvas.paste(p2, (pw, header_h))
    canvas.paste(p3, (pw * 2, header_h))

    draw = ImageDraw.Draw(canvas)
    f_title = load_font(22, bold=True)
    f_sub = load_font(14, bold=False)
    f_lbl = load_font(16, bold=True)
    f_cap = load_font(13, bold=False)

    # Header bar
    draw.rectangle([0, 0, total_w, header_h], fill=(20, 22, 26))
    draw.line([(0, header_h - 1), (total_w, header_h - 1)], fill=(60, 65, 75), width=1)
    draw.text((24, 14), "OOPS Craft Texture Preview — ReStock SC-9001 Science Jr. (Dark Variant)", fill=(235, 238, 244), font=f_title)
    draw.text((24, 44), "Stacked directly under ReStock FL-T200 (Dark)  |  Actual .mu meshes + DXT5nm normal maps + KSP/Bumped Specular shading (2x SSAA)",
              fill=(150, 158, 170), font=f_sub)

    # Subtle dividers between panels
    for x in (pw, pw * 2):
        draw.line([(x, header_h), (x, header_h + ph)], fill=(48, 52, 60), width=2)

    # Footer bar with labels
    draw.rectangle([0, header_h + ph, total_w, total_h], fill=(20, 22, 26))
    draw.line([(0, header_h + ph), (total_w, header_h + ph)], fill=(60, 65, 75), width=1)
    panels_meta = [
        (0, "1. BEFORE (Front 3/4)", "FL-T200 Dark + Stock ReStock White Science Jr."),
        (pw, "2. AFTER — DARK (Front 3/4)", "Doors, gunmetal latches, seam collar & blue stripe"),
        (pw * 2, "3. AFTER — DARK (Rear 3/4, 142°)", "Blue science hazard stripe & rear hull paneling"),
    ]
    for x0, title, sub in panels_meta:
        draw.text((x0 + 20, header_h + ph + 7), title, fill=(230, 235, 242), font=f_lbl)
        draw.text((x0 + 20, header_h + ph + 26), sub, fill=(145, 152, 165), font=f_cap)

    canvas.save(out_path)


def render_texture_compare(
    sci_orig: np.ndarray,
    sci_dark: np.ndarray,
    ft_dark: np.ndarray,
    masks: dict[str, np.ndarray],
    out_path: Path,
) -> None:
    """Create side-by-side texture comparison sheet with sampled FL-T200 Dark swatches & UV legend."""
    # Show full top-half (1024x512) of Original vs Dark (scaled to 800x400 each), plus Exterior Crop + Specular Alpha + Swatches
    W_sheet, H_sheet = 1720, 1020
    canvas = Image.new("RGB", (W_sheet, H_sheet), (22, 24, 28))
    draw = ImageDraw.Draw(canvas)

    f_title = load_font(20, bold=True)
    f_hdr = load_font(15, bold=True)
    f_txt = load_font(13, bold=False)

    draw.text((24, 16), "Texture Atlas Comparison — restock-science-1.dds (Original) vs restock-materialbay-125-dark.png (Dark)",
              fill=(235, 238, 244), font=f_title)
    draw.text((24, 44), "Top half (v = 0.0..0.5) holds 100% of Science Jr. UVs; interior bay (left half) preserved bit-for-bit intact.",
              fill=(150, 158, 170), font=f_txt)

    # Row 1: Top-half Diffuse RGB (Original left, Dark right)
    orig_top = Image.fromarray(sci_orig[:512, :, :3], "RGB").resize((816, 408), Image.Resampling.LANCZOS)
    dark_top = Image.fromarray(sci_dark[:512, :, :3], "RGB").resize((816, 408), Image.Resampling.LANCZOS)

    draw.text((24, 74), "ORIGINAL Diffuse RGB (top half, A=255 for inspection)", fill=(205, 212, 224), font=f_hdr)
    canvas.paste(orig_top, (24, 98))
    draw.rectangle([23, 97, 24 + 816, 98 + 408], outline=(75, 80, 92), width=1)

    draw.text((876, 74), "NEW DARK Diffuse RGB (top half, A=255 for inspection)", fill=(130, 215, 255), font=f_hdr)
    canvas.paste(dark_top, (876, 98))
    draw.rectangle([875, 97, 876 + 816, 98 + 408], outline=(90, 150, 200), width=1)

    # Row 2 Left: Exterior Specular Alpha (Orig vs Dark)
    y2 = 530
    orig_a_ext = Image.fromarray(sci_orig[:485, 535:1024, 3], "L").convert("RGB").resize((390, 386), Image.Resampling.LANCZOS)
    dark_a_ext = Image.fromarray(sci_dark[:485, 535:1024, 3], "L").convert("RGB").resize((390, 386), Image.Resampling.LANCZOS)
    draw.text((24, y2), "ORIGINAL Specular Alpha (Exterior UVs)", fill=(205, 212, 224), font=f_hdr)
    canvas.paste(orig_a_ext, (24, y2 + 24))
    draw.rectangle([23, y2 + 23, 24 + 390, y2 + 24 + 386], outline=(75, 80, 92), width=1)

    draw.text((436, y2), "NEW DARK Specular Alpha (_SpecColor matched)", fill=(130, 215, 255), font=f_hdr)
    canvas.paste(dark_a_ext, (436, y2 + 24))
    draw.rectangle([435, y2 + 23, 436 + 390, y2 + 24 + 386], outline=(90, 150, 200), width=1)

    # Row 2 Mid: UV Island Classification Map (Exterior)
    ext_crop = sci_dark[:485, 535:1024, :3].astype(np.float32) * 0.60
    reg_cols = [
        ("outer_wall", "Hull & Door Frame (Charcoal + Blue)", (255, 75, 75)),
        ("door_outer", "Outer Door Skins (Charcoal)", (70, 245, 115)),
        ("endcap_flat", "Mounting Collars & Endcap (Satin)", (110, 205, 255)),
        ("door_bezel_ring", "Door Latch Bezel (Gunmetal)", (255, 235, 70)),
        ("handles", "Door Turn Handles (Gunmetal)", (245, 95, 240)),
        ("door_inner_edge", "Door Inner Edge / Jamb", (80, 155, 255)),
    ]
    for key, _, col in reg_cols:
        m = masks[key][:485, 535:1024] > 0
        ext_crop[m] = ext_crop[m] * 0.55 + np.array(col, dtype=np.float32) * 0.45
    uv_im = Image.fromarray(np.clip(ext_crop, 0, 255).astype(np.uint8), "RGB").resize((390, 386), Image.Resampling.LANCZOS)
    draw.text((876, y2), "Exterior UV Region Map (Mat[0])", fill=(205, 212, 224), font=f_hdr)
    canvas.paste(uv_im, (876, y2 + 24))
    draw.rectangle([875, y2 + 23, 876 + 390, y2 + 24 + 386], outline=(75, 80, 92), width=1)

    # Row 2 Right: Palette Swatches & Specs
    sx = 1296
    draw.text((sx, y2), "FL-T200 Dark vs Science Jr. Dark Swatches", fill=(230, 235, 244), font=f_hdr)

    swatches = [
        ("FL-T200 Dark Smooth Hull", (44, 44, 44), "medA=46 (_Spec 0.75 -> eff 0.136)"),
        ("FL-T200 Dark Ribbed Crest/Trough", (66, 66, 66), "trough=17..24, wear=66..82"),
        ("FL-T200 Dark Trim Ring Metal", (109, 110, 109), "medA=211 (satin gunmetal)"),
        ("Science Jr. Dark Hull & Doors", (44, 44, 44), "medA=69 (_Spec 0.50 -> eff 0.136)"),
        ("Science Jr. Dark Edge Wear", (62, 62, 62), "panel bevels + chamfers, A~90"),
        ("Science Jr. Blue Science Stripe", (80, 129, 160), "crisp ReStock blue, A~53 matte"),
        ("Science Jr. Latch Bezel / Bar", (82, 83, 85), "gunmetal A~155 (bowl RGB~34)"),
    ]
    sy = y2 + 30
    for name, rgb, detail in swatches:
        draw.rectangle([sx, sy, sx + 48, sy + 32], fill=rgb, outline=(160, 165, 175), width=1)
        draw.text((sx + 58, sy + 1), name, fill=(230, 235, 242), font=f_txt)
        draw.text((sx + 58, sy + 17), f"RGB{rgb}  {detail}", fill=(145, 152, 165), font=load_font(11))
        sy += 40

    sy += 6
    draw.text((sx, sy), "UV Legend:", fill=(215, 220, 230), font=f_hdr)
    sy += 20
    for _, lbl, col in reg_cols:
        draw.rectangle([sx, sy + 2, sx + 12, sy + 13], fill=col)
        draw.text((sx + 18, sy), lbl, fill=(185, 192, 204), font=load_font(12))
        sy += 17

    canvas.save(out_path)


def main():
    t0 = time.time()
    sci_m = parse_mu_full(KSP_RESTOCK / "Science/restock-materialbay-125-1.mu")
    sci1_img = load_ksp_dds(KSP_RESTOCK / "Science/restock-science-1.dds")
    sci1_norm = load_ksp_dds(KSP_RESTOCK / "Science/restock-science-1-n.dds")
    ft_dark_img = load_ksp_dds(KSP_RESTOCK / "FuelTank/restock-fueltank-125-1-dark.dds")

    sci1_arr = np.array(sci1_img)
    ft_dark_arr = np.array(ft_dark_img)
    masks = build_region_masks(sci_m)

    dark_arr, dbg = author_dark_science_texture(sci1_arr, sci1_norm, masks)
    dark_img_dds_orient = Image.fromarray(dark_arr, "RGBA")
    # Save KSP-ready PNG (standard PNG top-down orientation: row 0 = v=1, flipped relative to KSP DDS!)
    dark_path = OUT_DIR / "restock-materialbay-125-dark.png"
    dark_img_dds_orient.transpose(Image.Transpose.FLIP_TOP_BOTTOM).save(dark_path)
    # Also save DDS-orientation PNG (row 0 = v=0) in case operator converts directly to DXT5 .dds without vflip
    dark_img_dds_orient.save(OUT_DIR / "restock-materialbay-125-dark_dds_orient.png")

    # End-to-end orientation proof: reload KSP-ready PNG and flip vertically just like KSP GameDatabase does!
    dark_reloaded_for_render = Image.open(dark_path).transpose(Image.Transpose.FLIP_TOP_BOTTOM)

    # Verify interior bay untouched bit-for-bit!
    ib = masks["interior_bay"] > 0
    ib_diff = np.abs(dark_arr[ib].astype(int) - sci1_arr[ib].astype(int)).max()
    print(f"Interior bay max pixel diff: {ib_diff} (should be 0!)")

    # Report stats on dark regions
    for name, m in [
        ("outer_wall (non-blue)", (masks["outer_wall"] > 0) & (dbg["blue_w"] < 0.1)),
        ("blue_stripe", dbg["blue_w"] > 0.5),
        ("door_outer", (masks["door_outer"] > 0)),
        ("endcap_flat", (masks["endcap_flat"] > 0)),
        ("door_bezel_ring", (masks["door_bezel_ring"] > 0)),
        ("handles", (masks["handles"] > 0)),
    ]:
        p50 = np.percentile(dark_arr[m, :3], 50, axis=0)
        p90 = np.percentile(dark_arr[m, :3], 90, axis=0)
        ma = dark_arr[m, 3].mean()
        print(f"  {name:22s}: medRGB={p50.round(1)} p90RGB={p90.round(1)} meanA={ma:.1f}")

    render_preview_3d(sci1_img, dark_reloaded_for_render, OUT_DIR / "preview_3d.png")
    render_texture_compare(sci1_arr, dark_arr, ft_dark_arr, masks, OUT_DIR / "texture_compare.png")
    print(f"Done in {time.time() - t0:.2f}s")


if __name__ == "__main__":
    main()
