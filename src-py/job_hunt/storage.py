import csv
import json
import pathlib
import shutil
from datetime import datetime
from typing import cast

from loguru import logger
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import MetaData, Table, func, inspect, select, text
from sqlalchemy.engine import URL

from database import create_database
from database.models import BatchRow, InteractionRow, JobRow
from job_hunt.schemas import CollectBatch, JobInteraction, JobPosting

NEW_JOB_COLUMNS = {
    "platform",
    "job_id",
    "title",
    "salary",
    "area",
    "detail_address",
    "experience",
    "degree",
    "company_id",
    "company_name",
    "company_nature",
    "company_size",
    "publish_time",
    "job_rank",
    "job_url",
    "company_url",
    "description",
    "first_seen_at",
    "last_seen_at",
    "collected_from",
    "job_update_time",
    "job_update_time_source",
    "hr_active_status",
    "hr_name",
    "job_tags",
    "raw_context",
    "action_state",
}

# AI: 采集 upsert 时不可覆盖的字段：主键与首次采集时间由历史维护，动作状态由交互记录维护
UPSERT_IMMUTABLE_FIELDS = {"platform", "job_id", "first_seen_at", "action_state"}

INDEX_SQL = [
    "CREATE INDEX IF NOT EXISTS idx_jobs_platform ON jobs(platform)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_publish_time ON jobs(publish_time)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_job_update_time ON jobs(job_update_time)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_first_seen_at ON jobs(first_seen_at)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_company_id ON jobs(company_id)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_area ON jobs(area)",
    "CREATE INDEX IF NOT EXISTS idx_batches_platform ON batches(platform)",
    "CREATE INDEX IF NOT EXISTS idx_interactions_job ON interactions(platform, job_id)",
]


