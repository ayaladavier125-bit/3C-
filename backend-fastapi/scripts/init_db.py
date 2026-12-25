"""一键导入 contracts/mysql_schema.sql 与 sample_mysql_seed.sql 至本地 MySQL。"""
from pathlib import Path
import sys

import pymysql
from pymysql.constants import CLIENT

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings  # noqa: E402


def execute_sql_file(cursor, sql_path: Path) -> None:
    sql_text = sql_path.read_text(encoding="utf-8")
    cursor.execute(sql_text)
    while cursor.nextset():
        pass


def main() -> None:
    settings = get_settings()
    contracts_dir = ROOT.parent / "contracts"
    schema_file = contracts_dir / "mysql_schema.sql"
    seed_file = contracts_dir / "sample_mysql_seed.sql"

    if not schema_file.exists() or not seed_file.exists():
        raise FileNotFoundError(f"未在 {contracts_dir} 找到 mysql_schema.sql 或 sample_mysql_seed.sql")

    conn = pymysql.connect(
        host=settings.mysql_host,
        port=settings.mysql_port,
        user=settings.mysql_user,
        password=settings.mysql_password,
        charset="utf8mb4",
        client_flag=CLIENT.MULTI_STATEMENTS,
        autocommit=False,
    )
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{settings.mysql_database}` "
                "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_as_cs;"
            )
            cur.execute(f"USE `{settings.mysql_database}`;")
            print(f"[1/2] 正在导入建表契约: {schema_file.name} ...")
            execute_sql_file(cur, schema_file)
            conn.commit()

            print(f"[2/2] 正在导入模拟种子库: {seed_file.name} ...")
            execute_sql_file(cur, seed_file)
            conn.commit()

            cur.execute("SHOW TABLES;")
            tables = [row[0] for row in cur.fetchall()]
            print(f"导入完成！当前数据库 `{settings.mysql_database}` 共 {len(tables)} 张表：")
            for tbl in tables:
                cur.execute(f"SELECT COUNT(*) FROM `{tbl}`;")
                cnt = cur.fetchone()[0]
                print(f"  - {tbl}: {cnt} 行")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
