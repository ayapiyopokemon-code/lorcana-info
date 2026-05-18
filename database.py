import os
from supabase import create_client

SUPABASE_URL = (os.environ.get('LORCANA_SUPABASE_URL') or os.environ.get('SUPABASE_URL') or '').strip()
SUPABASE_KEY = (os.environ.get('LORCANA_SUPABASE_KEY') or os.environ.get('SUPABASE_KEY') or '').strip()

_client = None


def _sb():
    global _client
    if _client is None:
        if not SUPABASE_URL or not SUPABASE_KEY:
            raise RuntimeError(
                f'Supabase env vars missing: '
                f'SUPABASE_URL={"set" if SUPABASE_URL else "EMPTY"}, '
                f'SUPABASE_KEY={"set" if SUPABASE_KEY else "EMPTY"}'
            )
        _client = create_client(SUPABASE_URL, SUPABASE_KEY)
    return _client


def init_db():
    """Supabaseではテーブルはダッシュボードで作成済みのため何もしない。"""
    pass


# ---------- Sets ----------

def upsert_set(s):
    _sb().table('lorcana_sets').upsert({
        'id':             s['id'],
        'name':           s['name'],
        'released_at':    s.get('released_at', ''),
        'japan_released': s.get('japan_released', 0),
        'japan_name':     s.get('japan_name'),
        'card_count':     s.get('card_count', 0),
    }).execute()


def get_sets(japan_only=False):
    q = _sb().table('lorcana_sets').select('*').order('id')
    if japan_only:
        q = q.eq('japan_released', 1)
    return q.execute().data or []


# ---------- Cards ----------

def upsert_card(card):
    _sb().table('lorcana_cards').upsert({
        'id':             card['id'],
        'name':           card['name'],
        'version':        card.get('version', ''),
        'full_name':      card['full_name'],
        'ink':            card['ink'],
        'cost':           card.get('cost'),
        'type':           card.get('type', ''),
        'rarity':         card.get('rarity', ''),
        'inkwell':        card.get('inkwell', 0),
        'set_code':       card.get('set_code', ''),
        'set_name':       card.get('set_name', ''),
        'set_number':     card.get('set_number'),
        'strength':       card.get('strength'),
        'willpower':      card.get('willpower'),
        'lore':           card.get('lore'),
        'abilities_json': card.get('abilities_json', '[]'),
        'flavor_text':    card.get('flavor_text', ''),
        'artist':         card.get('artist', ''),
        'image_url':      card.get('image_url', ''),
        'image_full_url': card.get('image_full_url', ''),
        'japan_released': card.get('japan_released', 0),
    }).execute()


def get_card_count(japan_only=False):
    q = _sb().table('lorcana_cards').select('id', count='exact')
    if japan_only:
        q = q.eq('japan_released', 1)
    result = q.execute()
    return result.count or 0


def get_card(card_id):
    result = _sb().table('lorcana_cards').select('*').eq('id', card_id).limit(1).execute()
    return result.data[0] if result.data else None


def get_cards_filtered(filters, page=1, per_page=60):
    q = _sb().table('lorcana_cards').select('*, lorcana_collection(quantity_normal, quantity_foil)', count='exact')

    if filters.get('japan_only', True):
        q = q.eq('japan_released', 1)

    if filters.get('inks'):
        q = q.in_('ink', filters['inks'])

    if filters.get('inkable') == '1':
        q = q.eq('inkwell', 1)
    elif filters.get('inkable') == '0':
        q = q.eq('inkwell', 0)

    if filters.get('costs'):
        q = q.in_('cost', [int(c) for c in filters['costs']])

    if filters.get('types'):
        q = q.in_('type', filters['types'])

    if filters.get('rarities'):
        q = q.in_('rarity', filters['rarities'])

    if filters.get('set_codes'):
        q = q.in_('set_code', filters['set_codes'])

    if filters.get('q'):
        term = filters['q']
        q = q.or_(f'full_name.ilike.%{term}%,name.ilike.%{term}%')

    offset = (page - 1) * per_page
    q = q.order('set_code').order('set_number').range(offset, offset + per_page - 1)

    result = q.execute()
    total  = result.count or 0
    rows   = result.data or []

    # lorcana_collection の埋め込みを展開
    for row in rows:
        col = row.pop('lorcana_collection', None)
        if col and isinstance(col, list) and col:
            row['quantity_normal'] = col[0].get('quantity_normal', 0)
            row['quantity_foil']   = col[0].get('quantity_foil', 0)
        else:
            row['quantity_normal'] = 0
            row['quantity_foil']   = 0

    return rows, total


