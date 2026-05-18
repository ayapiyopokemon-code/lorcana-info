import requests
import json
import re
import time
from bs4 import BeautifulSoup
import database as db

DISNEYLORCANA_JP_BASE = 'https://disneylorcana.jp'
DISNEYLORCANA_JP_DECK_URL = 'https://disneylorcana.jp/deck/'

INK_JP_TO_EN = {
    'アンバー': 'Amber', 'アメジスト': 'Amethyst', 'エメラルド': 'Emerald',
    'ルビー': 'Ruby', 'サファイア': 'Sapphire', 'スチール': 'Steel',
}
INK_ICON_TO_EN = {
    'icon2-ink_amber': 'Amber', 'icon2-ink_amethyst': 'Amethyst',
    'icon2-ink_emerald': 'Emerald', 'icon2-ink_ruby': 'Ruby',
    'icon2-ink_sapphire': 'Sapphire', 'icon2-ink_steel': 'Steel',
}

LORCANAJSON_URL = 'https://lorcanajson.org/files/current/en/allCards.json'
LORCAST_BASE = 'https://api.lorcast.com/v0'

# 日本発売済みセット（タカラトミー公式確認済み）
JAPAN_SETS = {
    '1':  ('第1弾 物語のはじまり',        '2024-05-30'),
    '2':  ('第2弾 フラッドボーンの渾沌',   '2024-07-25'),
    '3':  ('第3弾 インクランド探訪',       '2024-09-26'),
    '4':  ('第4弾 逆襲のアースラ',         '2024-11-21'),
    '5':  ('第5弾 星々の輝き',             '2025-02-20'),
    '6':  ('第6弾 大いなるアズライト',     '2025-04-24'),
    '7':  ('第7弾 アーケイジアと魔法の島', '2025-08-28'),
    '8':  ('第8弾 ジャファーの王権',       '2025-11-27'),
    '9':  ('第9弾 未知なる彼方へ',         '2026-02-26'),
}


# ---------- Lorcast API ----------

def _normalize_lorcast_card(c, set_code, set_name):
    try:
        card_id = c.get('id', '')
        if not card_id:
            return None
        name = c.get('name', '')
        version = c.get('version', '')
        full_name = f"{name} - {version}" if version else name
        image_uris = c.get('image_uris', {})
        image_url = (image_uris.get('digital', {}).get('normal', '')
                     or image_uris.get('normal', '')
                     or image_uris.get('thumbnail', ''))
        image_full = (image_uris.get('digital', {}).get('large', '')
                      or image_uris.get('large', '')
                      or image_url)
        abilities = c.get('abilities', [])
        # type/rarity はリストで返ることがあるため文字列に変換
        def _str(v):
            if isinstance(v, list):
                return v[0] if v else ''
            return v or ''

        return {
            'id': str(card_id),
            'name': name,
            'version': version,
            'full_name': full_name,
            'ink': _str(c.get('ink')),
            'cost': c.get('cost'),
            'type': _str(c.get('type')),
            'rarity': _str(c.get('rarity')),
            'inkwell': 1 if c.get('inkwell') else 0,
            'set_code': set_code,
            'set_name': set_name,
            'set_number': c.get('collector_number') or c.get('number'),
            'strength': c.get('strength'),
            'willpower': c.get('willpower'),
            'lore': c.get('lore'),
            'abilities_json': json.dumps(abilities, ensure_ascii=False) if abilities else '[]',
            'flavor_text': c.get('flavor_text', ''),
            'artist': c.get('artist', ''),
            'image_url': image_url,
            'image_full_url': image_full,
        }
    except Exception:
        return None


