import json
import logging
from datetime import datetime, date
from typing import Optional

import asyncpg

from config_copy import (
    DATABASE_URL,
    EXPECTED_SUBSCRIBER_DDL_COLUMNS,
    EXPECTED_SUPPORT_TICKET_DDL_COLUMNS,
    IST,
    _parse_bool_flag,
    generate_ticket_id,
    parse_payload_dict,
    record_to_dict,
    resolve_bullion_key,
)

logger = logging.getLogger("aura_bot.db")

DB_POOL: Optional[asyncpg.Pool] = None
SUBSCRIBERS_COLUMNS: set[str] = set()
HAS_LOCALITY_COLUMN: bool = False


async def get_db_pool() -> asyncpg.Pool:
    global DB_POOL
    if DB_POOL is None:
        DB_POOL = await asyncpg.create_pool(
            dsn=DATABASE_URL,
            min_size=1,
            max_size=5,
            command_timeout=30,
        )
    return DB_POOL


async def _fetch_subscribers_columns(conn: asyncpg.Connection) -> set[str]:
    rows = await conn.fetch(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'subscribers'
        """
    )
    return {r["column_name"] for r in rows}


async def _reconcile_subscribers_columns(conn: asyncpg.Connection) -> set[str]:
    cols = await _fetch_subscribers_columns(conn)
    for col_name, col_ddl in EXPECTED_SUBSCRIBER_DDL_COLUMNS:
        if col_name not in cols:
            await conn.execute(f"ALTER TABLE subscribers ADD COLUMN IF NOT EXISTS {col_name} {col_ddl}")
    cols = await _fetch_subscribers_columns(conn)
    if "language" in cols and "preferred_language" in cols:
        await conn.execute(
            """
            UPDATE subscribers
            SET preferred_language = COALESCE(NULLIF(preferred_language, ''), language, 'en')
            WHERE preferred_language IS NULL OR preferred_language = ''
            """
        )
    if "location" in cols and "city" in cols:
        await conn.execute(
            """
            UPDATE subscribers
            SET city = COALESCE(NULLIF(city, ''), location)
            WHERE (city IS NULL OR city = '') AND location IS NOT NULL
            """
        )
    return cols


async def _reconcile_support_tickets_columns(conn: asyncpg.Connection) -> None:
    ticket_cols_rows = await conn.fetch(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'support_tickets'
        """
    )
    ticket_cols = {r["column_name"] for r in ticket_cols_rows}
    for col_name, col_ddl in EXPECTED_SUPPORT_TICKET_DDL_COLUMNS:
        if col_name not in ticket_cols:
            await conn.execute(f"ALTER TABLE support_tickets ADD COLUMN IF NOT EXISTS {col_name} {col_ddl}")
    if "user_id" in ticket_cols:
        try:
            await conn.execute("ALTER TABLE support_tickets ALTER COLUMN user_id DROP NOT NULL")
        except Exception as exc:
            logger.debug("Could not drop NOT NULL on legacy support_tickets.user_id: %s", exc)


