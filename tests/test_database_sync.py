import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import psycopg2

import database


class FakeCloudCursor:
    def __init__(self, fail_on_execute=False):
        self.fail_on_execute = fail_on_execute
        self.executed = []

    def execute(self, query, params):
        if self.fail_on_execute:
            raise psycopg2.OperationalError("simulated cloud connection failure")
        self.executed.append((query, params))


class FakeCloudConnection:
    def __init__(self, fail_on_execute=False, fail_on_commit=False):
        self.fake_cursor = FakeCloudCursor(fail_on_execute)
        self.fail_on_commit = fail_on_commit
        self.commits = 0
        self.rollbacks = 0
        self.closed = False

    def cursor(self):
        return self.fake_cursor

    def commit(self):
        if self.fail_on_commit:
            raise psycopg2.OperationalError("simulated cloud commit failure")
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


class PendingTelemetrySyncTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "backup.db"
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                """
                CREATE TABLE telemetria_backup (
                    id INTEGER PRIMARY KEY,
                    timestamp TEXT,
                    machine_name TEXT,
                    pressure_bar REAL,
                    pressure_sink_bar REAL,
                    separator_filter_dp REAL,
                    temperature_c REAL,
                    run_hours REAL,
                    operating_state TEXT,
                    shutdown_code INTEGER,
                    warnings TEXT
                )
                """
            )
            connection.executemany(
                """
                INSERT INTO telemetria_backup
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        9,
                        "2026-01-02 00:00:00",
                        "SULLAIR_COMPRESSOR",
                        7,
                        8,
                        1,
                        80,
                        10,
                        "LOAD",
                        0,
                        "[]",
                    ),
                    (
                        3,
                        "2026-01-01 00:00:00",
                        "AERCOM_22P",
                        7,
                        8,
                        1,
                        80,
                        10,
                        "LOAD",
                        0,
                        "[]",
                    ),
                ],
            )
            connection.commit()
        finally:
            connection.close()
        self.db_path_patch = patch.object(database, "DB_LOCAL_NAME", str(self.database_path))
        self.db_path_patch.start()
        self.addCleanup(self.db_path_patch.stop)

    def tearDown(self):
        self.temp_dir.cleanup()

    def _pending_ids(self):
        connection = sqlite3.connect(self.database_path)
        try:
            return [
                row[0]
                for row in connection.execute(
                    "SELECT id FROM telemetria_backup ORDER BY id"
                )
            ]
        finally:
            connection.close()

    def test_sync_keeps_rows_after_cloud_error_and_stops_batch(self):
        cloud = FakeCloudConnection(fail_on_execute=True)
        with patch.object(database, "get_cloud_connection", return_value=cloud):
            database.sincronizar_datos_pendientes()

        self.assertEqual(self._pending_ids(), [3, 9])
        self.assertEqual(cloud.rollbacks, 1)
        self.assertEqual(cloud.commits, 0)
        self.assertEqual(len(cloud.fake_cursor.executed), 0)

    def test_sync_keeps_rows_when_cloud_commit_fails(self):
        cloud = FakeCloudConnection(fail_on_commit=True)
        with patch.object(database, "get_cloud_connection", return_value=cloud):
            database.sincronizar_datos_pendientes()

        self.assertEqual(self._pending_ids(), [3, 9])
        self.assertEqual(cloud.rollbacks, 1)

    def test_sync_orders_rows_and_deletes_only_after_each_cloud_commit(self):
        cloud = FakeCloudConnection()
        with patch.object(database, "get_cloud_connection", return_value=cloud):
            database.sincronizar_datos_pendientes()

        synced_names = [params[1] for _, params in cloud.fake_cursor.executed]
        self.assertEqual(synced_names, ["AERCOM_22P", "SULLAIR_COMPRESSOR"])
        self.assertEqual(cloud.commits, 2)
        self.assertEqual(self._pending_ids(), [])
        self.assertTrue(
            all("current_amps" not in query for query, _ in cloud.fake_cursor.executed)
        )


if __name__ == "__main__":
    unittest.main()
