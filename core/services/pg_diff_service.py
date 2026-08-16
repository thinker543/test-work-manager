# core/services/pg_diff_service.py — PG 数据表变更比对服务
import json
import psycopg2
from psycopg2.extras import RealDictCursor
from typing import Dict, List, Any, Optional


class PgDiffService:
    """PostgreSQL 数据表变更比对服务（从 PgOpDiffDemo 改造）"""

    @staticmethod
    def test_connection(db_conf: dict) -> dict:
        """测试数据库连接"""
        try:
            conn = psycopg2.connect(**db_conf)
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute("SELECT version();")
                version = cur.fetchone()[0]
            conn.close()
            return {"ok": True, "version": version}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    @staticmethod
    def list_tables(db_conf: dict, schema: str = "public") -> List[str]:
        """获取数据库所有表名"""
        conn = psycopg2.connect(**db_conf)
        conn.autocommit = True
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT table_name FROM information_schema.tables
                    WHERE table_schema = %s ORDER BY table_name;
                """, (schema,))
                return [row[0] for row in cur.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def get_table_columns(db_conf: dict, table: str, schema: str = "public") -> List[dict]:
        """获取表的列信息"""
        conn = psycopg2.connect(**db_conf)
        conn.autocommit = True
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT column_name, data_type, is_nullable
                    FROM information_schema.columns
                    WHERE table_schema = %s AND table_name = %s
                    ORDER BY ordinal_position;
                """, (schema, table))
                return [{"name": r[0], "type": r[1], "nullable": r[2] == "YES"} for r in cur.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def _get_db_now(conn) -> str:
        with conn.cursor() as cur:
            cur.execute("SELECT now()::timestamp;")
            return str(cur.fetchone()[0])

    @staticmethod
    def _get_single_table_snapshot(conn, schema: str, table: str, pk_col: str, t_filter: str) -> Dict[str, Any]:
        full_name = f'"{schema}"."{table}"'
        with conn.cursor() as cur:
            cur.execute(f'SELECT count(*) AS cnt, max("{pk_col}") AS max_pk FROM {full_name};')
            cnt, max_pk = cur.fetchone()

        id_map: Dict[Any, int] = {}
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            sql = f'''
                SELECT "{pk_col}" as pk_val, deleted
                FROM {full_name}
                WHERE update_time >= %s
            '''
            cur.execute(sql, (t_filter,))
            rows = cur.fetchall()
            for r in rows:
                id_map[r["pk_val"]] = r["deleted"]

        return {
            "schema": schema,
            "table": table,
            "pk_column": pk_col,
            "count": cnt,
            "max_pk": max_pk,
            "id_map": {str(k): v for k, v in id_map.items()},
        }

    @staticmethod
    def take_pre_snapshot(db_conf: dict, watch_tables: List[dict]) -> dict:
        """采集操作前快照"""
        conn = psycopg2.connect(**db_conf)
        conn.autocommit = True
        try:
            t_pre = PgDiffService._get_db_now(conn)
            snapshots = {}
            for wt in watch_tables:
                table = wt["table"]
                pk = wt["pk"]
                snap = PgDiffService._get_single_table_snapshot(conn, "public", table, pk, t_pre)
                snapshots[f"public.{table}"] = snap

            return {
                "t_pre": t_pre,
                "snapshots": snapshots,
            }
        finally:
            conn.close()

    @staticmethod
    def take_post_snapshot(db_conf: dict, watch_tables: List[dict], t_pre: str) -> dict:
        """采集操作后快照（复用前快照时间过滤）"""
        conn = psycopg2.connect(**db_conf)
        conn.autocommit = True
        try:
            snapshots = {}
            for wt in watch_tables:
                table = wt["table"]
                pk = wt["pk"]
                snap = PgDiffService._get_single_table_snapshot(conn, "public", table, pk, t_pre)
                snapshots[f"public.{table}"] = snap

            return {"snapshots": snapshots}
        finally:
            conn.close()

    @staticmethod
    def generate_report(snapshot_pre: dict, snapshot_post: dict) -> dict:
        """比对前后快照，生成报告"""
        pre_snaps = snapshot_pre["snapshots"]
        post_snaps = snapshot_post["snapshots"]

        report = {}
        for table_key in pre_snaps.keys():
            pre = pre_snaps[table_key]
            post = post_snaps[table_key]

            pre_id_set = set(pre["id_map"].keys())
            post_id_set = set(post["id_map"].keys())

            insert_ids = list(post_id_set - pre_id_set)
            insert_cnt = len(insert_ids)

            soft_del_ids = []
            recover_ids = []
            state_change_ids = []
            normal_update_ids = []

            for pid in (pre_id_set & post_id_set):
                old_del = int(pre["id_map"][pid])
                new_del = int(post["id_map"][pid])
                if old_del == 0 and new_del == 1:
                    soft_del_ids.append(pid)
                elif old_del == 1 and new_del == 0:
                    recover_ids.append(pid)
                elif old_del != new_del:
                    state_change_ids.append(pid)
                else:
                    normal_update_ids.append(pid)

            physical_del_cnt = max(0, pre["count"] - post["count"])

            has_change = any([
                insert_cnt, len(soft_del_ids), len(recover_ids),
                len(state_change_ids), len(normal_update_ids), physical_del_cnt
            ])

            report[table_key] = {
                "has_change": has_change,
                "pre_count": pre["count"],
                "post_count": post["count"],
                "insert_cnt": insert_cnt,
                "soft_del_cnt": len(soft_del_ids),
                "recover_cnt": len(recover_ids),
                "deleted_state_change_cnt": len(state_change_ids),
                "normal_update_cnt": len(normal_update_ids),
                "physical_del_cnt": physical_del_cnt,
                "insert_ids": insert_ids,
                "soft_del_ids": soft_del_ids,
                "recover_ids": recover_ids,
                "state_change_ids": state_change_ids,
                "normal_update_ids": normal_update_ids,
            }

        return report
