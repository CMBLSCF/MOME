# WorkLog Agent v0.2.1 源码讲解手册

本文基于 `WorkLog_Agent_v0.2.1_source.zip` 中的实际代码，目标是帮助后续自行修改采集逻辑、模型调用、数据库、界面和导出功能。

---

## 1. 先用一句话理解整个项目

WorkLog Agent 是一个由 Qt 定时器驱动的 Windows 桌面程序：

1. 获取当前活动窗口；
2. 做空闲、隐私和窗口稳定性判断；
3. 截取活动窗口并计算图片哈希；
4. 使用本地规则或多模态模型生成结构化工作事件；
5. 把事件保存到 SQLite；
6. 从数据库读取事件生成日报、周报或阶段总结。

整个项目最核心的数据对象不是截图，而是 `WorkEvent`。

```text
活动窗口 + 截图
      ↓
AnalysisResult
      ↓
WorkEvent
      ↓
SQLite
      ↓
时间线 / 工作总结
```

截图是输入证据，`WorkEvent` 才是后续编辑、统计和汇报的核心数据。

---

## 2. 项目分层

```text
main.py                         程序入口
│
└── app/ui/main_window.py       总控制器和主窗口
    │
    ├── UI 层                  页面、按钮、Qt 信号
    ├── Service 层             业务流程编排
    ├── Analyzer 层            本地规则和 LLM
    ├── Collector 层           Windows 窗口、空闲、截图
    ├── DB 层                  SQLite 持久化
    └── Core 层                配置、路径、密钥、日志
```

依赖方向大致为：

```text
UI → Service → Analyzer / Collector / Database
                ↓
              Models
```

理想情况下，底层模块不应该反向依赖 UI。当前项目基本符合这个方向。

---

## 3. 文件目录和职责

```text
worklog_agent_v0_2_1/
├── main.py
├── app/
│   ├── models.py
│   ├── privacy.py
│   ├── version.py
│   ├── core/
│   │   ├── config.py
│   │   ├── credentials.py
│   │   ├── logging_config.py
│   │   └── paths.py
│   ├── collectors/
│   │   ├── active_window.py
│   │   ├── idle.py
│   │   ├── screenshot.py
│   │   └── retention.py
│   ├── analyzers/
│   │   ├── base.py
│   │   ├── local.py
│   │   ├── providers.py
│   │   ├── factory.py
│   │   ├── compatible_provider.py
│   │   └── openai_provider.py
│   ├── db/
│   │   └── database.py
│   ├── services/
│   │   ├── capture_service.py
│   │   ├── event_service.py
│   │   ├── summary_service.py
│   │   └── export_service.py
│   └── ui/
│       ├── main_window.py
│       ├── timeline_page.py
│       ├── summary_page.py
│       ├── settings_page.py
│       ├── dialogs.py
│       └── workers.py
├── tests/
├── requirements.txt
├── run_windows.bat
└── build_windows.bat
```

### 一览表

| 文件 | 作用 | 常见修改场景 |
|---|---|---|
| `main.py` | 创建 Qt 应用并启动主窗口 | 启动参数、单实例、全局异常处理 |
| `models.py` | 定义跨模块传递的数据结构 | 增加事件字段 |
| `core/config.py` | 配置模型及配置文件读写 | 增加设置项 |
| `core/credentials.py` | API Key 的环境变量与 keyring 读取 | 增加厂商密钥 |
| `core/paths.py` | 数据库、截图、日志目录 | 改存储目录 |
| `collectors/*` | 获取窗口、空闲时间和截图 | 改采集方式 |
| `privacy.py` | 采集前的进程和标题黑名单 | 加隐私规则 |
| `analyzers/local.py` | 无模型时的本地规则 | 增加应用识别规则 |
| `analyzers/compatible_provider.py` | 统一调用 OpenAI 兼容接口 | 改提示词、解析、请求格式 |
| `analyzers/factory.py` | 根据配置选择本地或远程分析器 | 增加新分析器 |
| `db/database.py` | SQLite 表、迁移、增删改查 | 增字段、增表、增查询 |
| `services/capture_service.py` | 完整采集业务流程 | 调整采集、去重、回退、合并 |
| `services/summary_service.py` | 总结生成及失败回退 | 多阶段总结、模板化 |
| `ui/main_window.py` | 组装服务、定时器、线程池和托盘 | 全局交互 |
| `ui/settings_page.py` | 设置界面和模型连接测试 | 增加设置控件 |
| `ui/timeline_page.py` | 工作事件列表和编辑 | 增加列、筛选、批量操作 |
| `ui/summary_page.py` | 选择日期并展示总结 | 增加导出类型 |
| `ui/workers.py` | 把耗时函数放入线程池 | 后台任务 |