def fetch_cards_from_lorcast():
    """Lorcast API でセットごとにカードを取得してDBに保存する。"""
    try:
        resp = requests.get(f'{LORCAST_BASE}/sets', timeout=15)
        resp.raise_for_status()
        data = resp.json()
        sets_list = data.get('results', data) if isinstance(data, dict) else data

        total = 0
        set_card_counts = {}

        for s in sets_list:
            set_code = str(s.get('id', '') or s.get('code', ''))
            set_name = s.get('name', '')
            if not set_code:
                continue

            # sets テーブルに登録
            japan_info = JAPAN_SETS.get(set_code)
            db.upsert_set({
                'id': set_code,
                'name': set_name,
                'released_at': s.get('released_at', ''),
                'japan_released': 1 if japan_info else 0,
                'japan_name': japan_info[0] if japan_info else None,
                'card_count': 0,
            })

            page = 1
            set_total = 0
            while True:
                cards_resp = requests.get(
                    f'{LORCAST_BASE}/sets/{set_code}/cards',
                    params={'page': page},
                    timeout=15
                )
                if cards_resp.status_code != 200:
                    break
                cdata = cards_resp.json()
                cards = cdata.get('results', cdata) if isinstance(cdata, dict) else cdata
                if not cards:
                    break
                for c in cards:
                    card = _normalize_lorcast_card(c, set_code, set_name)
                    if card:
                        db.upsert_card(card)
                        total += 1
                        set_total += 1
                if isinstance(cdata, dict) and not cdata.get('has_more'):
                    break
                page += 1

            set_card_counts[set_code] = set_total
            # カード数を更新
            db.upsert_set({
                'id': set_code,
                'name': set_name,
                'released_at': s.get('released_at', ''),
                'japan_released': 1 if japan_info else 0,
                'japan_name': japan_info[0] if japan_info else None,
                'card_count': set_total,
            })
            time.sleep(0.3)

        return {'success': True, 'source': 'lorcast', 'count': total}
    except Exception as e:
        return {'success': False, 'source': 'lorcast', 'error': str(e)}


# ---------- LorcanaJSON ----------

def _normalize_lorcanajson_card(c):
    try:
        card_id = c.get('id', '') or c.get('culture_invariant_id', '')
        if not card_id:
            return None
        card_id = str(card_id)
        name = c.get('name', '')
        version = c.get('subtitle', '') or c.get('version', '')
        full_name = f"{name} - {version}" if version else name
        images = c.get('images', {})
        image_url = images.get('thumbnail', '') or images.get('full', '')
        image_full_url = images.get('full', '')
        abilities = c.get('abilities', [])
        set_code = str(c.get('setCode', '') or c.get('set_num', ''))
        return {
            'id': card_id,
            'name': name,
            'version': version,
            'full_name': full_name,
            'ink': c.get('color', '') or c.get('ink', ''),
            'cost': c.get('cost'),
            'type': c.get('type'),
            'rarity': c.get('rarity'),
            'inkwell': 1 if c.get('inkwell') else 0,
            'set_code': set_code,
            'set_name': c.get('set_name', ''),
            'set_number': c.get('number'),
            'strength': c.get('strength'),
            'willpower': c.get('willpower'),
            'lore': c.get('lore'),
            'abilities_json': json.dumps(abilities, ensure_ascii=False) if abilities else '[]',
            'flavor_text': c.get('flavorText', ''),
            'artist': c.get('artistsText', '') or c.get('artist', ''),
            'image_url': image_url,
            'image_full_url': image_full_url,
        }
    except Exception:
        return None


def fetch_cards_from_lorcanajson():
    """LorcanaJSON allCards.json から全カードを取得（タイムアウト長め）。"""
    try:
        resp = requests.get(LORCANAJSON_URL, timeout=180)
        resp.raise_for_status()
        data = resp.json()
        cards_list = data if isinstance(data, list) else data.get('cards', [])

        total = 0
        set_card_counts = {}
        for c in cards_list:
            card = _normalize_lorcanajson_card(c)
            if card:
                db.upsert_card(card)
                total += 1
                sc = card['set_code']
                if sc:
                    set_card_counts[sc] = set_card_counts.get(sc, 0) + 1

        # sets テーブルを更新
        for code, count in set_card_counts.items():
            japan_info = JAPAN_SETS.get(code)
            db.upsert_set({
                'id': code,
                'name': f'Set {code}',
                'released_at': '',
                'japan_released': 1 if japan_info else 0,
                'japan_name': japan_info[0] if japan_info else None,
                'card_count': count,
            })

        return {'success': True, 'source': 'lorcanajson', 'count': total}
    except Exception as e:
        return {'success': False, 'source': 'lorcanajson', 'error': str(e)}


def fetch_cards():
    """Lorcast API → LorcanaJSON の順でカードデータを取得する。"""
    result = fetch_cards_from_lorcast()
    if result['success']:
        return result
    fallback = fetch_cards_from_lorcanajson()
    fallback['fallback_used'] = True
    fallback['lorcast_error'] = result.get('error', '')
    return fallback


# ---------- disneylorcana.jp デッキ取得 ----------