def get_collection_card(card_id):
    result = _sb().table('lorcana_collection').select('*').eq('card_id', card_id).limit(1).execute()
    return result.data[0] if result.data else None


# ---------- Collection ----------

def upsert_collection(card_id, quantity_normal, quantity_foil):
    _sb().table('lorcana_collection').upsert({
        'card_id':         card_id,
        'quantity_normal': max(0, quantity_normal),
        'quantity_foil':   max(0, quantity_foil),
    }, on_conflict='card_id').execute()


def get_collection_stats():
    sets   = get_sets(japan_only=True)
    col_all = _sb().table('lorcana_collection').select('card_id, quantity_normal, quantity_foil').execute().data or []
    owned_ids = {
        c['card_id']
        for c in col_all
        if (c.get('quantity_normal') or 0) > 0 or (c.get('quantity_foil') or 0) > 0
    }

    result = []
    for s in sets:
        cards_in_set = _sb().table('lorcana_cards').select('id', count='exact').eq('set_code', s['id']).execute()
        total  = cards_in_set.count or 0
        ids    = {c['id'] for c in (cards_in_set.data or [])}
        owned  = len(ids & owned_ids)
        result.append({
            'set_code':   s['id'],
            'japan_name': s.get('japan_name', s['name']),
            'set_name':   s['name'],
            'total_cards': total,
            'owned_cards': owned,
        })
    return result


def get_collection_cards(filters=None):
    col = _sb().table('lorcana_collection').select('card_id, quantity_normal, quantity_foil').execute().data or []
    owned_ids = [c['card_id'] for c in col if (c.get('quantity_normal') or 0) > 0 or (c.get('quantity_foil') or 0) > 0]
    if not owned_ids:
        return []

    col_map = {c['card_id']: c for c in col}

    q = _sb().table('lorcana_cards').select('*').in_('id', owned_ids).eq('japan_released', 1)
    if filters:
        if filters.get('set_code'):
            q = q.eq('set_code', filters['set_code'])
        if filters.get('ink'):
            q = q.eq('ink', filters['ink'])
        if filters.get('rarity'):
            q = q.eq('rarity', filters['rarity'])

    rows = q.order('set_code').order('set_number').execute().data or []
    for row in rows:
        c = col_map.get(row['id'], {})
        row['quantity_normal'] = c.get('quantity_normal', 0)
        row['quantity_foil']   = c.get('quantity_foil', 0)
    return rows


# ---------- Decks ----------

def get_decks(source=None, ink=None, limit=100, offset=0):
    q = _sb().table('lorcana_decks').select('*, lorcana_deck_cards(id, quantity)')
    if source:
        q = q.eq('source', source)
    if ink:
        q = q.or_(f'ink1.eq.{ink},ink2.eq.{ink}')
    q = q.order('created_at', desc=True).range(offset, offset + limit - 1)
    rows = q.execute().data or []

    for row in rows:
        dc = row.pop('lorcana_deck_cards', []) or []
        row['card_types']  = len(dc)
        row['total_cards'] = sum(c.get('quantity', 0) for c in dc)
    return rows


def get_deck_count():
    result = _sb().table('lorcana_decks').select('id', count='exact').execute()
    return result.count or 0


def get_deck(deck_id):
    result = _sb().table('lorcana_decks').select('*').eq('id', deck_id).limit(1).execute()
    return result.data[0] if result.data else None


def get_deck_cards(deck_id):
    dc_rows = _sb().table('lorcana_deck_cards').select('*').eq('deck_id', deck_id).execute().data or []
    if not dc_rows:
        return []

    card_ids = [r['card_id'] for r in dc_rows if r.get('card_id')]
    card_map = {}
    if card_ids:
        cards = _sb().table('lorcana_cards').select('id,ink,cost,type,rarity,image_url,strength,willpower,lore').in_('id', card_ids).execute().data or []
        card_map = {c['id']: c for c in cards}

    result = []
    for r in sorted(dc_rows, key=lambda x: (card_map.get(x.get('card_id') or '', {}).get('cost') or 99, x['card_name'])):
        card = card_map.get(r.get('card_id') or '', {})
        result.append({**r, **card})
    return result