---

## 4. 四个核心数据类

文件：`app/models.py`

### 4.1 `WindowInfo`

表示 Windows 当前活动窗口：

```python
@dataclass(slots=True)
class WindowInfo:
    handle: int
    application: str
    process_name: str
    title: str
    left: int = 0
    top: int = 0
    right: int = 0
    bottom: int = 0
```

- `handle`：窗口句柄 HWND。
- `process_name`：例如 `Code.exe`。
- `application`：去掉扩展名后的 `Code`。
- `title`：窗口标题。
- 四个坐标用于截取活动窗口。
- `bbox` 属性在坐标有效时返回截图矩形。

### 4.2 `AnalysisResult`

分析器的统一输出：

```python
class AnalysisResult:
    project: str
    activity_type: str
    task: str
    action: str
    result: str
    blocker: str
    confidence: float
    sensitive: bool
    evidence: list[str]
```

无论是本地规则还是云端模型，都必须转换为这个结构。这样采集服务不关心底层到底使用哪个模型。

### 4.3 `WorkEvent`

数据库中的核心工作事件：

```python
class WorkEvent:
    id: int | None
    start_time: datetime
    end_time: datetime
    application: str
    process_name: str
    window_title: str
    project: str
    activity_type: str
    task: str
    action: str
    result: str
    blocker: str
    screenshot_path: str
    image_hash: str
    confidence: float
    sensitive: bool
    source: str
    analyzer: str
    analysis_error: str
    evidence: list[str]
    user_corrected: bool
```

其中：

- `source` 区分自动采集、手动截图和手工添加。
- `analyzer` 记录实际使用了哪个模型或本地规则。
- `analysis_error` 保存云端失败原因。
- `user_corrected` 表示用户是否人工修正过。
- `evidence` 是模型判断依据，数据库中以 JSON 文本保存。

### 4.4 `CaptureResult`

采集服务返回 UI 的轻量结果：

```python
class CaptureResult:
    status: str
    message: str
    event_id: int | None
```

常见状态包括：

```text
busy / paused / idle / excluded / unstable / extended / created / error
```

UI 通过状态和消息决定刷新时间线或显示通知。

---

## 5. 程序启动过程

入口：`main.py`

```python
def main() -> int:
    setup_logging()
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    window = MainWindow()
    if not window.config_store.load().start_minimized:
        window.show()
    return app.exec()
```

启动步骤：

```text
main.py
  ↓ setup_logging()
创建 QApplication
  ↓
检查系统托盘是否可用
  ↓
创建 MainWindow
  ↓
MainWindow 创建 ConfigStore、Database 和三个 Service
  ↓
创建三个页面
  ↓
启动 QTimer
  ↓
进入 Qt 事件循环 app.exec()
```

`app.setQuitOnLastWindowClosed(False)` 的意思是：关闭主窗口时程序不退出，而是继续留在系统托盘。

---

## 6. `MainWindow` 为什么是项目的总装配中心

文件：`app/ui/main_window.py`

主窗口初始化时创建：

```python
self.config_store = ConfigStore()
self.db = Database()
self.capture_service = CaptureService(self.db, self.config_store)
self.event_service = EventService(self.db)
self.summary_service = SummaryService(self.db, self.config_store)
```

