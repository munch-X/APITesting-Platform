"""流量录制：会话管理、mitmdump 进程控制、采集插件上报入口。"""
from __future__ import annotations

import os
import shutil
import subprocess
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import pagination
from app.config import settings
from app.core.errors import AppError, ConflictError, NotFoundError, ValidationAppError
from app.core.response import ok, page
from app.core.security import get_current_user, require_editor, verify_capture_token
from app.db.base import utcnow
from app.db.base import get_db
from app.db.models import Application, CaptureSession, HttpFlow, Project, User
from app.repositories.base import CRUDBase
from app.schemas.common import ORMModel
from app.services import audit_service, client_profiles as client_profile_service, flow_service

router = APIRouter(prefix="/capture", tags=["流量录制"])
repo = CRUDBase[CaptureSession, "SessionIn", "SessionUpdate"](CaptureSession)


class SessionIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    project_id: int | None = None
    application_id: int | None = None
    proxy_port: int = Field(8888, ge=1024, le=65535)
    config: dict[str, Any] = Field(default_factory=dict)


class SessionUpdate(BaseModel):
    name: str | None = None
    status: str | None = None
    config: dict[str, Any] | None = None


class SessionOut(ORMModel):
    id: int
    name: str
    project_id: int | None
    application_id: int | None
    status: str
    proxy_host: str
    proxy_port: int
    capture_id: str
    flow_count: int
    error_message: str
    config: dict[str, Any]
    started_at: datetime | None
    stopped_at: datetime | None
    created_at: datetime


class BatchIn(BaseModel):
    capture_id: str = Field(..., min_length=1, max_length=64)
    flows: list[dict[str, Any]] = Field(default_factory=list, max_length=500)


def _serialize(obj: CaptureSession) -> dict[str, Any]:
    return SessionOut.model_validate(obj).model_dump()


@router.get("/sessions")
def list_sessions(
    paging: dict = Depends(pagination),
    project_id: int | None = None,
    status: str | None = None,
    keyword: str | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    items, total = repo.list(
        db, page=paging["page"], page_size=paging["page_size"],
        filters={"project_id": project_id, "status": status},
        keyword=keyword, keyword_fields=("name", "capture_id"),
        sort_by=paging["sort_by"], order=paging["order"],
    )
    return page([_serialize(i) for i in items], total, paging["page"], paging["page_size"])


@router.post("/sessions")
def create_session(
    payload: SessionIn, request: Request, db: Session = Depends(get_db),
    user: User = Depends(require_editor),
):
    if payload.project_id and db.get(Project, payload.project_id) is None:
        raise NotFoundError("项目不存在")
    if payload.application_id and db.get(Application, payload.application_id) is None:
        raise NotFoundError("应用端不存在")
    conflicting = (
        db.query(CaptureSession)
        .filter(
            CaptureSession.proxy_port == payload.proxy_port,
            CaptureSession.status == "running",
            CaptureSession.is_deleted.is_(False),
        )
        .first()
    )
    if conflicting:
        raise ConflictError(f"端口 {payload.proxy_port} 已被运行中的会话 #{conflicting.id} 占用")
    obj = repo.create(
        db,
        {
            "name": payload.name,
            "project_id": payload.project_id,
            "application_id": payload.application_id,
            "proxy_port": payload.proxy_port,
            "proxy_host": request.base_url.hostname or "127.0.0.1",
            "capture_id": uuid.uuid4().hex,
            "status": "created",
            "config": payload.config,
        },
    )
    audit_service.record(db, "capture.session.create", actor=user.username,
                         resource_type="capture_session", resource_id=obj.id,
                         ip=request.client.host if request.client else "")
    return ok(_serialize(obj))


@router.get("/sessions/{session_id}")
def get_session(
    session_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)
):
    return ok(_serialize(repo.get(db, session_id)))


@router.put("/sessions/{session_id}")
def update_session(
    session_id: int, payload: SessionUpdate, db: Session = Depends(get_db),
    _: User = Depends(require_editor),
):
    obj = repo.get(db, session_id)
    if obj.status == "running" and payload.status != "stopped":
        raise ConflictError("运行中的会话不能修改，请先停止")
    data = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None}
    return ok(_serialize(repo.update(db, obj, data)))


@router.delete("/sessions/{session_id}")
def delete_session(
    session_id: int, db: Session = Depends(get_db), _: User = Depends(require_editor)
):
    obj = repo.get(db, session_id)
    if obj.status == "running":
        raise ConflictError("请先停止录制再删除")
    repo.delete(db, obj)
    return ok(message="录制会话已删除")


