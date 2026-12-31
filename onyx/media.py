"""Media tools: draw images (without an image model), generate images, speak,
and inspect video — each using whatever backend is available and degrading
cleanly when none is.

* ``draw_image``     — the model writes SVG or HTML; Onyx saves it and renders a
  PNG if a renderer exists (Playwright/Chromium, cairosvg, or rsvg-convert).
* ``generate_image`` — calls an image-generation API (OpenAI Images) when a key
  is configured; otherwise explains how to enable it.
* ``speak``          — text-to-speech via the OS voice (Windows SAPI, macOS
  ``say``, Linux ``espeak``/``spd-say``).
* ``video_info``     — media metadata via ``ffprobe`` when installed.

No hard dependencies: every tool checks for its backend first.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

from .config import Config
from .tools import Tool, ToolContext, ToolError


# --------------------------------------------------------------------------
# Rendering vector/markup to PNG
# --------------------------------------------------------------------------

def _render_to_png(src: Path, out_png: Path, is_html: bool) -> str:
    # 1) Playwright (handles both HTML and SVG)
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(src.resolve().as_uri(), wait_until="networkidle", timeout=20000)
            page.screenshot(path=str(out_png), full_page=True)
            browser.close()
        return "playwright"
    except Exception:
        pass
    if not is_html:
        # 2) cairosvg
        try:
            import cairosvg
            cairosvg.svg2png(url=str(src), write_to=str(out_png))
            return "cairosvg"
        except Exception:
            pass
        # 3) rsvg-convert
        if shutil.which("rsvg-convert"):
            try:
                subprocess.run(["rsvg-convert", str(src), "-o", str(out_png)],
                               check=True, capture_output=True, timeout=30)
                return "rsvg-convert"
            except Exception:
                pass
        # 4) ImageMagick
        if shutil.which("magick") or shutil.which("convert"):
            tool = "magick" if shutil.which("magick") else "convert"
            try:
                subprocess.run([tool, str(src), str(out_png)],
                               check=True, capture_output=True, timeout=30)
                return tool
            except Exception:
                pass
    return ""


# --------------------------------------------------------------------------
# Text to speech
# --------------------------------------------------------------------------

def speak_text(text: str) -> str:
    """Speak via the OS. Returns the backend used, or '' if none available."""
    if sys.platform == "darwin" and shutil.which("say"):
        subprocess.Popen(["say", text])
        return "say"
    if sys.platform.startswith("linux"):
        for cmd in (["spd-say", text], ["espeak", text]):
            if shutil.which(cmd[0]):
                subprocess.Popen(cmd)
                return cmd[0]
    if sys.platform.startswith("win"):
        ps = ("Add-Type -AssemblyName System.Speech; "
              "(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak($env:ONYX_TTS)")
        env = {**os.environ, "ONYX_TTS": text}
        subprocess.Popen(["powershell", "-NoProfile", "-Command", ps], env=env)
        return "sapi"
    return ""


# --------------------------------------------------------------------------
# Tools
# --------------------------------------------------------------------------

def build_media_tools(config: Config) -> list[Tool]:
    def _draw(args: dict, ctx: ToolContext) -> str:
        content = str(args.get("content", ""))
        if not content.strip():
            raise ToolError("provide SVG or HTML content to draw")
        fmt = str(args.get("format", "svg")).lower()
        is_html = fmt == "html" or content.lstrip().lower().startswith("<!doctype") or "<html" in content[:200].lower()
        ext = "html" if is_html else "svg"
        out = args.get("output") or f"onyx-image.{ext}"
        src = ctx.resolve(str(out))
        ok, reason = ctx.approval.allow_write(ctx.rel(src))
        if not ok:
            raise ToolError(f"write refused: {reason}")
        src.parent.mkdir(parents=True, exist_ok=True)
        src.write_text(content, encoding="utf-8")
        png = src.with_suffix(".png")
        backend = _render_to_png(src, png, is_html)
        if backend:
            return f"Saved {ctx.rel(src)} and rendered {ctx.rel(png)} (via {backend})."
        return (f"Saved {ctx.rel(src)}. No PNG renderer found — install one of: "
                "playwright (+chromium), cairosvg, rsvg-convert, or ImageMagick.")

    def _generate(args: dict, ctx: ToolContext) -> str:
        prompt = str(args.get("prompt", "")).strip()
        if not prompt:
            raise ToolError("provide an image prompt")
        pc = config.providers.get("openai")
        key = pc.resolve_key() if pc else ""
        if not key:
            raise ToolError("image generation needs OPENAI_API_KEY (OpenAI Images API).")
        out = ctx.resolve(str(args.get("output") or "onyx-generated.png"))
        ok, reason = ctx.approval.allow_write(ctx.rel(out))
        if not ok:
            raise ToolError(f"write refused: {reason}")
        payload = json.dumps({
            "model": str(args.get("model", "gpt-image-1")),
            "prompt": prompt,
            "size": str(args.get("size", "1024x1024")),
            "n": 1,
        }).encode()
        req = urllib.request.Request(
            (pc.base_url or "https://api.openai.com/v1") + "/images/generations",
            data=payload, headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.loads(resp.read())
        except Exception as exc:
            raise ToolError(f"image API failed: {exc}")
        item = (data.get("data") or [{}])[0]
        if item.get("b64_json"):
            out.write_bytes(base64.b64decode(item["b64_json"]))
        elif item.get("url"):
            with urllib.request.urlopen(item["url"], timeout=120) as r:
                out.write_bytes(r.read())
        else:
            raise ToolError("image API returned no image")
        return f"Saved generated image to {ctx.rel(out)}."

    def _speak(args: dict, ctx: ToolContext) -> str:
        text = str(args.get("text", "")).strip()
        if not text:
            raise ToolError("provide text to speak")
        backend = speak_text(text)
        return f"spoke via {backend}" if backend else "no text-to-speech backend available on this system"

    def _video(args: dict, ctx: ToolContext) -> str:
        path = ctx.resolve(str(args.get("path", "")))
        if not path.exists():
            raise ToolError(f"no such file: {ctx.rel(path)}")
        if not shutil.which("ffprobe"):
            raise ToolError("ffprobe (FFmpeg) is not installed; cannot inspect media.")
        try:
            proc = subprocess.run(
                ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                capture_output=True, text=True, timeout=60,
            )
            info = json.loads(proc.stdout or "{}")
        except Exception as exc:
            raise ToolError(f"ffprobe failed: {exc}")
        fmt = info.get("format", {})
        streams = info.get("streams", [])
        lines = [f"{ctx.rel(path)}",
                 f"  duration: {fmt.get('duration', '?')}s  size: {fmt.get('size', '?')} bytes"]
        for s in streams:
            if s.get("codec_type") == "video":
                lines.append(f"  video: {s.get('codec_name')} {s.get('width')}x{s.get('height')} @ {s.get('r_frame_rate')}")
            elif s.get("codec_type") == "audio":
                lines.append(f"  audio: {s.get('codec_name')} {s.get('sample_rate')}Hz {s.get('channels')}ch")
        return "\n".join(lines)

    return [
        Tool("draw_image",
             "Draw an image by writing SVG or HTML; Onyx saves it and renders a PNG if a renderer is available.",
             {"type": "object", "properties": {"content": {"type": "string"}, "format": {"type": "string", "enum": ["svg", "html"]}, "output": {"type": "string"}}, "required": ["content"]},
             _draw, writes=True),
        Tool("generate_image",
             "Generate an image from a text prompt via the OpenAI Images API (needs OPENAI_API_KEY).",
             {"type": "object", "properties": {"prompt": {"type": "string"}, "output": {"type": "string"}, "size": {"type": "string"}}, "required": ["prompt"]},
             _generate, writes=True),
        Tool("speak", "Speak text aloud using the operating system's voice.",
             {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
             _speak),
        Tool("video_info", "Report metadata for an audio/video file using ffprobe (FFmpeg).",
             {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
             _video),
    ]
