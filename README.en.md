# LM Labeling Tool

[한국어](README.md) | **English** | [中文](README.zh-CN.md)

A labeling tool for **correcting, on your own PC**, the stitched images and crack masks produced by the AI server.
Edit crack masks, mark repair areas (OBB) and check the scale (px/cm), then upload the results back to the server (EC2).

Workflow: **Log in → Fetch a new job → Label → Save and upload**

---

## Download

[**Download the latest version (Releases)**](https://github.com/CYHooo/labeling-tool/releases/latest) — take **one** file for your system from the table at the top of the page.

| System | File | Size |
|---|---|---|
| Windows 10 / 11 (64-bit) | `LM_LabelingTool-Setup-v<version>.exe` | about 400 MB |
| Ubuntu 22.04 / 24.04 (64-bit) | `lm-labeling-tool_<version>_amd64.deb` | about 400 MB |
| macOS 14 or later, Apple Silicon (M series) | `LM_LabelingTool-v<version>-macos14-arm64.dmg` | about 400 MB |

## Install

### Windows

1. Double-click the downloaded `LM_LabelingTool-Setup-v<version>.exe`.
2. If "Windows protected your PC" appears, click **More info → Run anyway**.
3. Go through the setup wizard with the defaults. No administrator rights are needed.
4. Start **LM_LabelingTool** from the **Start menu**.

### Ubuntu

```bash
sudo dpkg -i lm-labeling-tool_<version>_amd64.deb
```

Start **LM Labeling Tool** from the applications menu.

### macOS

**Apple menu → About This Mac** shows which Mac you have: a "Chip" that starts with Apple M means Apple Silicon. Intel Macs are not supported (v0.2.24 was the last version for them).

1. Open the dmg and drag **LM_LabelingTool** into the **Applications** folder.
2. Double-click **LM_LabelingTool** in the Applications folder. When macOS says Apple could not verify it, close the warning (do not move it to the Trash).
3. Open **System Settings → Privacy & Security**, click **Open Anyway** in the "Security" section near the bottom, and enter your password.
4. From then on a double-click starts it.

The build is not signed with an Apple developer certificate or notarized, which is why these steps are needed once, the first time.

## Updates

The app checks for a new version **at startup, every 4 hours while running**, and **when you log in**.

- At log-in, a new version has to be installed before the job list opens. "Update" installs it and restarts the app; log in again afterwards. "Cancel" keeps you on the login screen. Without an internet connection, or if the update fails, the app says why and continues with the current version.
- The checks at startup and every 4 hours still offer "Later".

- Small updates (a few MB) are downloaded in the background first, then offered. "Restart and update" applies them right away. On Ubuntu you enter your password once.
- On macOS every update downloads the whole dmg (about 400 MB). The app shows the size first and, once you agree, replaces itself and restarts.
- While you are labeling, the app does not interrupt you; it asks when you close the job window.
- A large update that needs the full installer shows its size first and is never downloaded without your consent.
- If an update fails or the power goes out midway, the app returns to the previous version.

## How to use

After signing in, the job list opens. Fetch a new job from the server, or continue a job already on this PC, then label and upload it.

### 1. Log in and open a job

On the first screen, enter the **ID** and **password** of your server account, then click "Log in". There is no server address or key to enter. The ID is saved and filled in next time; the password is never stored. The display language and the version are at the bottom of this screen.

After logging in, the jobs screen opens: **Local jobs** lists the jobs already on this PC, newest first. "Log out" at the top right returns to the first screen. When a sign-in expires after a long time without use, the app asks you to log in again; the labeling on this PC is kept.

- **A new job**: "Fetch a new job" → pick the "Job ID"; photos are "All" by default, or choose "Range" for a photo-number range (e.g. 10 ~ 50) → "Fetch". The labeling window opens once the photos are in. After a "Range" fetch it lists just those photos; "Show all" above the list shows every photo of the job on this PC (upload covers the listed photos).
- **A job you already have**: pick it in the list and click "Open" (or double-click). Uploads go to the server the job came from.
- The list opens most recently modified first. Click a column header (inspection name, photos / uploaded, last modified) to sort by it; click again to reverse. Hover over a row to see its job number. The photo count leaves out photos deleted on the server.
- When the server cannot be reached, `admin` / `admin` logs in to open and save the jobs already on this PC. Fetching a new job and uploading need a server account.
- Fetching a job that is already on this PC asks "Open" or "Fetch again". Fetching again keeps your labeling and upload records. A same-numbered job fetched from another server can't be opened here.

### 2. Label

The top of the left column shows the inspection name and the photo count; "?" opens the help, which holds every tool's usage and shortcuts. The image list shows "No." (the photo number), "Side" and "File name", with "Previous" / "Next" / "Save draft" (A / D / S) below it. The triangle at the middle of the list's right edge (or L) collapses and expands the list.

The right panel holds, from the top, "Display · Scale", "Edit tools", and "Save and upload" pinned at the bottom. Under "Edit tools", click "View", "Brush", "AI select" or "Repair area": the selected tool is the editing mode ("View" edits nothing), and its options appear right below. The type is chosen from the type list on the Brush and AI select pages (number keys 1-9).

**Types** are crack, spalling and the types registered on the server (efflorescence, water leakage, exposed rebar, tile detachment and so on). The server numbers the types, so a number means the same on every PC and in every language; only the name follows the language of the screen (Korean, English, Chinese), and the Korean name is shown where a type has no name in that language. Every type except the crack is an area: Brush, Fill, AI select, repair areas and the upload work for it exactly as for spalling.

- **Adding a type**: signed in with an account that may add types (staff, administrators), a "+" appears next to the type list. Enter the Korean name (required: it is the official name), the English and Chinese names (optional) and a colour. If a type with the same name already exists in any language, no new one is made and the existing type is selected. Without the permission or without a connection to the server there is no "+".
- **Retired types**: a type retired on the server can no longer be chosen. What was labelled with it stays on the photo with its name and colour, and is kept as it is when saving and uploading.

| Feature | What it does |
|---|---|
| **Display** | "Display · Scale" has one switch per type (crack, spalling, the other types), plus the highlight around cracks and the 15 cm boundary around repair areas. They change the view only, never what is saved or uploaded. A hidden type shows again when you start editing it. |
| **Scale (px/cm)** | Shows the value the server computed; it cannot be changed. "Measure" appears only for a photo the server gave no scale: click two points of a reference line and enter its real length. A value measured by hand earlier stays in effect and is shown in amber. |
| **Brush** (B) | Paints a crack or another type at the brush's own width. For cracks, set the brush close to the real crack width: the width figures are measured from it. |
| **Fill** (G) | A switch on the Brush page. Click inside a closed region to fill it with the current type (not cracks). Every labelled pixel is a border; a region that reaches the photo's edge is not closed and is not filled. Ctrl+Z undoes it. |
| **Back to AI result** | Puts this photo's labels back to what the AI first detected. It counts as one edit, so Ctrl+Z undoes it. Not available for a photo without an AI result. |
| **AI select (cracks)** | Choose the "Crack" type and click a crack once: the connected crack is selected at its width. Right-click to exclude. If only part is selected, keep clicking along the crack, and fill in what is still missing with the brush. Fine cracks can come out 1-2 px too wide, so check them when the width matters. |
| **AI select (spalling · the other types)** | Left-click to include and right-click to exclude; the region is found automatically. "Confirm" records it as the chosen (area) type; Enter also confirms. Ctrl+Z undoes the last point and Esc clears all unconfirmed points. Until confirmed, the selection is drawn in its type's colour (red for a crack) with a white outline. Pressing S or moving to another photo confirms an unconfirmed selection automatically. |
| **AI select speed** | A usable GPU is used automatically, otherwise the CPU. There is nothing to set. The "?" help window shows at the bottom which one is in use. |
| **Repair area** (X) | Mark repair regions with rotatable rectangles (OBB). Overlaps are counted once. |
| **Surface** | "Display · Scale" shows the photo's surface (Floor / Wall / Ceiling) and the shooting angle; if the surface is wrong, fix it with the buttons. The server decides the surface; with no value it shows "Unknown". The image list shows it in the "Side" column, with corrected values in amber. An upload sends only the surface, not the images again. |
| **Delete photo** | Signed in with a server account allowed to delete photos, each row of the image list ends in a trash button. After you confirm, the original photo and its labels are deleted on the server at once, for good. The deleted photo stays in the list, red and struck through, to be looked at only, and its files stay on this PC; the numbers of the photos after it are then fetched again. Photos cannot be deleted while an upload runs. |
| **Photo numbers** | Opening a job takes the server's current photo numbers. A photo deleted on the server is a red, struck-through row with `—` for its number. It can be viewed but not edited, and it is neither uploaded nor counted. |

No GPU is needed. The first click in a new place takes about a second to analyse; further clicks there are immediate.

Your work is saved automatically when you move to another image; "Save draft" (S) saves it on demand. A draft is saved on this PC only.

When you are done, "Job list" at the top left goes back to the job list, so you can choose another job without signing in again. The photo on screen is saved first, and you are asked about photos not uploaded yet.

### 3. Save and upload

"Save and upload" saves the photo on screen first, then uploads **only the photos you edited**, together with the mask, highlight and 15 cm boundary. After uploading, the app reads the server back to confirm every photo arrived and lists any that did not. Details are written to `vapi.log` in the job folder.

### Where data and logs are

| Item | Linux | Windows |
|---|---|---|
| Jobs (photos, labeling results) | `~/.local/share/lm-labeling-tool/data/session_<job ID>/` | `<install folder>\data\session_<job ID>\` |
| Job log | `vapi.log` in the job folder | `vapi.log` in the job folder |
| App log | `~/.local/share/lm-labeling-tool/logs/app.log` | `<install folder>\logs\app.log` |

On Windows, `<install folder>` defaults to `%LOCALAPPDATA%\Programs\LM_LabelingTool`. The app log (`app.log`) records startup, sign-in, updates, unexpected errors and every job log line; it rotates at 1 MB and keeps the last five files. When something goes wrong, open the folder from "?" → "Open log folder" on the labeling screen and send `app.log`. Passwords and API keys are never logged.

## Language

Change the display language (한국어 / 中文 / English) with "Language:" at the bottom of the login screen or under "Settings" in the labeling window. Your choice is saved.

## Data location and uninstall

| | Data location | Uninstall |
|---|---|---|
| Windows | `%LOCALAPPDATA%\Programs\LM_LabelingTool` | Control Panel → Uninstall a program |
| Ubuntu | `~/.local/share/lm-labeling-tool/` | `sudo apt purge lm-labeling-tool` |

Your settings, downloaded jobs and model files **stay after uninstalling**, so a reinstall picks up where you left off.

---

## For developers

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
./run.sh                           # Windows: run.bat
```

- Tests: `pip install -r requirements-dev.txt`, then `QT_QPA_PLATFORM=offscreen python -m pytest tests labeling_tool/tests -q`
- Release process: [`docs/RELEASING.md`](docs/RELEASING.md) (Chinese)
- UI terminology: [`docs/i18n-glossary.md`](docs/i18n-glossary.md)
