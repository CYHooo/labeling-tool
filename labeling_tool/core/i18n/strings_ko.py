# Terminology: docs/i18n-glossary.md
"""Korean UI strings.

The Korean text used to be machine-translated; docs/i18n-glossary.md is now
the authority and wins over whatever was here before (e.g. crack -> 균열,
spalling -> 박리, scale -> 축척).
"""

STRINGS = {
    # --- main window ---
    "window_title":       "마스크 편집 라벨링 도구",
    "language":           "언어:",
    "cat_crack":          "균열",
    "cat_spalling":       "박리",
    "btn_brush_on":       "브러시 모드 진입",
    "btn_brush_off":      "브러시 모드 종료",
    "btn_ai_reset": "AI 결과로 되돌리기",
    "ai_reset_tip": "이 사진의 라벨링을 AI 검출 결과로 되돌립니다",
    "ai_reset_done": "AI 검출 결과로 되돌렸습니다.",
    "ai_reset_same": "이미 AI 검출 결과와 같습니다.",
    "btn_fill": "채우기",
    "fill_tip": "닫힌 영역 안을 클릭하면 현재 종류로 채웁니다 ({shortcut})",
    "fill_area_only": "균열에는 채우기를 사용할 수 없습니다.",
    "fill_not_closed": "닫힌 영역이 아니어서 채우지 않았습니다.",
    "lbl_brush_size":     "크기 (px)",
    "btn_back_to_jobs": "작업 목록",
    "brush_saved":        "마스크 저장 완료 → {p}",
    "brush_no_image":     "이미지가 로드되지 않음",
    "photo_count":        "{n}장",
    "list_col_number":    "번호",
    "list_col_file":      "파일 이름",
    "list_col_surface":   "면",
    "group_tools":        "편집 도구",
    "tip_shortcut":       "단축키: {shortcut}",
    "tip_named_shortcut": "{name} ({shortcut})",
    "group_display":      "표시 · 축척",
    "tool_view":          "보기",
    "tool_brush":         "브러시",
    "tool_sam": "AI 자동 선택",
    "tool_bbox":          "보수 구역",
    "tool_view_tip": "편집하지 않고 사진을 봅니다",
    "tool_brush_tip": "직접 그리거나 지웁니다 ({shortcut})",
    "tool_sam_tip": "클릭한 곳의 손상을 AI가 자동으로 선택합니다",
    "tool_bbox_tip": "보수 구역을 지정합니다 ({shortcut})",
    "btn_open_logs":      "로그 폴더 열기",
    "log_folder_path":    "로그 폴더: {path}",
    "btn_undo":           "실행 취소",
    "btn_redo":           "다시 실행",
    "list_marks_tip": "✓ 업로드됨 · ● 수정됨 (업로드 필요) · 빨간색 취소선: 서버에서 삭제됨",
    "list_range_label":   "사진 {a} ~ {b} ({n}장)",
    "btn_show_all":       "전체 보기",
    "btn_show_range":     "범위만 보기",
    "photo_count_part":   "{shown} / {total}장",
    "group_list":         "이미지 목록",
    "list_collapse_tip":  "이미지 목록 접기 (단축키: {shortcut})",
    "list_expand_tip":    "이미지 목록 펼치기 (단축키: {shortcut})",
    "group_hint":         "도움말 / 사용법",
    "btn_prev":           "이전 사진",
    "btn_next":           "다음 사진",
    "btn_save": "임시 저장",
    # One row per line, "topic<TAB>text"; an empty topic continues the row
    # above (core/window/ui_builder.py build_help_dialog lays them out).
    "hint_text":
        "보기\t왼쪽 드래그=이동 · 휠=확대/축소\n"
        "브러시 (B)\t왼쪽 드래그=그리기 · 오른쪽 드래그=지우기\n"
        "\t1~9=종류 선택 · [ / ]=크기\n"
        "채우기 (G)\t닫힌 영역 안을 클릭=현재 종류로 채우기 (균열 제외)\n"
        "\t라벨링된 픽셀이 경계 · 사진 가장자리에 닿는 영역은 채우지 않음\n"
        "AI 자동 선택\t좌클릭=포함 · 우클릭=제외 · Enter=확정 · Esc=전체 취소\n"
        "\t확정 전에는 흰 테두리로 표시 · 확정하면 선택한 종류로 기록\n"
        "보수 구역 (X)\t클릭=점 추가 · Enter=확정 · Esc=취소 · Del=삭제\n"
        "AI 결과로 되돌리기\t이 사진의 라벨링을 AI 검출 결과로 되돌림 (Ctrl+Z 로 취소)\n"
        "공통\tCtrl+Z=실행 취소 (확정 전 점부터) · Ctrl+Y=다시 실행\n"
        "표시\t종류별 표시는 화면에만 적용 (저장·업로드와 무관)\n"
        "\t숨긴 종류는 편집을 시작하면 다시 표시\n"
        "수동 측정\t서버에 축척이 없는 사진만: 알려진 길이의 양 끝을 클릭 (마커 변 7cm)\n"
        "화면\t휠 버튼 드래그 / Ctrl+드래그=이동 · 휠=확대/축소\n"
        "탐색\tA / D=이전/다음 사진 · S / Ctrl+S=임시 저장 · 전환 시 자동 저장\n"
        "\tL=이미지 목록 접기/펼치기\n"
        "목록\t✓ 업로드됨 · ● 수정됨 (업로드 필요)\n"
        "\t빨간색 취소선=서버에서 삭제된 사진 (보기만 가능)",
    "ready":              "준비 완료",
    "loaded_n_images":    "이미지 {n}장 로드됨",
    "warn_select_first":  "먼저 Origin과 Detected 폴더를 선택하세요",
    "warn_title":         "경고",
    "warn_no_images":     "{dir}/ 디렉토리에 이미지 파일이 없습니다.",
    "err_no_origin_title":"오류",
    "err_no_origin_msg":  "Origin 폴더를 찾을 수 없습니다.",
    "status_template":    "{i}/{n}: {f}  |  편집됨: {edited}",
    "status_edited_yes":  "예",
    "status_edited_no":   "아니오",
    "status_category_changed": "종류: {cat}",
    "status_error":       "[오류] {error}",
    "btn_bbox_on":           "보수 구역 모드 진입",
    "btn_bbox_off":          "보수 구역 모드 종료",
    "lbl_scale":             "축척: {scale} mm/px",
    "scale_manual_tip":      "수동 측정값 (서버 값 대신 사용)",
    "btn_measure":           "수동 측정",
    "btn_measure_cancel":    "측정 취소",
    "surface_label":         "촬영면",
    "surface_floor":         "바닥",
    "surface_wall":          "벽",
    "surface_ceiling":       "천장",
    "surface_unknown":       "모름",
    "surface_unknown_short": "?",
    "tilt_deg":              "{deg}°",
    "tilt_none":             "—",
    "tilt_manual_tip":       "수정된 값입니다",
    "photo_deleting_label":  "삭제 중…",
    "photo_delete_tip":      "서버에서 이 사진을 삭제합니다",
    # real-time photo delete (v1.0.17)
    "photo_delete_title": "사진 삭제",
    "photo_delete_msg": "{photo} 사진을 서버에서 삭제할까요?\n\n원본 사진과 라벨링 결과가 서버에서 함께 삭제되며 되돌릴 수 없습니다. 공개 페이지와 보고서에도 바로 반영되고, 뒤 사진들의 번호가 하나씩 당겨집니다.",
    "photo_delete_edits_lost": "이 사진에서 아직 업로드하지 않은 수정 내용은 서버에 반영되지 않습니다.",
    "photo_delete_btn": "삭제",
    "photo_delete_btn_cancel": "취소",
    "photo_deleting_status": "{photo} 사진을 삭제하는 중…",
    "photo_deleted_status": "{photo} 사진을 삭제했습니다.",
    "photo_delete_failed_title": "삭제 실패",
    "photo_delete_not_confirmed": "서버가 삭제를 확인하지 않았습니다. 사진은 그대로 둡니다. 자세한 내용은 로그에 있습니다.",
    "photo_delete_busy": "업로드나 삭제가 끝난 뒤에 다시 시도하세요.",
    "close_delete_running_title": "삭제 중",
    "close_delete_running_msg": "사진 삭제가 끝난 뒤에 닫아 주세요.",
    "upload_surface_summary": "촬영면 변경 {n}장",
    "upload_skipped_summary": "서버에 없는 사진 {n}장 (업로드에서 제외)",
    "server_missing_tip":    "서버에서 삭제된 사진입니다. 볼 수만 있고 수정할 수 없습니다.",
    "photo_refresh_failed":  "사진 번호를 새로 받지 못했습니다. 작업을 다시 가져오면 맞춰집니다.",
    "measure_dialog_title":  "수동 축척",
    "measure_dialog_label":  "측정한 선분의 실제 길이 (cm):",
    "measure_done":          "수동 축척 설정됨: {scale} mm/px",
    "bbox_need_more_clicks": "최소 2개 점 필요",
    "bbox_no_scale":         "축척 없음, 15cm 여백 계산 불가",
    "btn_show_highlight":    "하이라이트",
    "btn_show_repair15":     "15cm 경계",
    "class_toggle_tip": "「{cat}」 표시 (화면에만 적용)",
    "btn_sam": "AI 자동 선택",
    "btn_sam_commit":  "확정",
    "btn_sam_cancel":  "취소",
    "btn_sam_undo":    "포인트 취소",
    "sam_device_gpu": "AI 자동 선택: GPU({name})",
    "sam_device_cpu": "AI 자동 선택: CPU",
    "sam_device_checking": "AI 자동 선택: CPU (그래픽 카드 확인 중…)",
    "sam_undone": "마지막 포인트를 취소했습니다.",
    "sam_redone": "포인트를 다시 추가했습니다.",
    "sam_committed_to": "확정하지 않은 선택 영역을 「{cat}」(으)로 기록했습니다.",
    "sam_auto_committed": "확정하지 않은 선택 영역을 선택한 종류로 기록했습니다.",
    "bbox_auto_committed": "확정하지 않은 보수 구역을 확정했습니다.",
    "bbox_auto_dropped": "축척이 없어 확정하지 않은 보수 구역 점을 버렸습니다.",
    "sam_committed": "선택 영역을 선택한 종류로 기록했습니다.",
    "sam_failed": "AI 자동 선택에 실패했습니다. 브러시를 사용하세요. 자세한 내용은 로그를 확인하세요.",
    "sam_unavailable": "AI 자동 선택을 사용할 수 없습니다 (onnxruntime 또는 models/sam/*.onnx 없음).",

    # --- fetch/progress (shared, used across future screens too) ---
    "fetch_progress": "다운로드 {done}/{total}",

    # --- login ---
    "login_title":                    "로그인",
    "login_col_inspection":           "점검명",
    "login_col_photos":               "사진 / 업로드",
    "login_col_modified":             "최근 수정",
    "login_jobs_empty": "받은 작업이 없습니다.",
    "login_new_job": "새 작업 가져오기",
    "login_jobs_title": "로컬 작업",
    "fetch_existing_title": "이미 받은 작업",
    "fetch_existing_msg": "작업 {sid} 은(는) 이 PC 에 이미 있습니다.\n이어서 열까요, 서버에서 다시 가져올까요?\n(다시 가져와도 라벨링 결과와 업로드 기록은 유지됩니다.)",
    "fetch_existing_refetch": "다시 가져오기",
    "fetch_other_server_title": "다른 서버의 작업",
    "fetch_other_server_msg": "이 PC 의 작업 {sid} 은(는) {base} 에서 받은 다른 작업입니다.\n번호만 같을 뿐 지금 서버의 작업과 다르므로 여기서 열거나 다시 가져올 수 없습니다.\n그 작업은 작업 화면의 로컬 작업 목록에서 여세요.",
    "work_title": "작업",
    "signin_field_id": "ID",
    "signin_field_password": "비밀번호",
    "signin_button": "로그인",
    "signin_error": "ID 또는 비밀번호가 올바르지 않습니다.",
    "signin_error_server": "ID 또는 비밀번호가 올바르지 않습니다.",
    "signin_first_login": "먼저 웹에서 최초 로그인(비밀번호 변경·약관 동의)을 완료하세요.",
    "signin_locked": "로그인 실패가 많아 잠시 잠겼습니다. 15분 뒤에 다시 시도하세요.",
    # plain-language text for failed server requests (api/error_text.py)
    "err_no_tool_permission": "이 계정에는 라벨링 툴 사용 권한이 없습니다. 관리자에게 문의하세요.",
    "err_no_delete_permission": "이 계정에는 사진 삭제 권한이 없습니다. 관리자에게 문의하세요.",
    "err_forbidden": "이 작업을 할 권한이 없습니다. 관리자에게 문의하세요.",
    "err_session_expired": "로그인이 만료되었습니다. 작업 목록으로 돌아가 다시 로그인하세요.",
    "err_network": "서버에 연결할 수 없습니다. 네트워크를 확인하세요.",
    "err_server": "서버 오류로 실패했습니다. 잠시 후 다시 시도하세요. 자세한 내용은 로그에 있습니다.",
    "err_request": "서버가 요청을 처리하지 못했습니다. 자세한 내용은 로그에 있습니다.",
    "err_disk": "이 PC의 파일을 읽거나 쓰지 못했습니다. 디스크 공간과 권한을 확인하세요. 자세한 내용은 로그에 있습니다.",
    "err_unknown": "알 수 없는 오류로 실패했습니다. 자세한 내용은 로그에 있습니다.",
    "login_logout": "로그아웃",
    "signin_checking_update": "업데이트 확인 중…",
    "signin_expired": "로그인이 만료되었습니다. 다시 로그인하세요.",
    "signin_offline_no_fetch": "서버에 로그인되어 있지 않아 새 작업을 가져올 수 없습니다. 네트워크를 확인하고 다시 로그인하세요.",
    "login_job_tip": "작업 번호 {job}",
    "login_open":                     "열기",
    "login_warn_no_manifest_title":    "없음",
    "login_warn_no_manifest_msg":      "로컬 매니페스트 없음: {path}",
    "login_warn_manifest_error_title": "매니페스트 오류",
    "login_warn_manifest_error_msg":
        "로컬 매니페스트를 읽을 수 없습니다: {path}\n{exc}",
    "login_version":                  "버전 {version}",

    # --- fetch dialog ---
    "fetch_job_label":                 "작업 ID",
    "fetch_job_placeholder":           "작업 ID 입력",
    "fetch_photos_label":              "사진",
    "fetch_photos_all":                "전체",
    "fetch_photos_range":              "범위 지정",
    "fetch_photo_number":              "사진 번호",
    "fetch_range_end":                 "끝",
    "fetch_range_title":               "범위 확인",
    "fetch_range_reversed_msg":        "시작 번호가 끝 번호보다 큽니다.",
    "fetch_back":                      "작업 목록",
    "fetch_btn":                       "가져오기",
    "fetch_session_item":              "작업 {sid}",
    "fetch_session_item_named":        "작업 {sid} · {name}",
    "fetch_photo_count":               "({count}장)",
    "fetch_sessions_failed_title":     "작업 목록 실패",
    "fetch_sessions_failed_msg":       "작업 목록을 불러오지 못했습니다. 수동 입력하세요.\n{error}",
    "fetch_input_required_title":      "입력 필요",
    "fetch_input_required_msg":        "작업 ID를 선택하거나 입력하세요.",
    "fetch_failed_title":              "가져오기 실패",
    "fetch_empty_title":               "비어있음",
    "fetch_empty_msg":                 "선택된 사진이 없습니다 (범위를 확인하세요).",
    "fetch_partial_failed_title":      "일부 실패",
    "fetch_partial_failed_msg":        "{count}건 다운로드 실패. 나머지는 사용 가능합니다.",

    # --- update dialog ---
    "update_title":                    "업데이트",
    "update_available":                "새 버전이 있습니다: v{version}",
    "update_download_size":            "\n다운로드 크기: 약 {size} MB",
    "update_full_warning":
        "\n\n⚠ 실행 환경 구성이 바뀌어 전체 설치 파일을 내려받습니다. "
        "충분한 네트워크/디스크 공간을 확인하세요.",
    "update_informative":              "설치 후 자동으로 다시 시작됩니다.\n\n{notes}",
    "update_btn_update":               "지금 업데이트",
    "update_btn_later":                "나중에",
    "update_btn_skip":                 "이 버전 건너뛰기",
    # the check at sign-in: the update is required (update/ui.py)
    "update_btn_required": "업데이트",
    "update_required_informative": "업데이트해야 계속할 수 있습니다. 업데이트가 끝나면 다시 로그인하세요.\n\n{notes}",
    "update_gate_check_failed_msg": "새 버전이 있는지 확인하지 못했습니다. 지금 버전으로 계속합니다.\n\n{reason}",
    "update_reason_network": "인터넷에 연결되지 않았거나 응답이 늦습니다.",
    "update_reason_other": "업데이트 정보를 읽지 못했습니다. 자세한 내용은 로그에 있습니다.",
    "update_gate_no_password_msg": "관리자 비밀번호를 입력하지 않아 업데이트하지 못했습니다. 지금 버전으로 계속합니다.",
    "update_ready_status":             "새 버전 v{version} 준비됨 — 작업 창을 닫으면 업데이트합니다",
    "update_btn_restart":              "지금 재시작하여 업데이트",
    "update_ready_informative":        "업데이트가 준비되었습니다. 재시작하면 바로 적용됩니다.\n\n{notes}",
    "update_applying":                 "업데이트를 적용하는 중입니다…",
    "update_apply_failed_msg":         "업데이트를 적용하지 못했습니다. 프로그램을 모두 닫고 다시 시도하세요.\n\n{exc}",
    "update_progress_label":           "업데이트 다운로드 중…",
    "update_progress_template":        "업데이트 다운로드 중… {done} / {total} MB",
    "update_cancel":                   "취소",
    "update_failed_title":             "업데이트 실패",
    "update_failed_msg":
        "{type}: {exc}\n\n나중에 다시 시도하거나 직접 내려받으세요:\n{url}",
    "update_dev_build_msg":            "개발 빌드에서는 업데이트를 확인할 수 없습니다.",
    "update_checking_msg":             "업데이트 확인 중입니다.",
    "update_uptodate_msg":             "최신 버전을 사용 중입니다.",
    "update_check_failed_title":       "업데이트 확인 실패",
    "update_check_failed_msg":
        "업데이트 확인 중 오류가 발생했습니다: {type}: {exc}\n\n{url}",
    "update_linux_deps_title":         "시스템 라이브러리 부족",
    "update_linux_deps_msg":
        "패키지 파일은 기록되었지만, 일부 시스템 라이브러리가 없어 설정을 "
        "마치지 못했습니다.\n\n"
        "터미널을 열고 다음을 실행하세요:\nsudo apt-get install -f\n\n{detail}",
    "update_linux_restart_title":      "업데이트 설치 완료",
    "update_linux_restart_msg":        "업데이트가 정상적으로 설치되었습니다. 앱을 다시 시작해 주세요.",
    # macOS: the whole .app is replaced from a dmg (update/mac.py).
    "update_mac_installing":           "업데이트를 설치하는 중입니다… 잠시 기다려 주세요.",
    "update_mac_blocked_translocated":
        "지금은 자동으로 업데이트할 수 없습니다. 프로그램이 ‘응용 프로그램’ 폴더가 "
        "아닌 곳에서 실행되고 있습니다.\n\n"
        "프로그램을 종료하고 LM_LabelingTool을 ‘응용 프로그램’ 폴더로 옮긴 뒤, "
        "거기에서 다시 여세요.",
    "update_mac_blocked_disk_image":
        "지금은 자동으로 업데이트할 수 없습니다. 프로그램이 설치 파일(dmg) 안에서 "
        "바로 실행되고 있습니다.\n\n"
        "프로그램을 종료하고 LM_LabelingTool을 ‘응용 프로그램’ 폴더로 옮긴 뒤, "
        "거기에서 다시 여세요.",
    "update_mac_blocked_not_writable":
        "지금은 자동으로 업데이트할 수 없습니다. 이 사용자 계정에는 프로그램이 "
        "설치된 폴더를 변경할 권한이 없습니다.\n\n"
        "새 버전을 직접 내려받아 설치하세요:\n{url}",
    "update_mac_blocked_other":
        "이 설치 방식에서는 자동으로 업데이트할 수 없습니다.\n\n"
        "새 버전을 직접 내려받아 설치하세요:\n{url}",
    "update_mac_failed_msg":
        "업데이트를 설치하지 못했습니다. 지금 버전은 그대로 사용할 수 있습니다.\n\n"
        "나중에 다시 시도하거나 직접 내려받으세요:\n{url}\n\n{detail}",
    "update_mac_rollback_failed_msg":
        "업데이트 도중 문제가 생겨 프로그램 이름이 ‘{name}’으로 바뀌었습니다.\n\n"
        "프로그램을 종료한 뒤 같은 폴더에 있는 ‘{name}’을 열면 원래대로 "
        "돌아갑니다. 열리지 않으면 직접 내려받아 다시 설치하세요:\n{url}",
    "update_mac_restart_msg":          "업데이트가 설치되었습니다. 프로그램을 다시 열어 주세요.",

    # --- viewer main window (labeling_tool/ui/main_window.py) ---
    "vmw_btn_upload": "저장 및 업로드",
    "class_unknown_on_upload": "서버에 없는 종류({ids})는 마스크에만 남기고 면적은 보내지 않았습니다.",
    "class_unknown": "#{id}",
    "vmw_offline_title":               "오프라인",
    "vmw_offline_msg":                 "서버에 로그인되어 있지 않아 업로드할 수 없습니다. 작업 목록에서 로그아웃한 뒤 다시 로그인하세요.",
    "vmw_status_no_edits":
        "업로드할 편집본이 없습니다 (저장된 마스크 없음)",
    "vmw_none_title":                  "없음",
    "vmw_msg_no_edits":                "업로드할 편집본이 없습니다.",
    "vmw_no_scale_title":              "축척 없음",
    "vmw_status_no_scale":
        "pxPerCm가 있는 편집본이 없습니다 — ArUco 자동검출 또는 수동 측정 필요",
    "vmw_msg_no_scale":                "pxPerCm가 있는 편집본이 없습니다 (ArUco 필요).",
    "vmw_phase_prepare":               "준비",
    "vmw_phase_upload":                "업로드",
    "vmw_progress_format":             "{phase} %v/%m",
    "vmw_status_upload_starting": "업로드 준비… (0/{total})",
    "vmw_status_progress": "{phase} 중… ({done}/{total})",
    "vmw_upload_failed":               "업로드 실패",
    "vmw_status_no_items":             "업로드할 항목이 없습니다",
    "vmw_status_done":                 "업로드 완료: {count}건 (서버 확인 완료)",
    "vmw_status_done_edits":           "업로드 완료 · {summary}",
    "vmw_done_title":                  "완료",
    "vmw_done_msg":                    "{count}건 업로드 + 서버 확인 완료.{report_line}",
    "close_unuploaded_title":          "업로드하지 않은 사진",
    "close_unuploaded_msg":            "업로드하지 않은 사진이 {n}장 있습니다.\n닫아도 수정 내용은 이 PC에 남습니다.\n닫기 전에 업로드할까요?",
    "close_unuploaded_btn_upload":     "업로드 후 닫기",
    "close_unuploaded_btn_close":      "닫기",
    "close_unuploaded_btn_cancel":     "취소",
    "close_upload_running_title":      "업로드 중",
    "close_upload_running_msg":        "업로드가 끝난 뒤에 닫아 주세요.",
    "vmw_report_line":                 "\n검증 보고서(CSV): {report}",
    "vmw_err_unrecorded":              "(원인 미기록)",
    "vmw_part_failed_batches":         "{count}개 배치 업로드 실패 — 원인: {err}",
    "vmw_part_verify_failures":
        "서버 확인 결과 {count}장 미반영 (번호/타임스탬프: {nums}{more})",
    "vmw_part_anomalies":
        "서버가 일부만 저장 (요청보다 {missing}장 미반영)",
    "vmw_status_partial":
        "서버 확인 {count}장 정상, 일부 미반영 — 다시 시도하세요",
    "vmw_partial_title":               "일부 실패 / 미반영",
    "vmw_partial_msg_header":          "서버에 확인된 사진: {count}장\n\n",
    "vmw_partial_msg_footer":          "\n자세한 로그: {log_path}\n\n다시 업로드하세요.",

    # damage class picker (brush / SAM pages)
    "lbl_class": "종류",
    "class_add_tip": "종류 추가",
    "class_add_title": "종류 추가",
    "class_add_name_ko": "한국어 이름",
    "class_add_name_en": "영어 이름",
    "class_add_name_zh": "중국어 이름",
    "class_add_ko_hint": "필수 · 정식 이름",
    "class_add_other_hint": "비우면 한국어 이름으로 표시",
    "class_add_ko_tip": "정식 이름입니다. 모든 PC와 웹 사이트가 이 이름을 기준으로 하며, 다른 언어 이름이 없으면 이 이름이 표시됩니다.",
    "class_add_other_tip": "이 언어로 화면을 쓰는 사용자에게 표시되는 이름입니다. 비워 두면 한국어 이름이 표시됩니다.",
    "class_add_no_permission": "이 계정은 종류를 추가할 권한이 없습니다. 관리자에게 문의하세요.",
    "class_add_retired": "같은 이름의 종류가 사용 중지되어 있어 추가할 수 없습니다.\n다른 이름을 쓰거나 관리자에게 문의하세요.",
    "class_add_exists": "이미 있는 종류입니다. 「{cat}」을(를) 선택했습니다.",
    "class_retired_switched": "「{cat}」은(는) 사용 중지된 종류입니다. 「{to}」(으)로 바꿨습니다.",
    "class_toggle_tip_retired": "「{cat}」 표시 (사용 중지된 종류)",
    "class_add_color": "색상",
    "class_add_ok": "추가",
    "class_add_cancel": "취소",
    "class_add_failed": "종류를 추가하지 못했습니다.\n{error}",
    "class_add_full": "종류를 더 추가할 수 없습니다 (최대 252개).",
}
