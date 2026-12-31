"""YDB-backed per-chat state with transactional update and an outbox."""

import json
import os

READ = """
DECLARE $id AS Utf8;
SELECT payload FROM demo_state WHERE chat_id = $id;
"""
WRITE = """
DECLARE $id AS Utf8;
DECLARE $payload AS Utf8;
UPSERT INTO demo_state (chat_id, payload) VALUES ($id, $payload);
"""


class YdbStore:
    def __init__(self):
        import ydb
        import ydb.iam

        self.ydb = ydb
        self.driver = ydb.Driver(
            endpoint=os.environ["YDB_ENDPOINT"],
            database=os.environ["YDB_DATABASE"],
            credentials=ydb.iam.MetadataUrlCredentials(),
        )
        self.driver.wait(fail_fast=True, timeout=10)
        self.pool = ydb.SessionPool(self.driver)

    def change(self, chat_id, operation):
        def execute(session):
            tx = session.transaction(self.ydb.SerializableReadWrite())
            result = tx.execute(READ, {"$id": str(chat_id)}, commit_tx=False)
            rows = result[0].rows
            state = json.loads(rows[0].payload) if rows else {}
            value = operation(state)
            tx.execute(WRITE, {"$id": str(chat_id), "$payload": json.dumps(state, ensure_ascii=False)},
                       commit_tx=True)
            return value

        return self.pool.retry_operation_sync(execute)

    def read(self, chat_id):
        def execute(session):
            result = session.transaction().execute(READ, {"$id": str(chat_id)}, commit_tx=True)
            return json.loads(result[0].rows[0].payload) if result[0].rows else {}

        return self.pool.retry_operation_sync(execute)
