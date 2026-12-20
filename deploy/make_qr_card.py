"""Printable QR card(s) for the public link.

Usage (from ~/quality-app):
    .venv/bin/python deploy/make_qr_card.py --url https://quality.example.com/
    .venv/bin/python deploy/make_qr_card.py --url https://quality.example.com/ --short bit.ly/xyz --logo logo.png
Writes docs/qr/quality-qr.png and docs/qr/quality-qr-card.pdf (A4, two cards to cut).
"""
import argparse
import base64
import html
import io
from pathlib import Path

import qrcode
from PIL import Image
from qrcode.constants import ERROR_CORRECT_H
from weasyprint import HTML

APP = Path(__file__).resolve().parents[1]
OUT = APP / "docs" / "qr"


def qr_png(data, logo_path):
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_H, box_size=24, border=2)
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0f1b2d", back_color="white").convert("RGBA")
    if logo_path.exists():
        logo = Image.open(logo_path).convert("RGBA")
        side = int(img.width * 0.22)
        logo.thumbnail((side, side), Image.LANCZOS)
        pad = int(side * 0.12)
        badge = Image.new("RGBA", (logo.width + 2 * pad, logo.height + 2 * pad), "white")
        badge.alpha_composite(logo, (pad, pad))
        img.alpha_composite(badge, ((img.width - badge.width) // 2, (img.height - badge.height) // 2))
    return img.convert("RGB")


def data_uri(path_or_img):
    buf = io.BytesIO()
    img = path_or_img if isinstance(path_or_img, Image.Image) else Image.open(path_or_img)
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def card(qr_uri, logo_uri, url, short):
    shown = html.escape((short.replace("https://", "").replace("http://", "")) if short else url.replace("https://", "").rstrip("/"))
    return f"""
<div class="card">
  <div class="stripe"></div>
  <div class="head">{f'<img class="logo" src="{logo_uri}">' if logo_uri else ''}<h1>إدارة الجودة</h1></div>
  <p class="lead">امسح الكود بكاميرا الموبايل</p>
  <img class="qr" src="{qr_uri}">
  <div class="link" dir="ltr">{shown}</div>
  {'<div class="link-hint">أو اكتب اللينك ده في المتصفح</div>' if short else ''}
  <table class="steps">
    <tr><td class="n"><span>1</span></td><td>افتح الكاميرا ووجّهها على الكود، واضغط على اللينك اللي هيظهر.</td></tr>
    <tr><td class="n"><span>2</span></td><td>ادخل باسم الدخول وكلمة السر بتوعك.</td></tr>
    <tr><td class="n"><span>3</span></td><td>من قايمة المتصفح اختار «إضافة إلى الشاشة الرئيسية» علشان يبقى زي التطبيق.</td></tr>
  </table>
  <p class="foot">لو نسيت كلمة السر أو الحساب اتقفل، كلّم مدير النظام.</p>
</div>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True, help="the app's address that the QR opens")
    ap.add_argument("--short", default="", help="short link to print on the card, e.g. bit.ly/xyz")
    ap.add_argument("--logo", default="", help="a picture to put in the middle of the QR (optional)")
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    logo = Path(args.logo) if args.logo else APP / "no-logo"   # a path that doesn't exist = no logo
    # the QR always opens the full address directly (works even if the short-link service is down);
    # the short link is only printed for people who type it
    target = args.url
    img = qr_png(target, logo)
    img.save(OUT / "quality-qr.png", optimize=True)
    qr_uri, logo_uri = data_uri(img), (data_uri(logo) if logo.exists() else "")
    link_size = "16pt" if args.short else "9.5pt"

    page = f"""<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><style>
@page {{ size: A4; margin: 0; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; font-family: "Noto Sans Arabic", sans-serif; color: #0f1b2d; }}
.half {{ height: 148.4mm; padding: 6mm 18mm; overflow: hidden; display: flex; align-items: center; justify-content: center; }}
.half + .half {{ border-top: 0.6pt dashed #9aa4b2; }}
.card {{ width: 100%; height: 100%; border: 1pt solid #e1e6ee; border-radius: 12pt; padding: 6mm 10mm 4mm; position: relative; overflow: hidden; text-align: center; }}
.stripe {{ position: absolute; top: 0; left: 0; right: 0; height: 5pt; background: linear-gradient(90deg, #D72445 0 33.3%, #FFCB2B 33.3% 66.6%, #24BC96 66.6%); }}
.head {{ display: flex; align-items: center; justify-content: center; gap: 8pt; }}
.logo {{ height: 30pt; }}
h1 {{ font-family: "Noto Kufi Arabic", sans-serif; font-size: 20pt; margin: 0; color: #D72445; }}
.lead {{ font-size: 12pt; font-weight: 700; margin: 2pt 0 2pt; }}
.qr {{ width: 60mm; height: 60mm; image-rendering: pixelated; }}
.link {{ font: 700 {link_size} "DejaVu Sans", sans-serif; color: #0d7f63; margin: 2pt 0 0; word-break: break-all; }}
.link-hint {{ font-size: 8.5pt; color: #667385; margin: 0 0 5pt; }}
.steps {{ margin: 0 auto; border-collapse: collapse; font-size: 9.5pt; line-height: 1.5; }}
.steps td {{ text-align: right; padding: 1.5pt 0; vertical-align: middle; }}
.steps td.n {{ width: 18pt; }}
.steps td.n span {{ display: block; width: 13pt; height: 13pt; line-height: 13pt; border-radius: 50%; background: #FFCB2B; color: #3b2f00; text-align: center; font: 700 8pt 'DejaVu Sans'; }}
.foot {{ font-size: 8.5pt; color: #667385; margin: 4pt 0 0; }}
</style></head><body>
<div class="half">{card(qr_uri, logo_uri, args.url, args.short)}</div>
<div class="half">{card(qr_uri, logo_uri, args.url, args.short)}</div>
</body></html>"""
    HTML(string=page).write_pdf(OUT / "quality-qr-card.pdf")
    print("QR ->", target)
    print("wrote", OUT / "quality-qr.png", "and", OUT / "quality-qr-card.pdf")


if __name__ == "__main__":
    main()
