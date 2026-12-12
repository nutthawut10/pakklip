"""Script writing, engine recommendation, and the hybrid FFmpeg renderer."""

import asyncio
import shutil
import subprocess
import textwrap
from pathlib import Path

import httpx

from app import config
from app.catalog import opportunity_score

VOICES = {
    "female": ("th-TH-PremwadeeNeural", "+0%"),
    "male": ("th-TH-NiwatNeural", "+0%"),
    "teen": ("th-TH-PremwadeeNeural", "+8%"),
}

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/tlwg/Garuda.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansThai-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansThai-Bold.ttf",
    "C:/Windows/Fonts/LeelawUI.ttf",
    "C:/Windows/Fonts/tahoma.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
]


def find_font() -> str | None:
    for candidate in FONT_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    return None


def clip_cost_usd(engine: dict, seconds: int = 8) -> float:
    per_sec = float(engine["cost_per_sec_usd"])
    markup = float(engine["markup_pct"] or 0) / 100
    return round(per_sec * seconds * (1 + markup), 4)


def recommend(product: dict, engines: list[dict], connected: set[str]) -> tuple[str, str]:
    price = float(product.get("price") or 0)
    rate = float(product.get("commission_rate") or 0)
    title = (product.get("title") or "").lower()
    payout = price * rate / 100
    hybrid = "hybrid_ffmpeg"
    if payout >= 80 and "veo" in connected:
        return "veo_3_1_fast", "ค่าคอมต่อชิ้นสูงพอที่จะใช้คลิปพรีเมียม 8 วินาทีได้"
    if any(word in title for word in ("เสื้อ", "กระเป๋า", "รองเท้า")) and "luma" in connected:
        return "luma_ray_3", "สินค้าแฟชั่นที่ต้องคงทรง ใช้ภาพนิ่งขยับสั้นๆ"
    if "hybrid_ffmpeg" not in {row["code"] for row in engines}:
        return hybrid, "สูตรภาพสินค้าจริง"
    return hybrid, "สินค้าตรงปกและต้นทุนต่ำที่สุด เหมาะกับคลิปปักตะกร้า"


def write_script(product: dict, provider: str = "template") -> dict:
    title = product.get("title") or "สินค้านี้"
    short = title.split(" ")[0]
    price = float(product.get("price") or 0)
    commission = float(product.get("estimated_commission") or 0)
    reviews = product.get("scraped_reviews") or []
    proof = reviews[0] if reviews else f"เรต {product.get('rating') or '-'} จากคนที่ซื้อไปแล้ว"
    price_text = f"{price:,.0f} บาท" if price else "ราคาในตะกร้า"
    script = {
        "hook": f"ถ้ายังซื้อ{short}ใบเดิมอยู่ ดูคลิปนี้ 3 วินาที",
        "pain": f"ของถูกบางทีใช้ไม่ถึงเดือน แต่ใบนี้คนซื้อซ้ำเพราะ {proof}",
        "proof": f"{title} อยู่ที่ {price_text} ค่าคอมโดยประมาณ {commission:,.0f} บาทต่อชิ้น",
        "cta": "กดตะกร้าซ้ายล่างได้เลย ลิงก์อยู่ในคอมเมนต์ด้วย",
        "scenes": [
            {"caption": f"หยุดดู {short}", "prompt": f"Slow push-in on the real product photo of {title}, soft daylight, label readable"},
            {"caption": proof, "prompt": "Cut to a close detail of the product in use, no warped packaging"},
            {"caption": "กดตะกร้าซ้ายล่าง", "prompt": "End card with the product centered and space at the lower left for a basket button"},
        ],
        "provider": provider,
    }
    return script


def blocked(script: dict) -> str | None:
    blob = " ".join(
        [script.get("hook", ""), script.get("pain", ""), script.get("proof", ""), script.get("cta", "")]
    ).lower()
    for term in config.BLOCKED_TERMS:
        if term.lower() in blob:
            return term
    return None


def gemini_script(product: dict, api_key: str) -> dict | None:
    prompt = textwrap.dedent(
        f"""
        เขียนสคริปต์คลิป Affiliate ภาษาไทย ความยาวพูดประมาณ 15 วินาที
        สินค้า: {product.get('title')}
        ราคา: {product.get('price')} บาท
        รีวิวที่มี: {product.get('scraped_reviews')}
        ตอบเป็น JSON เท่านั้น ด้วยคีย์ hook, pain, proof, cta
        โทนคนเล่าของที่ใช้เอง ไม่ใช้คำว่า "สุดยอด" "พลาดไม่ได้" และไม่กล่าวอ้างเกินรีวิว
        """
    ).strip()
    try:
        response = httpx.post(
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent",
            params={"key": api_key},
            json={"contents": [{"parts": [{"text": prompt}]}]},
            timeout=30,
        )
        data = response.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"]
    except Exception:
        return None
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    import json

    try:
        parsed = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    script = write_script(product, provider="gemini")
    for key in ("hook", "pain", "proof", "cta"):
        if parsed.get(key):
            script[key] = str(parsed[key]).strip()
    script["provider"] = "gemini"
    return script


