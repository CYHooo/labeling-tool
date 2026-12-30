"""Startup login screen and job list.

A signed-in user comes first: page 1 asks for ID / PW only
(labeling_tool.auth). The server is built in (labeling_tool.api.server) and
nothing asks for a key. Before the jobs page opens, a newer version has to
be installed (update.ui.require_update_at_sign_in). Page 2 lists the jobs
already fetched to this PC (labeling_tool/data/session_<id>/): "Fetch a new
job" goes on to the fetch screen, "Open" reopens a fetched job, uploading to
the server it came from when this user has something to send there.

Outputs for app.py (`self.mode`):
  * MODE_ONLINE:  self.base set, self.workspace is None -> FetchDialog
  * MODE_SESSION: self.workspace / self.manifest set -> go straight to main window
                  (self.base set only when uploading is possible)
`self.key` is a key saved by an older version for `self.base`, or "". The
account token is not an output: app.py takes it from `self.user`.
"""

from __future__ import annotations

from datetime import datetime
from urllib.parse import urlsplit

from PyQt5 import sip
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (
    QDialog, QFormLayout, QLineEdit, QPushButton, QHBoxLayout, QVBoxLayout, QStackedWidget,
    QLabel, QMessageBox, QWidget, QTableWidget,
    QTableWidgetItem, QAbstractItemView, QHeaderView, QComboBox,
    QApplication,
)

from labeling_tool import auth
from labeling_tool.api import server
from labeling_tool.core import i18n
from labeling_tool.core.i18n import LANGUAGES, LANG_DISPLAY_NAMES
from labeling_tool.ui import icons
from labeling_tool.ui.dialog_helpers import load_config, save_user_id
from labeling_tool.session.workspace import Workspace, DEFAULT_DATA_ROOT
from labeling_tool.session.local_jobs import LocalJob, list_local_jobs
from labeling_tool.session.manifest import Manifest
from labeling_tool.session.focus import (
    PhotoFocus, focus_from_manifest, pin_focus_photos, restore_range_from_log)
from labeling_tool.logging_setup import attach_session_log, vlog
from labeling_tool.update import ui as update_ui
from labeling_tool.update.version import read_build_info

MODE_ONLINE = "online"
MODE_SESSION = "session"

PAGE_SIGN_IN, PAGE_WORK = 0, 1

# Translation keys for the job table's column headers, in display order.
# No job-number column: the number is in each row's tooltip, which is enough
# to tell two jobs of the same name apart.
JOB_COLUMN_KEYS = (
    "login_col_inspection", "login_col_photos", "login_col_modified",
)
# The list opens newest first; a header click re-sorts it for this session
# only (the order is not saved).
JOB_DEFAULT_SORT = (2, Qt.DescendingOrder)
# Width of the sign-in page's form: two fields look lost across the dialog.
SIGN_IN_WIDTH = 340
# Lines kept free under the log-in button for a message. Always there, so a
# message appearing does not move the button under the pointer, and tall
# enough for the longest one in every language (test_sign_in.py checks).
SIGN_IN_MESSAGE_LINES = 4
# Item data roles: the value a column sorts by, and (column 0) the job id.
SORT_KEY_ROLE = Qt.UserRole
JOB_ID_ROLE = Qt.UserRole + 1


class _SortableItem(QTableWidgetItem):
    """Table cell that sorts by its SORT_KEY_ROLE value (a number or a
    string) instead of its display text, so job 10 sorts after job 9."""

    def __init__(self, text: str, sort_key):
        super().__init__(text)
        self.setData(SORT_KEY_ROLE, sort_key)

    def __lt__(self, other):
        mine, theirs = self.data(SORT_KEY_ROLE), other.data(SORT_KEY_ROLE)
        try:
            return mine < theirs
        except TypeError:
            return super().__lt__(other)