def save_deck(data, cards):
    res = _sb().table('lorcana_decks').insert({
        'name':            data['name'],
        'ink1':            data.get('ink1'),
        'ink2':            data.get('ink2'),
        'format':          data.get('format', 'Core'),
        'archetype':       data.get('archetype'),
        'source':          data.get('source', 'user'),
        'source_url':      data.get('source_url'),
        'player_name':     data.get('player_name'),
        'tournament_name': data.get('tournament_name'),
        'event_date':      data.get('event_date'),
        'notes':           data.get('notes'),
    }).execute()
    deck_id = res.data[0]['id']
    _save_deck_cards(deck_id, cards)
    return deck_id


def update_deck(deck_id, data, cards):
    _sb().table('lorcana_decks').update({
        'name':            data['name'],
        'ink1':            data.get('ink1'),
        'ink2':            data.get('ink2'),
        'format':          data.get('format', 'Core'),
        'archetype':       data.get('archetype'),
        'player_name':     data.get('player_name'),
        'tournament_name': data.get('tournament_name'),
        'event_date':      data.get('event_date'),
        'notes':           data.get('notes'),
    }).eq('id', deck_id).execute()
    _sb().table('lorcana_deck_cards').delete().eq('deck_id', deck_id).execute()
    _save_deck_cards(deck_id, cards)


def _save_deck_cards(deck_id, cards):
    if not cards:
        return
    rows = []
    for card in cards:
        res = _sb().table('lorcana_cards').select('id').or_(
            f'full_name.eq.{card["card_name"]},name.eq.{card["card_name"]}'
        ).limit(1).execute()
        card_id = res.data[0]['id'] if res.data else None
        rows.append({
            'deck_id':   deck_id,
            'card_id':   card_id,
            'card_name': card['card_name'],
            'quantity':  card['quantity'],
        })
    if rows:
        _sb().table('lorcana_deck_cards').upsert(rows, on_conflict='deck_id,card_name').execute()


def delete_deck(deck_id):
    _sb().table('lorcana_decks').delete().eq('id', deck_id).execute()


def deck_exists_by_source_url(source_url):
    result = _sb().table('lorcana_decks').select('id').eq('source_url', source_url).limit(1).execute()
    return bool(result.data)


# ---------- Prices ----------

def upsert_price(p):
    _sb().table('lorcana_prices').upsert({
        'card_name':    p['card_name'],
        'rarity':       p.get('rarity'),
        'set_number':   p.get('set_number'),
        'set_code':     p.get('set_code'),
        'price_normal': p.get('price_normal'),
        'price_foil':   p.get('price_foil'),
        'source':       p.get('source', 'lorhappy'),
        'source_url':   p.get('source_url'),
    }, on_conflict='card_name,rarity,set_number,source').execute()


def get_prices(set_code=None, rarity=None, sort='number'):
    q = _sb().table('lorcana_prices').select('*')
    if set_code:
        q = q.eq('set_code', str(set_code))
    if rarity:
        q = q.eq('rarity', rarity)

    if sort == 'price_desc':
        q = q.order('price_normal', desc=True, nulls_first=False)
    elif sort == 'price_asc':
        q = q.order('price_normal', nulls_first=False)
    elif sort == 'rarity':
        # レアリティ順はPython側でソート
        rows = q.order('set_number').execute().data or []
        order_map = {'E': 0, 'EP': 1, 'L': 2, 'SR': 3, 'R': 4, 'UC': 5, 'C': 6}
        return sorted(rows, key=lambda r: (order_map.get(r.get('rarity', ''), 9), r.get('set_number') or 999))
    else:  # number
        q = q.order('set_number')

    return q.execute().data or []


def get_prices_meta():
    rows = _sb().table('lorcana_prices').select('set_code, fetched_at').execute().data or []
    meta = {}
    for r in rows:
        sc = r['set_code']
        if sc not in meta:
            meta[sc] = {'set_code': sc, 'card_count': 0, 'fetched_at': r['fetched_at']}
        meta[sc]['card_count'] += 1
        if r['fetched_at'] > meta[sc]['fetched_at']:
            meta[sc]['fetched_at'] = r['fetched_at']
    return list(meta.values())


def delete_prices(set_code):
    _sb().table('lorcana_prices').delete().eq('set_code', str(set_code)).execute()
