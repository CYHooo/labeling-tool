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
    "btn_brush_reset":    "복원",
    "lbl_brush_size":     "크기 (px)",
    "btn_fine_annotation": "정밀 라벨링 (굵기 유지)",
    "brush_hint":
        "왼쪽 드래그   그리기 (현재 카테고리 채널)\n"
        "오른쪽 드래그 지우기 (현재 카테고리만)\n"
        "휠 버튼 드래그 / Ctrl+드래그   화면 이동\n"
        "휠            확대/축소\n"
        "이미지 전환 시 Labeling/<mask 이름>에 자동 저장\n"
        "  R=균열 G=박리",
    "brush_saved":        "마스크 저장 완료 → {p}",
    "brush_no_image":     "이미지가 로드되지 않음",
    "brush_reset":        "마스크가 로드된 상태로 복원됨",
    "photo_count":        "{n}장",
    "job_info_head":      "작업 {job} · {count}",
    "list_col_number":    "번호",
    "list_col_file":      "파일 이름",
    "list_col_surface":   "면",
    "group_tools":        "편집 도구",
    "tip_shortcut":       "단축키: {shortcut}",
    "tip_named_shortcut": "{name} ({shortcut})",
    "group_display":      "표시 · 축척",
    "tool_view":          "보기",
    "tool_brush":         "브러시",
    "tool_sam":           "SAM",
    "tool_bbox":          "보수 구역",
    "tool_view_hint":     "편집하지 않고 봅니다. 왼쪽 드래그로 이동하고 휠로 확대/축소합니다.",
    "tool_brush_hint":    "왼쪽 드래그로 그리고, 오른쪽 드래그로 지웁니다.",
    "tool_sam_hint":      "좌클릭으로 포함, 우클릭으로 제외합니다. Enter 로 확정하면 선택한 카테고리로 기록됩니다. Ctrl+Z 는 마지막 포인트 취소, Esc 는 전체 취소입니다.",
    "tool_bbox_hint":     "클릭으로 점을 추가하고 Enter 로 확정합니다. Ctrl+Z 는 마지막 점 취소, Esc 는 취소, Del 은 삭제입니다.",
    "btn_open_logs":      "로그 폴더 열기",
    "log_folder_path":    "로그 폴더: {path}",
    "btn_undo":           "실행 취소",
    "btn_redo":           "다시 실행",
    "list_marks_tip":     "✓ 업로드됨 · ● 수정됨 (업로드 필요)",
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
    "btn_save":           "저장",
    "hint_text":
        "브러시  왼쪽=그리기 · 오른쪽=지우기 · 1~9=카테고리\n"
        "        B=토글 · [ / ]=크기\n"
        "SAM     좌클릭=포함 · 우클릭=제외 · Enter=확정 · Esc=전체 취소\n"
        "보수 구역  클릭=점추가 · Enter=확정 · Esc=취소 · Del=삭제\n"
        "공통    Ctrl+Z=실행 취소 (확정 전 점부터) · Ctrl+Y=다시 실행\n"
        "측정    알려진 길이 기준의 양 끝을 클릭 (기본 마커변 7cm)\n"
        "화면    휠 버튼 드래그 / Ctrl+드래그=이동 (보기: 왼쪽 드래그) · 휠=확대/축소\n"
        "탐색    A / D=이전/다음 · S / Ctrl+S=저장 · 전환 시 자동저장\n"
        "        L=이미지 목록 접기/펼치기",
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
    "status_category_changed": "카테고리 -> {cat}",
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
    "photo_delete_edits_lost": "이 사진의 저장하지 않은 수정 내용도 함께 사라집니다.",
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
    "server_missing_label":  "서버에 없음",
    "server_missing_tip":    "다른 작업자가 서버에서 삭제한 사진입니다. 수정 내용은 이 PC에만 남습니다.",
    "photo_refresh_failed":  "사진 번호를 새로 받지 못했습니다. 작업을 다시 가져오면 맞춰집니다.",
    "measure_dialog_title":  "수동 축척",
    "measure_dialog_label":  "측정한 선분의 실제 길이 (cm):",
    "measure_hint":          "알려진 길이 기준(기본 ArUco 마커 변 7cm)의 양 끝을 클릭하세요",
    "measure_done":          "수동 축척 설정됨: {scale} mm/px",
    "bbox_need_more_clicks": "최소 2개 점 필요",
    "bbox_no_scale":         "축척 없음, 15cm 여백 계산 불가",
    "btn_show_highlight":    "하이라이트",
    "btn_show_repair15":     "15cm 경계",
    "btn_sam":         "SAM 분할",
    "btn_sam_commit":  "확정",
    "btn_sam_cancel":  "취소",
    "btn_sam_undo":    "포인트 취소",
    "sam_undone":      "마지막 SAM 포인트를 취소했습니다.",
    "sam_redone":      "SAM 포인트를 다시 추가했습니다.",
    "sam_hint":        "좌클릭=포함, 우클릭=제외; Enter=확정(선택한 카테고리로 기록); Ctrl+Z=마지막 포인트 취소; Esc=전체 취소",
    "sam_auto_committed": "확정하지 않은 SAM 영역을 선택한 카테고리로 기록했습니다.",
    "bbox_auto_committed": "확정하지 않은 보수 구역을 확정했습니다.",
    "bbox_auto_dropped": "축척이 없어 확정하지 않은 보수 구역 점을 버렸습니다.",
    "sam_committed":   "SAM 영역을 선택한 카테고리로 기록했습니다.",
    "sam_unavailable": "SAM 사용 불가 (onnxruntime 또는 models/sam/*.onnx 없음).",

    # --- fetch/progress (shared, used across future screens too) ---
    "fetch_progress": "다운로드 {done}/{total}",

    # --- login ---
    "login_title":                    "로그인",
    "login_tab_fewshot":              "Few-shot 라벨링",
    "login_field_base":               "BASE URL",
    "login_field_key":                "X-Viewer-Api-Key",
    "login_col_job":                  "작업",
    "login_col_inspection":           "점검명",
    "login_col_photos":               "사진 / 업로드",
    "login_col_modified":             "최근 수정",
    "login_jobs_empty": "받은 작업이 없습니다. 「{button}」를 눌러 데이터를 가져오세요.",
    "login_tab_labeling": "라벨링",
    "login_new_job": "새 작업 가져오기",
    "login_jobs_title": "로컬 작업 (이 PC 에 받은 작업)",
    "fetch_existing_title": "이미 받은 작업",
    "fetch_existing_msg": "작업 {sid} 은(는) 이 PC 에 이미 있습니다.\n이어서 열까요, 서버에서 다시 가져올까요?\n(다시 가져와도 라벨링 결과와 업로드 기록은 유지됩니다.)",
    "fetch_existing_refetch": "다시 가져오기",
    "fetch_other_server_title": "다른 서버의 작업",
    "fetch_other_server_msg": "이 PC 의 작업 {sid} 은(는) {base} 에서 받은 다른 작업입니다.\n번호만 같을 뿐 지금 서버의 작업과 다르므로 여기서 열거나 다시 가져올 수 없습니다.\n그 작업은 작업 화면의 로컬 작업 목록에서 여세요.",
    "work_title": "작업",
    "signin_field_id": "ID",
    "signin_field_password": "비밀번호",
    "signin_server_section": "서버",
    "signin_button": "로그인",
    "signin_error": "ID 또는 비밀번호가 올바르지 않습니다.",
    "signin_error_server": "ID, 비밀번호 또는 API 키가 올바르지 않습니다.",
    # plain-language text for failed server requests (api/error_text.py)
    "err_no_tool_permission": "이 계정에는 라벨링 툴 사용 권한이 없습니다. 관리자에게 문의하세요.",
    "err_no_delete_permission": "이 계정에는 사진 삭제 권한이 없습니다. 관리자에게 문의하세요.",
    "err_forbidden": "이 작업을 할 권한이 없습니다. 관리자에게 문의하세요.",
    "err_session_expired": "로그인이 만료되었습니다. 로그아웃한 뒤 다시 로그인하세요.",
    "err_api_key": "서버 주소 또는 API 키를 확인하세요.",
    "err_network": "서버에 연결할 수 없습니다. 네트워크를 확인하세요.",
    "err_server": "서버 오류로 실패했습니다. 잠시 후 다시 시도하세요. 자세한 내용은 로그에 있습니다.",
    "err_request": "서버가 요청을 처리하지 못했습니다. 자세한 내용은 로그에 있습니다.",
    "err_disk": "이 PC의 파일을 읽거나 쓰지 못했습니다. 디스크 공간과 권한을 확인하세요. 자세한 내용은 로그에 있습니다.",
    "err_unknown": "알 수 없는 오류로 실패했습니다. 자세한 내용은 로그에 있습니다.",
    "login_logout": "로그아웃",
    "login_signed_in_as": "로그인: {user}",
    "signin_server_required": "새 작업을 가져오려면 서버(BASE URL / Key)를 입력한 뒤 다시 로그인하세요.",
    "login_open":                     "열기",
    "login_fewshot_hint_lite":
        "⚠ 이 빌드는 lite 버전이라 few-shot 도구를 사용할 수 없습니다.\n"
        "few-shot 도구가 필요하면 full 빌드를 설치하세요.",
    "login_fewshot_hint_mac_intel":
        "⚠ Intel Mac에서는 few-shot 도구를 사용할 수 없습니다.\n"
        "Apple Silicon Mac, Windows 또는 Linux에서 사용하세요.",
    "login_fewshot_hint_no_torch":
        "⚠ torch 가 설치되어 있지 않아 사용할 수 없습니다.\n"
        "설치: pip install -r annotation_tool/requirements-gpu.txt",
    "login_fewshot_desc_lite":
        "SAM2.1 기반 다중 클래스 반자동 라벨링 도구 (few-shot 학습 데이터용).\n"
        "GPU(torch)와 SAM 가중치가 필요하며, 처음 열 때 모델 로딩에 시간이 걸립니다.",
    "login_fewshot_desc_full":
        "SAM3 / SAM2.1 기반 다중 클래스 반자동 라벨링 도구 (few-shot 학습 데이터용).\n"
        "GPU(torch)와 SAM 가중치가 필요하며, 처음 열 때 모델 로딩에 시간이 걸립니다.",
    "login_upload_possible": "업로드: 가능 → {host}",
    "login_upload_impossible": "업로드: 불가 — 로컬 저장만 (로그아웃 후 서버를 입력하면 업로드 가능)",
    "login_warn_no_manifest_title":    "없음",
    "login_warn_no_manifest_msg":      "로컬 매니페스트 없음: {path}",
    "login_warn_manifest_error_title": "매니페스트 오류",
    "login_warn_manifest_error_msg":
        "로컬 매니페스트를 읽을 수 없습니다: {path}\n{exc}",
    "login_version":                  "버전 {version}",
    "login_check_update":             "업데이트 확인",

    "login_loading_detail":            "SAM2.1 가중치를 메모리에 올리는 중입니다. 최대 1분 정도 걸리며,\n"
        "그동안 창이 응답하지 않을 수 있습니다.",
    "login_loading_failed":            "Few-shot 도구를 열 수 없습니다: {type}: {exc}",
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

    # --- SAM2.1 weights dialog ---
    "weights_title":                   "SAM2.1 모델 다운로드",
    "weights_confirm":
        "Few-shot 라벨링에는 SAM2.1 모델(약 {size} MB)이 필요합니다.\n"
        "처음 한 번만 내려받으며, 다음부터는 바로 사용됩니다.\n\n"
        "저장 위치: {path}\n\n지금 다운로드할까요?",
    "weights_progress_label":          "SAM2.1 모델 다운로드 중…",
    "weights_progress_template":       "SAM2.1 모델 다운로드 중… {done} / {total} MB",
    "weights_cancel":                  "취소",
    "weights_failed_title":            "다운로드 실패",
    "weights_failed_msg":
        "SAM2.1 모델을 내려받지 못했습니다.\n{type}: {exc}\n\n"
        "인터넷 연결을 확인하거나, 파일을 직접 받아 {path} 에 두세요:\n{url}",

    # --- update dialog ---
    "update_title":                    "업데이트",
    "update_available":                "새 버전이 있습니다: v{version}",
    "update_download_size":            "\n다운로드 크기: 약 {size} MB",
    "update_full_warning":
        "\n\n⚠ torch / CUDA 구성이 바뀌어 전체 설치 파일을 내려받습니다. "
        "충분한 네트워크/디스크 공간을 확인하세요.",
    "update_informative":              "설치 후 자동으로 다시 시작됩니다.\n\n{notes}",
    "update_btn_update":               "지금 업데이트",
    "update_btn_later":                "나중에",
    "update_btn_skip":                 "이 버전 건너뛰기",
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

    # --- app / startup ---
    "app_fewshot_loading":             "Few-shot 모델 로딩 중… 잠시 기다려 주세요.",
    "app_fewshot_error_title":         "Few-shot 도구를 열 수 없습니다",
    "app_fewshot_error_msg":
        "{type}: {exc}\n\nSAM 가중치(./checkpoint)와 torch 설치를 확인하세요 "
        "(annotation_tool/USAGE.md 참고).",

    # --- few-shot tool (annotation_tool/ui/main_window.py) ---
    # Class names themselves (joint, concrete, scalebar, shoe, distractor,
    # and any user-added class) are never translated: they are the identities
    # stored in classes.json and map to pixel values in the training data.
    "fs_status_choose_folder":
        "File ▸ Open Folder (Ctrl+O)로 이미지 폴더를 선택하세요",
    "fs_classes_corrupt":
        "클래스 파일이 손상되어 기본 클래스를 사용합니다. 수정 내용은 저장되지 "
        "않습니다: {exc}",
    "fs_save_classes_failed_title":     "클래스 저장 실패",
    "fs_add_class_title":               "클래스 추가",
    "fs_add_class_label":               "클래스 이름:",
    "fs_choose_color_title":            "클래스 색상 선택",
    "fs_add_class_failed_title":        "클래스 추가 실패",
    "fs_status_class_added":            "클래스 {cid}: {name} 추가됨",
    "fs_rename_class_title":            "클래스 이름 변경",
    "fs_rename_class_label":            "클래스 {cid}의 새 이름:",
    "fs_rename_failed_title":           "이름 변경 실패",
    "fs_class_color_title":             "클래스 {cid}: {name}의 색상",
    "fs_btn_add":                       "추가",
    "fs_tip_add":                       "새 클래스 추가",
    "fs_btn_rename":                    "이름 변경",
    "fs_tip_rename":                    "현재 클래스 이름 변경",
    "fs_btn_priority_up":               "우선순위 ↑",
    "fs_tip_priority_up":
        "현재 클래스의 내보내기 우선순위를 높입니다 (다른 클래스를 덮어씀)",
    "fs_btn_priority_down":             "↓",
    "fs_tip_priority_down":             "현재 클래스의 내보내기 우선순위를 낮춥니다",
    "fs_section_tool":                  "도구",
    "fs_tool_sam":                      "SAM 점/박스 [V]",
    "fs_tool_brush":                    "브러시 [B]",
    "fs_tool_eraser":                   "지우개 [E]",
    "fs_label_brush":                   "브러시",
    "fs_confirm":                       "확인 (Enter)",
    "fs_save":                          "저장 (Ctrl+S)",
    "fs_tip_swatch":                    "클릭하여 색상 변경",
    "fs_export_order":                  "내보내기 우선순위 (낮음→높음): {order}",
    "fs_menu_file":                     "파일",
    "fs_action_open_folder":            "폴더 열기…",
    "fs_dialog_select_folder":
        "이미지 폴더 선택 (해당 폴더의 이미지를 직접 읽습니다)",
    "fs_invalid_folder_title":          "유효하지 않은 폴더",
    "fs_folder_not_found":              "폴더를 찾을 수 없습니다:\n{dir}",
    "fs_window_title":                  "ConcJoint Annotator — {name} ({count}장)",
    "fs_status_dataset_loaded":
        "이미지 {count}장, 라벨링 완료 {n_masks}장; 마스크 폴더: {mask_dir}",
    "fs_no_images_title":               "이미지 없음",
    "fs_no_images_msg":                 "{dir}에서 이미지 파일을 찾을 수 없습니다",
    "fs_mask_read_error":               "마스크 {name} 읽기 실패: {exc}",
    "fs_mask_size_mismatch":
        "마스크 {name} 크기 {mw}x{mh}가 이미지 {w}x{h}와 일치하지 않아 불러오지 "
        "않았습니다. 원본 보호를 위해 이 이미지는 저장이 금지됩니다",
    "fs_mask_unknown_pixels":
        "경고: 마스크에 정의되지 않은 픽셀 값 {values}이 있어 저장 시 삭제됩니다. "
        "먼저 해당 클래스를 추가하세요",
    "fs_save_blocked_title":            "저장 금지",
    "fs_status_saved":                  "{name} 저장 완료",
    "fs_inference_error_title":         "추론 오류",
    "fs_dock_images":                   "이미지",
    "fs_dock_classes":                  "클래스",

    # --- viewer main window (labeling_tool/ui/main_window.py) ---
    "vmw_btn_upload":                  "EC2 업로드",
    "class_unknown_on_upload": "서버에 없는 카테고리({ids})는 마스크에만 남기고 면적은 보내지 않았습니다.",
    "class_unknown": "#{id}",
    "vmw_offline_title":               "오프라인",
    "vmw_offline_msg":                 "API 클라이언트가 없어 업로드할 수 없습니다.",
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
    "vmw_status_upload_starting":      "EC2 업로드 준비… (0/{total})",
    "vmw_status_progress":             "EC2 {phase} 중… ({done}/{total})",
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
    "lbl_class": "카테고리",
    "class_add_unavailable": "카테고리 추가는 서버 연결이 필요합니다.",
    "class_add_tip": "카테고리 추가",
    "class_add_unsupported": "서버가 카테고리 추가를 지원하지 않습니다 (서버 업데이트 필요).",
    "class_add_title": "카테고리 추가",
    "class_add_name": "이름",
    "class_add_name_hint": "예: 백태, 누수",
    "class_add_color": "색상",
    "class_add_ok": "추가",
    "class_add_cancel": "취소",
    "class_add_failed": "카테고리를 추가하지 못했습니다.\n{error}",
    "class_add_full": "카테고리를 더 추가할 수 없습니다 (최대 252개).",
}
