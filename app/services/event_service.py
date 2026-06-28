from __future__ import annotations

from datetime import datetime

from app.db.database import Database
from app.models import WorkEvent


class EventService:
    def __init__(self, db: Database) -> None:
        self.db = db

    def add_manual(
        self,
        start_time: datetime,
        end_time: datetime,
        project: str,
        activity_type: str,
        task: str,
        result: str = "",
        blocker: str = "",
        project_type: str = "未识别",
    ) -> int:
        if end_time < start_time:
            start_time, end_time = end_time, start_time
        event = WorkEvent(
            id=None,
            start_time=start_time,
            end_time=end_time,
            application="手动记录",
            process_name="manual",
            window_title="",
            project=project.strip() or "未分类",
            project_type=project_type.strip() or "未识别",
            activity_type=activity_type.strip() or "其他",
            task=task.strip() or "未命名工作",
            result=result.strip(),
            blocker=blocker.strip(),
            confidence=1.0,
            source="manual",
            user_corrected=True,
        )
        return self.db.insert_event(event)

    def update_from_user(
        self,
        event_id: int,
        project: str,
        activity_type: str,
        task: str,
        action: str,
        result: str,
        blocker: str,
        project_type: str = "未识别",
    ) -> None:
        self.db.update_event(
            event_id,
            project=project.strip() or "未分类",
            project_type=project_type.strip() or "未识别",
            activity_type=activity_type.strip() or "其他",
            task=task.strip() or "未命名工作",
            action=action.strip(),
            result=result.strip(),
            blocker=blocker.strip(),
            confidence=1.0,
            user_corrected=True,
        )