class LoginDialog(QDialog):
    def __init__(self, parent=None, user: auth.User | None = None,
                 authenticator: auth.Authenticator | None = None,
                 notice: str | None = None):
        """`notice`: the i18n key of a message to open the sign-in page with
        (app.py: the sign-in ran out while working)."""
        super().__init__(parent)
        self.resize(680, 460)

        # which tool / flow the user picked (see module docstring)
        self.mode: str | None = None
        # The signed-in user. app.py passes the previous dialog's user back in
        # when it reopens this dialog, so one sign-in lasts until log-out.
        self.user: auth.User | None = user
        self._auth = authenticator or auth.default_authenticator()
        # online outputs
        self.base: str = ""
        self.key: str = ""
        # True when the dialog closed because an update is being installed:
        # app.py ends the run.
        self.quit_for_update = False
        # Signed in on the server but not let in yet: the update check at
        # sign-in is still out (self._gate). Not self.user until it passes,
        # so a dialog closed meanwhile leaves nobody signed in.
        self._pending_user: auth.User | None = None
        self._gate = None
        # downloaded-job outputs
        self.workspace: Workspace | None = None
        self.manifest: Manifest | None = None
        # the job's remembered range fetch: the window opens on those photos
        self.focus: PhotoFocus | None = None
        # remembered build info, so retranslate() can rebuild the version
        # label without calling read_build_info() again.
        self._build_info = read_build_info()
        cfg = load_config()
        # config.json as it was when the dialog opened: only read from now
        # on (the remembered ID, and a key an older version saved).
        self._cfg = cfg if isinstance(cfg, dict) else {}

        sign_in_page = self._build_sign_in_page(cfg)
        jobs_page = self._build_labeling_page(cfg)

        root = QVBoxLayout(self)
        self.pages = QStackedWidget()
        self.pages.addWidget(sign_in_page)
        self.pages.addWidget(jobs_page)
        self.pages.setCurrentIndex(PAGE_WORK if user is not None else PAGE_SIGN_IN)
        root.addWidget(self.pages)
        # The ID is usually remembered: start typing the password.
        (self.ed_password if self.ed_user.text() else self.ed_user).setFocus()

        self.retranslate()
        if notice and user is None:
            self._show_sign_in_message(notice)
        # app.py's login loop recreates LoginDialog() on every retry (failed
        # fetch); disconnect from the process-wide
        # LanguageManager singleton once this dialog is done so dead dialogs
        # don't keep piling up as listeners.
        self._lang_conn = i18n.language_manager().languageChanged.connect(
            self._on_language_changed_elsewhere)
        self.finished.connect(self._disconnect_language_manager)

    @property
    def awaits_sign_in(self) -> bool:
        """Nobody is signed in yet (update/ui.py: the sign-in will ask)."""
        return self.pages.currentIndex() == PAGE_SIGN_IN

    # ------------------------------------------------------------ i18n
    def _on_language_changed(self, idx: int) -> None:
        code = self.cmb_language.itemData(idx)
        if code:
            i18n.set_language(code)

    def _on_language_changed_elsewhere(self, _code: str) -> None:
        self.retranslate()

    def _disconnect_language_manager(self, *_args) -> None:
        conn = getattr(self, "_lang_conn", None)
        if conn is not None:
            try:
                i18n.language_manager().languageChanged.disconnect(conn)
            except TypeError:
                pass  # already disconnected
            self._lang_conn = None

    def closeEvent(self, event) -> None:
        # accept()/reject() (the exec_() path used by app.py) already emit
        # `finished`, but a plain close() (e.g. the window's [x] button, or
        # a test) does not -- cover that path here too.
        self._drop_pending_sign_in()
        self._disconnect_language_manager()
        super().closeEvent(event)

    def retranslate(self) -> None:
        """Re-apply every translated string. Called on init and whenever
        the language changes (either from this dialog's own combo, or from
        elsewhere, e.g. the main window)."""
        self.setWindowTitle(i18n.tr(
            "login_title" if self.pages.currentIndex() == PAGE_SIGN_IN else "work_title"))
        self.lbl_app_name.setText("LM Labeling Tool")
        self.lbl_field_user.setText(i18n.tr("signin_field_id"))
        self.lbl_field_password.setText(i18n.tr("signin_field_password"))
        self.btn_sign_in.setText(i18n.tr("signin_button"))
        self._show_sign_in_message(self._sign_in_msg_key, self._sign_in_msg_is_error)
        self.btn_log_out.setText(i18n.tr("login_logout"))
        self.lbl_jobs_title.setText(f"{i18n.tr('login_jobs_title')}  ({len(self._jobs)})")
        self.lbl_language.setText(i18n.tr("language"))
        self._refresh_job_headers()
        self._refresh_job_tips()
        self.btn_new_job.setText(i18n.tr("login_new_job"))
        self.lbl_jobs_empty.setText(i18n.tr("login_jobs_empty"))
        self.btn_open_job.setText(i18n.tr("login_open"))

        info = self._build_info
        # One package per platform now: no "(full)" suffix.
        self.lbl_version.setText(i18n.tr("login_version", version=info.version))

    # ---------------------------------------------------------------- tabs
    def _build_sign_in_page(self, cfg: dict) -> QWidget:
        """Page 1: ID, password and the log-in button; language and version
        along the bottom (nowhere else in the app)."""
        self.lbl_app_name = QLabel("")
        self.lbl_app_name.setAlignment(Qt.AlignCenter)
        self.lbl_app_name.setStyleSheet("font-size: 18px; font-weight: bold; padding: 8px;")
        self.ed_user = QLineEdit(cfg.get("userId", ""))
        self.ed_password = QLineEdit()
        self.ed_password.setEchoMode(QLineEdit.Password)
        self.lbl_field_user = QLabel("")
        self.lbl_field_password = QLabel("")
        form = QFormLayout()
        form.addRow(self.lbl_field_user, self.ed_user)
        form.addRow(self.lbl_field_password, self.ed_password)

        self.lbl_sign_in_error = QLabel("")
        self.lbl_sign_in_error.setWordWrap(True)
        self.lbl_sign_in_error.setOpenExternalLinks(True)
        self.lbl_sign_in_error.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        # (+4: the last line's descenders, which lineSpacing() leaves out)
        self.lbl_sign_in_error.setFixedHeight(
            SIGN_IN_MESSAGE_LINES * self.lbl_sign_in_error.fontMetrics().lineSpacing() + 4)
        # The message shown there, by key, so a language change re-translates
        # the same message rather than guessing which one it was.
        self._sign_in_msg_key: str | None = None
        self._sign_in_msg_is_error = True
        self.btn_sign_in = QPushButton("")
        self.btn_sign_in.setObjectName("primaryAction")
        icons.set_text_icon(self.btn_sign_in, "log-in", primary=True)
        # Enter in any field signs in -- wired per field, not as the dialog's
        # default button, which would also fire from the jobs page.
        self.btn_sign_in.setAutoDefault(False)
        self.btn_sign_in.clicked.connect(self._on_sign_in)
        self.ed_user.returnPressed.connect(self._on_user_return)
        self.ed_password.returnPressed.connect(self._on_sign_in)
        for ed in (self.ed_user, self.ed_password):
            ed.textChanged.connect(lambda _t: self._show_sign_in_message(None))

        # one centred column: form, button, message
        column = QWidget()
        column.setFixedWidth(SIGN_IN_WIDTH)
        col = QVBoxLayout(column)
        col.setContentsMargins(0, 0, 0, 0)
        col.addLayout(form)
        col.addSpacing(6)
        col.addWidget(self.btn_sign_in)
        col.addWidget(self.lbl_sign_in_error)

        # bottom row: language selector and build identity
        self.lbl_language = QLabel("")
        self.cmb_language = QComboBox()
        for code in LANGUAGES:
            self.cmb_language.addItem(LANG_DISPLAY_NAMES[code], code)
        self.cmb_language.setCurrentIndex(LANGUAGES.index(i18n.current_language()))
        self.cmb_language.currentIndexChanged.connect(self._on_language_changed)
        self.lbl_language_icon = QLabel()
        self.lbl_language_icon.setPixmap(icons.pixmap("globe"))
        self.lbl_version = QLabel("")
        self.lbl_version.setStyleSheet("color: #9ea3aa;")
        bottom = QHBoxLayout()
        bottom.addWidget(self.lbl_language_icon)
        bottom.addWidget(self.lbl_language)
        bottom.addWidget(self.cmb_language)
        bottom.addStretch(1)
        bottom.addWidget(self.lbl_version)

        page = QWidget()
        lay = QVBoxLayout(page)
        logo = QLabel()
        logo.setAlignment(Qt.AlignCenter)
        from labeling_tool.core.app_paths import resource_path
        from PyQt5.QtGui import QPixmap
        logo.setPixmap(QPixmap(str(resource_path("icon-48.png"))))
        lay.addStretch(1)
        lay.addWidget(logo)
        lay.addWidget(self.lbl_app_name)
        lay.addSpacing(8)
        lay.addWidget(column, 0, Qt.AlignHCenter)
        lay.addStretch(2)
        lay.addLayout(bottom)
        return page

    def _show_sign_in_message(self, key: str | None, error: bool = True) -> None:
        """The line under the log-in button: an error in red, or (error
        False) what the page is busy with."""
        self._sign_in_msg_key, self._sign_in_msg_is_error = key, error
        self.lbl_sign_in_error.setStyleSheet(
            "color: #e06c6c;" if error else "color: #9ea3aa;")
        self.lbl_sign_in_error.setText(self._sign_in_text(key) if key else "")

    @staticmethod
    def _sign_in_text(key: str) -> str:
        """The message, with a link to the web site where the first sign-in
        is done: an account for this tool only has no other reason to know
        its address. Our own strings, so rich text is safe."""
        text = i18n.tr(key)
        if key != "signin_first_login":
            return text
        host = urlsplit(server.SERVER_BASE).netloc
        return (f'{text}<br><a style="color:#7fb0ff" '
                f'href="{server.SERVER_BASE}/accounts/login/">{host}</a>')

    @staticmethod
    def _save_settings(save, *args) -> None:
        """config.json writes are a convenience (the remembered ID): a
        read-only or full disk must not take the app down -- an exception
        escaping a Qt slot aborts PyQt5."""
        try:
            save(*args)
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            vlog().warning("could not save settings: %s", exc)

    def _on_user_return(self):
        """Enter in the ID with no password yet: go on to the password."""
        if self.ed_password.text():
            self._on_sign_in()
        else:
            self.ed_password.setFocus()

    def _on_sign_in(self):
        if self._pending_user is not None:
            return                  # Enter again while the update check is out
        base = server.SERVER_BASE
        try:
            # The server sign-in is one short request: show that it is running.
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                user = self._auth.login(self.ed_user.text(), self.ed_password.text(),
                                        base=base, key=server.saved_key(base, self._cfg))
            finally:
                QApplication.restoreOverrideCursor()
        except auth.AuthError as e:
            # Not the typed ID: a password pasted into the wrong field would
            # otherwise land in the log.
            vlog().info("sign-in refused (%s)", type(e).__name__)
            self._show_sign_in_message(getattr(e, "message_key", "signin_error"))
            self.ed_password.selectAll()
            self.ed_password.setFocus()
            return
        except Exception:                    # never let a slot abort PyQt5
            vlog().exception("sign-in failed")
            self._show_sign_in_message("err_unknown")
            return
        # Remembering the ID is a convenience: a read-only or full disk must
        # not crash the first screen (an exception escaping a Qt slot aborts
        # PyQt5).
        self._save_settings(save_user_id, user.user_id)
        vlog().info("signed in as %s (%s, delete=%s)", user.user_id,
                    "server" if user.token else "local", user.can_delete_photos)
        # The account is good; the jobs page opens once this version is
        # known to be the newest. The check runs on a thread and answers
        # through _on_update_checked -- at once in a dev build.
        self._pending_user = user
        self._set_checking(True)
        try:
            gate = update_ui.require_update_at_sign_in(self, self._on_update_checked)
        except Exception:                    # the check must never keep anybody out
            vlog().exception("update check at sign-in failed")
            gate = None
            self._on_update_checked(update_ui.PROCEED)
        # None, or already answered: nothing left to abandon
        self._gate = gate if self._pending_user is not None else None

    def _set_checking(self, checking: bool) -> None:
        """The sign-in page while the update check is out: nothing to type
        or press, and a line that says what it is waiting for."""
        for w in (self.ed_user, self.ed_password, self.btn_sign_in, self.cmb_language):
            w.setEnabled(not checking)
        self._show_sign_in_message("signin_checking_update" if checking else None,
                                   error=False)

    def _on_update_checked(self, result: str) -> None:
        """The answer of the update check at sign-in (update.ui.PROCEED /
        STAY / QUIT)."""
        user, self._pending_user = self._pending_user, None
        self._gate = None
        if user is None or sip.isdeleted(self):
            return                           # the dialog closed meanwhile
        self._set_checking(False)
        if result == update_ui.PROCEED:
            self.user = user
            self.pages.setCurrentIndex(PAGE_WORK)
            self.retranslate()
            return
        # Not let in: nobody is signed in, and the server forgets the token.
        vlog().info("sign-in not completed: update %s", result)
        auth.logout(user)
        if result == update_ui.QUIT:
            self.quit_for_update = True
            self.reject()
            return
        self.ed_password.selectAll()
        self.ed_password.setFocus()

    def _drop_pending_sign_in(self) -> None:
        """The dialog is closing while the update check is out: nobody ends
        up signed in, and the check's answer is no longer wanted."""
        user, self._pending_user = self._pending_user, None
        gate, self._gate = self._gate, None
        if gate is not None:
            gate.abandon()
        if user is not None:
            auth.logout(user)

    def done(self, result: int) -> None:
        self._drop_pending_sign_in()
        super().done(result)

    def _on_log_out(self, keep_password: bool = False):
        vlog().info("signed out (%s)", self.user.user_id if self.user else "-")
        auth.logout(self.user)
        self.user = None
        if not keep_password:
            self.ed_password.clear()
        self.pages.setCurrentIndex(PAGE_SIGN_IN)
        self.retranslate()
        self.ed_password.setFocus()

    def _build_labeling_page(self, cfg: dict) -> QWidget:
        """The jobs already on this PC and two ways on: fetch a new job, or
        open a fetched one. Log-out is at the top right."""
        self.lbl_jobs_icon = QLabel()
        self.lbl_jobs_icon.setPixmap(icons.pixmap("folder", 18))
        self.lbl_jobs_title = QLabel("")
        self.lbl_jobs_title.setStyleSheet("font-weight: bold;")
        self._jobs: list[LocalJob] = list_local_jobs(DEFAULT_DATA_ROOT)
        self.tbl_jobs = QTableWidget(len(self._jobs), len(JOB_COLUMN_KEYS))
        self.tbl_jobs.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl_jobs.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tbl_jobs.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl_jobs.verticalHeader().setVisible(False)
        self.tbl_jobs.setAlternatingRowColors(True)
        header = self.tbl_jobs.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for row, job in enumerate(self._jobs):
            cells = (
                # unnamed jobs (their number, "#18") sort after every named one
                (job.inspection_name or f"#{job.session_id}", (not job.inspection_name,
                                              job.inspection_name or "")),
                (f"{job.photo_count} / {job.synced_count}", job.photo_count),
                (datetime.fromtimestamp(job.modified).strftime("%Y-%m-%d %H:%M"),
                 job.modified),
            )
            for col, (text, key) in enumerate(cells):
                self.tbl_jobs.setItem(row, col, _SortableItem(text, key))
            self.tbl_jobs.item(row, 0).setData(JOB_ID_ROLE, job.session_id)
        # Enabled only after filling: with sorting on, rows move while
        # setItem() runs and later cells land in the wrong row.
        self.tbl_jobs.setSortingEnabled(True)
        # Qt's own indicator is a faint triangle that this style draws
        # upside down; the header text carries a ▲/▼ instead.
        header.setSortIndicatorShown(False)
        header.sortIndicatorChanged.connect(self._on_job_sort_changed)
        self.tbl_jobs.sortByColumn(*JOB_DEFAULT_SORT)
        self._refresh_job_headers()
        self.tbl_jobs.itemSelectionChanged.connect(self._on_job_selected)
        self.tbl_jobs.cellDoubleClicked.connect(lambda *_: self._on_open_job())

        # Shown instead of nothing when the list is empty: a state, not a
        # how-to.
        self.lbl_jobs_empty = QLabel("")
        self.lbl_jobs_empty.setStyleSheet("color: #9ea3aa;")
        self.lbl_jobs_empty.setVisible(not self._jobs)

        self.btn_new_job = QPushButton("")
        self.btn_new_job.setObjectName("primaryAction")
        icons.set_text_icon(self.btn_new_job, "plus", primary=True)
        self.btn_new_job.clicked.connect(self._on_new_job)
        self.btn_open_job = QPushButton("")
        icons.set_text_icon(self.btn_open_job, "external-link")
        self.btn_open_job.clicked.connect(self._on_open_job)
        self.btn_open_job.setEnabled(False)
        # No default button: Enter must not open the newest old job, nor
        # start a fetch. Both take an explicit click.
        for btn in (self.btn_new_job, self.btn_open_job):
            btn.setAutoDefault(False)
            btn.setDefault(False)
        self.btn_log_out = QPushButton("")
        icons.set_text_icon(self.btn_log_out, "log-out")
        self.btn_log_out.setAutoDefault(False)
        self.btn_log_out.clicked.connect(lambda: self._on_log_out())
        nav = QHBoxLayout()
        nav.addWidget(self.lbl_jobs_empty)
        nav.addStretch(1)               # keeps "open" at the right, its own size
        nav.addWidget(self.btn_open_job)

        # title row: what the list is, the way to add to it, and the way out
        # at the far right
        title = QHBoxLayout()
        title.addWidget(self.lbl_jobs_icon)
        title.addWidget(self.lbl_jobs_title, 1)
        title.addWidget(self.btn_new_job)
        title.addWidget(self.btn_log_out)
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.addLayout(title)
        lay.addWidget(self.tbl_jobs, 1)
        lay.addLayout(nav)
        if self._jobs:
            self.tbl_jobs.selectRow(0)  # most recent job
        return page

    def _refresh_job_tips(self) -> None:
        """Each row's tooltip carries the job number, which has no column."""
        for row in range(self.tbl_jobs.rowCount()):
            tip = i18n.tr("login_job_tip",
                          job=self.tbl_jobs.item(row, 0).data(JOB_ID_ROLE))
            for col in range(self.tbl_jobs.columnCount()):
                self.tbl_jobs.item(row, col).setToolTip(tip)

    # -------------------------------------------------------------- actions
    def _credentials(self, base: str) -> tuple[str, bool]:
        """(saved key, anything to send at all) for `base`: the key an older
        version saved for that server, and whether this user has that or a
        token of that server."""
        key = server.saved_key(base, self._cfg)
        return key, bool(key or server.token_for(self.user, base))

    def _on_new_job(self):
        base = server.SERVER_BASE
        key, can_send = self._credentials(base)
        if not can_send:
            # Signed in without the server (it could not be reached): back
            # to the sign-in page, password kept, to try again.
            self._on_log_out(keep_password=True)
            self._show_sign_in_message("signin_offline_no_fetch")
            return
        self.base, self.key = base, key
        self.mode = MODE_ONLINE
        self.accept()

    def _refresh_job_headers(self) -> None:
        """Column titles, the sorted one followed by ▲ (ascending) / ▼."""
        header = self.tbl_jobs.horizontalHeader()
        sorted_col = header.sortIndicatorSection()
        arrow = " ▲" if header.sortIndicatorOrder() == Qt.AscendingOrder else " ▼"
        self.tbl_jobs.setHorizontalHeaderLabels(
            [i18n.tr(k) + (arrow if col == sorted_col else "")
             for col, k in enumerate(JOB_COLUMN_KEYS)])
        # Like a file manager: a first click on the date shows newest first.
        date_col, _ = JOB_DEFAULT_SORT
        self.tbl_jobs.horizontalHeaderItem(date_col).setData(
            Qt.InitialSortOrderRole, Qt.DescendingOrder)

    def _on_job_sort_changed(self, *_):
        self._refresh_job_headers()
        # The selected job moved; keep it on screen. Deferred: this signal
        # fires before the view has re-laid out the sorted rows.
        QTimer.singleShot(0, self._scroll_to_selected_job)

    def _scroll_to_selected_job(self) -> None:
        if sip.isdeleted(self.tbl_jobs):
            return
        rows = self.tbl_jobs.selectionModel().selectedRows()
        if rows:
            self.tbl_jobs.scrollTo(rows[0])

    def _selected_job(self) -> LocalJob | None:
        # By id, not row: the rows are in whatever order the user sorted.
        rows = self.tbl_jobs.selectionModel().selectedRows()
        if not rows:
            return None
        job_id = self.tbl_jobs.item(rows[0].row(), 0).data(JOB_ID_ROLE)
        return next((j for j in self._jobs if j.session_id == job_id), None)

    def _upload_target(self, job: LocalJob | None) -> str:
        """Where a job's edits go: the server it was fetched from, so it can
        never land on another one; the built-in server only for a job whose
        manifest predates recording it."""
        if job is not None and job.base:
            return job.base
        return server.SERVER_BASE

    def _on_job_selected(self):
        self.btn_open_job.setEnabled(self._selected_job() is not None)

    def _on_open_job(self):
        job = self._selected_job()
        if job is None:
            return
        ws = Workspace(root=DEFAULT_DATA_ROOT, session_id=job.session_id)
        if not ws.manifest_path.exists():
            QMessageBox.warning(self, i18n.tr("login_warn_no_manifest_title"),
                                 i18n.tr("login_warn_no_manifest_msg", path=ws.manifest_path))
            return
        try:
            manifest = Manifest.load(ws.manifest_path)
        except (ValueError, KeyError, TypeError, OSError) as exc:
            QMessageBox.warning(
                self, i18n.tr("login_warn_manifest_error_title"),
                i18n.tr("login_warn_manifest_error_msg", path=ws.manifest_path, exc=exc),
            )
            return
        # Uploading goes to the job's own server, and only when this user
        # has something to send there: the token when that server issued it,
        # or a key saved for it. Otherwise the job opens offline (upload
        # disabled in the main window).
        target = self._upload_target(job)
        key, can_send = self._credentials(target)
        if can_send:
            self.base, self.key = server.normalize(target), key
        # A job fetched as a range reopens on that range; one fetched before
        # ranges were kept takes it from its log once (saved for next time).
        restored = restore_range_from_log(manifest, ws.session_dir)
        if pin_focus_photos(manifest) or restored:
            try:
                manifest.save(ws.manifest_path)
            except OSError as exc:
                vlog().warning("session %s: range not saved (%s)", job.session_id, exc)
        self.workspace = ws
        self.manifest = manifest
        self.focus = focus_from_manifest(manifest)
        attach_session_log(ws.session_dir)
        vlog().info("=== session %s opened (local, upload=%s) ===",
                    job.session_id, self.base or "off")
        self.mode = MODE_SESSION
        self.accept()
