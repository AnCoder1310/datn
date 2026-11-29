"""Database enforcement for appointment and hold intervals across all writers."""

ACTIVE_APPOINTMENTS = ("pending", "in_progress")
CONFLICT = "sales_appointment_overlap"


def install_appointment_guards(conn):
    sqlite = conn.dialect.name == "sqlite"
    if not sqlite and conn.dialect.name != "postgresql":
        raise RuntimeError("Appointment guards require SQLite or PostgreSQL")

    appointments = "copilot_followup_tasks"
    holds = "sales_appointment_holds"
    now = "julianday('now')" if sqlite else "clock_timestamp()"

    def timestamp(expr):
        return f"julianday({expr})" if sqlite else expr

    def overlaps(table):
        return (
            f"{timestamp(f'{table}.starts_at')} < {timestamp('NEW.ends_at')} AND "
            f"{timestamp(f'{table}.ends_at')} > {timestamp('NEW.starts_at')}"
        )

    active = "'pending', 'in_progress'"
    if not sqlite:
        conn.exec_driver_sql("""
            CREATE TABLE IF NOT EXISTS sales_appointment_write_guards (advisor_id VARCHAR(120) PRIMARY KEY)
        """)
    for table, owner, enabled, columns in (
        (appointments, "owner_sales_id",
         f"NEW.item_type = 'appointment' AND NEW.status IN ({active}) AND NEW.starts_at IS NOT NULL AND NEW.ends_at IS NOT NULL",
         "owner_sales_id, item_type, status, starts_at, ends_at"),
        (holds, "advisor_id", f"{timestamp('NEW.expires_at')} > {now}",
         "advisor_id, starts_at, ends_at, expires_at"),
    ):
        name = f"sales_guard_{'appointment' if table == appointments else 'hold'}"
        skip_appointment = "AND a.id <> NEW.id" if table == appointments else """
            AND NOT (NEW.booking_id IS NOT NULL AND a.id = NEW.booking_id AND EXISTS (
                SELECT 1 FROM copilot_customers c WHERE c.id = a.customer_id AND c.auth_user_id = NEW.auth_user_id
            ))
        """
        skip_hold = "AND h.id <> NEW.id" if table == holds else ""
        checks = f"""
            EXISTS (SELECT 1 FROM {appointments} a WHERE a.owner_sales_id = NEW.{owner}
                AND a.item_type = 'appointment' AND a.status IN ({active})
                {skip_appointment} AND {overlaps('a')})
            OR EXISTS (SELECT 1 FROM {holds} h WHERE h.advisor_id = NEW.{owner}
                AND {timestamp('h.expires_at')} > {now}
                {skip_hold} AND {overlaps('h')})
        """
        if sqlite:
            for suffix, operation in (("insert", "INSERT"), ("update", f"UPDATE OF {columns}")):
                conn.exec_driver_sql(f"DROP TRIGGER IF EXISTS {name}_{suffix}")
                conn.exec_driver_sql(f"""
                    CREATE TRIGGER {name}_{suffix} BEFORE {operation} ON {table}
                    FOR EACH ROW WHEN {enabled}
                    BEGIN
                        SELECT RAISE(ABORT, '{CONFLICT}') WHERE {checks};
                    END
                """)
        else:
            conn.exec_driver_sql(f"""
                CREATE OR REPLACE FUNCTION {name}() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN
                    IF {enabled} THEN
                        -- A real row write serializes even clients using snapshot isolation.
                        INSERT INTO sales_appointment_write_guards (advisor_id) VALUES (NEW.{owner})
                        ON CONFLICT (advisor_id) DO UPDATE SET advisor_id = EXCLUDED.advisor_id;
                        IF {checks} THEN
                            RAISE EXCEPTION '{CONFLICT}' USING ERRCODE = '23P01';
                        END IF;
                    END IF;
                    RETURN NEW;
                END;
                $$
            """)
            conn.exec_driver_sql(f"DROP TRIGGER IF EXISTS {name} ON {table}")
            conn.exec_driver_sql(f"""
                CREATE TRIGGER {name} BEFORE INSERT OR UPDATE OF {columns} ON {table}
                FOR EACH ROW EXECUTE FUNCTION {name}()
            """)