async def ensure_subscribers_schema() -> set[str]:
    global SUBSCRIBERS_COLUMNS, HAS_LOCALITY_COLUMN
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS subscribers (
                telegram_id BIGINT PRIMARY KEY,
                first_name TEXT,
                username TEXT,
                preferred_language VARCHAR(8) DEFAULT 'en',
                dob VARCHAR(20),
                locality TEXT,
                city TEXT,
                rasi VARCHAR(32),
                show_gold_silver BOOLEAN DEFAULT TRUE,
                show_weather BOOLEAN DEFAULT TRUE,
                frequency SMALLINT DEFAULT 1,
                is_active BOOLEAN DEFAULT TRUE,
                consent_given_at TIMESTAMPTZ DEFAULT NOW(),
                created_at TIMESTAMPTZ DEFAULT NOW(),
                updated_at TIMESTAMPTZ DEFAULT NOW()
            )
            """
        )
        cols = await _reconcile_subscribers_columns(conn)

        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS daily_deliveries (
                id BIGSERIAL PRIMARY KEY,
                telegram_id BIGINT NOT NULL,
                delivery_date DATE NOT NULL,
                slot_no SMALLINT NOT NULL DEFAULT 1,
                message_id BIGINT,
                sent_at TIMESTAMPTZ DEFAULT NOW(),
                status VARCHAR(32) DEFAULT 'sent',
                error_detail TEXT,
                UNIQUE (telegram_id, delivery_date, slot_no)
            )
            """
        )
        await conn.execute(
            "ALTER TABLE daily_deliveries ADD COLUMN IF NOT EXISTS message_id BIGINT"
        )

        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS support_tickets (
                id BIGSERIAL PRIMARY KEY,
                ticket_id VARCHAR(32) UNIQUE NOT NULL,
                telegram_id BIGINT NOT NULL,
                preferred_language VARCHAR(16) DEFAULT 'en',
                category VARCHAR(64) DEFAULT 'help_feedback',
                message_text TEXT NOT NULL,
                status VARCHAR(24) DEFAULT 'open',
                email_dispatched BOOLEAN DEFAULT FALSE,
                created_at TIMESTAMPTZ DEFAULT NOW(),
                closed_at TIMESTAMPTZ
            )
            """
        )
        await _reconcile_support_tickets_columns(conn)

        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS daily_shared_cache (
                cache_date DATE NOT NULL,
                category VARCHAR(32) NOT NULL,
                cache_key VARCHAR(64) NOT NULL,
                payload_json JSONB NOT NULL,
                updated_at TIMESTAMPTZ DEFAULT NOW(),
                PRIMARY KEY (cache_date, category, cache_key)
            )
            """
        )

        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS locality_geocache (
                locality_key VARCHAR(128) PRIMARY KEY,
                raw_query TEXT NOT NULL,
                resolved_name TEXT,
                lat DOUBLE PRECISION NOT NULL,
                lon DOUBLE PRECISION NOT NULL,
                updated_at TIMESTAMPTZ DEFAULT NOW()
            )
            """
        )

        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS feedback_events (
                id BIGSERIAL PRIMARY KEY,
                telegram_id BIGINT NOT NULL,
                delivery_date DATE NOT NULL,
                rating_code VARCHAR(32) NOT NULL,
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
            """
        )

    SUBSCRIBERS_COLUMNS = set(cols)
    HAS_LOCALITY_COLUMN = "locality" in SUBSCRIBERS_COLUMNS
    return SUBSCRIBERS_COLUMNS


async def get_cached_geocode(locality_key: str) -> Optional[tuple[float, float, Optional[str]]]:
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT lat, lon, resolved_name FROM locality_geocache WHERE locality_key = $1",
                (locality_key or "").strip().lower(),
            )
            if row:
                return float(row["lat"]), float(row["lon"]), row["resolved_name"]
    except Exception as exc:
        logger.warning("get_cached_geocode failed for %r: %s", locality_key, exc)
    return None


async def upsert_cached_geocode(
    locality_key: str,
    raw_query: str,
    lat: float,
    lon: float,
    resolved_name: Optional[str] = None,
) -> None:
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO locality_geocache (locality_key, raw_query, resolved_name, lat, lon, updated_at)
                VALUES ($1, $2, $3, $4, $5, NOW())
                ON CONFLICT (locality_key) DO UPDATE SET
                    raw_query = EXCLUDED.raw_query,
                    resolved_name = COALESCE(EXCLUDED.resolved_name, locality_geocache.resolved_name),
                    lat = EXCLUDED.lat,
                    lon = EXCLUDED.lon,
                    updated_at = NOW()
                """,
                (locality_key or "").strip().lower(),
                raw_query,
                resolved_name,
                float(lat),
                float(lon),
            )
    except Exception as exc:
        logger.warning("upsert_cached_geocode failed for %r: %s", locality_key, exc)


async def upsert_shared_cache_entry(
    cache_date: date,
    category: str,
    cache_key: str,
    payload: dict,
) -> None:
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO daily_shared_cache (cache_date, category, cache_key, payload_json, updated_at)
                VALUES ($1, $2, $3, $4::jsonb, NOW())
                ON CONFLICT (cache_date, category, cache_key) DO UPDATE SET
                    payload_json = EXCLUDED.payload_json,
                    updated_at = NOW()
                """,
                cache_date,
                category,
                cache_key,
                json.dumps(payload),
            )
    except Exception as exc:
        logger.warning(
            "upsert_shared_cache_entry failed (%s, %s, %s): %s",
            cache_date,
            category,
            cache_key,
            exc,
        )


