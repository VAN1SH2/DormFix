ALTER TABLE public.residents
    ADD COLUMN IF NOT EXISTS unassigned_dormitory_id INTEGER
        REFERENCES public.dormitories(id) ON DELETE RESTRICT,
    ALTER COLUMN room_id DROP NOT NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.residents'::regclass
          AND conname = 'resident_has_room_or_dormitory'
    ) THEN
        ALTER TABLE public.residents ADD CONSTRAINT resident_has_room_or_dormitory
            CHECK (num_nonnulls(room_id, unassigned_dormitory_id) = 1);
    END IF;
END
$$;