def find_mitmdump() -> str | None:
    """优先使用项目 venv 内的 mitmdump。

    系统路径下的 mitmdump 可能是 PyInstaller 独立二进制（不含 sqlite3 等标准库），
    会导致采集插件加载失败；venv 内由 pip 安装的版本带完整标准库。
    """
    root = Path(__file__).resolve().parents[4]
    venv_bin = root / ".venv" / "bin" / "mitmdump"
    if venv_bin.exists():
        return str(venv_bin)
    return shutil.which("mitmdump")


def _resolved_api_base(request: Request) -> str:
    """采集机上报地址：显式配置优先，否则用请求到达后端的地址自动推导。

    这样后端跑在任意端口（如本地 18000）或经局域网访问时，插件都能正确回连，
    不会误报到被其它服务占用的 8000。
    """
    if settings.CAPTURE_API_BASE:
        return settings.CAPTURE_API_BASE.rstrip("/")
    return f"{str(request.base_url).rstrip('/')}/api/v1"


def _addon_command(session: CaptureSession, api_base: str | None = None) -> tuple[list[str], dict[str, str]]:
    # __file__ = <root>/backend/app/api/v1/capture.py → parents[4] = <root>
    root = Path(__file__).resolve().parents[4]
    addon = root / "mitm_addon" / "capture.py"
    if not addon.exists():
        raise AppError("采集插件文件不存在，请检查部署完整性", code=500, http_status=500)
    env = os.environ.copy()
    env.update(
        {
            "CAPTURE_ID": session.capture_id,
            "CAPTURE_PROJECT_ID": str(session.project_id or ""),
            "CAPTURE_APPLICATION_ID": str(session.application_id or ""),
            "CAPTURE_API_BASE": api_base or settings.CAPTURE_API_BASE or "http://127.0.0.1:18000/api/v1",
            "CAPTURE_API_TOKEN": settings.CAPTURE_API_TOKEN,
            "CAPTURE_BUFFER_DB": str(root / "data" / f"capture_{session.capture_id[:8]}.db"),
            "MAX_BODY_SIZE": str(settings.MAX_BODY_SIZE),
        }
    )
    cfg = session.config or {}
    for key, env_key in (
        ("domain_whitelist", "CAPTURE_DOMAIN_WHITELIST"),
        ("domain_blacklist", "CAPTURE_DOMAIN_BLACKLIST"),
        ("method_filter", "CAPTURE_METHOD_FILTER"),
        ("sensitive_keys", "CAPTURE_SENSITIVE_KEYS"),
    ):
        if key in cfg:
            import json

            env[env_key] = json.dumps(cfg[key], ensure_ascii=False)
    if "filter_static" in cfg:
        env["CAPTURE_FILTER_STATIC"] = str(bool(cfg["filter_static"])).lower()
    cmd = [
        find_mitmdump() or "mitmdump",
        "-s", str(addon),
        "--listen-port", str(session.proxy_port),
        "--set", "flow_detail=0",
    ]
    return cmd, env