def _parse_deck_title(title):
    tournament_name = ''
    player_name = ''
    ink1 = ''
    ink2 = ''
    m = re.match(r'【(.+?)】(.+)', title)
    if m:
        tournament_name = m.group(1).strip()
        rest = m.group(2).strip()
    else:
        rest = title
    if '｜' in rest:
        parts = rest.split('｜', 1)
        player_name = parts[0].replace('選手', '').strip()
        ink_part = parts[1].strip()
        inks = [INK_JP_TO_EN.get(i.strip(), '') for i in ink_part.split('・')]
        inks = [i for i in inks if i]
        if inks:
            ink1 = inks[0]
        if len(inks) > 1:
            ink2 = inks[1]
    else:
        player_name = rest.replace('選手', '').strip()
    return {'tournament_name': tournament_name, 'player_name': player_name,
            'ink1': ink1, 'ink2': ink2 or None}


def _fetch_deck_cards_from_page(url):
    headers = {'User-Agent': 'Mozilla/5.0 (compatible; LorcanaApp/1.0)'}
    resp = requests.get(url, headers=headers, timeout=15)
    resp.raise_for_status()
    resp.encoding = 'utf-8'
    soup = BeautifulSoup(resp.text, 'html.parser')
    cards = []
    for table in soup.find_all('table'):
        for row in table.find_all('tr'):
            tds = row.find_all('td')
            if len(tds) >= 2:
                name = tds[0].get_text(strip=True)
                qty_text = tds[1].get_text(strip=True)
                if name and re.match(r'^\d+$', qty_text):
                    cards.append({'card_name': name, 'quantity': min(int(qty_text), 4)})
    return cards


def _get_deck_items_from_page(page_num):
    url = DISNEYLORCANA_JP_DECK_URL if page_num == 1 else f'{DISNEYLORCANA_JP_DECK_URL}page/{page_num}/'
    headers = {'User-Agent': 'Mozilla/5.0 (compatible; LorcanaApp/1.0)'}
    resp = requests.get(url, headers=headers, timeout=15)
    if resp.status_code == 404:
        return []
    resp.raise_for_status()
    resp.encoding = 'utf-8'
    soup = BeautifulSoup(resp.text, 'html.parser')
    items = []
    for ul in soup.find_all('ul', class_='decklist00'):
        for li in ul.find_all('li'):
            a = li.find('a', href=re.compile(r'/deck/\d+/'))
            if not a:
                continue
            href = a.get('href', '')
            link = href if href.startswith('http') else DISNEYLORCANA_JP_BASE + href
            txt_span = a.find('span', class_='txt')
            title = txt_span.get_text(strip=True) if txt_span else a.get_text(strip=True)
            inks = []
            for i_tag in a.find_all('i'):
                for cls in i_tag.get('class', []):
                    ink = INK_ICON_TO_EN.get(cls)
                    if ink:
                        inks.append(ink)
            items.append({'url': link, 'name': title, 'inks': inks})
    return items


def fetch_jp_decks(max_pages=13):
    """disneylorcana.jp から大会デッキを取得してDBに保存する。"""
    try:
        total_new = 0
        total_skip = 0
        ink_names_jp = {v: k for k, v in INK_JP_TO_EN.items()}

        for page in range(1, max_pages + 1):
            items = _get_deck_items_from_page(page)
            if not items:
                break
            for item in items:
                deck_url = item['url']
                title = item['name']
                inks = item.get('inks', [])
                if not deck_url or not title:
                    continue
                if db.deck_exists_by_source_url(deck_url):
                    total_skip += 1
                    continue
                parsed = _parse_deck_title(title)
                ink1 = inks[0] if inks else parsed['ink1']
                ink2 = inks[1] if len(inks) > 1 else parsed['ink2']
                if not ink1:
                    continue
                parts = [ink_names_jp.get(ink1, ink1)]
                if ink2:
                    parts.append(ink_names_jp.get(ink2, ink2))
                deck_data = {
                    'name': '・'.join(parts),
                    'ink1': ink1, 'ink2': ink2 or None,
                    'format': 'Core', 'archetype': None,
                    'source': 'disneylorcana.jp',
                    'source_url': deck_url,
                    'player_name': parsed['player_name'],
                    'tournament_name': parsed['tournament_name'],
                    'event_date': None,
                    'notes': title,
                }
                try:
                    deck_id = db.save_deck(deck_data, [])
                    cards = _fetch_deck_cards_from_page(deck_url)
                    if cards:
                        db.update_deck(deck_id, deck_data, cards)
                    total_new += 1
                except Exception:
                    pass
                time.sleep(0.5)
            time.sleep(1)

        return {'success': True, 'new': total_new, 'skipped': total_skip}
    except Exception as e:
        return {'success': False, 'error': str(e)}


