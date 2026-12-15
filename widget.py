import asyncio
import json
import logging
import plistlib
import tempfile
from pathlib import Path
from urllib.parse import quote

log = logging.getLogger("remote")

SIGN_TIMEOUT_SECONDS = 60
SHORTCUT_COLOR_BLUE = 463140863
SHORTCUT_GLYPH_REMOTE = 59511
MAX_NAME_CHARACTERS = 40


def shortcut_file_name(name):
    cleaned = "".join(character for character in name if character.isalnum() or character in " -_()").strip()
    return (cleaned or "Mac Remote")[:MAX_NAME_CHARACTERS] + ".shortcut"


def run_link(host, token, action):
    return f"https://{host}/api/run?token={quote(token)}&action={quote(json.dumps(action, separators=(',', ':')))}"


def unsigned_shortcut(url):
    return plistlib.dumps(
        {
            "WFWorkflowActions": [
                {
                    "WFWorkflowActionIdentifier": "is.workflow.actions.downloadurl",
                    "WFWorkflowActionParameters": {"WFURL": url, "WFHTTPMethod": "GET", "ShowHeaders": False},
                }
            ],
            "WFWorkflowClientVersion": "2605.0.5",
            "WFWorkflowMinimumClientVersion": 900,
            "WFWorkflowMinimumClientVersionString": "900",
            "WFWorkflowIcon": {"WFWorkflowIconStartColor": SHORTCUT_COLOR_BLUE, "WFWorkflowIconGlyphNumber": SHORTCUT_GLYPH_REMOTE},
            "WFWorkflowImportQuestions": [],
            "WFWorkflowInputContentItemClasses": [],
            "WFWorkflowOutputContentItemClasses": [],
            "WFWorkflowTypes": ["NCWidget", "WatchKit"],
            "WFWorkflowHasOutputFallback": False,
            "WFWorkflowHasShortcutInputVariables": False,
            "WFQuickActionSurfaces": [],
        },
        fmt=plistlib.FMT_BINARY,
    )


async def signed_shortcut(url):
    with tempfile.TemporaryDirectory() as folder:
        unsigned_path = Path(folder) / "unsigned.shortcut"
        signed_path = Path(folder) / "signed.shortcut"
        unsigned_path.write_bytes(unsigned_shortcut(url))
        try:
            process = await asyncio.create_subprocess_exec(
                "shortcuts", "sign", "--mode", "anyone", "--input", str(unsigned_path), "--output", str(signed_path),
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
            )
            _, errors = await asyncio.wait_for(process.communicate(), SIGN_TIMEOUT_SECONDS)
        except (OSError, asyncio.TimeoutError) as error:
            log.warning("Could not sign the widget shortcut: %s", error)
            return None
        if process.returncode != 0 or not signed_path.exists():
            log.warning("Could not sign the widget shortcut: %s", errors.decode("utf-8", "replace").strip())
            return None
        return signed_path.read_bytes()
