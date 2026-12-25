"""Phase 1 幂等增量迁移脚本：扩展 ods_competitor_prices 3 个可空字段并同步 ck_price 约束。

严格对齐 contracts/mysql_schema.sql，不清空、不破坏任何既有数据，支持重复执行。
"""
from pathlib import Path
import sys

import pymysql

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings  # noqa: E402


EXPECTED_COLUMNS = [
    (
        "list_price_amount",
        "ADD COLUMN `list_price_amount` DECIMAL(12,2) NULL COMMENT '划线原价|原币，非负' AFTER `converted_currency`",
    ),
    (
        "discount_rate",
        "ADD COLUMN `discount_rate` DECIMAL(6,4) NULL COMMENT '折扣率|0–1，如 0.2000 表示 8 折' AFTER `list_price_amount`",
    ),
    (
        "promo_tag",
        "ADD COLUMN `promo_tag` VARCHAR(128) NULL COMMENT '营销标签|Coupon/Deal/Prime 等' AFTER `discount_rate`",
    ),
]

TARGET_CK_PRICE_SQL = """
CONSTRAINT ck_price CHECK (
    price_amount >= 0 AND data_source IN ('mock_seed','collector_fact')
    AND (list_price_amount IS NULL OR list_price_amount >= 0)
    AND (discount_rate IS NULL OR discount_rate BETWEEN 0 AND 1)
    AND ((fx_rate IS NULL AND converted_amount IS NULL AND converted_currency IS NULL)
      OR (fx_rate IS NOT NULL AND fx_rate > 0 AND converted_amount IS NOT NULL
          AND converted_amount = ROUND(price_amount * fx_rate, 2) AND converted_currency IS NOT NULL
          AND (original_currency <> converted_currency OR fx_rate = 1)))
)
""".strip()


def migrate() -> None:
    settings = get_settings()
    conn = pymysql.connect(
        host=settings.mysql_host,
        port=settings.mysql_port,
        user=settings.mysql_user,
        password=settings.mysql_password,
        database=settings.mysql_database,
        charset="utf8mb4",
        autocommit=False,
    )
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM `ods_competitor_prices`;")
            before_count = int(cur.fetchone()[0])
            print(f"[Phase 1 Migration] 目标库 `{settings.mysql_database}`，迁移前 ods_competitor_prices 行数: {before_count}")

            cur.execute(
                """
                SELECT COLUMN_NAME
                FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_SCHEMA = %s AND TABLE_NAME = 'ods_competitor_prices';
                """,
                (settings.mysql_database,),
            )
            existing_cols = {row[0] for row in cur.fetchall()}

            added_cols: list[str] = []
            for col_name, alter_clause in EXPECTED_COLUMNS:
                if col_name not in existing_cols:
                    cur.execute(f"ALTER TABLE `ods_competitor_prices` {alter_clause};")
                    added_cols.append(col_name)
                    print(f"  + 已新增列: {col_name}")
                else:
                    print(f"  = 列已存在，跳过: {col_name}")

            # 同步 CHECK 约束 ck_price（对齐 contracts/mysql_schema.sql）
            cur.execute(
                """
                SELECT CONSTRAINT_NAME, CHECK_CLAUSE
                FROM INFORMATION_SCHEMA.CHECK_CONSTRAINTS
                WHERE CONSTRAINT_SCHEMA = %s AND CONSTRAINT_NAME = 'ck_price';
                """,
                (settings.mysql_database,),
            )
            row = cur.fetchone()
            need_update_ck = True
            if row and "list_price_amount" in row[1] and "discount_rate" in row[1]:
                need_update_ck = False
                print("  = CHECK 约束 ck_price 已包含新字段校验，跳过")

            if need_update_ck:
                if row:
                    cur.execute(
                        f"ALTER TABLE `ods_competitor_prices` DROP CHECK `ck_price`, ADD {TARGET_CK_PRICE_SQL};"
                    )
                    print("  + 已重建并同步 CHECK 约束: ck_price")
                else:
                    cur.execute(
                        f"ALTER TABLE `ods_competitor_prices` ADD {TARGET_CK_PRICE_SQL};"
                    )
                    print("  + 已创建 CHECK 约束: ck_price")

            conn.commit()

            cur.execute("SELECT COUNT(*) FROM `ods_competitor_prices`;")
            after_count = int(cur.fetchone()[0])
            cur.execute("SHOW COLUMNS FROM `ods_competitor_prices`;")
            final_cols = [r[0] for r in cur.fetchall()]
            print(f"[Phase 1 Migration] 迁移完成！行数保持: {before_count} -> {after_count}")
            print(f"[Phase 1 Migration] 当前字段 ({len(final_cols)}): {final_cols}")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
