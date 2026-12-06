from flask import Blueprint, jsonify

from ..access import PUBLIC, access
from ..db import engine
from sqlalchemy import text

bp = Blueprint("health", __name__)


@bp.get("/healthz")
@access(PUBLIC)
def healthz():
    with engine().connect() as conn:
        conn.execute(text("SELECT 1"))
    return jsonify(status="ok")