这里使用的是简单的“依赖注入”：

- `CaptureService` 不自行创建数据库，而是从外部接收。
- `TimelinePage` 和 `CaptureService` 使用同一个 `Database` 对象。
- 后续测试时可以传入临时数据库。

### 定时采集

```python
self.timer = QTimer(self)
self.timer.timeout.connect(lambda: self.start_capture(manual=False))
```

`apply_settings()` 根据配置设置定时器间隔：

```python
self.timer.setInterval(config.capture_interval_minutes * 60 * 1000)
```

### 为什么不能直接在按钮回调里调用模型

模型请求和截图分析可能耗时数秒。如果直接在主线程调用，界面会卡死。

所以：

```python
worker = FunctionWorker(self.capture_service.capture_once, manual)
self.thread_pool.start(worker)
```

耗时函数在线程池执行，结果通过 Qt Signal 送回主线程。

### `_workers` 集合的意义

```python
self._workers: set[FunctionWorker] = set()
```

它用于保持 Worker 的 Python 引用，避免任务执行过程中对象过早被垃圾回收。任务结束后再从集合移除。

---

## 7. 自动采集完整调用链

```text
QTimer.timeout
  ↓
MainWindow.start_capture(manual=False)
  ↓
FunctionWorker
  ↓
CaptureService.capture_once(False)
  ↓
Database.insert_event()
  ↓
WorkerSignals.result
  ↓
MainWindow.on_capture_result()
  ↓
TimelinePage.refresh()
```

### `CaptureService.capture_once()` 是项目最重要的方法

文件：`app/services/capture_service.py`

可以把它分成十步。

### 第一步：防止多个采集任务重叠

```python
if not self._lock.acquire(blocking=False):
    return CaptureResult("busy", "已有采集任务正在运行")
```

例如模型请求需要 30 秒，而定时器又触发一次，第二次会直接返回 `busy`，不会同时上传两张截图。

### 第二步：读取最新配置

```python
config = self.config_store.load()
```

每次采集都重新加载配置，因此保存设置后通常不用重启程序。

### 第三步：暂停和空闲判断

```python
if self._paused and not manual:
    ...
if not manual and idle_seconds() >= config.idle_threshold_minutes * 60:
    ...
```

手动记录会绕过暂停和空闲检查，但仍然会经过隐私黑名单。

### 第四步：获取活动窗口并做隐私判断

```python
window = self.window_collector.get()
reason = exclusion_reason(window, config)
```

隐私过滤目前只根据：

- 进程名；
- 窗口标题关键词；
- 是否存在有效窗口。

### 第五步：窗口稳定检测

```python
signature = f"{window.handle}|{window.process_name}|{window.title}"
```

窗口刚发生切换时，自动采集先返回 `unstable`，等待保持一段时间再记录，避免把临时切换误当成工作。

手动记录会跳过稳定等待。

### 第六步：截图和感知哈希

```python
screenshot_path, image = self.screenshot_collector.capture(window)
current_hash = str(imagehash.phash(image))
```

感知哈希 `pHash` 不是文件哈希。两张视觉上很相似的图片，其哈希距离也比较小。

### 第七步：相似画面去重

```python
if not manual and self._can_extend_by_similarity(...):
    self.db.update_event(latest.id, end_time=now)
```

满足以下条件时，不新建事件，只延长上一条：

- 自动采集；
- 进程相同；
- 距离上一条时间不太久；
- 图片哈希距离小于阈值。

手动“立即记录”不会被相似度去重，确保会重新调用分析器。

### 第八步：选择分析器并分析

```python
analyzer = create_activity_analyzer(config)
analysis = analyzer.analyze(screenshot_path, window)
```

如果云端失败：

```python
analysis = LocalActivityAnalyzer(config).analyze(...)
analyzer_name = "本地规则（云端失败回退）"
```

因此云端异常不会导致工作记录丢失。

