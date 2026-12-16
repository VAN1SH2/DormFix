BEGIN;

SET LOCAL search_path TO public;

CREATE TABLE dormitories 
(
	id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
	number VARCHAR(10) NOT NULL UNIQUE	
);

CREATE TABLE rooms
(
	id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
	dormitory_id INTEGER NOT NULL REFERENCES dormitories(id),
	room_number VARCHAR(10) NOT NULL,
	UNIQUE(dormitory_id, room_number)
);

CREATE TYPE user_role AS ENUM ('resident', 'worker', 'commandant');

CREATE TABLE users (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    full_name VARCHAR(150) NOT NULL CHECK (btrim(full_name) <> ''),
    phone_encrypted TEXT NOT NULL,
    phone_lookup TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role user_role NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Категории работ.
CREATE TYPE repair_category AS ENUM (
    'carpenter',
    'plumber',
    'electrician'
);

-- Статусы заявок.
CREATE TYPE request_status AS ENUM (
    'created',
    'in_progress',
    'completed',
    'cancelled'
);

-- Жильцы.
CREATE TABLE residents (
    user_id INTEGER PRIMARY KEY
        REFERENCES users(id) ON DELETE CASCADE,

    room_id INTEGER NOT NULL
        REFERENCES rooms(id) ON DELETE RESTRICT,

    telegram_chat_id BIGINT UNIQUE
);

-- Мастера.
CREATE TABLE workers (
    user_id INTEGER PRIMARY KEY
        REFERENCES users(id) ON DELETE CASCADE,

    dormitory_id INTEGER NOT NULL
        REFERENCES dormitories(id) ON DELETE RESTRICT,

    specialization repair_category NOT NULL
);

-- Коменданты.
CREATE TABLE commandants (
    user_id INTEGER PRIMARY KEY
        REFERENCES users(id) ON DELETE CASCADE,

    dormitory_id INTEGER NOT NULL
        REFERENCES dormitories(id) ON DELETE RESTRICT
);

-- Заявки.
CREATE TABLE repair_requests (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    resident_id INTEGER
        REFERENCES residents(user_id) ON DELETE SET NULL,

    room_id INTEGER NOT NULL
        REFERENCES rooms(id) ON DELETE RESTRICT,

    category repair_category NOT NULL,

    worker_id INTEGER
        REFERENCES workers(user_id) ON DELETE SET NULL,

    description TEXT NOT NULL
        CHECK (btrim(description) <> ''),

    status request_status NOT NULL DEFAULT 'created',

    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),

    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),

    closed_at TIMESTAMPTZ,

    -- Заявка в работе должна иметь исполнителя.
    CONSTRAINT request_requires_worker
        CHECK (
            status <> 'in_progress'
            OR worker_id IS NOT NULL
        ),

    -- У закрытой заявки должна быть дата закрытия.
    -- У активной заявки дата закрытия отсутствует.
    CONSTRAINT request_closed_at_matches_status
        CHECK (
            (
                status IN ('completed', 'cancelled')
                AND closed_at IS NOT NULL
            )
            OR
            (
                status IN ('created', 'in_progress')
                AND closed_at IS NULL
            )
        ),

    -- Закрытие не может произойти раньше создания.
    CONSTRAINT request_closed_after_creation
        CHECK (
            closed_at IS NULL
            OR closed_at >= created_at
        )
);

-- Фотографии заявок.
CREATE TABLE request_photos (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    request_id INTEGER NOT NULL
        REFERENCES repair_requests(id) ON DELETE CASCADE,

    file_path TEXT NOT NULL
        CHECK (btrim(file_path) <> ''),

    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Комментарии.
CREATE TABLE request_comments (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    request_id INTEGER NOT NULL
        REFERENCES repair_requests(id) ON DELETE CASCADE,

    author_id INTEGER
        REFERENCES users(id) ON DELETE SET NULL,

    text TEXT NOT NULL
        CHECK (btrim(text) <> ''),

    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- История изменений.
CREATE TABLE request_history (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    request_id INTEGER NOT NULL
        REFERENCES repair_requests(id) ON DELETE CASCADE,

    changed_by INTEGER
        REFERENCES users(id) ON DELETE SET NULL,

    event_type VARCHAR(30) NOT NULL
        CHECK (
            event_type IN (
                'created',
                'status_changed',
                'worker_changed'
            )
        ),

    old_status request_status,

    new_status request_status,

    old_worker_id INTEGER
        REFERENCES workers(user_id) ON DELETE SET NULL,

    new_worker_id INTEGER
        REFERENCES workers(user_id) ON DELETE SET NULL,

    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Индексы для поиска и загрузки связанных записей.

CREATE INDEX idx_residents_room
    ON residents (room_id);

CREATE INDEX idx_workers_dormitory_specialization
    ON workers (dormitory_id, specialization);

CREATE INDEX idx_commandants_dormitory
    ON commandants (dormitory_id);

CREATE INDEX idx_requests_resident_created
    ON repair_requests (resident_id, created_at);

CREATE INDEX idx_requests_worker_status
    ON repair_requests (worker_id, status);

CREATE INDEX idx_requests_room_status
    ON repair_requests (room_id, status);

CREATE INDEX idx_requests_category_status
    ON repair_requests (category, status);

CREATE INDEX idx_photos_request
    ON request_photos (request_id);

CREATE INDEX idx_comments_request_created
    ON request_comments (request_id, created_at);

CREATE INDEX idx_history_request_created
    ON request_history (request_id, created_at);

COMMIT;
