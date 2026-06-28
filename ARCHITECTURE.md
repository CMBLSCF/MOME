# Architecture

```text
Windows activity window / screenshot
        ↓
privacy filter + idle/stability checks + image hash deduplication
        ↓
ActivityAnalyzer
  ├─ LocalActivityAnalyzer
  └─ CompatibleActivityAnalyzer
       ├─ OpenAI
       ├─ Qwen / DashScope
       ├─ DeepSeek or another compatible endpoint
       ├─ Zhipu GLM
       └─ custom OpenAI-compatible service
        ↓
SQLite WorkEvent
        ↓
Timeline editor
        ↓
ReportSummarizer
  ├─ LocalReportSummarizer
  └─ CompatibleReportSummarizer
        ↓
Markdown daily / weekly / project report
```

## 持续升级约束

1. 配置只通过 `AppConfig` 和 `ConfigStore` 演进，并兼容旧字段。
2. 模型厂商元数据集中维护在 `app/analyzers/providers.py`。
3. 厂商调用统一通过 `compatible_provider.py`，避免业务层依赖某一家 SDK 写法。
4. API 密钥不写入 `settings.json`，由 `credentials.py` 按厂商隔离保存。
5. 数据库升级必须在 `Database.migrate()` 中递增 schema version。
6. 所有云端失败必须保留本地回退路径，不能阻断工作记录。
7. 新增视觉厂商时，优先增加 provider preset；仅在协议不兼容时新增独立 analyzer。
