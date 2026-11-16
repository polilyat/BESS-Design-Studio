"""An optional Windows worker assigned to one Studio identity."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ..models import DesignError
from .database import setting


class HostWorker(BaseModel):
    model_config = ConfigDict(extra="forbid")

    userId: UUID
    device: UUID
    profile: UUID | None = None
    model: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_.-]{1,100}$")
    nativeSolvers: bool = False

    @model_validator(mode="after")
    def check_services(self):
        if bool(self.profile) != bool(self.model) or not (self.model or self.nativeSolvers):
            raise ValueError("Configure a profile and model together, or enable native solvers.")
        return self


def for_user(user_id):
    raw = setting("BESS_HOST_WORKER")
    if not raw:
        return None
    try:
        worker = HostWorker.model_validate_json(raw)
    except ValidationError:
        raise RuntimeError("Invalid BESS_HOST_WORKER configuration.") from None
    return worker if worker.userId == user_id else None


def describe(user_id, device):
    worker = for_user(user_id)
    if not worker or worker.device == device:
        return None
    model = {"slug": worker.model, "displayName": worker.model} if worker.model else None
    return {"model": model, "nativeSolvers": worker.nativeSolvers}


def assign_model(params, user_id):
    if not params.useHostWorker:
        return params
    worker = for_user(user_id)
    if not worker or not worker.model:
        raise DesignError("host_worker_unavailable", "Tài khoản Studio này chưa được cấu hình máy Windows chạy Codex.")
    if params.model and params.model != worker.model:
        raise DesignError("host_worker_model", "Máy Windows không phục vụ mô hình Codex đã chọn.")
    return type(params).model_validate({
        **params.model_dump(), "model": worker.model, "profile": worker.profile,
        "device": worker.device, "useHostWorker": False,
    })


def native_device(user_id, requester_device):
    worker = for_user(user_id)
    return worker.device if worker and worker.nativeSolvers else requester_device
