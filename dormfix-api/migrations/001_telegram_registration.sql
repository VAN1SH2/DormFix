BEGIN;

CREATE UNIQUE INDEX IF NOT EXISTS users_phone_lookup_key
    ON public.users (phone_lookup);

CREATE UNIQUE INDEX IF NOT EXISTS residents_telegram_chat_id_key
    ON public.residents (telegram_chat_id);

CREATE TABLE IF NOT EXISTS public.resident_registration_codes (
    code_hash TEXT PRIMARY KEY,
    room_id INTEGER NOT NULL REFERENCES public.rooms(id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS public.telegram_link_codes (
    resident_id INTEGER PRIMARY KEY REFERENCES public.residents(user_id) ON DELETE CASCADE,
    code_hash TEXT NOT NULL UNIQUE,
    expires_at TIMESTAMPTZ NOT NULL
);

COMMIT;