@router.get("/sessions/{session_id}/command")
def preview_command(
    session_id: int, request: Request, db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """返回可复制到真机/独立机器执行的命令，不启动进程。"""
    session = repo.get(db, session_id)
    cmd, env = _addon_command(session, _resolved_api_base(request))
    safe_env = {k: ("***" if "TOKEN" in k else v) for k, v in env.items() if k.startswith("CAPTURE_")}
    proxy = f"http://127.0.0.1:{session.proxy_port}"
    # 会话绑定的应用端决定客户端接入方式：Android/iOS 原生、小程序、H5 各有不同步骤
    app = db.get(Application, session.application_id) if session.application_id else None
    client_type = app.app_type if app else None
    return ok({
        "command": " ".join(cmd),
        "env": safe_env,
        "proxy": proxy,
        "api_base": env.get("CAPTURE_API_BASE"),
        "client_type": client_type,
        "client_setup": client_profile_service.setup_guide(client_type, proxy),
        "client_setup_guides": {
            key: client_profile_service.setup_guide(key, proxy)
            for key in client_profile_service.CLIENT_TYPES
        },
    })


@router.post("/sessions/{session_id}/start")
def start_session(
    session_id: int, request: Request, db: Session = Depends(get_db),
    user: User = Depends(require_editor),
):
    session = repo.get(db, session_id)
    if session.status == "running":
        raise ConflictError("会话已在运行")
    if find_mitmdump() is None:
        raise AppError(
            "当前后端主机未找到 mitmdump，请先 pip install mitmproxy，或使用 /command 获取命令在采集机手动启动",
            code=503, http_status=503,
        )
    cmd, env = _addon_command(session, _resolved_api_base(request))
    log_dir = Path(settings.UPLOAD_DIR).parent / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"capture_{session.capture_id[:8]}.log"
    try:
        log_file = open(log_path, "ab", buffering=0)
        proc = subprocess.Popen(
            cmd, env=env, stdout=log_file, stderr=subprocess.STDOUT, cwd=str(Path(__file__).resolve().parents[4])
        )
    except Exception as exc:
        raise AppError(f"启动 mitmdump 失败: {exc}", code=500, http_status=500) from exc
    cfg = dict(session.config or {})
    cfg.update({"pid": proc.pid, "command": cmd, "log_file": str(log_path)})
    session.status = "running"
    session.started_at = utcnow()
    session.stopped_at = None
    session.error_message = ""
    session.config = cfg
    db.add(session)
    db.commit()
    audit_service.record(db, "capture.session.start", actor=user.username,
                         resource_type="capture_session", resource_id=session_id,
                         ip=request.client.host if request.client else "")
    return ok({
        "status": "running",
        "pid": proc.pid,
        "log_file": str(log_path),
        "api_base": env.get("CAPTURE_API_BASE"),
        "proxy": f"http://127.0.0.1:{session.proxy_port}",
    })


@router.post("/sessions/{session_id}/stop")
def stop_session(
    session_id: int, request: Request, db: Session = Depends(get_db),
    user: User = Depends(require_editor),
):
    session = repo.get(db, session_id)
    cfg = dict(session.config or {})
    pid = cfg.get("pid")
    if pid:
        try:
            os.kill(int(pid), 15)
        except ProcessLookupError:
            pass
        except PermissionError as exc:
            raise AppError(f"无权限停止进程 {pid}: {exc}", code=500, http_status=500) from exc
        cfg["pid"] = None
    session.status = "stopped"
    session.stopped_at = utcnow()
    session.config = cfg
    db.add(session)
    db.commit()
    audit_service.record(db, "capture.session.stop", actor=user.username,
                         resource_type="capture_session", resource_id=session_id,
                         ip=request.client.host if request.client else "")
    return ok(_serialize(session))


@router.get("/sessions/{session_id}/flows")
def session_flows(
    session_id: int, limit: int = 50, db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    session = repo.get(db, session_id)
    rows = (
        db.query(HttpFlow)
        .filter(HttpFlow.session_id == session.id, HttpFlow.is_deleted.is_(False))
        .order_by(HttpFlow.created_at.desc())
        .limit(min(limit, 200))
        .all()
    )
    return ok(
        [
            {
                "id": r.id, "flow_id": r.flow_id, "method": r.method, "url": r.url,
                "status": r.response_status, "duration_ms": r.duration_ms,
                "started_at": r.started_at, "endpoint_id": r.endpoint_id,
            }
            for r in rows
        ]
    )


@router.get("/ca-cert")
def ca_cert_info(_: User = Depends(get_current_user)):
    """mitmproxy CA 证书位置与安装说明（不返回证书私钥）。"""
    home = Path.home() / ".mitmproxy"
    return ok(
        {
            "cert_dir": str(home),
            "files": ["mitmproxy-ca-cert.pem", "mitmproxy-ca-cert.p12", "mitmproxy-ca-cert.cer"],
            "instructions": {
                key: meta["cert_setup"] for key, meta in client_profile_service.CLIENT_PROFILES.items()
            },
            "proxy_setup": {
                key: meta["proxy_setup"] for key, meta in client_profile_service.CLIENT_PROFILES.items()
            },
        }
    )


# ─── 采集插件上报（独立于用户认证，使用采集令牌） ──────────────────
@router.post("/flows/batch", dependencies=[Depends(verify_capture_token)])
def ingest_batch(payload: BatchIn, db: Session = Depends(get_db)):
    if not payload.flows:
        return ok({"inserted": 0, "duplicated": 0, "errors": 0, "endpoints_created": 0})
    if len(payload.flows) > 500:
        raise ValidationAppError("单次最多上报 500 条流量")
    result = flow_service.ingest_batch(db, payload.capture_id, payload.flows)
    return ok(result)


@router.get("/flows/batch/stats")
def capture_stats(
    db: Session = Depends(get_db), _: User = Depends(get_current_user)
):
    return ok(
        {
            "sessions": db.query(CaptureSession).filter(CaptureSession.is_deleted.is_(False)).count(),
            "running": db.query(CaptureSession).filter(
                CaptureSession.status == "running", CaptureSession.is_deleted.is_(False)
            ).count(),
            "flows": db.query(HttpFlow).filter(HttpFlow.is_deleted.is_(False)).count(),
        }
    )