def render_hybrid(job: dict, product: dict, workdir: Path, progress) -> Path:
    workdir.mkdir(parents=True, exist_ok=True)
    progress(12, "กำลังเตรียมภาพสินค้า")
    image = _materialize_image(product, workdir / "still.jpg")
    script = job.get("script_json") or {}
    width, height = config.ASPECTS.get(job.get("aspect_ratio") or "9:16", (1080, 1920))
    hook = _clean(script.get("hook") or product.get("title") or "ปักตะกร้า")
    cta = _clean(script.get("cta") or "กดตะกร้าซ้ายล่าง")
    (workdir / "hook.txt").write_text(hook, encoding="utf-8")
    (workdir / "cta.txt").write_text(cta, encoding="utf-8")
    progress(36, "กำลังเรนเดอร์ภาพและซับไตเติล")
    silent = workdir / "silent.mp4"
    _ffmpeg_picture(image, silent, width, height, workdir / "hook.txt", workdir / "cta.txt")
    progress(72, "กำลังใส่เสียงพากย์")
    spoken = " ".join(
        part for part in (script.get("hook"), script.get("pain"), script.get("cta")) if part
    )
    voice_file = workdir / "voice.mp3"
    voiced = _speak(spoken, job.get("voice") or "female", voice_file)
    final = workdir / "final.mp4"
    if voiced:
        progress(88, "กำลังประกอบเสียงกับภาพ")
        _mux(silent, voice_file, final)
    else:
        progress(88, "ไม่มีเสียงพากย์ในรอบนี้ ใช้ภาพและซับไตเติล")
        shutil.copyfile(silent, final)
    progress(96, "กำลังเก็บไฟล์")
    return final


def _clean(text: str) -> str:
    return " ".join(str(text).split())[:90]


def _materialize_image(product: dict, dest: Path) -> Path:
    images = product.get("image_urls") or []
    if isinstance(images, str):
        images = [images]
    src = images[0] if images else ""
    if isinstance(src, str) and src.startswith("/static/"):
        local = config.APP_DIR / src.lstrip("/")
        # /static/products/... lives in app/static
        local = config.APP_DIR / "static" / src.split("/static/", 1)[-1]
        if local.exists():
            shutil.copyfile(local, dest)
            return dest
    if isinstance(src, str) and src.startswith("http"):
        try:
            response = httpx.get(src, timeout=20, follow_redirects=True)
            response.raise_for_status()
            dest.write_bytes(response.content)
            return dest
        except Exception:
            pass
    _placeholder(dest, product.get("title") or "Pakklip")
    return dest


def _placeholder(dest: Path, title: str):
    font = find_font()
    color = "0xF5F5F7"
    draw = ""
    if font:
        label = dest.with_suffix(".txt")
        label.write_text(_clean(title), encoding="utf-8")
        draw = f",drawtext=fontfile='{_ff(font)}':textfile='{_ff(label)}':fontsize=42:fontcolor=0x1D1D1F:x=(w-text_w)/2:y=(h-text_h)/2"
    cmd = [
        "ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c={color}:s=1080x1920:d=1",
        "-vf", f"format=yuv420p{draw}", "-frames:v", "1", str(dest),
    ]
    subprocess.run(cmd, check=True, capture_output=True)


def _ff(path: Path | str) -> str:
    return Path(path).as_posix().replace(":", "\\:")


def _ffmpeg_picture(image: Path, dest: Path, width: int, height: int, hook: Path, cta: Path):
    font = find_font()
    scale = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},fps=25,format=yuv420p"
    )
    if font:
        font_arg = _ff(font)
        hook_arg = _ff(hook)
        cta_arg = _ff(cta)
        scale += (
            f",drawtext=fontfile='{font_arg}':textfile='{hook_arg}':fontsize=54:fontcolor=white:"
            f"box=1:boxcolor=black@0.45:boxborderw=18:x=(w-text_w)/2:y=h*0.16:enable='lt(t,4)'"
            f",drawtext=fontfile='{font_arg}':textfile='{cta_arg}':fontsize=48:fontcolor=white:"
            f"box=1:boxcolor=0xFF9500@0.92:boxborderw=16:x=w*0.08:y=h*0.72:enable='gte(t,4)'"
        )
    cmd = [
        "ffmpeg", "-y", "-loop", "1", "-i", str(image),
        "-vf", scale, "-t", "8", "-r", "25",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(dest),
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True)
    except subprocess.CalledProcessError:
        # Font or filter failed. Render the picture without captions.
        cmd[cmd.index("-vf") + 1] = (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},fps=25,format=yuv420p"
        )
        subprocess.run(cmd, check=True, capture_output=True)


def _speak(text: str, voice_key: str, dest: Path) -> bool:
    if not text.strip():
        return False
    voice, rate = VOICES.get(voice_key, VOICES["female"])
    try:
        import edge_tts
    except ImportError:
        return False

    async def _run():
        communicate = edge_tts.Communicate(text[:240], voice, rate=rate)
        await communicate.save(str(dest))

    try:
        asyncio.run(_run())
    except Exception:
        return False
    return dest.exists() and dest.stat().st_size > 1000


def _mux(video: Path, audio: Path, dest: Path):
    cmd = [
        "ffmpeg", "-y", "-i", str(video), "-i", str(audio),
        "-c:v", "copy", "-c:a", "aac", "-shortest", "-movflags", "+faststart",
        str(dest),
    ]
    subprocess.run(cmd, check=True, capture_output=True)


def score_of(product: dict) -> int:
    return opportunity_score(
        product.get("price"), product.get("commission_rate"), product.get("sales_volume"), product.get("rating")
    )
