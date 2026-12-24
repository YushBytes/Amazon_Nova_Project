"""Prepare the recorded demonstration on a running, isolated stack.

    python scripts/demo_advert.py OUT.json       # then frontend/scripts/record-walkthrough.mjs

Renders an original synthetic advert (invented brands, no third-party media),
creates a throwaway account, project and brand policy, and writes what the
recorder needs. The analysis, correction and check are NOT done here: they
happen on camera, with the real local model.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

os.environ.setdefault("NOVAFLOW_API_BASE", "http://localhost:8080/api")
os.environ.setdefault("NOVAFLOW_WEB_ORIGIN", "http://localhost:8080")
import httpx  # noqa: E402

import _localhost_cookies  # noqa: E402

API, ORIGIN = os.environ["NOVAFLOW_API_BASE"], os.environ["NOVAFLOW_WEB_ORIGIN"]
_localhost_cookies.allow_for(ORIGIN)
SIZE, FPS, SECONDS = (1280, 720), 24, 12
RULES = [
    {"kind": "prohibited_visual", "title": "No Zestra branding", "severity": "high",
     "category": "competitor_branding", "phrases": ["ZESTRA"], "allowed_phrases": ["Larkspur", "LARK"],
     "description": "The ZESTRA soft drink brand: its name, logo or products."},
    {"kind": "prohibited_visual", "title": "No clinical claims", "severity": "medium", "category": "claims",
     "phrases": ["Clinically proven"], "description": "Text that claims the drink is clinically proven."},
    {"kind": "required_visual", "title": "Recycling notice", "severity": "medium", "category": "disclaimer",
     "phrases": ["Please recycle this can"],
     "description": "The notice Please recycle this can must be shown."},
]


def render(out: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont

    w, h = SIZE
    font = ImageFont.load_default

    def sky(top, bottom):
        column = Image.new("RGB", (1, h))
        column.putdata([tuple(int(a + (b - a) * y / h) for a, b in zip(top, bottom)) for y in range(h)])
        return column.resize(SIZE)

    def can(draw, x, y, name, colour, dark):
        draw.ellipse([x - 12, y + 330, x + 182, y + 372], fill=(60, 48, 40))
        draw.rounded_rectangle([x, y, x + 170, y + 350], 26, fill=colour)
        draw.rectangle([x + 128, y + 26, x + 150, y + 324], fill=dark)
        draw.ellipse([x + 8, y - 12, x + 162, y + 26], fill=(205, 208, 212), outline=(120, 124, 130), width=3)
        draw.text((x + 66, y + 180), name, anchor="mm", font=font(34), fill="white")

    morning, table = sky((250, 196, 140), (253, 236, 205)), sky((150, 200, 225), (232, 240, 235))
    pipe = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
                             "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p",
                             "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE)
    for n in range(SECONDS * FPS):
        t = n / FPS
        image = (morning if t < 4 or t >= 9 else table).copy()
        draw = ImageDraw.Draw(image)
        if t < 4:
            draw.ellipse([830, 130, 1130, 430], fill=(255, 224, 150))
            can(draw, 230, 210, "LARK", (32, 92, 160), (22, 66, 120))
            draw.text((800, 520), "Morning, in a can.", anchor="mm", font=font(58), fill=(60, 40, 30))
        elif t < 9:
            draw.rectangle([0, 500, w, h], fill=(166, 122, 82))
            for y in range(540, h, 60):
                draw.line([0, y, w, y], fill=(140, 100, 66), width=3)
            can(draw, 280, 230, "LARK", (32, 92, 160), (22, 66, 120))
            if t >= 5:
                can(draw, 850, 230, "ZESTRA", (206, 62, 32), (160, 42, 20))
        else:
            draw.text((w / 2, 270), "LARK", anchor="mm", font=font(130), fill=(32, 92, 160))
            draw.text((w / 2, 440), "Clinically proven energy", anchor="mm", font=font(62), fill=(60, 40, 30))
        pipe.stdin.write(image.tobytes())
    pipe.stdin.close()
    if pipe.wait():
        raise RuntimeError("could not render the advert")


def main(out: str) -> int:
    clip = Path(tempfile.mkdtemp()) / "larkspur-advert.mp4"
    render(clip)
    email, password = f"demo-{uuid.uuid4().hex[:6]}@example.com", f"demo {uuid.uuid4().hex}"
    c = httpx.Client(base_url=API, headers={"Origin": ORIGIN}, timeout=60)

    def call(method, path, body=None):
        return c.request(method, path, json=body).raise_for_status().json()

    session = call("POST", "/auth/signup", {"email": email, "password": password, "display_name": "Demo Reviewer",
                                             **_localhost_cookies.invitation(API, email)})
    c.headers["X-CSRF-Token"] = session["csrf_token"]
    project = call("POST", "/projects", {"name": "Larkspur summer advert", "brand_names": ["Larkspur", "LARK"]})
    policy = call("POST", "/policies", {"name": "Larkspur brand rules"})
    policy = call("PATCH", f"/policies/{policy['policy_id']}", {"revision": policy["revision"], "rules": RULES})
    policy = call("POST", f"/policies/{policy['policy_id']}/publish", {"revision": policy["revision"]})
    call("POST", f"/projects/{project['project_id']}/policy",
         {"revision": project["revision"], "policy_id": policy["policy_id"], "version": 1})
    # A throwaway account on an isolated stack; the file is for the recorder only.
    Path(out).write_text(json.dumps({"base": ORIGIN, "email": email, "password": password, "clip": str(clip),
                                     "project": project["project_id"], "policy": policy["policy_id"]}))
    print(f"ready: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
