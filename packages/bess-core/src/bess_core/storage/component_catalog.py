"""PostgreSQL storage for project drafts and reviewed component versions."""

from psycopg.types.json import Jsonb

from ..models import DesignError


def save(conn, project_id, definitions):
    for definition in definitions:
        conn.execute("""INSERT INTO component_versions(project_id,version,definition)
                     VALUES (%s,%s,%s) ON CONFLICT DO NOTHING""",
                     (project_id, definition["version"], Jsonb(definition)))


def search(conn, project_id, query="", *, limit=60):
    return conn.execute("""SELECT definition, approved_by IS NOT NULL AS approved, project_id=%s AS owned
        FROM component_versions WHERE (project_id=%s OR approved_by IS NOT NULL)
        AND (%s='' OR strpos(lower(definition->>'name'),lower(%s))>0
                  OR strpos(lower(definition->>'kind'),lower(%s))>0
                  OR strpos(lower(definition->>'code'),lower(%s))>0
                  OR strpos(lower(definition->>'description'),lower(%s))>0
                  OR strpos(lower(definition->>'material'),lower(%s))>0
                  OR strpos(lower(definition->>'purpose'),lower(%s))>0)
        ORDER BY owned DESC, approved DESC, version LIMIT %s""",
        (project_id, project_id, query, query, query, query, query, query, query, limit)).fetchall()


def find(conn, project_id, version):
    row = conn.execute("""SELECT definition FROM component_versions WHERE version=%s
        AND (project_id=%s OR approved_by IS NOT NULL) ORDER BY (project_id=%s) DESC LIMIT 1""",
                       (version, project_id, project_id)).fetchone()
    if row is None:
        raise DesignError("unknown_component", "Không tìm thấy phiên bản linh kiện trong kho.")
    return row["definition"]


def reviewed(conn, *, limit=400):
    return [row["definition"] for row in conn.execute("""SELECT DISTINCT ON (version) definition
        FROM component_versions WHERE approved_by IS NOT NULL ORDER BY version LIMIT %s""", (limit,))]


def publish(conn, project_id, version, reviewer):
    row = conn.execute("""UPDATE component_versions SET approved_by=COALESCE(approved_by,%s)
                          WHERE project_id=%s AND version=%s RETURNING definition""",
                       (reviewer, project_id, version)).fetchone()
    if not row:
        raise DesignError("unknown_component", "Không tìm thấy phiên bản linh kiện trong dự án.")
    return {"definition": row["definition"], "approved": True, "owned": True}
