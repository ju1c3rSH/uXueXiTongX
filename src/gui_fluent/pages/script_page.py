from PyQt5.QtCore import Qt, QLocale
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QPlainTextEdit, QDoubleSpinBox
from qfluentwidgets import ScrollArea, PrimaryPushButton, InfoBar, MessageBox
from qfluentwidgets import SettingCardGroup, SettingCard, SwitchSettingCard
from qfluentwidgets import FluentIcon as FIF

from app import TaskManager
from app.utils import global_config, save_config
from ..i18n import tr
from ..widgets.log_handler import LogSignal, LogHandler
import logging


class ScriptPage(ScrollArea):
    def __init__(self, backend: TaskManager, parent=None):
        super().__init__(parent)
        self.backend = backend
        self._busy = False
        self._error_connected = False
        self._setup_ui()

        self._log_signal = LogSignal()
        self._log_signal.message.connect(self._append_log)

        log_fmt = logging.Formatter(
            '%(asctime)s [%(levelname)s] %(message)s', datefmt='%H:%M:%S'
        )
        self._log_handler = LogHandler(self._log_signal)
        self._log_handler.setFormatter(log_fmt)
        logging.getLogger().addHandler(self._log_handler)

    def _connect_error_handler(self):
        if self._error_connected:
            return
        self._error_connected = True

        def on_error(msg: str):
            InfoBar.error(tr("Connection Lost"), msg, parent=self, duration=0)
            box = MessageBox(
                tr("Browser Disconnected"),
                tr("The browser connection was lost. Do you want to restart it?"),
                self
            )
            box.yesButton.setText(tr("Restart"))
            box.cancelButton.setText(tr("Cancel"))
            if box.exec():
                self.backend.dispatch("restart_browser", [])

        self.backend.error_emitted.connect(on_error)

    def _setup_ui(self):
        view = QWidget()
        layout = QVBoxLayout(view)
        layout.setContentsMargins(36, 24, 36, 24)
        layout.setSpacing(16)

        self.title = QLabel(tr("Script"))
        self.title.setStyleSheet("font-size: 26px; font-weight: bold;")
        layout.addWidget(self.title)

        self.btn_launch = PrimaryPushButton(FIF.PLAY, tr("Launch Browser"))
        self.btn_launch.setMinimumHeight(44)
        self.btn_launch.clicked.connect(self._on_launch)
        layout.addWidget(self.btn_launch)

        self.btn_inject = PrimaryPushButton(FIF.SEND, tr("Inject Script"))
        self.btn_inject.setMinimumHeight(44)
        self.btn_inject.clicked.connect(self._on_inject)
        self.btn_inject.setEnabled(False)
        layout.addWidget(self.btn_inject)

        self.btn_mouse = PrimaryPushButton(FIF.ZOOM, tr("Start Mouse"))
        self.btn_mouse.setMinimumHeight(44)
        self.btn_mouse.clicked.connect(self._on_mouse)
        self.btn_mouse.setEnabled(False)
        layout.addWidget(self.btn_mouse)

        self.group = SettingCardGroup(tr("Behavior"), view)

        ac = global_config.get("auto_course", {})
        self.sw_keep = SwitchSettingCard(
            FIF.UPDATE, tr("Keep Login"),
            tr("Restore cookies on startup")
        )
        self.sw_keep.setChecked(ac.get("restore_cookies", True))
        self.sw_keep.checkedChanged.connect(self._auto_save)
        self.group.addSettingCard(self.sw_keep)

        self.sw_speed = SwitchSettingCard(
            FIF.SPEED_HIGH, tr("Force Speed"),
            tr("Override playback rate")
        )
        self.sw_speed.setChecked(ac.get("force_speed", False))
        self.sw_speed.checkedChanged.connect(self._auto_save)
        self.sw_speed.checkedChanged.connect(self._on_force_speed_toggled)
        self.group.addSettingCard(self.sw_speed)

        self._speed_card = SettingCard(FIF.SPEED_HIGH, tr("Speed"))
        self._speed_spin = QDoubleSpinBox()
        self._speed_spin.setRange(0.5, 4.0)
        self._speed_spin.setSingleStep(0.1)
        self._speed_spin.setDecimals(1)
        self._speed_spin.setLocale(QLocale.c())
        self._speed_spin.setValue(ac.get("speed", 2.0))
        self._speed_spin.setEnabled(ac.get("force_speed", False))
        self._speed_spin.valueChanged.connect(self._auto_save)
        self._speed_card.hBoxLayout.addWidget(self._speed_spin, 0, Qt.AlignRight)
        self.group.addSettingCard(self._speed_card)
        layout.addWidget(self.group)

        # --- Logcat ---
        log_header = QWidget()
        log_h = QHBoxLayout(log_header)
        log_h.setContentsMargins(0, 0, 0, 0)
        self._lbl_log = QLabel(tr("Logcat"))
        self._lbl_log.setStyleSheet("font-size: 16px; font-weight: bold;")
        log_h.addWidget(self._lbl_log)
        log_h.addStretch()
        self._btn_clear = QPushButton(tr("Clear"))
        self._btn_clear.setFixedSize(60, 24)
        self._btn_clear.setStyleSheet("font-size: 12px;")
        log_h.addWidget(self._btn_clear)
        layout.addWidget(log_header)

        self._log_view = QPlainTextEdit()
        self._log_view.setReadOnly(True)
        self._log_view.setMaximumBlockCount(2000)
        self._log_view.setMinimumHeight(160)
        self._log_view.setStyleSheet(
            "font-family: 'Cascadia Code', 'Consolas', 'Courier New', monospace; font-size: 12px;"
        )
        layout.addWidget(self._log_view, stretch=1)
        self._btn_clear.clicked.connect(self._log_view.clear)
        self.setWidget(view)
        self.setWidgetResizable(True)

    def _guard(self) -> bool:
        if self._busy:
            InfoBar.warning(tr("Busy"), tr("Task in progress"), parent=self)
            return False
        return True

    def _dispatch_task(self, task_name, button, busy_text, idle_text,
                       on_success, success_msg, fail_title, fail_msg):
        """派发一个后台业务，并统一处理忙碌态、按钮态与信号生命周期

        三个操作按钮的差异仅在于文案与成功后的联动，统一收敛到这里，
        避免重复代码导致的信号泄漏（每次点击新建闭包却不一定被断开）。
        """
        if not self._guard():
            return
        self._connect_error_handler()

        # 先占位忙碌态并连接信号，再派发：
        # 反序则可能出现「任务已返回 finished，但槽还没连上」的竞态，
        # 导致按钮永久卡在忙碌文案且回调闭包泄漏。
        # my_id 为可变容器，派发前为 -1，派发后回填真实 job_id
        my_id: list[int] = [-1]

        def done(finished_id: int, result) -> None:
            # 只处理自己派发的任务，避免其他任务完成时误改本按钮状态
            if finished_id != my_id[0]:
                return
            # disconnect 与 connect 必须成对：漏掉会造成闭包泄漏，
            # 之后每个任务的回调都会滞留并重复改写本按钮
            self.backend.finished.disconnect(done)
            self._busy = False
            button.setEnabled(True)
            button.setText(idle_text)
            if result:
                on_success()
                InfoBar.success(tr("Done"), success_msg, parent=self)
            else:
                InfoBar.error(fail_title, fail_msg, parent=self, duration=0)

        self._busy = True
        button.setEnabled(False)
        button.setText(busy_text)
        self.backend.finished.connect(done)

        job_id: int = self.backend.dispatch(task_name, [])
        if job_id < 0:
            # 工作线程已停止：不会有 finished 信号，必须就地断开并复位 UI
            self.backend.finished.disconnect(done)
            self._busy = False
            button.setEnabled(True)
            button.setText(idle_text)
            InfoBar.error(
                fail_title, tr("Background worker is not running."),
                parent=self, duration=0,
            )
            return
        my_id[0] = job_id

    def _on_launch(self):
        self._dispatch_task(
            "launch_driver",
            self.btn_launch,
            tr("Launching..."), tr("Launch Browser"),
            lambda: self.btn_inject.setEnabled(True),
            tr("Browser launched"),
            tr("Launch Failed"), tr("Could not launch any browser"),
        )

    def _on_inject(self):
        self._dispatch_task(
            "launch_script",
            self.btn_inject,
            tr("Injecting..."), tr("Inject Script"),
            lambda: self.btn_mouse.setEnabled(True),
            tr("Script injected"),
            tr("Injection Failed"), tr("Browser is not running."),
        )

    def _on_mouse(self):
        if not self._guard():
            return
        self._connect_error_handler()
        if self.backend.dispatch("pretend_active", []) < 0:
            InfoBar.error(
                tr("Launch Failed"), tr("Background worker is not running."),
                parent=self, duration=0,
            )
            return
        InfoBar.info(tr("Active"), tr("Mouse simulation started"), parent=self)

    def _auto_save(self):
        ac = global_config.setdefault("auto_course", {})
        ac["restore_cookies"] = self.sw_keep.isChecked()
        ac["force_speed"] = self.sw_speed.isChecked()
        ac["speed"] = self._speed_spin.value()
        save_config()

    def _on_force_speed_toggled(self, enabled: bool):
        self._speed_spin.setEnabled(enabled)

    def _append_log(self, msg: str):
        sb = self._log_view.verticalScrollBar()
        at_bottom = sb.value() >= sb.maximum() - 1
        self._log_view.appendPlainText(msg)
        if at_bottom:
            sb.setValue(sb.maximum())
    
    def retranslate(self):
        self.title.setText(tr("Script"))
        self.btn_launch.setText(tr("Launch Browser"))
        self.btn_inject.setText(tr("Inject Script"))
        self.btn_mouse.setText(tr("Start Mouse"))
        self._lbl_log.setText(tr("Logcat"))
        self._btn_clear.setText(tr("Clear"))

        self.group.titleLabel.setText(tr("Behavior"))

        self.sw_keep.titleLabel.setText(tr("Keep Login"))
        self.sw_keep.contentLabel.setText(tr("Restore cookies on startup"))

        self.sw_speed.titleLabel.setText(tr("Force Speed"))
        self.sw_speed.contentLabel.setText(tr("Override playback rate"))

        self._speed_card.titleLabel.setText(tr("Speed"))