"""Generate true animated character videos for <sherlock-avatar> using Gemini Omni 1.2 Flash.

Select which API key to use with --key:
  - prod   -> SHERLOCK_PROD_KEY (default, paid tier)
  - trial  -> SHERLOCK_TRIAL_KEY
  - gemini -> GEMINI_API_KEY

Usage:
  python3 scripts/generate_avatar_videos.py --key prod
  python3 scripts/generate_avatar_videos.py --key gemini --states greeting thinking
"""

import argparse
import base64
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict

KEY_ENV_MAP = {
    "prod": "SHERLOCK_PROD_KEY",
    "trial": "SHERLOCK_TRIAL_KEY",
    "gemini": "GEMINI_API_KEY",
}

STATE_PROMPTS: Dict[str, Dict[str, object]] = {
    "greeting": {
        "loop": False,
        "duration": 4,
        "prompt": (
            "The tweed-and-brass robot detective lifts his right hand to politely tip "
            "his deerstalker cap, gives a warm subtle smile and small nod, then lowers "
            "his hand back to rest. Fixed studio camera, dark charcoal-navy background, "
            "no text, no subtitles."
        ),
    },
    "idle": {
        "loop": True,
        "duration": 4,
        "prompt": (
            "Seamless loop. The tweed-and-brass robot detective breathes calmly with "
            "an occasional natural blink and gentle warm metallic shimmer across the "
            "brass chest puzzle-gear emblem. Fixed studio camera, dark charcoal-navy "
            "background, no text."
        ),
    },
    "listening": {
        "loop": True,
        "duration": 4,
        "prompt": (
            "Seamless loop. The tweed-and-brass robot detective leans in slightly with "
            "an attentive, understanding expression, makes a gentle nod, and soft cyan "
            "light pulses subtly near the ear pieces. Fixed studio camera, dark "
            "charcoal-navy background, no text."
        ),
    },
    "thinking": {
        "loop": True,
        "duration": 4,
        "prompt": (
            "Seamless loop. The tweed-and-brass robot detective shifts his eyes "
            "thoughtfully side to side while the brass chest puzzle-gear and three "
            "small lower gears slowly rotate with a warm golden glow. Fixed studio "
            "camera, dark charcoal-navy background, no text."
        ),
    },
    "alert": {
        "loop": True,
        "duration": 4,
        "prompt": (
            "The tweed-and-brass robot detective raises his head attentively with a "
            "focused, alert expression as the brass chest emblem flashes a brief warm "
            "amber highlight. Fixed studio camera, dark charcoal-navy background, no text."
        ),
    },
}


def load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def resolve_api_key(choice: str) -> tuple[str, str]:
    load_env_file(Path(".env"))
    load_env_file(Path.home() / ".env")
    env_var = KEY_ENV_MAP[choice]
    key = os.environ.get(env_var, "").strip()
    return env_var, key


def convert_to_webm(mp4_path: Path, webm_path: Path) -> bool:
    if not shutil.which("ffmpeg"):
        return False
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(mp4_path),
        "-c:v",
        "libvpx-vp9",
        "-b:v",
        "0",
        "-crf",
        "32",
        "-an",
        str(webm_path),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Sherlock avatar videos.")
    parser.add_argument(
        "--key",
        choices=list(KEY_ENV_MAP.keys()),
        default="prod",
        help="API key tier to use: prod (SHERLOCK_PROD_KEY), trial (SHERLOCK_TRIAL_KEY), or gemini (GEMINI_API_KEY).",
    )
    parser.add_argument(
        "--states",
        nargs="+",
        choices=list(STATE_PROMPTS.keys()),
        default=list(STATE_PROMPTS.keys()),
        help="Which avatar states to generate.",
    )
    parser.add_argument(
        "--image",
        default="public/avatar/idle.png",
        help="Source portrait PNG path.",
    )
    parser.add_argument(
        "--out-dir",
        default="public/avatar",
        help="Output directory for generated avatar videos.",
    )
    args = parser.parse_args()

    env_var, api_key = resolve_api_key(args.key)
    if not api_key:
        print(f"ERROR: {env_var} is not set in the environment, .env, or ~/.env.")
        print(f'Add it safely with: read -s K && echo "{env_var}=$K" >> .env && unset K')
        return 1

    try:
        from google import genai
    except ImportError:
        print("ERROR: google-genai is not installed. Run: pip install -U google-genai")
        return 1

    src_path = Path(args.image)
    if not src_path.exists():
        print(f"ERROR: Source image not found: {src_path}")
        return 1

    img_b64 = base64.b64encode(src_path.read_bytes()).decode("ascii")
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    client = genai.Client(api_key=api_key)

    for state in args.states:
        spec = STATE_PROMPTS[state]
        print(f"[{state}] Generating {spec['duration']}s animation using {env_var}...")
        inputs = [
            {
                "type": "image",
                "mime_type": "image/png",
                "data": img_b64,
            }
        ]
        if spec["loop"]:
            inputs.append(
                {
                    "type": "image",
                    "mime_type": "image/png",
                    "data": img_b64,
                }
            )
        inputs.append({"type": "text", "text": str(spec["prompt"])})

        interaction = client.interactions.create(
            model="gemini-omni-1.2-flash",
            input=inputs,
            response_modalities=["video"],
            generation_config={"video_config": {"duration_seconds": spec["duration"]}},
        )
        video = getattr(interaction, "output_video", None)
        if not video or not getattr(video, "data", None):
            print(f"[{state}] WARNING: No video returned (check regional restrictions or quota).")
            continue

        mp4_path = out_dir / f"{state}.mp4"
        mp4_path.write_bytes(base64.b64decode(video.data))
        webm_path = out_dir / f"{state}.webm"
        if convert_to_webm(mp4_path, webm_path):
            print(f"[{state}] Saved {webm_path} (and {mp4_path})")
        else:
            print(f"[{state}] Saved {mp4_path} (install ffmpeg to convert to .webm)")

    return 0


if __name__ == "__main__":
    sys.exit(main())