async def fetch_shared_cache_with_fallback(
    target_date: date,
    category: str,
    candidate_keys: list[str],
    allow_previous_day: bool = True,
) -> dict:
    """Fetches cache payload for target_date across candidate_keys, falling back to prior dates if needed."""
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        for key in candidate_keys:
            if not key:
                continue
            row = await conn.fetchrow(
                """
                SELECT payload_json
                FROM daily_shared_cache
                WHERE cache_date = $1 AND category = $2 AND cache_key = $3
                """,
                target_date,
                category,
                key,
            )
            if row and row["payload_json"] is not None:
                parsed = parse_payload_dict(row["payload_json"])
                if parsed:
                    return parsed

        if allow_previous_day:
            for key in candidate_keys:
                if not key:
                    continue
                row = await conn.fetchrow(
                    """
                    SELECT payload_json, cache_date
                    FROM daily_shared_cache
                    WHERE category = $1 AND cache_key = $2 AND cache_date < $3
                    ORDER BY cache_date DESC
                    LIMIT 1
                    """,
                    category,
                    key,
                    target_date,
                )
                if row and row["payload_json"] is not None:
                    parsed = parse_payload_dict(row["payload_json"])
                    if parsed:
                        logger.info(
                            "Using prior-day cache fallback (%s) for (%s, %s) on %s",
                            row["cache_date"],
                            category,
                            key,
                            target_date,
                        )
                        return parsed
    return {}


async def fetch_gold_cache_for_locality(target_date: date, raw_locality: Optional[str]) -> dict:
    """Resolves city/state bullion benchmark key from locality/city with previous-day & INDIA fallbacks."""
    primary_key = resolve_bullion_key(raw_locality)
    keys = [primary_key, "CHENNAI_TN", "MUMBAI_MH", "INDIA", "TODAY"]
    deduped = list(dict.fromkeys(k for k in keys if k))
    return await fetch_shared_cache_with_fallback(
        target_date=target_date,
        category="GOLD_INR",
        candidate_keys=deduped,
        allow_previous_day=True,
    )


async def record_daily_delivery_with_message_id(
    telegram_id: int,
    message_id: Optional[int],
    delivery_date: Optional[date] = None,
    slot_no: int = 1,
    status: str = "sent_on_demand",
) -> None:
    if not message_id:
        return
    d_date = delivery_date or datetime.now(IST).date()
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO daily_deliveries (telegram_id, delivery_date, slot_no, message_id, status)
                VALUES ($1, $2, $3, $4, $5)
                ON CONFLICT (telegram_id, delivery_date, slot_no) DO UPDATE SET
                    message_id = EXCLUDED.message_id,
                    sent_at = NOW(),
                    status = EXCLUDED.status
                """,
                telegram_id,
                d_date,
                slot_no,
                message_id,
                status,
            )
    except Exception as exc:
        logger.warning("Failed recording daily delivery message_id for %s: %s", telegram_id, exc)


async def cleanup_prior_daily_deliveries(bot, chat_id: int, keep_message_id: Optional[int] = None) -> int:
    deleted_count = 0
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT id, message_id
                FROM daily_deliveries
                WHERE telegram_id = $1 AND message_id IS NOT NULL
                ORDER BY id DESC
                LIMIT 20
                """,
                chat_id,
            )
        for r in rows:
            mid = r["message_id"]
            if not mid or (keep_message_id and int(mid) == int(keep_message_id)):
                continue
            try:
                await bot.delete_message(chat_id=chat_id, message_id=int(mid))
                deleted_count += 1
            except Exception:
                pass
    except Exception as exc:
        logger.debug("cleanup_prior_daily_deliveries skipped for %s: %s", chat_id, exc)
    return deleted_count


