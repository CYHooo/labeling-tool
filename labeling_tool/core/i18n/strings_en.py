# Terminology: docs/i18n-glossary.md
"""English UI strings."""

STRINGS = {
    # --- main window ---
    "window_title":       "Mask Editing Annotation Tool",
    "language":           "Language:",
    "cat_crack":          "Crack",
    "cat_spalling":       "Spalling",
    "btn_brush_on":       "Enter Brush Mode",
    "btn_brush_off":      "Exit Brush Mode",
    "btn_brush_reset":    "Reset",
    "lbl_brush_size":     "Size (px)",
    "btn_back_to_jobs": "Job list",
    "brush_hint":
        "Left drag    Paint (writes current category channel)\n"
        "Right drag   Erase (current category only)\n"
        "Middle-drag / Ctrl+drag    Pan view\n"
        "Wheel        Zoom\n"
        "Auto-saves to Labeling/<mask name> on image switch\n"
        "  R = crack, G = spalling",
    "brush_saved":        "Mask saved -> {p}",
    "brush_no_image":     "No image loaded",
    "brush_reset":        "Mask reset to loaded mask",
    "photo_count":        "Photos: {n}",
    "job_info_head":      "Job {job} · {count}",
    "list_col_number":    "No.",
    "list_col_file":      "File name",
    "list_col_surface":   "Side",
    "group_tools":        "Edit tools",
    "tip_shortcut":       "Shortcut: {shortcut}",
    "tip_named_shortcut": "{name} ({shortcut})",
    "group_display":      "Display · Scale",
    "tool_view":          "View",
    "tool_brush":         "Brush",
    "tool_sam":           "SAM",
    "tool_bbox":          "Repair area",
    "tool_view_hint":     "View only, no editing. Left-drag to pan, wheel to zoom.",
    "tool_brush_hint":    "Left-drag to draw, right-drag to erase.",
    "tool_sam_hint":      "Left-click includes, right-click excludes. Enter confirms it as the chosen category; Ctrl+Z undoes the last point, Esc clears all.",
    "tool_bbox_hint":     "Click to add points, Enter to confirm. Ctrl+Z undoes the last point, Esc cancels, Del deletes.",
    "btn_open_logs":      "Open log folder",
    "log_folder_path":    "Log folder: {path}",
    "btn_undo":           "Undo",
    "btn_redo":           "Redo",
    "list_marks_tip":     "✓ uploaded · ● edited (needs upload)",
    "list_range_label":   "Photos {a} ~ {b} ({n})",
    "btn_show_all":       "Show all",
    "btn_show_range":     "Range only",
    "photo_count_part":   "Photos: {shown} / {total}",
    "group_list":         "Image List",
    "list_collapse_tip":  "Collapse the image list (Shortcut: {shortcut})",
    "list_expand_tip":    "Expand the image list (Shortcut: {shortcut})",
    "group_hint":         "Help / Usage",
    "btn_prev":           "Previous",
    "btn_next":           "Next",
    "btn_save":           "Save",
    "hint_text":
        "Brush   L-drag paint · R-drag erase · 1-9 category\n"
        "        B toggle · [ / ] size\n"
        "SAM     L-click include · R-click exclude · Enter confirm · Esc clear all\n"
        "Repair  click add point · Enter confirm · Esc cancel · Del delete\n"
        "Common  Ctrl+Z undo (unconfirmed points first) · Ctrl+Y redo\n"
        "Measure click the two ends of a known-length reference\n"
        "View    middle-drag / Ctrl+drag pan (View tool: left-drag) · wheel zoom\n"
        "Nav     A / D prev/next · S / Ctrl+S save · auto-save on switch\n"
        "        L collapse/expand the image list",
    "ready":              "Ready",
    "loaded_n_images":    "Loaded {n} images",
    "warn_select_first":  "Please select Origin and Detected folders first",
    "warn_title":         "Warning",
    "warn_no_images":     "No image files in {dir}/.",
    "err_no_origin_title":"Error",
    "err_no_origin_msg":  "Origin folder not found.",
    "status_template":    "{i}/{n}: {f}  |  edited: {edited}",
    "status_edited_yes":  "yes",
    "status_edited_no":   "no",
    "status_category_changed": "Category -> {cat}",
    "status_error":       "[Error] {error}",
    "btn_bbox_on":           "Enter Repair Area Mode",
    "btn_bbox_off":          "Exit Repair Area Mode",
    "lbl_scale":             "Scale: {scale} mm/px",
    "scale_manual_tip":      "Measured by hand (used instead of the server's value)",
    "btn_measure":           "Measure",
    "btn_measure_cancel":    "Cancel",
    "surface_label":         "Surface",
    "surface_floor":         "Floor",
    "surface_wall":          "Wall",
    "surface_ceiling":       "Ceiling",
    "surface_unknown":       "Unknown",
    "surface_unknown_short": "?",
    "tilt_deg":              "{deg}°",
    "tilt_none":             "—",
    "tilt_manual_tip":       "Corrected by hand",
    "photo_deleting_label":  "Deleting…",
    "photo_delete_tip":      "Delete this photo on the server",
    # real-time photo delete (v1.0.17)
    "photo_delete_title": "Delete photo",
    "photo_delete_msg": "Delete photo {photo} on the server?\n\nThe original photo and its labels are deleted on the server for good. Public pages and reports change at once, and the photos after it move up one number.",
    "photo_delete_edits_lost": "Unsaved changes to this photo are lost too.",
    "photo_delete_btn": "Delete",
    "photo_delete_btn_cancel": "Cancel",
    "photo_deleting_status": "Deleting photo {photo}…",
    "photo_deleted_status": "Photo {photo} deleted.",
    "photo_delete_failed_title": "Delete failed",
    "photo_delete_not_confirmed": "The server did not confirm the delete; the photo stays. Details are in the log.",
    "photo_delete_busy": "Try again when the upload or delete has finished.",
    "close_delete_running_title": "Deleting",
    "close_delete_running_msg": "Close the window after the photo is deleted.",
    "upload_surface_summary": "{n} surfaces changed",
    "upload_skipped_summary": "Not on the server, left out: {n}",
    "server_missing_label":  "Not on server",
    "server_missing_tip":    "This photo was deleted on the server; it can be viewed but not edited",
    "photo_refresh_failed":  "Could not refresh photo numbers; fetching the job again updates them.",
    "measure_dialog_title":  "Manual Scale",
    "measure_dialog_label":  "Real length of the measured segment (cm):",
    "measure_hint":          "Click the two ends of a known-length reference (default 7 cm marker side)",
    "measure_done":          "Manual scale set: {scale} mm/px",
    "bbox_need_more_clicks": "Need at least 2 clicks",
    "bbox_no_scale":         "No scale; cannot compute 15cm padding",
    "btn_show_highlight":    "Highlight",
    "btn_show_repair15":     "15cm boundary",
    "btn_sam":         "SAM segment",
    "btn_sam_commit":  "Confirm",
    "btn_sam_cancel":  "Cancel",
    "btn_sam_undo":    "Undo point",
    "sam_device_gpu":  "SAM: GPU ({name})",
    "sam_device_cpu":  "SAM: CPU",
    "sam_device_checking": "SAM: CPU (checking the graphics card…)",
    "sam_undone":      "Last SAM point undone.",
    "sam_redone":      "SAM point restored.",
    "sam_hint":        "Left-click = include, right-click = exclude; Enter confirms (writes the chosen category); Ctrl+Z undoes the last point; Esc clears all.",
    "sam_committed_to": "Unconfirmed SAM selection recorded as \"{cat}\".",
    "sam_auto_committed": "Unconfirmed SAM selection recorded as the chosen category.",
    "bbox_auto_committed": "Unconfirmed repair area confirmed.",
    "bbox_auto_dropped": "No scale: unconfirmed repair-area points dropped.",
    "sam_committed":   "SAM region recorded as the chosen category.",
    "sam_failed":
        "SAM failed; use the brush instead. See the log for details.",
    "sam_unavailable": "SAM unavailable (onnxruntime or models/sam/*.onnx missing).",

    # --- fetch/progress (shared, used across future screens too) ---
    "fetch_progress": "Downloaded {done}/{total}",

    # --- login ---
    "login_title":                    "Log in",
    "login_field_base":               "BASE URL",
    "login_field_key":                "X-Viewer-Api-Key",
    "login_col_job":                  "Job",
    "login_col_inspection":           "Inspection name",
    "login_col_photos":               "Photos / uploaded",
    "login_col_modified":             "Last modified",
    "login_jobs_empty": "No jobs yet. Click “{button}” to fetch one.",
    "login_new_job": "Fetch a new job",
    "login_jobs_title": "Local jobs (fetched to this PC)",
    "fetch_existing_title": "Already fetched",
    "fetch_existing_msg": "Job {sid} is already on this PC.\nOpen it, or fetch it again from the server?\n(Fetching again keeps your labeling and upload records.)",
    "fetch_existing_refetch": "Fetch again",
    "fetch_other_server_title": "Job from another server",
    "fetch_other_server_msg": "Job {sid} on this PC is a different job, fetched from {base}.\nOnly the number matches the current server's job, so it can't be opened or fetched again here.\nOpen it from the Local jobs list on the jobs screen.",
    "work_title": "Jobs",
    "signin_field_id": "ID",
    "signin_field_password": "Password",
    "signin_server_section": "Server",
    "signin_button": "Log in",
    "signin_error": "Incorrect ID or password.",
    "signin_error_server": "Incorrect ID or password.",
    "signin_first_login": "Finish the first sign-in on the web first (change the password, accept the terms).",
    "signin_locked": "Too many failed sign-ins; try again in 15 minutes.",
    # plain-language text for failed server requests (api/error_text.py)
    "err_no_tool_permission": "This account may not use the labeling tool. Ask an administrator.",
    "err_no_delete_permission": "This account may not delete photos. Ask an administrator.",
    "err_forbidden": "This account may not do this. Ask an administrator.",
    "err_session_expired": "Your sign-in has expired. Log out and log in again.",
    "err_network": "Cannot reach the server. Check the network.",
    "err_server": "The server failed. Try again later; details are in the log.",
    "err_request": "The server could not process the request; details are in the log.",
    "err_disk": "Could not read or write a file on this PC. Check disk space and permissions; details are in the log.",
    "err_unknown": "Something went wrong; details are in the log.",
    "login_logout": "Log out",
    "login_signed_in_as": "Signed in: {user}",
    "signin_server_required": "To fetch a new job, enter the server (BASE URL / Key) and log in again.",
    "login_open":                     "Open",
    "login_upload_possible": "Upload: possible → {host}",
    "login_upload_impossible": "Upload: not possible — local save only (log out and enter the server to enable upload)",
    "login_warn_no_manifest_title":    "Not found",
    "login_warn_no_manifest_msg":      "Local manifest not found: {path}",
    "login_warn_manifest_error_title": "Manifest error",
    "login_warn_manifest_error_msg":
        "Could not read the local manifest: {path}\n{exc}",
    "login_version":                  "Version {version}",
    "login_check_update":             "Check for updates",

    # --- fetch dialog ---
    "fetch_job_label":                 "Job ID",
    "fetch_job_placeholder":           "Enter a job ID",
    "fetch_photos_label":              "Photos",
    "fetch_photos_all":                "All",
    "fetch_photos_range":              "Range",
    "fetch_photo_number":              "Photo number",
    "fetch_range_end":                 "End",
    "fetch_range_title":               "Check the range",
    "fetch_range_reversed_msg":        "The start number is greater than the end number.",
    "fetch_back":                      "Job list",
    "fetch_btn":                       "Fetch",
    "fetch_session_item":              "Job {sid}",
    "fetch_session_item_named":        "Job {sid} · {name}",
    "fetch_photo_count":               "({count} photos)",
    "fetch_sessions_failed_title":     "Job list failed",
    "fetch_sessions_failed_msg":       "Could not load the job list. Enter it manually.\n{error}",
    "fetch_input_required_title":      "Input required",
    "fetch_input_required_msg":        "Select or enter a job ID.",
    "fetch_failed_title":              "Fetch failed",
    "fetch_empty_title":               "Empty",
    "fetch_empty_msg":                 "No photos selected (check the range).",
    "fetch_partial_failed_title":      "Partial failure",
    "fetch_partial_failed_msg":        "{count} downloads failed. The rest are usable.",

    # --- update dialog ---
    "update_title":                    "Update",
    "update_available":                "A new version is available: v{version}",
    "update_download_size":            "\nDownload size: about {size} MB",
    "update_full_warning":
        "\n\n⚠ The bundled runtime changed, so the full installer will be "
        "downloaded. Check your network and free disk space.",
    "update_informative":              "The app restarts automatically after installing.\n\n{notes}",
    "update_btn_update":               "Update now",
    "update_btn_later":                "Later",
    "update_btn_skip":                 "Skip this version",
    # the check at sign-in: the update is required (update/ui.py)
    "update_btn_required": "Update",
    "update_required_informative": "You need to update to continue. Log in again when the update is done.\n\n{notes}",
    "update_gate_check_failed_msg": "Could not check for a newer version. Continuing with the current version.\n\n{reason}",
    "update_reason_network": "No internet connection, or the answer took too long.",
    "update_reason_other": "The update information could not be read. See the log for details.",
    "update_gate_no_password_msg": "The update was not installed because the administrator password was not entered. Continuing with the current version.",
    "update_ready_status":             "Version {version} is ready — it installs when you close this window",
    "update_btn_restart":              "Restart and update",
    "update_ready_informative":        "The update is ready and applies on restart.\n\n{notes}",
    "update_applying":                 "Applying the update…",
    "update_apply_failed_msg":         "The update could not be applied. Close every window of the program and try again.\n\n{exc}",
    "update_progress_label":           "Downloading update…",
    "update_progress_template":        "Downloading update… {done} / {total} MB",
    "update_cancel":                   "Cancel",
    "update_failed_title":             "Update failed",
    "update_failed_msg":
        "{type}: {exc}\n\nTry again later, or download it manually:\n{url}",
    "update_dev_build_msg":            "Update checks are unavailable on a development build.",
    "update_checking_msg":             "Checking for updates.",
    "update_uptodate_msg":             "You're using the latest version.",
    "update_check_failed_title":       "Update check failed",
    "update_check_failed_msg":
        "An error occurred while checking for updates: {type}: {exc}\n\n{url}",
    "update_linux_deps_title":         "Missing system libraries",
    "update_linux_deps_msg":
        "The package files were written, but setup could not finish: some "
        "system libraries are still missing.\n\n"
        "Open a terminal and run:\nsudo apt-get install -f\n\n{detail}",
    "update_linux_restart_title":      "Update installed",
    "update_linux_restart_msg":        "The update installed successfully. Please restart the app.",
    # macOS: the whole .app is replaced from a dmg (update/mac.py).
    "update_mac_installing":           "Installing the update… please wait.",
    "update_mac_blocked_translocated":
        "The app cannot update itself right now: it is not running from the "
        "Applications folder.\n\n"
        "Quit the app, move LM_LabelingTool into the Applications folder, then "
        "open it from there.",
    "update_mac_blocked_disk_image":
        "The app cannot update itself right now: it is running straight from "
        "the installer file (dmg).\n\n"
        "Quit the app, move LM_LabelingTool into the Applications folder, then "
        "open it from there.",
    "update_mac_blocked_not_writable":
        "The app cannot update itself right now: this user account may not "
        "change the folder the app is in.\n\n"
        "Download the new version and install it yourself:\n{url}",
    "update_mac_blocked_other":
        "The app cannot update itself the way it is installed.\n\n"
        "Download the new version and install it yourself:\n{url}",
    "update_mac_failed_msg":
        "The update could not be installed. You can keep using this version.\n\n"
        "Try again later, or download it manually:\n{url}\n\n{detail}",
    "update_mac_rollback_failed_msg":
        "Something went wrong during the update and the app is now named "
        "“{name}”.\n\n"
        "Quit the app, then open “{name}” in the same folder: it puts itself "
        "back. If it does not open, download and install it again:\n{url}",
    "update_mac_restart_msg":          "The update is installed. Please open the app again.",

    # --- viewer main window (labeling_tool/ui/main_window.py) ---
    "vmw_btn_upload":                  "Upload to EC2",
    "class_unknown_on_upload": "Categories unknown to the server ({ids}) stay in the mask; their areas were not sent.",
    "class_unknown": "#{id}",
    "vmw_offline_title":               "Offline",
    "vmw_offline_msg":                 "Not signed in to the server, so nothing can be uploaded. Go back to the job list, log out and log in again.",
    "vmw_status_no_edits":
        "No edited masks to upload (nothing saved)",
    "vmw_none_title":                  "None",
    "vmw_msg_no_edits":                "No edited masks to upload.",
    "vmw_no_scale_title":              "No scale",
    "vmw_status_no_scale":
        "No edits have pxPerCm -- run ArUco auto-detect or measure manually",
    "vmw_msg_no_scale":                "No edits have pxPerCm (ArUco required).",
    "vmw_phase_prepare":               "Preparing",
    "vmw_phase_upload":                "Uploading",
    "vmw_progress_format":             "{phase} %v/%m",
    "vmw_status_upload_starting":      "Preparing EC2 upload... (0/{total})",
    "vmw_status_progress":             "EC2 {phase}... ({done}/{total})",
    "vmw_upload_failed":               "Upload failed",
    "vmw_status_no_items":             "Nothing to upload",
    "vmw_status_done":
        "Upload complete: {count} photo(s) (server-verified)",
    "vmw_status_done_edits":           "Upload complete · {summary}",
    "vmw_done_title":                  "Done",
    "vmw_done_msg":
        "{count} photo(s) uploaded and server-verified.{report_line}",
    "close_unuploaded_title":          "Photos not uploaded",
    "close_unuploaded_msg":            "{n} photo(s) have not been uploaded.\nYour changes stay on this PC if you close.\nUpload them before closing?",
    "close_unuploaded_btn_upload":     "Upload and close",
    "close_unuploaded_btn_close":      "Close",
    "close_unuploaded_btn_cancel":     "Cancel",
    "close_upload_running_title":      "Uploading",
    "close_upload_running_msg":        "Close the window after the upload finishes.",
    "vmw_report_line":                 "\nVerification report (CSV): {report}",
    "vmw_err_unrecorded":              "(cause not recorded)",
    "vmw_part_failed_batches":
        "{count} batch(es) failed to upload -- cause: {err}",
    "vmw_part_verify_failures":
        "Server verification found {count} photo(s) not reflected "
        "(number/timestamp: {nums}{more})",
    "vmw_part_anomalies":
        "Server saved only part of the batch "
        "({missing} photo(s) not reflected vs. requested)",
    "vmw_status_partial":
        "Server-verified {count} photo(s); some not reflected -- try again",
    "vmw_partial_title":               "Partial failure / not reflected",
    "vmw_partial_msg_header":          "Server-verified photos: {count}\n\n",
    "vmw_partial_msg_footer":
        "\nDetailed log: {log_path}\n\nPlease upload again.",

    # damage class picker (brush / SAM pages)
    "lbl_class": "Category",
    "class_add_unavailable": "Adding a category needs the server.",
    "class_add_tip": "Add a category",
    "class_add_unsupported": "The server cannot add categories yet (server update needed).",
    "class_add_title": "Add a category",
    "class_add_name": "Name",
    "class_add_name_hint": "e.g. efflorescence, leak",
    "class_add_color": "Color",
    "class_add_ok": "Add",
    "class_add_cancel": "Cancel",
    "class_add_failed": "Could not add the category.\n{error}",
    "class_add_full": "No more categories can be added (252 at most).",
}
