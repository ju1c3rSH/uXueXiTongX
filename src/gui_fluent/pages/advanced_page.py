from pathlib import Path
import shutil

from PyQt5.QtCore import Qt, QLocale
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QLabel, QPushButton
from PyQt5.QtGui import QFont
from qfluentwidgets import ScrollArea, ComboBox, LineEdit, SpinBox, SettingCard
from qfluentwidgets import SettingCardGroup, SwitchSettingCard, InfoBar, MessageBox
from qfluentwidgets import FluentIcon as FIF

from app import TaskManager
from app.config import ConfigProvider
from app.utils import global_config, save_config, init_config, static_path, writable_path
from ..i18n import tr


#: 深度思考开关已迁至 API 页；本页用静态文案避免跨页状态不一致
_THINKING_NOTE = (
    "Note: When Thinking is enabled (set on the API page), "
    "temperature and max_tokens are IGNORED by the model."
)


class AdvancedPage(ScrollArea):
    #: (配置值, i18n key)
    SEARCH_MODE_ITEMS: list[tuple[str, str]] = [
        ("off", "Search Off"),
        ("engine", "Search Engine"),
        ("ai_native", "AI Native Search"),
        ("both", "Both Search Modes"),
    ]

    SEARCH_DIALECT_ITEMS: list[tuple[str, str]] = [
        ("auto", "Auto Detect"),
        ("deepseek", "DeepSeek"),
        ("openai", "OpenAI"),
        ("anthropic", "Anthropic"),
        ("kimi", "Kimi"),
        ("bailian", "Bailian"),
    ]

    SEARCH_MODE_HINTS: dict[str, str] = {
        "off": "Hint: Search is disabled.",
        "engine": "Hint: Search engine results are cleaned and compressed to save tokens.",
        "ai_native": "Hint: The model searches on the server side. Search calls may be billed "
                     "by the provider; set API Timeout to at least 90 seconds.",
        "both": "Hint: Both channels are used - engine results enter the prompt and the model "
                "also searches server-side.",
    }

    def __init__(self, backend: TaskManager, parent=None):
        super().__init__(parent)
        self.backend = backend
        self._setup_ui()

    def _setup_ui(self):
        # 每次重建都重置，避免 reset 后残留已销毁控件的引用导致重译打到孤儿控件上
        self._spin_labels: list = []  # (QLabel, i18n key) 用于语言切换时重译
        self._spin_labels_by_widget: dict = {}
        self._combo_widgets: list = []  # (ComboBox, items) 用于语言切换时重填
        view = QWidget()
        layout = QVBoxLayout(view)
        layout.setContentsMargins(36, 24, 36, 24)
        layout.setSpacing(14)

        self.title = QLabel(tr("Advanced"))
        self.title.setStyleSheet("font-size: 26px; font-weight: bold;")
        layout.addWidget(self.title)

        self.desc = QLabel(tr("Fine-tune quiz, behavior and network parameters. Auto-saved."))
        self.desc.setStyleSheet("color: #888; font-size: 13px;")
        layout.addWidget(self.desc)

        self.lbl_quiz = QLabel(tr("Quiz"))
        self.lbl_quiz.setStyleSheet("font-size: 16px; font-weight: bold; margin-top: 12px;")
        layout.addWidget(self.lbl_quiz)

        q_cfg = global_config.get("quiz", {})
        self._batch = self._spin_row(layout, tr("Batch Size"), q_cfg.get("batch_size", 10), 1, 50)
        self._retry = self._spin_row(layout, tr("Retry Count"), q_cfg.get("retry_count", 3), 0, 10)
        self._timeout = self._spin_row(layout, tr("API Timeout (s)"), q_cfg.get("api_timeout", 40), 10, 300)

        self.behavior_group = SettingCardGroup(tr("Behavior"), view)
        layout.addWidget(self.behavior_group)

        ac = global_config.get("auto_course", {})
        self.sw_continue = SwitchSettingCard(
            FIF.UPDATE, tr("Continue After Completion"),
            tr("When all chapters are done, keep cycling from chapter 1. Toggle requires script re-injection.")
        )
        self.sw_continue.setChecked(ac.get("continue_after_completion", False))
        self.sw_continue.checkedChanged.connect(self._auto_save)
        self.behavior_group.addSettingCard(self.sw_continue)

        self._poll_card = SettingCard(FIF.SPEED_HIGH, tr("Poll Interval (ms)"))
        self._poll = SpinBox()
        self._poll.setRange(50, 1000)
        self._poll.setValue(ac.get("poll_interval_ms", 100))
        self._poll.setFont(QFont("Microsoft YaHei", 9))
        self._poll.setLocale(QLocale.c())
        self._poll.wheelEvent = lambda event: None
        self._poll_card.hBoxLayout.addWidget(self._poll, 0, Qt.AlignRight)
        self.behavior_group.addSettingCard(self._poll_card)

        self._retry_card = SettingCard(FIF.SPEED_HIGH, tr("Max Retries"))
        self._retry_max = SpinBox()
        self._retry_max.setRange(5, 200)
        self._retry_max.setValue(ac.get("poll_max_retry", 50))
        self._retry_max.setFont(QFont("Microsoft YaHei", 9))
        self._retry_max.setLocale(QLocale.c())
        self._retry_max.wheelEvent = lambda event: None
        self._retry_card.hBoxLayout.addWidget(self._retry_max, 0, Qt.AlignRight)
        self.behavior_group.addSettingCard(self._retry_card)

        self.lbl_ai = QLabel(tr("AI"))
        self.lbl_ai.setStyleSheet("font-size: 16px; font-weight: bold; margin-top: 12px;")
        layout.addWidget(self.lbl_ai)

        oa = global_config.get("openai", {})
        self._temp = self._spin_row(layout, tr("Temperature (x100)"), int(float(oa.get("temperature", 0.7)) * 100), 0, 200)
        self._max_tok = self._spin_row(layout, tr("Max Tokens"), oa.get("max_tokens", 4096), 256, 65536)

        self._thinking_note = QLabel(tr(_THINKING_NOTE))
        self._thinking_note.setStyleSheet("color: #999; font-size: 11px; margin-bottom: 8px;")
        layout.addWidget(self._thinking_note)

        self.lbl_search = QLabel(tr("Search Context"))
        self.lbl_search.setStyleSheet("font-size: 16px; font-weight: bold; margin-top: 12px;")
        layout.addWidget(self.lbl_search)

        self._search_desc = QLabel(
            tr("Web search results are cleaned and compressed to save tokens.")
        )
        self._search_desc.setStyleSheet("color: #888; font-size: 12px;")
        layout.addWidget(self._search_desc)

        sc = ConfigProvider.get_search()

        self.lbl_search_mode = QLabel(tr("Search Mode"))
        self.lbl_search_mode.setStyleSheet("font-size: 14px;")
        layout.addWidget(self.lbl_search_mode)
        self._search_mode = ComboBox()
        self._fill_combo(self._search_mode, self.SEARCH_MODE_ITEMS, sc.mode.value)
        self._combo_widgets.append((self._search_mode, self.SEARCH_MODE_ITEMS))
        layout.addWidget(self._search_mode)

        self._search_mode_hint = QLabel("")
        self._search_mode_hint.setStyleSheet("color: #888; font-size: 12px;")
        layout.addWidget(self._search_mode_hint)

        self.lbl_search_dialect = QLabel(tr("Search Dialect"))
        self.lbl_search_dialect.setStyleSheet("font-size: 14px;")
        layout.addWidget(self.lbl_search_dialect)
        self._search_dialect = ComboBox()
        self._fill_combo(self._search_dialect, self.SEARCH_DIALECT_ITEMS, sc.dialect.value)
        self._combo_widgets.append((self._search_dialect, self.SEARCH_DIALECT_ITEMS))
        layout.addWidget(self._search_dialect)

        self._search_uses = self._spin_row(
            layout, tr("Max Searches"), sc.max_uses, 1, 20,
        )
        self._search_body = self._spin_row(
            layout, tr("Body Limit (chars)"), sc.body_max_chars, 50, 2000,
        )
        self._search_total = self._spin_row(
            layout, tr("Context Limit (chars)"), sc.context_max_chars, 200, 20000,
        )
        self._search_items = self._spin_row(
            layout, tr("Max Items"), sc.max_items, 1, 50,
        )
        self._search_thresh = self._spin_row(
            layout, tr("Dedup Threshold (x100)"),
            int(float(sc.dedup_threshold) * 100), 50, 100,
        )

        self.lbl_network = QLabel(tr("Network"))
        self.lbl_network.setStyleSheet("font-size: 16px; font-weight: bold; margin-top: 12px;")
        layout.addWidget(self.lbl_network)

        nw = global_config.get("network", {})
        proxy_val = nw.get("proxy", "")
        self.lbl_proxy = QLabel(tr("HTTP Proxy"))
        self.lbl_proxy.setStyleSheet("font-size: 14px;")
        layout.addWidget(self.lbl_proxy)
        self._proxy = LineEdit()
        self._proxy.setText(proxy_val)
        self._proxy.setFont(QFont("Microsoft YaHei", 9))
        layout.addWidget(self._proxy)

        domains_val = nw.get("fallback_domains", [])
        self.lbl_domains = QLabel(tr("Fallback Domains (comma-separated)"))
        self.lbl_domains.setStyleSheet("font-size: 14px;")
        layout.addWidget(self.lbl_domains)
        self._domains = LineEdit()
        self._domains.setText(", ".join(domains_val))
        self._domains.setFont(QFont("Microsoft YaHei", 9))
        layout.addWidget(self._domains)

        for w in [self._batch, self._retry, self._timeout, self._poll, self._retry_max]:
            w.valueChanged.connect(self._auto_save)
        self._temp.valueChanged.connect(self._auto_save)
        self._max_tok.valueChanged.connect(self._auto_save)
        for w in (self._search_body, self._search_total,
                  self._search_items, self._search_thresh, self._search_uses):
            w.valueChanged.connect(self._auto_save)
        self._search_mode.currentIndexChanged.connect(self._sync_search_controls)
        self._search_mode.currentIndexChanged.connect(self._auto_save)
        self._search_dialect.currentIndexChanged.connect(self._auto_save)
        # 文本框用 editingFinished（失焦/回车）触发，避免只改这两项就关程序时丢失修改
        self._proxy.editingFinished.connect(self._auto_save)
        self._domains.editingFinished.connect(self._auto_save)

        layout.addSpacing(20)
        self.reset_btn = QPushButton(tr("Reset to Defaults"))
        self.reset_btn.setStyleSheet("""
            QPushButton {
                background-color: #d32f2f; color: white; border-radius: 8px;
                padding: 14px; font-size: 16px; font-weight: bold;
            }
            QPushButton:hover { background-color: #b71c1c; }
        """)
        self.reset_btn.clicked.connect(self._on_reset)
        layout.addWidget(self.reset_btn)

        layout.addStretch()
        self.setWidget(view)
        self.setWidgetResizable(True)
        self._sync_search_controls()

    def _spin_row(self, layout, label, value, lo, hi):
        lbl = QLabel(label)
        lbl.setStyleSheet("font-size: 14px;")
        layout.addWidget(lbl)
        self._spin_labels.append((lbl, label))
        sp = SpinBox()
        sp.setRange(lo, hi)
        sp.setValue(int(float(value)))
        sp.setFont(QFont("Microsoft YaHei", 9))
        sp.setLocale(QLocale.c())
        sp.wheelEvent = lambda event: None
        layout.addWidget(sp)
        self._spin_labels_by_widget[sp] = lbl
        return sp

    def _fill_combo(self, combo: ComboBox, items: list[tuple[str, str]], current: str) -> None:
        combo.blockSignals(True)
        combo.clear()
        for value, key in items:
            combo.addItem(tr(key), userData=value)
        index = combo.findData(current)
        combo.setCurrentIndex(index if index >= 0 else 0)
        combo.blockSignals(False)

    def _enable_spin(self, spin: SpinBox, enabled: bool) -> None:
        spin.setEnabled(enabled)
        label = self._spin_labels_by_widget.get(spin)
        if label is not None:
            label.setEnabled(enabled)

    def _sync_search_controls(self) -> None:
        mode = str(self._search_mode.currentData())
        native = mode in ("ai_native", "both")
        engine = mode in ("engine", "both")

        self.lbl_search_dialect.setEnabled(native)
        self._search_dialect.setEnabled(native)
        self._enable_spin(self._search_uses, native)
        for spin in (self._search_body, self._search_total,
                     self._search_items, self._search_thresh):
            self._enable_spin(spin, engine)
        self._search_mode_hint.setText(tr(self.SEARCH_MODE_HINTS.get(mode, "")))

    def _auto_save(self):
        q = global_config.setdefault("quiz", {})
        q["batch_size"] = self._batch.value()
        q["retry_count"] = self._retry.value()
        q["api_timeout"] = self._timeout.value()

        ac = global_config.setdefault("auto_course", {})
        ac["poll_interval_ms"] = self._poll.value()
        ac["poll_max_retry"] = self._retry_max.value()
        ac["continue_after_completion"] = self.sw_continue.isChecked()
        search = global_config.setdefault("search", {})
        mode = str(self._search_mode.currentData())
        search["mode"] = mode
        search["dialect"] = str(self._search_dialect.currentData())
        search["max_uses"] = self._search_uses.value()
        # 搜索上下文清洗参数：控制进提示词的资料体量与去重严格程度
        search["body_max_chars"] = self._search_body.value()
        search["context_max_chars"] = self._search_total.value()
        search["max_items"] = self._search_items.value()
        search["dedup_threshold"] = self._search_thresh.value() / 100.0
        # 兼容镜像：旧版本只认 auto_course.enable_search
        ac["enable_search"] = mode != "off"

        oa = global_config.setdefault("openai", {})
        oa["temperature"] = self._temp.value() / 100.0
        oa["max_tokens"] = self._max_tok.value()
        # enable_thinking / thinking_effort 由 API 页负责，
        # 此处不写回，避免两页互相覆盖对方的设置

        nw = global_config.setdefault("network", {})
        nw["proxy"] = self._proxy.text()
        nw["fallback_domains"] = [d.strip() for d in self._domains.text().split(",") if d.strip()]

        save_config()

    def _on_reset(self):
        m = MessageBox(tr("Confirm"), tr("Reset all settings to defaults?"), self)
        m.yesButton.setText(tr("Reset"))
        m.cancelButton.setText(tr("Cancel"))
        if not m.exec():
            return

        src = static_path("src", "resources", "toml", "default_config.toml")
        dst = Path(writable_path("data", "config.toml"))
        shutil.copy2(str(src), str(dst))

        init_config()
        InfoBar.success(tr("Reset"), tr("Settings restored to defaults"), parent=self)
        # setParent(None) 只解除父子关系，旧控件仍存活并持有信号连接，必须彻底销毁
        old = self.viewport().findChild(QWidget)
        if old is not None:
            old.setParent(None)
            old.deleteLater()
        self._setup_ui()

    def retranslate(self):
        self.title.setText(tr("Advanced"))
        self.desc.setText(tr("Fine-tune quiz, behavior and network parameters. Auto-saved."))
        self.lbl_quiz.setText(tr("Quiz"))
        self.behavior_group.titleLabel.setText(tr("Behavior"))
        self.sw_continue.setTitle(tr("Continue After Completion"))
        self.sw_continue.setContent(tr("When all chapters are done, keep cycling from chapter 1. Toggle requires script re-injection."))
        self._poll_card.setTitle(tr("Poll Interval (ms)"))
        self._retry_card.setTitle(tr("Max Retries"))
        for lbl, key in getattr(self, "_spin_labels", []):
            lbl.setText(tr(key))
        self.lbl_ai.setText(tr("AI"))
        self.lbl_search.setText(tr("Search Context"))
        self._search_desc.setText(
            tr("Web search results are cleaned and compressed to save tokens.")
        )
        self.lbl_search_mode.setText(tr("Search Mode"))
        self.lbl_search_dialect.setText(tr("Search Dialect"))
        for combo, items in self._combo_widgets:
            self._fill_combo(combo, items, str(combo.currentData()))
        self._sync_search_controls()
        self.lbl_network.setText(tr("Network"))
        self.lbl_proxy.setText(tr("HTTP Proxy"))
        self.lbl_domains.setText(tr("Fallback Domains (comma-separated)"))
        self._thinking_note.setText(tr(_THINKING_NOTE))
        self.reset_btn.setText(tr("Reset to Defaults"))