async def _insert_support_ticket_record(
    telegram_id: int,
    lang: str,
    message_text: str,
    email_dispatched: bool,
    ticket_id: Optional[str] = None,
    category: str = "help_feedback",
) -> str:
    tid = ticket_id or generate_ticket_id()
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        t_cols_rows = await conn.fetch(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'support_tickets'
            """
        )
        t_cols = {r["column_name"] for r in t_cols_rows}

        insert_cols: list[str] = []
        insert_vals: list = []

        if "ticket_id" in t_cols:
            insert_cols.append("ticket_id")
            insert_vals.append(tid)
        if "telegram_id" in t_cols:
            insert_cols.append("telegram_id")
            insert_vals.append(telegram_id)
        if "user_id" in t_cols:
            insert_cols.append("user_id")
            insert_vals.append(telegram_id)
        if "preferred_language" in t_cols:
            insert_cols.append("preferred_language")
            insert_vals.append(lang)
        elif "language" in t_cols:
            insert_cols.append("language")
            insert_vals.append(lang)
        if "category" in t_cols:
            insert_cols.append("category")
            insert_vals.append(category)
        if "message_text" in t_cols:
            insert_cols.append("message_text")
            insert_vals.append(message_text)
        elif "message" in t_cols:
            insert_cols.append("message")
            insert_vals.append(message_text)
        if "status" in t_cols:
            insert_cols.append("status")
            insert_vals.append("open")
        if "email_dispatched" in t_cols:
            insert_cols.append("email_dispatched")
            insert_vals.append(bool(email_dispatched))

        if not insert_cols:
            raise RuntimeError("support_tickets table has no recognized columns to insert")

        placeholders = ", ".join(f"${i}" for i in range(1, len(insert_vals) + 1))
        col_list = ", ".join(insert_cols)
        if "ticket_id" in insert_cols:
            sql = (
                f"INSERT INTO support_tickets ({col_list}) VALUES ({placeholders}) "
                f"ON CONFLICT (ticket_id) DO UPDATE SET "
                f"message_text = EXCLUDED.message_text, "
                f"email_dispatched = EXCLUDED.email_dispatched"
            )
        else:
            sql = f"INSERT INTO support_tickets ({col_list}) VALUES ({placeholders})"

        try:
            await conn.execute(sql, *insert_vals)
        except Exception as exc:
            logger.error(
                "Support ticket DB write failed for ticket_id=%s telegram_id=%s cols=%s: %s",
                tid,
                telegram_id,
                insert_cols,
                exc,
            )
            raise
    return tid


async def _lookup_ticket_in_db(ticket_id: str) -> Optional[dict]:
    cleaned = (ticket_id or "").strip().upper()
    if not cleaned:
        return None
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT ticket_id, telegram_id, preferred_language, message_text, status, created_at
                FROM support_tickets
                WHERE UPPER(ticket_id) = $1
                ORDER BY id DESC
                LIMIT 1
                """,
                cleaned,
            )
            return record_to_dict(row) if row else None
    except Exception as exc:
        logger.error("Failed looking up support ticket %s: %s", cleaned, exc)
        return None


