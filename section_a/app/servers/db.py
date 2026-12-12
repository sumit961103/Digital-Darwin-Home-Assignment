import os
import sqlite3
from contextlib import closing
from pathlib import Path


def query(sql, *parameters):
    path = Path(os.environ["DATA_DB"]).resolve()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute(sql, parameters)]
