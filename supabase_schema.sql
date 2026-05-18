-- ロルカナ情報収集アプリ Supabase テーブル定義
-- Supabase ダッシュボード > SQL Editor で実行してください

CREATE TABLE IF NOT EXISTS lorcana_sets (
    id           TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    released_at  TEXT,
    japan_released INTEGER DEFAULT 0,
    japan_name   TEXT,
    card_count   INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS lorcana_cards (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    version         TEXT,
    full_name       TEXT NOT NULL,
    ink             TEXT NOT NULL,
    cost            INTEGER,
    type            TEXT,
    rarity          TEXT,
    inkwell         INTEGER DEFAULT 0,
    set_code        TEXT,
    set_name        TEXT,
    set_number      INTEGER,
    strength        INTEGER,
    willpower       INTEGER,
    lore            INTEGER,
    abilities_json  TEXT,
    flavor_text     TEXT,
    artist          TEXT,
    image_url       TEXT,
    image_full_url  TEXT,
    japan_released  INTEGER DEFAULT 0,
    updated_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS lorcana_collection (
    id              BIGSERIAL PRIMARY KEY,
    card_id         TEXT NOT NULL UNIQUE REFERENCES lorcana_cards(id),
    quantity_normal INTEGER DEFAULT 0,
    quantity_foil   INTEGER DEFAULT 0,
    updated_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS lorcana_decks (
    id              BIGSERIAL PRIMARY KEY,
    name            TEXT NOT NULL,
    ink1            TEXT,
    ink2            TEXT,
    format          TEXT DEFAULT 'Core',
    archetype       TEXT,
    source          TEXT DEFAULT 'user',
    source_url      TEXT UNIQUE,
    player_name     TEXT,
    tournament_name TEXT,
    event_date      TEXT,
    notes           TEXT,
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    updated_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS lorcana_deck_cards (
    id        BIGSERIAL PRIMARY KEY,
    deck_id   BIGINT NOT NULL REFERENCES lorcana_decks(id) ON DELETE CASCADE,
    card_id   TEXT,
    card_name TEXT NOT NULL,
    quantity  INTEGER NOT NULL DEFAULT 1,
    UNIQUE(deck_id, card_name)
);

CREATE TABLE IF NOT EXISTS lorcana_prices (
    id           BIGSERIAL PRIMARY KEY,
    card_name    TEXT NOT NULL,
    rarity       TEXT,
    set_number   INTEGER,
    set_code     TEXT,
    price_normal INTEGER,
    price_foil   INTEGER,
    source       TEXT DEFAULT 'lorhappy',
    source_url   TEXT,
    fetched_at   TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(card_name, rarity, set_number, source)
);

-- 検索用インデックス
CREATE INDEX IF NOT EXISTS idx_lorcana_cards_ink        ON lorcana_cards(ink);
CREATE INDEX IF NOT EXISTS idx_lorcana_cards_rarity     ON lorcana_cards(rarity);
CREATE INDEX IF NOT EXISTS idx_lorcana_cards_set_code   ON lorcana_cards(set_code);
CREATE INDEX IF NOT EXISTS idx_lorcana_cards_japan      ON lorcana_cards(japan_released);
CREATE INDEX IF NOT EXISTS idx_lorcana_cards_full_name  ON lorcana_cards USING gin(to_tsvector('simple', full_name));
CREATE INDEX IF NOT EXISTS idx_lorcana_prices_set_code  ON lorcana_prices(set_code);

-- RLS を無効化（既存アプリと同じ設定）
ALTER TABLE lorcana_sets         DISABLE ROW LEVEL SECURITY;
ALTER TABLE lorcana_cards        DISABLE ROW LEVEL SECURITY;
ALTER TABLE lorcana_collection   DISABLE ROW LEVEL SECURITY;
ALTER TABLE lorcana_decks        DISABLE ROW LEVEL SECURITY;
ALTER TABLE lorcana_deck_cards   DISABLE ROW LEVEL SECURITY;
ALTER TABLE lorcana_prices       DISABLE ROW LEVEL SECURITY;
