ALTER TABLE public.request_photos
    ADD COLUMN IF NOT EXISTS content BYTEA,
    ADD COLUMN IF NOT EXISTS media_type TEXT;