### 第九步：隐私和截图保留

```python
if analysis.sensitive or not config.save_screenshots:
    screenshot_path.unlink()
```

需要注意：`analysis.sensitive` 是模型分析以后才得到的，因此如果使用云端视觉模型，图片已经上传后才能判断敏感。这是当前版本的重要隐私局限。

### 第十步：生成 `WorkEvent` 并写数据库

```python
event = WorkEvent(...)
event_id = self.db.insert_event(event)
```

新事件初始的开始和结束时间相同。下一次采集时，如果时间间隔合理，上一事件的 `end_time` 会被更新为当前时间。

---

## 8. Windows 采集层

### `collectors/active_window.py`

通过 `ctypes.windll.user32` 调用 Windows API：

- `GetForegroundWindow()`：获取前台窗口句柄；
- `GetWindowTextW()`：获取标题；
- `GetWindowThreadProcessId()`：获取进程 PID；
- `GetWindowRect()`：获取窗口坐标。

之后使用 `psutil.Process(pid).name()` 得到进程名。

这个文件应该只负责“读取窗口事实”，不要在这里放模型、数据库或 UI 逻辑。

### `collectors/idle.py`

调用 `GetLastInputInfo()`，计算距离最后一次键盘或鼠标输入的秒数。

它没有记录键盘内容，只读取最后输入时间。

### `collectors/screenshot.py`

```python
ImageGrab.grab(bbox=bbox, all_screens=True)
```

优先按照活动窗口坐标截图；如果失败，则退回截取所有屏幕。

后续优化时，建议把“截全屏回退”改成可配置或失败即放弃，因为全屏可能包含其他敏感窗口。

### `collectors/retention.py`

遍历截图目录，根据文件修改时间删除超过保留期的 JPG，并清理空目录。

当前只在程序启动时执行一次，并不是每天定时执行。

---

## 9. 分析器设计：接口、工厂和适配器

### 9.1 抽象接口 `base.py`

```python
class ActivityAnalyzer(ABC):
    def analyze(...) -> AnalysisResult:
        ...

class ReportSummarizer(ABC):
    def summarize(...) -> str:
        ...
```

这是策略模式：业务层只依赖接口，不依赖具体模型。

### 9.2 本地规则 `local.py`

`PROCESS_TYPES` 把进程映射到活动类型：

```python
"code.exe": ("代码开发", "正在使用 Visual Studio Code")
"winword.exe": ("文档编写", "正在编辑 Word 文档")
```

项目归类通过 `project_rules` 做不区分大小写的子串匹配。

本地分析并没有读取截图正文，仅使用：

- 进程名；
- 应用名；
- 窗口标题。

所以带标题时置信度固定为 `0.55`，没有标题时为 `0.35`。

### 9.3 厂商预设 `providers.py`

这里集中维护：

```python
ProviderPreset(
    key,
    label,
    base_url,
    models,
    supports_vision,
    note,
)
```

如果新厂商兼容 OpenAI Chat Completions，通常只需要在 `PROVIDER_PRESETS` 增加一项，并在 `credentials.py` 增加环境变量名称。

### 9.4 工厂 `factory.py`

截图分析器选择条件：

```python
远程厂商
+ 存在 API Key
+ 存在模型名
+ 允许上传截图
+ 声明模型支持视觉
```

全部满足才返回 `CompatibleActivityAnalyzer`，否则返回 `LocalActivityAnalyzer`。

报告总结只要求：

```text
远程厂商 + API Key + 模型名
```

因此不支持图片的文本模型仍可以总结日报。

### 9.5 统一兼容客户端 `compatible_provider.py`

`OpenAICompatibleClient` 包装 OpenAI Python SDK：

```python
self.client = OpenAI(
    api_key=api_key,
    base_url=base_url,
    timeout=timeout,
)
```

不同厂商通过不同 `base_url` 接入同一套调用代码。

### 图片如何发送

```python
encoded = base64.b64encode(screenshot_path.read_bytes()).decode("ascii")
```