async def _mark_ticket_replied_in_db(ticket_id: str) -> None:
    cleaned = (ticket_id or "").strip().upper()
    if not cleaned:
        return
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE support_tickets
                SET status = 'replied', closed_at = COALESCE(closed_at, NOW())
                WHERE UPPER(ticket_id) = $1
                """,
                cleaned,
            )
    except Exception as exc:
        logger.error("Failed marking support ticket %s as replied: %s", cleaned, exc)


async def _execute_dynamic_subscriber_upsert(
    conn: asyncpg.Connection,
    cols: set[str],
    telegram_id: int,
    values: dict,
) -> None:
    candidate_order = [
        "telegram_id",
        "first_name",
        "username",
        "preferred_language",
        "language",
        "dob",
        "locality",
        "city",
        "location",
        "rasi",
        "show_gold_silver",
        "show_weather",
        "frequency",
        "is_active",
        "consent_given_at",
    ]
    insert_cols: list[str] = []
    insert_vals: list = []

    for col in candidate_order:
        if col not in cols:
            continue
        if col == "telegram_id":
            insert_cols.append(col)
            insert_vals.append(telegram_id)
        elif col in values and values[col] is not None:
            insert_cols.append(col)
            insert_vals.append(values[col])

    placeholders = ", ".join(f"${i}" for i in range(1, len(insert_vals) + 1))
    col_sql = ", ".join(insert_cols)

    update_assignments: list[str] = []
    for col in insert_cols:
        if col == "telegram_id":
            continue
        update_assignments.append(f"{col} = EXCLUDED.{col}")
    if "updated_at" in cols:
        update_assignments.append("updated_at = NOW()")

    update_sql = ", ".join(update_assignments) if update_assignments else "telegram_id = EXCLUDED.telegram_id"
    sql = (
        f"INSERT INTO subscribers ({col_sql}) VALUES ({placeholders}) "
        f"ON CONFLICT (telegram_id) DO UPDATE SET {update_sql}"
    )
    await conn.execute(sql, *insert_vals)


async def upsert_subscriber_profile(
    telegram_id: int,
    first_name: Optional[str] = None,
    username: Optional[str] = None,
    preferred_language: Optional[str] = None,
    dob: Optional[str] = None,
    locality: Optional[str] = None,
    city: Optional[str] = None,
    rasi: Optional[str] = None,
    show_gold_silver: Optional[bool] = None,
    show_weather: Optional[bool] = None,
    is_active: Optional[bool] = None,
) -> None:
    cols = SUBSCRIBERS_COLUMNS or await ensure_subscribers_schema()
    existing_row = await _get_subscriber_row(telegram_id)
    existing = record_to_dict(existing_row)

    resolved_lang = preferred_language or existing.get("preferred_language") or existing.get("language") or "en"
    resolved_first_name = first_name if first_name is not None else existing.get("first_name")
    resolved_username = username if username is not None else existing.get("username")
    resolved_dob = dob if dob is not None else existing.get("dob")

    if locality is not None:
        resolved_locality = locality
    elif existing.get("locality"):
        resolved_locality = existing.get("locality")
    else:
        resolved_locality = city or existing.get("city") or existing.get("location")

    if city is not None:
        resolved_city = city
    elif locality is not None:
        resolved_city = locality.split(",")[-1].strip() if "," in locality else locality.strip()
    else:
        resolved_city = existing.get("city") or existing.get("location") or resolved_locality

    resolved_rasi = rasi if rasi is not None else existing.get("rasi")
    resolved_gold = (
        _parse_bool_flag(show_gold_silver, default=True)
        if show_gold_silver is not None
        else _parse_bool_flag(existing.get("show_gold_silver"), default=True)
    )
    resolved_weather = (
        _parse_bool_flag(show_weather, default=True)
        if show_weather is not None
        else _parse_bool_flag(existing.get("show_weather"), default=True)
    )
    resolved_active = (
        _parse_bool_flag(is_active, default=True)
        if is_active is not None
        else _parse_bool_flag(existing.get("is_active"), default=True)
    )

    payload_vals = {
        "first_name": resolved_first_name,
        "username": resolved_username,
        "preferred_language": resolved_lang,
        "language": resolved_lang,
        "dob": resolved_dob,
        "locality": resolved_locality,
        "city": resolved_city,
        "location": resolved_locality or resolved_city,
        "rasi": resolved_rasi,
        "show_gold_silver": resolved_gold,
        "show_weather": resolved_weather,
        "frequency": existing.get("frequency") if existing.get("frequency") is not None else 1,
        "is_active": resolved_active,
        "consent_given_at": existing.get("consent_given_at") or datetime.now(IST),
    }

    pool = await get_db_pool()
    async with pool.acquire() as conn:
        await _execute_dynamic_subscriber_upsert(conn, cols, telegram_id, payload_vals)


async def update_single_field(telegram_id: int, field: str, value) -> None:
    cols = SUBSCRIBERS_COLUMNS or await ensure_subscribers_schema()
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        if field == "preferred_language":
            if "preferred_language" in cols and "language" in cols:
                await conn.execute(
                    "UPDATE subscribers SET preferred_language = $1, language = $1, updated_at = NOW() WHERE telegram_id = $2",
                    value,
                    telegram_id,
                )
            elif "preferred_language" in cols:
                await conn.execute(
                    "UPDATE subscribers SET preferred_language = $1, updated_at = NOW() WHERE telegram_id = $2",
                    value,
                    telegram_id,
                )
            elif "language" in cols:
                await conn.execute(
                    "UPDATE subscribers SET language = $1, updated_at = NOW() WHERE telegram_id = $2",
                    value,
                    telegram_id,
                )
        elif field == "location":
            raw_loc = str(value or "").strip()
            city_only = raw_loc.split(",")[-1].strip() if "," in raw_loc else raw_loc
            if "locality" in cols and "city" in cols and "location" in cols:
                await conn.execute(
                    "UPDATE subscribers SET locality = $1, city = $2, location = $1, updated_at = NOW() WHERE telegram_id = $3",
                    raw_loc,
                    city_only,
                    telegram_id,
                )
            elif "locality" in cols and "city" in cols:
                await conn.execute(
                    "UPDATE subscribers SET locality = $1, city = $2, updated_at = NOW() WHERE telegram_id = $3",
                    raw_loc,
                    city_only,
                    telegram_id,
                )
            elif "city" in cols and "location" in cols:
                await conn.execute(
                    "UPDATE subscribers SET city = $2, location = $1, updated_at = NOW() WHERE telegram_id = $3",
                    raw_loc,
                    city_only,
                    telegram_id,
                )
            elif "city" in cols:
                await conn.execute(
                    "UPDATE subscribers SET city = $1, updated_at = NOW() WHERE telegram_id = $2",
                    raw_loc,
                    telegram_id,
                )
            elif "location" in cols:
                await conn.execute(
                    "UPDATE subscribers SET location = $1, updated_at = NOW() WHERE telegram_id = $2",
                    raw_loc,
                    telegram_id,
                )
        elif field in ("show_gold_silver", "show_weather", "is_active"):
            bool_val = _parse_bool_flag(value, default=True)
            if field in cols:
                await conn.execute(
                    f"UPDATE subscribers SET {field} = $1, updated_at = NOW() WHERE telegram_id = $2",
                    bool_val,
                    telegram_id,
                )
        elif field in cols:
            await conn.execute(
                f"UPDATE subscribers SET {field} = $1, updated_at = NOW() WHERE telegram_id = $2",
                value,
                telegram_id,
            )


async def _get_subscriber_row(telegram_id: int) -> Optional[asyncpg.Record]:
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            return await conn.fetchrow(
                "SELECT * FROM subscribers WHERE telegram_id = $1",
                telegram_id,
            )
    except Exception as exc:
        logger.warning("Failed fetching subscriber row for %s: %s", telegram_id, exc)
        return None


async def _get_user_lang_and_row(telegram_id: int, fallback_lang: str = "en") -> tuple[str, dict]:
    row = await _get_subscriber_row(telegram_id)
    row_dict = record_to_dict(row)
    lang = row_dict.get("preferred_language") or row_dict.get("language") or fallback_lang or "en"
    return lang, row_dict


async def _resolve_gold_weather_flags(telegram_id: int, row_dict: Optional[dict] = None) -> tuple[bool, bool]:
    data = row_dict
    if data is None:
        data = record_to_dict(await _get_subscriber_row(telegram_id))
    show_gold = _parse_bool_flag(data.get("show_gold_silver"), default=True)
    show_weather = _parse_bool_flag(data.get("show_weather"), default=True)
    return show_gold, show_weather


async def _erase_subscriber_data(telegram_id: int) -> None:
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        for tbl in ("feedback_events", "daily_deliveries", "support_tickets", "subscribers"):
            try:
                await conn.execute(f"DELETE FROM {tbl} WHERE telegram_id = $1", telegram_id)
            except Exception as exc:
                logger.warning("Failed deleting from %s for telegram_id=%s: %s", tbl, telegram_id, exc)
