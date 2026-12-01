# pc-wallpaper-scheduler

Upload a wallpaper image in the browser, set a date/time, and apply it to the Windows desktop automatically.

**Project files:**

app.py — FastAPI backend, upload handler, schedules.json store, and background scheduler loop.

index.html — Frontend UI to upload, schedule, apply immediately, or delete items.

schedules.json — Saved schedule entries and status (pending, applied, failed).

uploads/ — Uploaded image files (consider adding uploads/ and schedules.json to .gitignore if you do not want local test files tracked).

**How to run it:**

pip install fastapi uvicorn python-multipart

uvicorn app:app --host 127.0.0.1 --port 8000 --reload
