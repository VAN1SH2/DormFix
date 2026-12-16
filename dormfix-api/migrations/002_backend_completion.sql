BEGIN;

ALTER TABLE public.users ADD COLUMN IF NOT EXISTS auth_version INTEGER NOT NULL DEFAULT 1;

CREATE TABLE IF NOT EXISTS public.password_setup_codes (
    user_id INTEGER PRIMARY KEY REFERENCES public.users(id) ON DELETE CASCADE,
    code_hash TEXT NOT NULL UNIQUE,
    expires_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS public.telegram_notifications (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    request_id INTEGER NOT NULL REFERENCES public.repair_requests(id) ON DELETE CASCADE,
    resident_id INTEGER NOT NULL REFERENCES public.residents(user_id) ON DELETE CASCADE,
    status public.request_status NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    available_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    lease_id UUID,
    delivered_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_telegram_notifications_pending
    ON public.telegram_notifications (available_at, id)
    WHERE delivered_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_telegram_notifications_request
    ON public.telegram_notifications (request_id, id);
CREATE INDEX IF NOT EXISTS idx_telegram_notifications_resident
    ON public.telegram_notifications (resident_id);

COMMIT;