然后放入消息：

```python
{
    "type": "image_url",
    "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}
}
```

### LLM 输出如何转为结构化数据

提示词要求模型只返回 JSON。`_parse_json()` 还会兼容：

- Markdown 代码围栏；
- JSON 前后有少量解释文字。

解析后把长度、置信度和 evidence 数量限制在合理范围，最终构造 `AnalysisResult`。

### 报告总结

`CompatibleReportSummarizer` 不再上传截图，而是把数据库中的事件转换为 JSON 文本发送给模型。

这说明整个系统有两次模型使用机会：

```text
截图 → 结构化事件       多模态模型
事件列表 → 汇报文本     文本模型
```

当前两个阶段使用同一模型配置，后续可以拆成两个独立模型。

---

## 10. 配置、密钥和路径

### `core/config.py`

`AppConfig` 是全部普通设置的单一来源。

`ConfigStore.load()`：

1. 如果配置不存在，创建默认配置；
2. 读取 JSON；
3. 兼容旧版字段；
4. 忽略未知字段；
5. 调用 `normalized()` 修正范围和默认值。

保存时先写临时文件，再用 `replace()` 替换：

```python
temp.write_text(...)
temp.replace(self.path)
```

这样比直接覆盖更不容易因中途崩溃损坏配置。

### `core/credentials.py`

API Key 不进入 `settings.json`，读取顺序是：

```text
环境变量
  ↓ 没有
Windows 系统凭据库 keyring
  ↓ 没有
返回空字符串
```

每个厂商使用独立用户名：

```text
api_key:openai
api_key:qwen
api_key:deepseek
api_key:zhipu
api_key:custom
```

### `core/paths.py`

Windows 默认路径：

```text
%LOCALAPPDATA%\WorkLogAgent
```

支持使用 `WORKLOG_DATA_DIR` 覆盖，测试和调试时非常有用。

---

## 11. SQLite 数据库

文件：`app/db/database.py`

### 为什么使用 `RLock`

采集和总结都在线程池运行，可能同时访问数据库。`threading.RLock()` 在 Python 层串行化连接操作。

### 为什么使用 WAL

```python
conn.execute("PRAGMA journal_mode = WAL")
```

WAL 模式更适合读写并存的桌面程序。

### 事务管理

`connect()` 是上下文管理器：

- 正常结束自动 `commit()`；
- 异常自动 `rollback()`；
- 最后关闭连接。

### 数据库迁移

```python
SCHEMA_VERSION = 2
```

`schema_meta` 保存当前版本。升级时：

```python
if current < 3:
    ALTER TABLE ...
    current = 3
```

增加数据库字段时不能只改 `CREATE TABLE`，还必须：

1. 增加 schema version；
2. 写旧数据库到新版的迁移；
3. 更新 `_to_event()`；
4. 更新 `insert_event()`；
5. 必要时更新 `update_event()`；
6. 更新 `WorkEvent`；
7. 更新 UI。

### 软删除

```python
is_deleted = 1
```

删除记录并未真正从数据库移除，因此未来可以加入“回收站”。

### 时间范围查询

```sql
start_time < range_end AND end_time >= range_start
```

这会返回与选择时间段有交集的事件，而不只返回完全包含在时间范围内的事件。

---

## 12. UI 页面如何与业务逻辑连接

### 12.1 `timeline_page.py`

页面直接读取数据库展示事件，但“添加和用户修改”通过 `EventService` 完成。

自定义信号：

```python
request_capture = Signal()
```

页面不直接执行采集，而是发信号给 `MainWindow`，由主窗口放入线程池。

### 12.2 `dialogs.py`

`EventDialog` 同时用于：

- 新增手工记录；
- 编辑已有记录。

`values()` 把控件内容统一转换成字典。

### 12.3 `summary_page.py`

页面负责：

- 选择开始和结束日期；
- 选择日报、周报或阶段总结；
- 发送 `request_summary`；
- 展示返回文本；
- 导出 Markdown。

