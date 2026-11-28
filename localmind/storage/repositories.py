from dataclasses import asdict

from localmind.core.config import Config, OLLAMA_ENDPOINT

NOW = "STRFTIME('%Y-%m-%d %H:%M:%f', 'now')"


class Repository:
    def __init__(self, connection):
        self.db = connection

    def conversations(self):
        return self.db.execute(
            "SELECT * FROM conversations ORDER BY updated_at DESC, id DESC"
        ).fetchall()

    def create_conversation(self, model=""):
        with self.db:
            return self._insert_conversation(model)

    def _insert_conversation(self, model):
        return self.db.execute(
            f"INSERT INTO conversations(title, model, updated_at) VALUES ('New chat', ?, {NOW})",
            (model,),
        ).lastrowid

    def rename(self, chat_id, title):
        with self.db:
            self.db.execute("UPDATE conversations SET title = ? WHERE id = ?", (title, chat_id))

    def delete(self, chat_id):
        with self.db:
            self.db.execute("DELETE FROM conversations WHERE id = ?", (chat_id,))

    def set_model(self, chat_id, model):
        with self.db:
            self.db.execute("UPDATE conversations SET model = ? WHERE id = ?", (model, chat_id))

    def messages(self, chat_id, limit=-1):
        return self.db.execute(
            """SELECT * FROM (SELECT * FROM messages WHERE conversation_id = ?
               ORDER BY id DESC LIMIT ?) ORDER BY id""",
            (chat_id, limit),
        ).fetchall()

    def older_messages(self, chat_id, before_id, limit):
        return self.db.execute(
            """SELECT * FROM (SELECT * FROM messages WHERE conversation_id = ? AND id < ?
               ORDER BY id DESC LIMIT ?) ORDER BY id""",
            (chat_id, before_id, limit),
        ).fetchall()

    def context_messages(self, chat_id, limit, char_limit):
        # Keep one extra character so oversized messages still fail the budget check.
        return self.db.execute(
            """SELECT id, role,
                      CASE WHEN INSTR(content, CHAR(0)) = 0 THEN SUBSTR(content, 1, ?) ELSE content END AS content
               FROM
               (SELECT id, role, content FROM messages WHERE conversation_id = ?
                ORDER BY id DESC LIMIT ?) ORDER BY id""",
            (char_limit + 1, chat_id, limit),
        ).fetchall()

    def add_user(self, chat_id, content, model):
        with self.db:
            if chat_id is None:
                chat_id = self._insert_conversation(model)
            self.db.execute(
                f"""UPDATE conversations SET model = ?, updated_at = {NOW},
                    title = CASE WHEN title = 'New chat' AND NOT EXISTS
                    (SELECT 1 FROM messages WHERE conversation_id = ?) THEN ? ELSE title END
                    WHERE id = ?""",
                (model, chat_id, " ".join(content.split())[:64], chat_id),
            )
            self.db.execute(
                "INSERT INTO messages(conversation_id, role, content) VALUES (?, 'user', ?)",
                (chat_id, content),
            )
        return chat_id

    def save_reply(self, chat_id, content, model, replace_id=None):
        with self.db:
            if replace_id is not None:
                self.db.execute(
                    "DELETE FROM messages WHERE id = ? AND conversation_id = ? AND role = 'assistant'",
                    (replace_id, chat_id),
                )
            self.db.execute(
                "INSERT INTO messages(conversation_id, role, content) VALUES (?, 'assistant', ?)",
                (chat_id, content),
            )
            self.db.execute(
                f"UPDATE conversations SET model = ?, updated_at = {NOW} WHERE id = ?",
                (model, chat_id),
            )

    def memories(self, enabled_only=False):
        query = "SELECT * FROM memories"
        if enabled_only:
            query += " WHERE enabled = 1"
        return self.db.execute(query + " ORDER BY id").fetchall()

    def save_memory(self, content, enabled, memory_id=None):
        with self.db:
            if memory_id is None:
                return self.db.execute(
                    "INSERT INTO memories(content, enabled) VALUES (?, ?)", (content, enabled)
                ).lastrowid
            self.db.execute(
                f"UPDATE memories SET content = ?, enabled = ?, updated_at = {NOW} WHERE id = ?",
                (content, enabled, memory_id),
            )
            return memory_id

    def delete_memory(self, memory_id):
        with self.db:
            self.db.execute("DELETE FROM memories WHERE id = ?", (memory_id,))

    def config(self):
        settings = dict(self.db.execute("SELECT key, value FROM settings"))
        settings["endpoint"] = OLLAMA_ENDPOINT
        return Config.from_settings(settings)

    def save_config(self, config):
        with self.db:
            self.db.executemany(
                "INSERT INTO settings VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                [(key, str(value)) for key, value in asdict(config).items()],
            )
