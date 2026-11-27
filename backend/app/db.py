from psycopg_pool import ConnectionPool

from . import config

pool = ConnectionPool(config.DATABASE_URL, min_size=2, max_size=10, open=False,
                      kwargs={"autocommit": False})


def init_schema(path):
    with open(path, encoding="utf-8") as fh, pool.connection() as c:
        c.execute(fh.read())
