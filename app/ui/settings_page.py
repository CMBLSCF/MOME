from __future__ import annotations

from PySide6.QtCore import QThreadPool, QTime, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from app.analyzers.compatible_provider import OpenAICompatibleClient
from app.analyzers.providers import PROVIDER_PRESETS, get_provider_preset
from app.core.config import AppConfig, ConfigStore
from app.core.credentials import PROVIDER_ENV_VARS, get_api_key, set_api_key
from app.core.prompt_store import PromptStore
from app.ui.workers import FunctionWorker


class SettingsPage(QWidget):
    settings_saved = Signal()

    def __init__(self, config_store: ConfigStore, parent=None) -> None:
        super().__init__(parent)
        self.config_store = config_store
        self._loading = False
        self._workers: set[FunctionWorker] = set()
        self.thread_pool = QThreadPool.globalInstance()

        self.interval = QSpinBox()
        self.interval.setRange(1, 120)
        self.interval.setSuffix(" 分钟")
        self.idle = QSpinBox()
        self.idle.setRange(1, 240)
        self.idle.setSuffix(" 分钟")
        self.stable = QSpinBox()
        self.stable.setRange(0, 300)
        self.stable.setSuffix(" 秒")
        self.retention = QSpinBox()
        self.retention.setRange(0, 365)
        self.retention.setSuffix(" 天")
        self.save_screenshots = QCheckBox("保留原始截图")
        self.notifications = QCheckBox("显示系统托盘通知")
        self.start_minimized = QCheckBox("启动时最小化到托盘")

        self.schedule_enabled = QCheckBox("仅在指定时间自动记录")
        self.schedule_enabled.toggled.connect(self.refresh_schedule_controls)
        self.schedule_start = QTimeEdit()
        self.schedule_start.setDisplayFormat("HH:mm")
        self.schedule_start.setTime(QTime(9, 0))
        self.schedule_end = QTimeEdit()
        self.schedule_end.setDisplayFormat("HH:mm")
        self.schedule_end.setTime(QTime(18, 0))

        weekday_row = QHBoxLayout()
        self.weekday_checks: list[QCheckBox] = []
        for label in ("周一", "周二", "周三", "周四", "周五", "周六", "周日"):
            checkbox = QCheckBox(label)
            self.weekday_checks.append(checkbox)
            weekday_row.addWidget(checkbox)
        weekday_row.addStretch()
        self.weekday_widget = QWidget()
        self.weekday_widget.setLayout(weekday_row)

        time_row = QHBoxLayout()
        time_row.setContentsMargins(0, 0, 0, 0)
        time_row.addWidget(QLabel("开始"))
        time_row.addWidget(self.schedule_start)
        time_row.addSpacing(12)
        time_row.addWidget(QLabel("结束"))
        time_row.addWidget(self.schedule_end)
        time_row.addStretch()
        self.schedule_time_widget = QWidget()
        self.schedule_time_widget.setLayout(time_row)

        self.schedule_note = QLabel(
            "结束时间早于开始时间时按跨夜班次处理；开始和结束相同表示所选日期全天。"
            "“立即记录”不受时间限制。"
        )
        self.schedule_note.setWordWrap(True)
        self.schedule_note.setStyleSheet("color: #526175;")

        collection_box = QGroupBox("采集")
        collection_form = QFormLayout(collection_box)
        collection_form.addRow("采集间隔", self.interval)
        collection_form.addRow(self.schedule_enabled)
        collection_form.addRow("记录日期", self.weekday_widget)
        collection_form.addRow("记录时段", self.schedule_time_widget)
        collection_form.addRow(self.schedule_note)
        collection_form.addRow("空闲暂停阈值", self.idle)
        idle_note = QLabel(
            "达到阈值后将停止自动采集，并把最后一次键盘或鼠标操作之后产生的自动记录从工作时间中移除；“立即记录”不受限制。"
        )
        idle_note.setWordWrap(True)
        idle_note.setStyleSheet("color: #526175;")
        collection_form.addRow(idle_note)
        collection_form.addRow("窗口稳定时间", self.stable)
        collection_form.addRow("截图保留时间", self.retention)
        collection_form.addRow(self.save_screenshots)
        collection_form.addRow(self.notifications)
        collection_form.addRow(self.start_minimized)

        self.provider = QComboBox()
        for preset in PROVIDER_PRESETS.values():
            self.provider.addItem(preset.label, preset.key)
        self.provider.currentIndexChanged.connect(self.on_provider_changed)

        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setInsertPolicy(QComboBox.NoInsert)
        self.model.setToolTip("模型列表只是推荐值，也可以直接输入厂商提供的任意模型 ID。")

        self.base_url = QLineEdit()
        self.base_url.setPlaceholderText("例如 https://example.com/v1")
        self.base_url.setToolTip("可修改为国际站、企业网关、本地 Ollama/vLLM/LM Studio 等兼容端点。")

        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.Password)
        self.api_key.setPlaceholderText("留空表示不修改已保存的密钥")

        self.test_connection_btn = QPushButton("测试连接与图片")
        self.test_connection_btn.clicked.connect(self.test_connection)
        clear_key_btn = QPushButton("清除密钥")
        clear_key_btn.clicked.connect(self.clear_current_api_key)
        key_row = QHBoxLayout()
        key_row.addWidget(self.api_key, 1)
        key_row.addWidget(self.test_connection_btn)
        key_row.addWidget(clear_key_btn)
        key_widget = QWidget()
        key_widget.setLayout(key_row)

        self.timeout = QSpinBox()
        self.timeout.setRange(10, 600)
        self.timeout.setSuffix(" 秒")

        self.supports_vision = QCheckBox("当前模型和端点支持图片输入")
        self.supports_vision.toggled.connect(self.refresh_cloud_upload_state)
        self.cloud_upload = QCheckBox("允许将截图发送到所配置的云端模型")

        self.provider_note = QLabel()
        self.provider_note.setWordWrap(True)
        self.provider_note.setStyleSheet("color: #526175;")
        self.key_hint = QLabel()
        self.key_hint.setWordWrap(True)
        self.key_hint.setStyleSheet("color: #526175;")
        self.active_config_label = QLabel()
        self.active_config_label.setWordWrap(True)
        self.active_config_label.setStyleSheet("color: #0f766e; font-weight: 600;")

        warning = QLabel(
            "使用云端模型时，应用名称、进程名称和窗口标题会发送给模型，用于识别项目、"
            "项目类型和工作内容。只有模型支持图片且明确勾选截图上传授权后，截图才会离开本机。"
        )
        warning.setWordWrap(True)

        self.open_prompts_btn = QPushButton("打开提示词与输出格式文件")
        self.open_prompts_btn.setToolTip(
            "打开用户数据目录中的 prompts.json。保存后，下一次分析或生成报告立即生效。"
        )
        self.open_prompts_btn.clicked.connect(self.open_prompt_file)

        llm_box = QGroupBox("模型")
        llm_form = QFormLayout(llm_box)
        llm_form.addRow("模型厂商", self.provider)
        llm_form.addRow("模型名称", self.model)
        llm_form.addRow("Base URL", self.base_url)
        llm_form.addRow("API 密钥", key_widget)
        llm_form.addRow("请求超时", self.timeout)
        llm_form.addRow(self.supports_vision)
        llm_form.addRow(self.cloud_upload)
        llm_form.addRow("当前生效配置", self.active_config_label)
        llm_form.addRow(self.provider_note)
        llm_form.addRow(self.key_hint)
        llm_form.addRow("提示词配置", self.open_prompts_btn)
        llm_form.addRow(warning)

        self.excluded_processes = QPlainTextEdit()
        self.excluded_processes.setPlaceholderText("每行一个进程，例如：bitwarden.exe")
        self.excluded_keywords = QPlainTextEdit()
        self.excluded_keywords.setPlaceholderText("每行一个窗口标题关键词，例如：密码")
        self.project_rules = QPlainTextEdit()
        self.project_rules.setPlaceholderText("每行一条：关键词=项目名称\n例如：PEARL-main=开放词汇语义分割研究")

        privacy_box = QGroupBox("隐私黑名单与项目规则")
        privacy_form = QFormLayout(privacy_box)
        privacy_form.addRow("排除进程", self.excluded_processes)
        privacy_form.addRow("排除标题关键词", self.excluded_keywords)
        privacy_form.addRow("项目归类规则", self.project_rules)

        save_btn = QPushButton("保存设置")
        save_btn.clicked.connect(self.save)
        reload_btn = QPushButton("重新载入")
        reload_btn.clicked.connect(self.load)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(reload_btn)
        buttons.addWidget(save_btn)

        layout = QVBoxLayout(self)
        layout.addWidget(collection_box)
        layout.addWidget(llm_box)
        layout.addWidget(privacy_box)
        layout.addLayout(buttons)
        layout.addStretch()
        self.load()

    def refresh_schedule_controls(self) -> None:
        enabled = self.schedule_enabled.isChecked()
        self.weekday_widget.setEnabled(enabled)
        self.schedule_time_widget.setEnabled(enabled)
        self.schedule_note.setEnabled(enabled)

    def current_provider(self) -> str:
        return str(self.provider.currentData() or "local")

    def on_provider_changed(self) -> None:
        provider = self.current_provider()
        preset = get_provider_preset(provider)
        current_model = self.model.currentText().strip()
        self.model.blockSignals(True)
        self.model.clear()
        self.model.addItems(list(preset.models))
        self.model.blockSignals(False)

        if not self._loading:
            self.base_url.setText(preset.base_url)
            self.supports_vision.setChecked(preset.supports_vision)
            if preset.models:
                self.model.setCurrentText(preset.models[0])
            elif current_model:
                self.model.setCurrentText(current_model)

        is_remote = provider != "local"
        self.model.setEnabled(is_remote)
        self.base_url.setEnabled(is_remote)
        self.api_key.setEnabled(is_remote)
        self.test_connection_btn.setEnabled(is_remote)
        self.timeout.setEnabled(is_remote)
        self.supports_vision.setEnabled(is_remote)
        self.provider_note.setText(preset.note)
        self.refresh_key_hint()
        self.refresh_cloud_upload_state()

    def refresh_cloud_upload_state(self) -> None:
        enabled = self.current_provider() != "local" and self.supports_vision.isChecked()
        self.cloud_upload.setEnabled(enabled)
        if not enabled:
            self.cloud_upload.setChecked(False)

    def refresh_key_hint(self) -> None:
        provider = self.current_provider()
        if provider == "local":
            self.key_hint.setText("本地规则不需要 API 密钥。")
            self.api_key.setPlaceholderText("本地规则不需要密钥")
            return
        env_names = PROVIDER_ENV_VARS.get(provider, ())
        env_text = " / ".join(env_names) if env_names else "对应环境变量"
        if get_api_key(provider):
            self.api_key.setPlaceholderText("系统凭据库或环境变量中已有密钥；留空表示不修改")
            self.key_hint.setText(f"已检测到可用密钥。也可以通过 {env_text} 提供。")
        else:
            self.api_key.setPlaceholderText("输入后保存到系统凭据库")
            self.key_hint.setText(f"尚未检测到密钥。也可以通过 {env_text} 提供。")

    def test_connection(self) -> None:
        provider = self.current_provider()
        if provider == "local":
            QMessageBox.information(self, "本地模式", "本地规则不需要测试云端连接。")
            return
        api_key = self.api_key.text().strip() or get_api_key(provider)
        model = self.model.currentText().strip()
        base_url = self.base_url.text().strip()
        if not api_key:
            QMessageBox.warning(self, "缺少密钥", "请先输入 API 密钥，或设置对应环境变量。")
            return
        if not model or not base_url:
            QMessageBox.warning(self, "配置不完整", "模型名称和 Base URL 不能为空。")
            return

        self.test_connection_btn.setEnabled(False)
        self.test_connection_btn.setText("测试中…")

        test_vision = self.supports_vision.isChecked()

        def run_test() -> str:
            client = OpenAICompatibleClient(
                api_key=api_key,
                model=model,
                base_url=base_url,
                provider_name=get_provider_preset(provider).label,
                timeout_seconds=min(self.timeout.value(), 60),
            )
            text_result = client.test_connection()
            if test_vision:
                vision_result = client.test_vision()
                return f"文本请求：{text_result}\n图片请求：{vision_result}"
            return f"文本请求：{text_result}\n图片请求：未测试（未勾选图片支持）"

        worker = FunctionWorker(run_test)
        worker.signals.result.connect(self.on_test_connection_success)
        worker.signals.error.connect(self.on_test_connection_error)
        worker.signals.finished.connect(lambda w=worker: self._finish_worker(w))
        self._workers.add(worker)
        self.thread_pool.start(worker)

    def on_test_connection_success(self, result: object) -> None:
        answer = QMessageBox.question(
            self,
            "连接测试成功",
            f"{str(result)[:600]}\n\n测试只验证当前界面中的参数。是否立即保存并启用这些设置？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if answer == QMessageBox.Yes:
            self.save()

    def on_test_connection_error(self, traceback_text: str) -> None:
        lines = [line.strip() for line in traceback_text.splitlines() if line.strip()]
        detail = lines[-1] if lines else "未知错误"
        QMessageBox.critical(self, "连接失败", detail[:1000])

    def _finish_worker(self, worker: FunctionWorker) -> None:
        self._workers.discard(worker)
        self.test_connection_btn.setText("测试连接与图片")
        self.test_connection_btn.setEnabled(self.current_provider() != "local")

    def clear_current_api_key(self) -> None:
        provider = self.current_provider()
        if provider == "local":
            return
        answer = QMessageBox.question(
            self,
            "清除 API 密钥",
            "确定清除当前模型厂商保存在系统凭据库中的 API 密钥吗？\n环境变量中的密钥不会被修改。",
        )
        if answer != QMessageBox.Yes:
            return
        try:
            set_api_key(provider, "")
            self.api_key.clear()
            self.refresh_key_hint()
            QMessageBox.information(self, "已清除", "系统凭据库中的当前厂商密钥已清除。")
        except Exception as exc:
            QMessageBox.critical(self, "清除失败", str(exc))

    def open_prompt_file(self) -> None:
        try:
            path = PromptStore().ensure_file()
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
                raise RuntimeError(f"系统无法打开文件：{path}")
        except Exception as exc:
            QMessageBox.critical(self, "打开失败", str(exc))

    def load(self) -> None:
        config = self.config_store.load()
        self._loading = True
        try:
            self.interval.setValue(config.capture_interval_minutes)
            self.idle.setValue(config.idle_threshold_minutes)
            self.stable.setValue(config.min_window_stable_seconds)
            self.retention.setValue(config.screenshot_retention_days)
            self.save_screenshots.setChecked(config.save_screenshots)
            self.notifications.setChecked(config.show_notifications)
            self.start_minimized.setChecked(config.start_minimized)
            self.schedule_enabled.setChecked(config.schedule_enabled)
            self.schedule_start.setTime(QTime.fromString(config.schedule_start_time, "HH:mm"))
            self.schedule_end.setTime(QTime.fromString(config.schedule_end_time, "HH:mm"))
            selected_weekdays = set(config.schedule_weekdays)
            for day, checkbox in enumerate(self.weekday_checks):
                checkbox.setChecked(day in selected_weekdays)

            index = self.provider.findData(config.llm_provider)
            self.provider.setCurrentIndex(max(index, 0))
            self.on_provider_changed()
            self.model.setCurrentText(config.llm_model)
            self.base_url.setText(config.llm_base_url)
            self.timeout.setValue(config.llm_timeout_seconds)
            self.supports_vision.setChecked(config.llm_supports_vision)
            self.cloud_upload.setChecked(config.cloud_image_upload_enabled)
            self.api_key.clear()

            self.excluded_processes.setPlainText("\n".join(config.excluded_processes))
            self.excluded_keywords.setPlainText("\n".join(config.excluded_window_keywords))
            self.project_rules.setPlainText(
                "\n".join(
                    f"{rule.get('contains', '')}={rule.get('project', '')}"
                    for rule in config.project_rules
                    if rule.get("contains") and rule.get("project")
                )
            )
        finally:
            self._loading = False
        self.refresh_schedule_controls()
        self.on_provider_changed_after_load(config)

    def on_provider_changed_after_load(self, config: AppConfig) -> None:
        preset = get_provider_preset(config.llm_provider)
        self.provider_note.setText(preset.note)
        self.refresh_key_hint()
        self.refresh_cloud_upload_state()
        self.cloud_upload.setChecked(
            config.cloud_image_upload_enabled
            and config.llm_provider != "local"
            and config.llm_supports_vision
        )
        if config.llm_provider == "local":
            self.active_config_label.setText("本地规则；工作事件和报告均不调用云端模型。")
        elif config.cloud_image_upload_enabled and config.llm_supports_vision:
            self.active_config_label.setText(
                f"{preset.label} / {config.llm_model}；窗口元数据、截图分析和文本总结均使用云端模型。"
            )
        else:
            self.active_config_label.setText(
                f"{preset.label} / {config.llm_model}；窗口元数据分析和文本总结使用云端，截图不上传。"
            )

    def save(self) -> None:
        rules: list[dict[str, str]] = []
        for line in self.project_rules.toPlainText().splitlines():
            if "=" not in line:
                continue
            keyword, project = line.split("=", 1)
            if keyword.strip() and project.strip():
                rules.append({"contains": keyword.strip(), "project": project.strip()})

        provider = self.current_provider()
        current = self.config_store.load()
        schedule_weekdays = [
            day for day, checkbox in enumerate(self.weekday_checks) if checkbox.isChecked()
        ]
        config = AppConfig(
            capture_interval_minutes=self.interval.value(),
            idle_threshold_minutes=self.idle.value(),
            min_window_stable_seconds=self.stable.value(),
            save_screenshots=self.save_screenshots.isChecked(),
            screenshot_retention_days=self.retention.value(),
            schedule_enabled=self.schedule_enabled.isChecked(),
            schedule_start_time=self.schedule_start.time().toString("HH:mm"),
            schedule_end_time=self.schedule_end.time().toString("HH:mm"),
            schedule_weekdays=schedule_weekdays,
            llm_provider=provider,
            llm_model=self.model.currentText().strip(),
            llm_base_url=self.base_url.text().strip(),
            llm_supports_vision=self.supports_vision.isChecked(),
            llm_timeout_seconds=self.timeout.value(),
            cloud_image_upload_enabled=self.cloud_upload.isChecked(),
            auto_merge_minutes=current.auto_merge_minutes,
            image_hash_threshold=current.image_hash_threshold,
            excluded_processes=[x.strip() for x in self.excluded_processes.toPlainText().splitlines() if x.strip()],
            excluded_window_keywords=[x.strip() for x in self.excluded_keywords.toPlainText().splitlines() if x.strip()],
            project_rules=rules,
            start_minimized=self.start_minimized.isChecked(),
            show_notifications=self.notifications.isChecked(),
        )
        try:
            if config.schedule_enabled and not config.schedule_weekdays:
                raise ValueError("启用定时记录后，请至少选择一个记录日期。")
            if provider != "local" and not config.llm_model:
                raise ValueError("请选择或输入模型名称。")
            if provider != "local" and not config.llm_base_url:
                raise ValueError("Base URL 不能为空。")
            self.config_store.save(config)
            if provider != "local" and self.api_key.text().strip():
                set_api_key(provider, self.api_key.text())
                self.api_key.clear()
            QMessageBox.information(self, "保存成功", "设置已保存并立即生效。")
            self.settings_saved.emit()
            self.load()
        except Exception as exc:
            QMessageBox.critical(self, "保存失败", str(exc))
