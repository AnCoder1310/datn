"""Add dismiss timestamps without rewriting or deleting existing notifications."""

from sqlalchemy import inspect, text


def add_notification_dismissal(connection, table_name):
    # Run under the sales schema lock, alongside the existing additive migrations.
    if "dismissed_at" in {column["name"] for column in inspect(connection).get_columns(table_name)}:
        return
    table = connection.dialect.identifier_preparer.quote(table_name)
    timestamp = "TIMESTAMP WITH TIME ZONE" if connection.dialect.name == "postgresql" else "DATETIME"
    connection.execute(text(f"ALTER TABLE {table} ADD COLUMN dismissed_at {timestamp}"))
