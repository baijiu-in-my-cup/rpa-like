import csv
import json
import pathlib
import sqlite3
from datetime import datetime

from job_hunt.models import CollectBatch, JobPosting

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    salary TEXT NOT NULL,
    area TEXT NOT NULL,
    experience TEXT NOT NULL,
    degree TEXT NOT NULL,
    company_id TEXT NOT NULL,
    company_name TEXT NOT NULL,
    company_nature TEXT NOT NULL,
    company_size TEXT NOT NULL,
    publish_time TEXT NOT NULL,
    job_rank TEXT NOT NULL,
    job_url TEXT NOT NULL,
    company_url TEXT NOT NULL,
    description TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    collected_from TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jobs_publish_time ON jobs(publish_time);
CREATE INDEX IF NOT EXISTS idx_jobs_company_id ON jobs(company_id);
CREATE INDEX IF NOT EXISTS idx_jobs_area ON jobs(area);

CREATE TABLE IF NOT EXISTS batches (
    batch_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    filter_config TEXT NOT NULL,
    collected_count INTEGER NOT NULL,
    new_count INTEGER NOT NULL,
    updated_count INTEGER NOT NULL
);
"""


class JobStore:
    def __init__(self, db_path: str):
        self.db_path = pathlib.Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.db_path)
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript(SCHEMA)
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()

    def upsert(self, job: JobPosting) -> str:
        existing = self.connection.execute(
            "SELECT first_seen_at FROM jobs WHERE job_id = ?", (job.job_id,)
        ).fetchone()
        is_new = existing is None
        first_seen = (
            job.first_seen_at
            if is_new
            else datetime.fromisoformat(existing["first_seen_at"])
        )

        self.connection.execute(
            """
            INSERT INTO jobs (
                job_id, title, salary, area, experience, degree,
                company_id, company_name, company_nature, company_size,
                publish_time, job_rank, job_url, company_url, description,
                first_seen_at, last_seen_at, collected_from
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(job_id) DO UPDATE SET
                title = excluded.title,
                salary = excluded.salary,
                area = excluded.area,
                experience = excluded.experience,
                degree = excluded.degree,
                company_id = excluded.company_id,
                company_name = excluded.company_name,
                company_nature = excluded.company_nature,
                company_size = excluded.company_size,
                publish_time = excluded.publish_time,
                job_rank = excluded.job_rank,
                job_url = excluded.job_url,
                company_url = excluded.company_url,
                description = excluded.description,
                last_seen_at = excluded.last_seen_at,
                collected_from = excluded.collected_from
            """,
            (
                job.job_id,
                job.title,
                job.salary,
                job.area,
                job.experience,
                job.degree,
                job.company_id,
                job.company_name,
                job.company_nature,
                job.company_size,
                job.publish_time,
                job.job_rank,
                job.job_url,
                job.company_url,
                job.description,
                first_seen.isoformat(),
                job.last_seen_at.isoformat(),
                job.collected_from,
            ),
        )
        self.connection.commit()
        return "new" if is_new else "updated"

    def save_batch(self, batch: CollectBatch) -> None:
        self.connection.execute(
            """
            INSERT INTO batches (
                batch_id, started_at, filter_config, collected_count, new_count, updated_count
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(batch_id) DO UPDATE SET
                started_at = excluded.started_at,
                filter_config = excluded.filter_config,
                collected_count = excluded.collected_count,
                new_count = excluded.new_count,
                updated_count = excluded.updated_count
            """,
            (
                batch.batch_id,
                batch.started_at.isoformat(),
                batch.filter_config.model_dump_json(),
                batch.collected_count,
                batch.new_count,
                batch.updated_count,
            ),
        )
        self.connection.commit()

    def export_jsonl(self, output_path: str) -> None:
        target = pathlib.Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        rows = self.connection.execute(
            "SELECT * FROM jobs ORDER BY publish_time DESC"
        ).fetchall()
        with target.open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(dict(row), ensure_ascii=False) + "\n")

    def export_csv(self, output_path: str) -> None:
        target = pathlib.Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        rows = self.connection.execute(
            "SELECT * FROM jobs ORDER BY publish_time DESC"
        ).fetchall()
        if not rows:
            return
        with target.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows([dict(row) for row in rows])

    def export_excel(self, output_path: str) -> None:
        """导出 Excel，列顺序按字段语义排列，JD 全文放最后一列。"""
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter

        target = pathlib.Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        rows = self.connection.execute(
            "SELECT * FROM jobs ORDER BY publish_time DESC"
        ).fetchall()

        wb = Workbook()
        ws = wb.active
        ws.title = "职位"

        columns = [
            "job_id",
            "title",
            "salary",
            "area",
            "experience",
            "degree",
            "company_name",
            "company_nature",
            "company_size",
            "publish_time",
            "first_seen_at",
            "last_seen_at",
            "job_url",
            "company_url",
            "description",
        ]
        headers = {
            "job_id": "职位ID",
            "title": "职位名称",
            "salary": "薪资",
            "area": "工作地点",
            "experience": "经验要求",
            "degree": "学历",
            "company_name": "公司名称",
            "company_nature": "公司性质",
            "company_size": "公司规模",
            "publish_time": "发布时间",
            "first_seen_at": "首次采集",
            "last_seen_at": "最近采集",
            "job_url": "职位链接",
            "company_url": "公司链接",
            "description": "职位描述",
        }
        widths = {
            "job_id": 14,
            "title": 28,
            "salary": 14,
            "area": 18,
            "experience": 12,
            "degree": 10,
            "company_name": 24,
            "company_nature": 16,
            "company_size": 14,
            "publish_time": 20,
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
            data = dict(row)
            for col_idx, key in enumerate(columns, start=1):
                cell = ws.cell(row=row_idx, column=col_idx, value=data.get(key, ""))
                if key in ("job_url", "company_url"):
                    cell.hyperlink = data.get(key, "")
                    cell.font = Font(color="0563C1", underline="single")
                if key == "description":
                    cell.alignment = Alignment(wrap_text=True, vertical="top")

        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{len(rows) + 1}"
        wb.save(target)

    def count(self) -> int:
        return self.connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