# ---------- ロルハッピー 価格取得 ----------

# セットコード → ロルハッピーのカテゴリID
LORHAPPY_SETS = {
    '9': 'ct141',  # 第9弾 未知なる彼方へ
    '8': 'ct120',  # 第8弾 ジャファーの王権（要確認）
}

RARITY_SHORT = {
    'E': 'Enchanted', 'EP': 'Special', 'L': 'Legendary',
    'SR': 'Super Rare', 'R': 'Rare', 'UC': 'Uncommon', 'C': 'Common',
}


def _parse_lorhappy_item(raw_name, raw_price):
    """ロルハッピーの商品名と価格を解析してdictを返す。"""
    is_foil = raw_name.startswith('【FOIL】')
    clean = raw_name[7:] if is_foil else raw_name

    # パターン: "カード名【RARITY】[番号/合計 JA-XX]"
    m = re.match(r'^(.+?)【(\w+)】\[(\d+)/\d+\s+([^\]]+)\]$', clean)
    if not m:
        return None

    card_name  = m.group(1).strip()
    rarity     = m.group(2)
    set_number = int(m.group(3))

    # 価格解析: "￥4,780（税込）" → 4780
    price_str = re.sub(r'[^\d]', '', raw_price.split('（')[0])
    if not price_str:
        return None
    price = int(price_str)

    return {
        'card_name': card_name,
        'rarity': rarity,
        'set_number': set_number,
        'is_foil': is_foil,
        'price': price,
    }


def fetch_prices_from_lorhappy(set_code='9'):
    """ロルハッピーから指定セットの相場価格を全ページ取得してDBに保存する。"""
    category_id = LORHAPPY_SETS.get(str(set_code))
    if not category_id:
        return {'success': False, 'error': f'セット{set_code}のカテゴリIDが未登録です'}

    base_url = f'https://www.lorhappy.com/view/category/{category_id}'
    headers  = {'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'}

    # カード名をキーに通常/Foil価格をマージしながら収集
    items = {}   # key: (card_name, rarity, set_number) → dict

    page = 1
    while True:
        url = f'{base_url}?page={page}'
        try:
            resp = requests.get(url, headers=headers, timeout=15)
            if resp.status_code != 200:
                break
        except Exception as e:
            return {'success': False, 'error': str(e)}

        soup = BeautifulSoup(resp.text, 'html.parser')
        names  = soup.find_all(class_='product-card__name')
        prices = soup.find_all(class_='product-card__price')
        if not names:
            break

        for name_tag, price_tag in zip(names, prices):
            parsed = _parse_lorhappy_item(
                name_tag.get_text(strip=True),
                price_tag.get_text(strip=True),
            )
            if not parsed:
                continue

            key = (parsed['card_name'], parsed['rarity'], parsed['set_number'])
            if key not in items:
                items[key] = {
                    'card_name':    parsed['card_name'],
                    'rarity':       parsed['rarity'],
                    'set_number':   parsed['set_number'],
                    'set_code':     str(set_code),
                    'price_normal': None,
                    'price_foil':   None,
                    'source':       'lorhappy',
                    'source_url':   base_url,
                }
            if parsed['is_foil']:
                items[key]['price_foil']   = parsed['price']
            else:
                items[key]['price_normal'] = parsed['price']

        page += 1
        time.sleep(0.5)

    # DBに保存
    for row in items.values():
        db.upsert_price(row)

    return {'success': True, 'count': len(items), 'source': 'lorhappy', 'set_code': set_code}


def parse_decklist_text(text):
    """テキスト形式のデッキリストをパース。"""
    cards = {}
    for line in text.strip().split('\n'):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        m = re.match(r'^(\d+)\s+(.+)$', line)
        if m:
            qty = min(int(m.group(1)), 4)
            name = m.group(2).strip()
        else:
            qty = 1
            name = line
        if name:
            cards[name] = min(cards.get(name, 0) + qty, 4)
    return [{'card_name': n, 'quantity': q} for n, q in cards.items()]