它不直接访问模型和数据库。

### 12.4 `settings_page.py`

这是目前体量最大的 UI 文件，负责：

- 采集配置；
- 厂商、模型和 Base URL；
- 密钥保存；
- 文本和图片连接测试；
- 隐私黑名单；
- 项目规则。

连接测试使用 `FunctionWorker`，避免 UI 卡死。

保存后发出：

```python
settings_saved.emit()
```

主窗口收到后调用 `apply_settings()`，重设定时器和状态栏。

---

## 13. 总结生成流程

```text
SummaryPage.generate()
  ↓ request_summary
MainWindow.start_summary()
  ↓ FunctionWorker
SummaryService.generate()
  ↓
Database.list_events()
  ↓
create_report_summarizer()
  ├─ CompatibleReportSummarizer
  └─ LocalReportSummarizer
  ↓
Database.save_summary()
  ↓
SummaryPage.set_result()
```

`LocalReportSummarizer` 会：

- 按项目分组；
- 去掉完全重复的任务文本；
- 累计时间；
- 汇总结果和 blocker；
- 生成固定格式的下一步计划。

远程总结器会把结构化事件列表发送给 LLM，并要求合并重复项、不虚构结果。

---

## 14. 当前项目使用到的设计思想

### 分层架构

UI、业务服务、采集、分析、数据库相互分开。

### 策略模式

`ActivityAnalyzer` 可以替换成本地规则或云端模型。

### 工厂模式

`factory.py` 根据配置创建具体分析器。

### 适配器思想

`OpenAICompatibleClient` 把多个厂商统一为一个接口。

### 依赖注入

主窗口创建数据库后传给 Service 和 Page。

### 回退机制

云端失败时使用本地分析器，保证主流程可用。

### 数据库迁移

通过 schema version 保证程序升级后历史数据可继续使用。

---

## 15. 当前版本值得优先优化的地方

### 15.1 隐私检测发生得太晚

当前：

```text
标题黑名单 → 上传图片 → 模型判断 sensitive
```

更安全的结构应该是：

```text
本地 OCR / 敏感词 / 图像区域识别
        ↓
本地打码或拒绝上传
        ↓
云端模型
```

### 15.2 截图失败时退回全屏

活动窗口截图失败后会抓取所有屏幕，可能扩大隐私范围。建议改成失败即跳过，或增加设置开关。

### 15.3 截图没有限制分辨率

高分辨率窗口会增加：

- 上传时间；
- API 图片 token；
- 本地磁盘占用。

可以在上传前保留原图、另生成最大边 1600 或 1920 像素的模型输入图。

### 15.4 去重只看进程和图片哈希

当前没有判断任务语义。可增加独立的 `EventMergeService`：

- 进程和窗口标题相似；
- 项目相同；
- 时间间隔较短；
- 任务文本相似；
- 必要时让小模型判断是否属于同一任务。

### 15.5 视觉模型和总结模型耦合

建议增加：

```text
vision_provider / vision_model
summary_provider / summary_model
```

这样可以用视觉能力强的模型提取截图，用便宜的文本模型生成日报。

### 15.6 配置页重建 `AppConfig` 时遗漏隐藏字段

`SettingsPage.save()` 新建 `AppConfig`，但没有把 `auto_merge_minutes` 和 `image_hash_threshold` 从旧配置带回来。由于它们不在 UI 中，保存设置会恢复为默认值。

更稳妥的方式：

```python
config = self.config_store.load()
config.capture_interval_minutes = self.interval.value()
...
self.config_store.save(config)
```

即在原配置上修改，而不是重新构造全部配置。

### 15.7 截图清理只在启动时执行

可以增加每天一次的清理计时器，或每次保存设置后触发清理。

### 15.8 总结历史已保存但没有页面

`summaries` 表已经存在，可增加“历史报告”页，支持查看、修改、复制和重新生成。

### 15.9 数据库类职责较多

数据量和功能继续增长时，可以拆为：

