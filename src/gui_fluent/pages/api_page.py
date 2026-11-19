from PyQt5.QtCore import QLocale
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QLabel, QPushButton
from qfluentwidgets import ScrollArea, ComboBox, LineEdit, PasswordLineEdit, SpinBox
from qfluentwidgets import SwitchSettingCard
from qfluentwidgets import PrimaryPushButton, InfoBar
from qfluentwidgets import FluentIcon as FIF

from app import TaskManager
from app.utils import global_config, save_config
from ..i18n import tr


class ApiPage(ScrollArea):
    """API 配置页

    这里同时承载「连到哪个服务」与「怎么调模型」两类设置：
    接口协议、连接信息、推理档位、思考方式。

    推理相关的控件放在同一页，是因为它们的生效条件互相依赖
    （思考方式与预算只在 Anthropic 协议下有意义），
    放在一页才能即时联动、避免跨页状态不一致。
    """

    #: (配置值, i18n key)
    PROTOCOL_ITEMS: list[tuple[str, str]] = [
        ("openai_chat", "OpenAI Chat Completions"),
        ("openai_responses", "OpenAI Responses"),
        ("anthropic", "Anthropic Messages"),
    ]

    EFFORT_ITEMS: list[tuple[str, str]] = [
        ("off", "Off"),
        ("minimal", "Minimal"),
        ("low", "Low"),
        ("medium", "Medium"),
        ("high", "High"),
        ("xhigh", "Extra High"),
        ("max", "Maximum"),
    ]

    MODE_ITEMS: list[tuple[str, str]] = [
        ("off", "Off"),
        ("auto", "Adaptive"),
        ("budget", "Fixed Budget"),
    ]

    def __init__(self, backend: TaskManager, parent=None):
        super().__init__(parent)
        self.backend = backend
        self._setup_ui()


    def _setup_ui(self):
        oa = global_config.get("openai", {})

        view = QWidget()
        layout = QVBoxLayout(view)
        layout.setContentsMargins(36, 24, 36, 24)
        layout.setSpacing(16)

        self.title = QLabel(tr("API"))
        self.title.setStyleSheet("font-size: 26px; font-weight: bold;")
        layout.addWidget(self.title)

        self.lbl_protocol = QLabel(tr("API Protocol"))
        self.lbl_protocol.setStyleSheet("font-size: 14px;")
        layout.addWidget(self.lbl_protocol)
        self.protocol = ComboBox()
        self._fill_combo(self.protocol, self.PROTOCOL_ITEMS,
                         str(oa.get("api_protocol", "openai_chat")))
        self.protocol.currentIndexChanged.connect(self._sync_thinking_controls)
        layout.addWidget(self.protocol)

        self.lbl_key = QLabel(tr("API Key"))
        self.lbl_key.setStyleSheet("font-size: 14px;")
        layout.addWidget(self.lbl_key)
        self.api_key = PasswordLineEdit()
        self.api_key.setText(oa.get("api_key", ""))
        self.api_key.setPlaceholderText("sk-...")
        layout.addWidget(self.api_key)

        self.lbl_url = QLabel(tr("Base URL"))
        self.lbl_url.setStyleSheet("font-size: 14px;")
        layout.addWidget(self.lbl_url)
        self.base_url = LineEdit()
        self.base_url.setText(oa.get("base_url", "https://api.deepseek.com"))
        layout.addWidget(self.base_url)

        self.lbl_model = QLabel(tr("Model"))
        self.lbl_model.setStyleSheet("font-size: 14px;")
        layout.addWidget(self.lbl_model)
        self.model = LineEdit()
        self.model.setText(oa.get("model", "deepseek-v4-flash"))
        layout.addWidget(self.model)

        self.lbl_thinking = QLabel(tr("Thinking"))
        self.lbl_thinking.setStyleSheet("font-size: 16px; font-weight: bold; margin-top: 12px;")
        layout.addWidget(self.lbl_thinking)

        self.lbl_effort = QLabel(tr("Thinking Effort"))
        self.lbl_effort.setStyleSheet("font-size: 14px;")
        layout.addWidget(self.lbl_effort)
        self.effort = ComboBox()
        # 旧配置只有 enable_thinking 开关：据此推导初始档位
        default_effort = oa.get("thinking_effort")
        if not default_effort:
            default_effort = "high" if oa.get("enable_thinking", True) else "off"
        self._fill_combo(self.effort, self.EFFORT_ITEMS, str(default_effort))
        self.effort.currentIndexChanged.connect(self._sync_thinking_controls)
        layout.addWidget(self.effort)

        self.lbl_mode = QLabel(tr("Thinking Mode"))
        self.lbl_mode.setStyleSheet("font-size: 14px;")
        layout.addWidget(self.lbl_mode)
        self.mode = ComboBox()
        self._fill_combo(self.mode, self.MODE_ITEMS, str(oa.get("thinking_mode", "auto")))
        self.mode.currentIndexChanged.connect(self._sync_thinking_controls)
        layout.addWidget(self.mode)

        self.lbl_budget = QLabel(tr("Thinking Budget"))
        self.lbl_budget.setStyleSheet("font-size: 14px;")
        layout.addWidget(self.lbl_budget)
        self.budget = SpinBox()
        # 0 = 自动（按档位与 max_tokens 推导）；>0 = 手动指定，优先级高于档位
        self.budget.setRange(0, 131072)
        self.budget.setSingleStep(128)
        self.budget.setValue(int(oa.get("thinking_budget", 0)))
        self.budget.setSpecialValueText(tr("Auto"))
        self.budget.setFont(QFont("Microsoft YaHei", 9))
        self.budget.setLocale(QLocale.c())
        self.budget.wheelEvent = lambda event: None
        self.budget.valueChanged.connect(self._sync_thinking_controls)
        layout.addWidget(self.budget)

        self.hint = QLabel("")
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color: #999; font-size: 11px; margin-bottom: 8px;")
        layout.addWidget(self.hint)

        self.stream = SwitchSettingCard(
            FIF.PLAY, tr("Stream Output"),
            tr("Print the model's reasoning and answer to the console in real time")
        )
        self.stream.setChecked(oa.get("stream_output", True))
        layout.addWidget(self.stream)

        self.vision = SwitchSettingCard(
            FIF.VIEW, tr("Vision"),
            tr("Enable multi-modal image input")
        )
        self.vision.setChecked(oa.get("enable_vision", False))
        layout.addWidget(self.vision)

        self.test_btn = QPushButton(tr("Test Connection"))
        self.test_btn.setMinimumHeight(36)
        self.test_btn.clicked.connect(self._on_test)
        layout.addWidget(self.test_btn)

        self.btn = PrimaryPushButton(FIF.SAVE, tr("Save"))
        self.btn.setMinimumHeight(40)
        self.btn.clicked.connect(self._on_save)
        layout.addWidget(self.btn)

        layout.addStretch()
        self.setWidget(view)
        self.setWidgetResizable(True)
        self._sync_thinking_controls()

    def _fill_combo(self, combo: ComboBox, items: list[tuple[str, str]], current: str) -> None:
        """填充下拉框并选中当前值（值与显示文本分离，显示文本可随语言切换）"""
        combo.blockSignals(True)
        combo.clear()
        for value, key in items:
            combo.addItem(tr(key), userData=value)
        index = combo.findData(current)
        combo.setCurrentIndex(index if index >= 0 else 0)
        combo.blockSignals(False)


    def _sync_thinking_controls(self) -> None:
        """按当前协议与档位更新控件可用性与提示文案"""
        protocol = self.protocol.currentData()
        is_anthropic = protocol == "anthropic"
        mode = self.mode.currentData()
        effort = self.effort.currentData()
        budget = self.budget.value()

        # 思考方式只在 Anthropic 协议下有意义（OpenAI 只有 effort 与预算）
        self.mode.setEnabled(is_anthropic)
        self.lbl_mode.setEnabled(is_anthropic)

        self.budget.setEnabled(True)
        self.lbl_budget.setEnabled(True)

        max_tokens = int(global_config.get("openai", {}).get("max_tokens", 4096))

        if effort == "off":
            self.hint.setText(tr("Hint: Thinking is off, the model answers directly."))
        elif not is_anthropic:
            self.hint.setText(
                tr("Hint: OpenAI protocol passes a manual budget as thinking.budget_tokens.")
            )
        elif budget > 0:
            self.hint.setText(
                tr("Hint: A manual budget takes priority over the effort level.")
                + f"  ({budget} / max {max_tokens})"
            )
        else:
            self.hint.setText(
                tr("Hint: The budget is auto-derived from the effort level and Max Tokens.")
            )


    def _on_save(self):
        oa = global_config.setdefault("openai", {})
        effort = str(self.effort.currentData())
        oa["api_key"] = self.api_key.text()
        oa["base_url"] = self.base_url.text()
        oa["model"] = self.model.text()
        oa["enable_vision"] = self.vision.isChecked()
        oa["api_protocol"] = str(self.protocol.currentData())
        oa["thinking_effort"] = effort
        # 同步写回旧开关位，保证配置对老版本/手改用户依然自洽
        oa["enable_thinking"] = effort != "off"
        oa["thinking_mode"] = str(self.mode.currentData())
        oa["thinking_budget"] = self.budget.value()
        oa["stream_output"] = self.stream.isChecked()
        save_config()
        InfoBar.success(tr("Saved"), tr("API config saved"), parent=self)

    def _on_test(self):
        self.test_btn.setEnabled(False)
        self.test_btn.setText(tr("Testing..."))

        # 先连信号再派发，避免结果先返回导致按钮卡在 Testing... 且闭包泄漏
        my_id: list = [-1]

        def done(jid, r):
            # 只处理自己派发的任务，避免其他任务完成时误报
            if jid != my_id[0]:
                return
            try:
                self.backend.finished.disconnect(done)
            except TypeError:
                pass
            if r and isinstance(r, (list, tuple)) and len(r) == 2 and r[0] is True:
                InfoBar.success(tr("Connection OK"), str(r[1]), parent=self)
            else:
                msg = r[1] if isinstance(r, (list, tuple)) and len(r) == 2 else str(r)
                InfoBar.error(tr("Connection Failed"), msg, parent=self, duration=0)
            self.test_btn.setEnabled(True)
            self.test_btn.setText(tr("Test Connection"))

        self.backend.finished.connect(done)
        job_id = self.backend.dispatch("test_api_connection", [])
        if job_id < 0:
            # 工作线程已停：无 finished 信号，就地复位
            self.backend.finished.disconnect(done)
            self.test_btn.setEnabled(True)
            self.test_btn.setText(tr("Test Connection"))
            InfoBar.error(
                tr("Connection Failed"),
                tr("Background worker is not running."),
                parent=self, duration=0,
            )
            return
        my_id[0] = job_id


    def retranslate(self):
        self.title.setText(tr("API"))
        self.lbl_protocol.setText(tr("API Protocol"))
        self.lbl_key.setText(tr("API Key"))
        self.lbl_url.setText(tr("Base URL"))
        self.lbl_model.setText(tr("Model"))
        self.lbl_thinking.setText(tr("Thinking"))
        self.lbl_effort.setText(tr("Thinking Effort"))
        self.lbl_mode.setText(tr("Thinking Mode"))
        self.lbl_budget.setText(tr("Thinking Budget"))
        self.budget.setSpecialValueText(tr("Auto"))
        self.stream.setTitle(tr("Stream Output"))
        self.stream.setContent(tr("Print the model's reasoning and answer to the console in real time"))
        self.vision.setTitle(tr("Vision"))
        self.vision.setContent(tr("Enable multi-modal image input"))
        self.btn.setText(tr("Save"))
        self.test_btn.setText(tr("Test Connection"))

        # 下拉项文本也要跟着语言走：记录当前值 → 重填 → 还原
        selections = (
            (self.protocol, self.PROTOCOL_ITEMS),
            (self.effort, self.EFFORT_ITEMS),
            (self.mode, self.MODE_ITEMS),
        )
        for combo, items in selections:
            current = combo.currentData()
            self._fill_combo(combo, items, str(current))
        self._sync_thinking_controls()
