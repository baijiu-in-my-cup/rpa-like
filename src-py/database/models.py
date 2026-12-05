from sqlalchemy import JSON, ForeignKeyConstraint, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .sqlite_engine import MappedBase


class JobRow(MappedBase):
    __tablename__ = "jobs"

    platform: Mapped[str] = mapped_column(String(32), primary_key=True)
    job_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    title: Mapped[str] = mapped_column(Text, nullable=False, default="")
    salary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    area: Mapped[str] = mapped_column(Text, nullable=False, default="")
    detail_address: Mapped[str] = mapped_column(Text, nullable=False, default="")
    experience: Mapped[str] = mapped_column(Text, nullable=False, default="")
    degree: Mapped[str] = mapped_column(Text, nullable=False, default="")
    company_id: Mapped[str] = mapped_column(Text, nullable=False, default="")
    company_name: Mapped[str] = mapped_column(Text, nullable=False, default="")
    company_nature: Mapped[str] = mapped_column(Text, nullable=False, default="")
    company_size: Mapped[str] = mapped_column(Text, nullable=False, default="")
    publish_time: Mapped[str | None] = mapped_column(String(32), nullable=True)
    job_rank: Mapped[str] = mapped_column(Text, nullable=False, default="")
    job_url: Mapped[str] = mapped_column(Text, nullable=False, default="")
    company_url: Mapped[str] = mapped_column(Text, nullable=False, default="")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    first_seen_at: Mapped[str] = mapped_column(String(40), nullable=False)
    last_seen_at: Mapped[str] = mapped_column(String(40), nullable=False)
    collected_from: Mapped[str] = mapped_column(Text, nullable=False, default="")
    job_update_time: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    job_update_time_source: Mapped[str] = mapped_column(
        String(64), nullable=False, default=""
    )
    hr_active_status: Mapped[str] = mapped_column(
        String(64), nullable=False, default=""
    )
    hr_name: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    job_tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    raw_context: Mapped[dict[str, object]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    action_state: Mapped[str] = mapped_column(
        String(32), nullable=False, default="none"
    )


class BatchRow(MappedBase):
    __tablename__ = "batches"

    batch_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    platform: Mapped[str] = mapped_column(String(32), nullable=False, default="51job")
    started_at: Mapped[str] = mapped_column(String(40), nullable=False)
    filter_config: Mapped[dict[str, object]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    collected_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    new_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class InteractionRow(MappedBase):
    __tablename__ = "interactions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["platform", "job_id"],
            ["jobs.platform", "jobs.job_id"],
            ondelete="CASCADE",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    job_id: Mapped[str] = mapped_column(String(128), nullable=False)
    action_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    attempted_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    finished_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    decision_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    message: Mapped[str] = mapped_column(Text, nullable=False, default="")
    external_ref: Mapped[str] = mapped_column(Text, nullable=False, default="")
    error: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