```text
EventRepository
SummaryRepository
MigrationManager
```

### 15.10 本地规则可进一步增强

可加入：

- 浏览器网址和标签页标题规则；
- VS Code 工作区和文件扩展名；
- 终端命令识别；
- Office 文档路径；
- 本地 OCR。

---

## 16. 常见功能应该改哪些文件

### 新增一个 OpenAI 兼容模型厂商

1. `app/analyzers/providers.py`：增加 preset；
2. `app/core/credentials.py`：增加环境变量；
3. `tests/test_provider_config.py`：增加测试。

通常不需要修改采集服务。

### 新增不兼容 OpenAI 协议的厂商

1. 新建 `app/analyzers/xxx_provider.py`；
2. 实现 `ActivityAnalyzer` 和 `ReportSummarizer`；
3. 修改 `factory.py`；
4. 设置页增加对应配置；
5. 增加请求和解析测试。

### 增加一个工作事件字段

例如增加 `next_step`：

1. `models.py`；
2. `database.py` 的迁移、插入、读取、更新；
3. LLM 提示词和 JSON 解析；
4. 本地分析器；
5. 编辑对话框；
6. 时间线或总结逻辑；
7. 数据库测试。

### 增加 Word 导出

1. `requirements.txt` 增加 `python-docx`；
2. `export_service.py` 增加 `export_docx()`；
3. `summary_page.py` 增加按钮和文件选择；
4. 增加导出测试。

### 修改自动记录规则

主要查看：

```text
app/services/capture_service.py
app/core/config.py
app/ui/settings_page.py
```

### 修改 LLM 提取内容

主要查看：

```text
ACTIVITY_PROMPT
CompatibleActivityAnalyzer.analyze()
AnalysisResult
WorkEvent
```

---

## 17. 推荐调试方式

### 使用调试启动脚本

```text
run_debug_windows.bat
```

它使用 `python.exe` 而不是 `pythonw.exe`，可以看到控制台错误。

### 查看日志

```text
%LOCALAPPDATA%\WorkLogAgent\worklog_agent.log
```

日志采用轮转文件，单个最多约 2 MB，保留 3 个备份。

### 使用独立测试数据目录

```bat
set WORKLOG_DATA_DIR=D:\WorkLogAgentTestData
.venv\Scripts\python.exe main.py
```

这样不会污染正式数据库。

### 运行测试

```bash
pytest -q
python -m compileall app main.py
ruff check .
```

---

## 18. 推荐源码阅读顺序

第一次阅读不要从最大的设置页面开始。建议按以下顺序：

```text
1. app/models.py
2. main.py
3. app/ui/main_window.py
4. app/services/capture_service.py
5. app/analyzers/factory.py
6. app/analyzers/local.py
7. app/analyzers/compatible_provider.py
8. app/db/database.py
9. app/collectors/*
10. app/ui/timeline_page.py
11. app/ui/summary_page.py
12. app/ui/settings_page.py
```

阅读时始终追踪同一个问题：

> 一次点击“立即记录”，数据从哪里来，经过哪些对象，最后保存在哪里？

弄清这条主链以后，其余文件都会容易理解。

---

## 19. 最应该掌握的三条主链

### 主链一：采集

```text
按钮或定时器
→ MainWindow.start_capture
→ FunctionWorker
→ CaptureService.capture_once
→ Collector
→ Analyzer
→ WorkEvent
→ Database
→ TimelinePage.refresh
```

### 主链二：总结

```text
SummaryPage.generate
→ MainWindow.start_summary
→ SummaryService.generate
→ Database.list_events
→ ReportSummarizer
→ Database.save_summary
→ SummaryPage.set_result
```

### 主链三：设置

```text
SettingsPage.save
→ ConfigStore.save + set_api_key
→ settings_saved Signal
→ MainWindow.apply_settings
→ QTimer 和分析器选择在下一次任务中生效
```

掌握这三条链，就掌握了当前项目的大部分结构。
