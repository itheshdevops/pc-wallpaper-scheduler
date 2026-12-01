import ctypes
import json
import os
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import List

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "uploads"
SCHEDULE_FILE = BASE_DIR / "schedules.json"

UPLOAD_DIR.mkdir(exist_ok=True)

SPI_SETDESKWALLPAPER = 0x0014
SPIF_UPDATEINIFILE = 0x01
SPIF_SENDCHANGE = 0x02

state_lock = threading.Lock()

app = FastAPI(title="PC Wallpaper Scheduler")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")


def load_schedules() -> List[dict]:
    if not SCHEDULE_FILE.exists():
        return []
    with open(SCHEDULE_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_schedules(items: List[dict]) -> None:
    with open(SCHEDULE_FILE, "w", encoding="utf-8") as f:
        json.dump(items, f, indent=2)


def apply_windows_wallpaper(file_path: str) -> bool:
    abs_path = os.path.abspath(file_path)
    if not os.path.isfile(abs_path):
        print(f"[Skip] File not found: {abs_path}")
        return False
    ok = ctypes.windll.user32.SystemParametersInfoW(
        SPI_SETDESKWALLPAPER,
        0,
        abs_path,
        SPIF_UPDATEINIFILE | SPIF_SENDCHANGE,
    )
    print(f"[Wallpaper] {'Applied' if ok else 'Failed'}: {abs_path}")
    return bool(ok)


def scheduler_loop() -> None:
    while True:
        now = datetime.now()
        changed = False

        with state_lock:
            schedules = load_schedules()
            for item in schedules:
                if item.get("status") == "pending":
                    target = datetime.fromisoformat(item["run_at"])
                    if now >= target:
                        success = apply_windows_wallpaper(item["stored_path"])
                        item["status"] = "applied" if success else "failed"
                        item["applied_at"] = now.isoformat(timespec="seconds")
                        changed = True

            if changed:
                save_schedules(schedules)

        time.sleep(5)


@app.on_event("startup")
def on_startup() -> None:
    t = threading.Thread(target=scheduler_loop, daemon=True)
    t.start()


@app.get("/")
def serve_frontend():
    return FileResponse(BASE_DIR / "index.html")


@app.get("/api/schedules")
def get_schedules():
    with state_lock:
        return load_schedules()


@app.post("/api/schedules")
async def create_schedule(
    wallpaper: UploadFile = File(...),
    run_at: str = Form(...),
):
    ext = Path(wallpaper.filename or "wallpaper.jpg").suffix.lower()
    if ext not in {".jpg", ".jpeg", ".png", ".bmp"}:
        raise HTTPException(status_code=400, detail="Unsupported image format. Use JPG, PNG, or BMP.")

    try:
        parsed_dt = datetime.fromisoformat(run_at)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date/time format.")

    unique_name = f"{uuid.uuid4().hex}{ext}"
    dest_path = UPLOAD_DIR / unique_name

    content = await wallpaper.read()
    with open(dest_path, "wb") as f:
        f.write(content)

    entry = {
        "id": uuid.uuid4().hex[:8],
        "original_name": wallpaper.filename,
        "stored_name": unique_name,
        "stored_path": str(dest_path),
        "url": f"/uploads/{unique_name}",
        "run_at": parsed_dt.isoformat(timespec="minutes"),
        "status": "pending",
        "applied_at": None,
    }

    with state_lock:
        schedules = load_schedules()
        schedules.append(entry)
        schedules.sort(key=lambda x: x["run_at"])
        save_schedules(schedules)

    return entry


@app.post("/api/schedules/{schedule_id}/apply-now")
def apply_now(schedule_id: str):
    with state_lock:
        schedules = load_schedules()
        for item in schedules:
            if item["id"] == schedule_id:
                ok = apply_windows_wallpaper(item["stored_path"])
                item["status"] = "applied" if ok else "failed"
                item["applied_at"] = datetime.now().isoformat(timespec="seconds")
                save_schedules(schedules)
                return item

    raise HTTPException(status_code=404, detail="Schedule not found.")


@app.delete("/api/schedules/{schedule_id}")
def delete_schedule(schedule_id: str):
    with state_lock:
        schedules = load_schedules()
        remaining = [s for s in schedules if s["id"] != schedule_id]
        if len(remaining) == len(schedules):
            raise HTTPException(status_code=404, detail="Schedule not found.")
        save_schedules(remaining)
        return {"deleted": schedule_id}