class JobStore:
    def __init__(self, db_path: str):
        self.db_path = pathlib.Path(db_path)
        self.database = create_database(
            URL.create("sqlite", database=str(self.db_path.resolve()))
        )
        self.database.connect()
        self._ensure_schema()

    def close(self) -> None:
        self.database.disconnect()

    def _ensure_schema(self) -> None:
        inspector = inspect(self.database.engine)
        tables = set(inspector.get_table_names())
        if "jobs" in tables:
            columns = {column["name"] for column in inspector.get_columns("jobs")}
            primary_key = tuple(
                inspector.get_pk_constraint("jobs").get("constrained_columns", [])
            )
            needs_rebuild = primary_key != (
                "platform",
                "job_id",
            ) or not NEW_JOB_COLUMNS.issubset(columns)
            if needs_rebuild:
                self._rebuild_jobs_table()

        inspector = inspect(self.database.engine)
        tables = set(inspector.get_table_names())
        if "batches" in tables:
            batch_columns = {
                column["name"] for column in inspector.get_columns("batches")
            }
            if "platform" not in batch_columns:
                with self.database.engine.begin() as connection:
                    # AI: SQLite 的 ADD COLUMN 允许 NOT NULL 常量默认值，旧批次统一归到 51job
                    connection.execute(
                        text(
                            "ALTER TABLE batches "
                            "ADD COLUMN platform TEXT NOT NULL DEFAULT '51job'"
                        )
                    )

        with self.database.engine.begin() as connection:
            for statement in INDEX_SQL:
                connection.execute(text(statement))

    def _rebuild_jobs_table(self) -> None:
        stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
        backup_path = self.db_path.with_name(
            f"{self.db_path.stem}.bak-{stamp}{self.db_path.suffix}"
        )
        shutil.copy2(self.db_path, backup_path)
        logger.info(f"jobs 表结构升级，已备份数据库：{backup_path}")

        job_table = cast(Table, JobRow.__table__)
        jobs_new = job_table.to_metadata(MetaData(), name="jobs_new")
        with self.database.engine.begin() as connection:
            connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
            connection.execute(text("DROP TABLE IF EXISTS jobs_new"))
            jobs_new.create(bind=connection)
            connection.execute(
                text(
                    """
                    INSERT INTO jobs_new (
                        platform, job_id, title, salary, area, detail_address,
                        experience, degree,
                        company_id, company_name, company_nature, company_size,
                        publish_time, job_rank, job_url, company_url, description,
                        first_seen_at, last_seen_at, collected_from,
                        job_update_time, job_update_time_source, hr_active_status,
                        hr_name, job_tags, raw_context, action_state
                    )
                    SELECT
                        '51job', job_id, title, salary, area, '', experience, degree,
                        company_id, company_name, company_nature, company_size,
                        publish_time, job_rank, job_url, company_url, description,
                        first_seen_at, last_seen_at, collected_from,
                        '', '', '', '', '[]', '{}', 'none'
                    FROM jobs
                    """
                )
            )
            connection.execute(text("DROP TABLE jobs"))
            connection.execute(text("ALTER TABLE jobs_new RENAME TO jobs"))
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")

    def upsert(self, job: JobPosting) -> str:
        with self.database.session() as session:
            existing = session.get(JobRow, (job.platform, job.job_id))
            is_new = existing is None
            values = job.model_dump(mode="json", exclude=UPSERT_IMMUTABLE_FIELDS)
            if existing is None:
                session.add(
                    JobRow(
                        platform=job.platform,
                        job_id=job.job_id,
                        first_seen_at=job.first_seen_at.isoformat(),
                        action_state=job.action_state,
                        **values,
                    )
                )
            else:
                for key, value in values.items():
                    setattr(existing, key, value)
        return "new" if is_new else "updated"

    def record_interaction(self, interaction: JobInteraction) -> None:
        with self.database.session() as session:
            job = session.get(JobRow, (interaction.platform, interaction.job_id))
            if job is None:
                raise ValueError(
                    f"岗位不存在，无法记录动作：{interaction.platform}/{interaction.job_id}"
                )
            session.add(
                InteractionRow(
                    **interaction.model_dump(mode="json"),
                    created_at=datetime.now().astimezone().isoformat(),
                )
            )
            job.action_state = interaction.status

    def save_batch(self, batch: CollectBatch) -> None:
        with self.database.session() as session:
            existing = session.get(BatchRow, batch.batch_id)
            values = batch.model_dump(mode="json", exclude={"batch_id"})
            if existing is None:
                session.add(BatchRow(batch_id=batch.batch_id, **values))
            else:
                for key, value in values.items():
                    setattr(existing, key, value)

    def _ordered_rows(self) -> list[JobRow]:
        with self.database.session() as session:
            order_by = func.coalesce(
                func.nullif(JobRow.publish_time, ""),
                func.nullif(JobRow.job_update_time, ""),
                JobRow.first_seen_at,
            ).desc()
            return list(session.scalars(select(JobRow).order_by(order_by)).all())

    @staticmethod
    def _row_to_dict(row: JobRow) -> dict[str, object]:
        # AI: 基于表列映射，新增 ORM 字段时导出自动覆盖，避免手写字典遗漏
        columns = cast(Table, JobRow.__table__).columns
        data = {column.name: getattr(row, column.name) for column in columns}
        data["publish_time"] = data["publish_time"] or ""
        return data

    def export_jsonl(self, output_path: str) -> None:
        target = pathlib.Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8") as f:
            for row in self._ordered_rows():
                f.write(json.dumps(self._row_to_dict(row), ensure_ascii=False) + "\n")

    def export_csv(self, output_path: str) -> None:
        target = pathlib.Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        rows = [self._row_to_dict(row) for row in self._ordered_rows()]
        if not rows:
            return
        with target.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)

    def export_excel(self, output_path: str) -> None:
        target = pathlib.Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        rows = [self._row_to_dict(row) for row in self._ordered_rows()]

        wb = Workbook()
        ws = wb.active
        ws.title = "职位"

        columns = [
            "platform",
            "job_id",
            "title",
            "salary",
            "area",
            "detail_address",
            "experience",
            "degree",
            "company_name",
            "company_nature",
            "company_size",
            "publish_time",
            "job_update_time",
            "hr_active_status",
            "hr_name",
            "first_seen_at",
            "last_seen_at",
            "job_url",
            "company_url",
            "description",
        ]
        headers = {
            "platform": "平台",
            "job_id": "职位ID",
            "title": "职位名称",
            "salary": "薪资",
            "area": "工作地点",
            "detail_address": "工作地址全文",
            "experience": "经验要求",
            "degree": "学历",
            "company_name": "公司名称",
            "company_nature": "公司性质",
            "company_size": "公司规模",
            "publish_time": "发布时间",
            "job_update_time": "页面更新时间",
            "hr_active_status": "HR活跃度",
            "hr_name": "HR姓名",
            "first_seen_at": "首次采集",
            "last_seen_at": "最近采集",
            "job_url": "职位链接",
            "company_url": "公司链接",
            "description": "职位描述",
        }
        widths = {
            "platform": 10,
            "job_id": 20,
            "title": 28,
            "salary": 14,
            "area": 18,
            "detail_address": 40,
            "experience": 12,
            "degree": 10,
            "company_name": 24,
            "company_nature": 16,
            "company_size": 14,
            "publish_time": 20,
            "job_update_time": 20,
            "hr_active_status": 14,
            "hr_name": 14,
            "first_seen_at": 24,
            "last_seen_at": 24,
            "job_url": 42,
            "company_url": 42,
            "description": 80,
        }

        header_fill = PatternFill(
            start_color="4472C4", end_color="4472C4", fill_type="solid"
        )
        for col_idx, key in enumerate(columns, start=1):
            cell = ws.cell(row=1, column=col_idx, value=headers[key])
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = header_fill
            cell.alignment = Alignment(vertical="center")
            ws.column_dimensions[get_column_letter(col_idx)].width = widths[key]

        for row_idx, row in enumerate(rows, start=2):
            for col_idx, key in enumerate(columns, start=1):
                cell = ws.cell(row=row_idx, column=col_idx, value=row.get(key, ""))
                if key in ("job_url", "company_url"):
                    cell.hyperlink = str(row.get(key, ""))
                    cell.font = Font(color="0563C1", underline="single")
                if key == "description":
                    cell.alignment = Alignment(wrap_text=True, vertical="top")

        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{len(rows) + 1}"
        wb.save(target)

    def count(self) -> int:
        with self.database.session() as session:
            return int(session.scalar(select(func.count(JobRow.job_id))) or 0)
