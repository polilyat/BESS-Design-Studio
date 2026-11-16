from ..chat_media import Attachment


def metadata(conn, run_id, *, submitted_only=False):
    return conn.execute(
        """SELECT name,mime,octet_length(content) size,sha256 FROM chat_attachments
           WHERE run_id=%s AND (NOT %s OR source_url IS NULL) ORDER BY ordinal""",
        (run_id, submitted_only),
    ).fetchall()


def files(conn, run_id, *, submitted_only=False):
    rows = conn.execute(
        "SELECT name,mime,content FROM chat_attachments WHERE run_id=%s AND (NOT %s OR source_url IS NULL) ORDER BY ordinal",
        (run_id, submitted_only),
    ).fetchall()
    return [Attachment(row["name"], row["mime"], row["content"]) for row in rows]


def store(conn, run_id, attachments, *, offset=0, sources=None):
    for index, attachment in enumerate(attachments, offset):
        item = attachment.metadata()
        conn.execute("""INSERT INTO chat_attachments (run_id,ordinal,name,mime,sha256,content,source_url)
                        VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                     (run_id, index, item["name"], item["mime"], item["sha256"], attachment.data,
                      sources[item["sha256"]] if sources is not None else None))
