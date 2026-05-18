from flask import Flask, render_template, request, jsonify, redirect, url_for
import json
import base64
import os
import urllib.parse
import traceback
import threading
import database as db
import fetcher

# バックグラウンドタスクの状態管理
_fetch_tasks = {}

def _run_task(task_id, fn, *args, **kwargs):
    try:
        result = fn(*args, **kwargs)
        _fetch_tasks[task_id] = {'running': False, 'done': True, **result}
    except Exception as e:
        _fetch_tasks[task_id] = {
            'running': False, 'done': True,
            'success': False, 'error': str(e),
            'traceback': traceback.format_exc(),
        }

app = Flask(__name__)
app.secret_key = 'lorcana_info_secret_2024'

INK_LABELS = {
    'Amber':    'アンバー',
    'Amethyst': 'アメジスト',
    'Emerald':  'エメラルド',
    'Ruby':     'ルビー',
    'Sapphire': 'サファイア',
    'Steel':    'スチール',
}
INK_ICONS = {
    'Amber':    '/static/img/ink/amber.png',
    'Amethyst': '/static/img/ink/amethyst.png',
    'Emerald':  '/static/img/ink/emerald.png',
    'Ruby':     '/static/img/ink/ruby.png',
    'Sapphire': '/static/img/ink/sapphire.png',
    'Steel':    '/static/img/ink/steel.png',
}
RARITY_LABELS = {
    'Common':      'コモン',
    'Uncommon':    'アンコモン',
    'Rare':        'レア',
    'Super Rare':  'スーパーレア',
    'Legendary':   'レジェンダリー',
    'Enchanted':   'エンチャンテッド',
    'Special':     'スペシャル',
}
TYPE_LABELS = {
    'Character': 'キャラクター',
    'Action':    'アクション',
    'Item':      'アイテム',
    'Location':  'ロケーション',
}
ARCHETYPE_LABELS = {
    'aggro':      'アグロ',
    'midrange':   'ミッドレンジ',
    'control':    'コントロール',
    'combo':      'コンボ',
    'casual':     'カジュアル',
    'ramp':       'ランプ',
}

app.jinja_env.globals.update(
    INK_LABELS=INK_LABELS,
    INK_ICONS=INK_ICONS,
    RARITY_LABELS=RARITY_LABELS,
    TYPE_LABELS=TYPE_LABELS,
    ARCHETYPE_LABELS=ARCHETYPE_LABELS,
)


# ---------- Pages ----------

@app.route('/')
def index():
    db.init_db()
    card_count  = db.get_card_count(japan_only=True)
    deck_count  = db.get_deck_count()
    col_stats   = db.get_collection_stats()
    total_owned = sum(s['owned_cards'] for s in col_stats)
    total_cards = sum(s['total_cards'] for s in col_stats)
    return render_template('index.html',
                           card_count=card_count,
                           deck_count=deck_count,
                           total_owned=total_owned,
                           total_cards=total_cards)


@app.route('/cards')
def cards():
    db.init_db()
    sets = db.get_sets()
    japan_sets = [s for s in sets if s['japan_released']]
    card_count = db.get_card_count(japan_only=True)
    return render_template('cards.html',
                           sets=sets,
                           japan_sets=japan_sets,
                           card_count=card_count)


@app.route('/cards/<card_id>')
def card_detail(card_id):
    db.init_db()
    card = db.get_card(card_id)
    if not card:
        return redirect(url_for('cards'))
    abilities = []
    if card.get('abilities_json'):
        try:
            abilities = json.loads(card['abilities_json'])
        except Exception:
            abilities = []
    col = db.get_collection_card(card_id)
    search_name = urllib.parse.quote(card['full_name'])
    purchase_links = [
        {'name': 'カードラッシュ',
         'url': f'https://www.cardrush.jp/product/list?keyword={search_name}'},
        {'name': '遊々亭',
         'url': f'https://yuyu-tei.jp/game_top/lor/sell/search?ver=all&keyword={urllib.parse.quote(card["name"])}'},
    ]
    return render_template('card_detail.html',
                           card=card, abilities=abilities, col=col,
                           purchase_links=purchase_links)


@app.route('/collection')
def collection():
    db.init_db()
    stats = db.get_collection_stats()
    total_owned = sum(s['owned_cards'] for s in stats)
    total_cards = sum(s['total_cards'] for s in stats)
    filters = {
        'set_code': request.args.get('set_code'),
        'ink':      request.args.get('ink'),
        'rarity':   request.args.get('rarity'),
    }
    owned_cards = db.get_collection_cards(filters)
    sets = db.get_sets(japan_only=True)
    return render_template('collection.html',
                           stats=stats, owned_cards=owned_cards,
                           total_owned=total_owned, total_cards=total_cards,
                           sets=sets, filters=filters)


@app.route('/decks')
def decks():
    db.init_db()
    source = request.args.get('source', '')     # '' / 'user' / 'disneylorcana.jp'
    ink    = request.args.get('ink', '')
    decks_list = db.get_decks(
        source=source or None,
        ink=ink or None,
        limit=200,
    )
    return render_template('decks.html',
                           decks=decks_list,
                           filter_source=source,
                           filter_ink=ink)


@app.route('/decks/<int:deck_id>')
def deck_detail(deck_id):
    db.init_db()
    deck = db.get_deck(deck_id)
    if not deck:
        return redirect(url_for('decks'))
    cards_list = db.get_deck_cards(deck_id)
    total = sum(c['quantity'] for c in cards_list)

    # コストカーブ（0-10）
    cost_curve = {i: 0 for i in range(11)}
    ink_counts = {}
    for c in cards_list:
        cost = c.get('cost') if c.get('cost') is not None else 10
        if cost <= 10:
            cost_curve[cost] = cost_curve.get(cost, 0) + c['quantity']
        ink = c.get('ink', 'Unknown')
        ink_counts[ink] = ink_counts.get(ink, 0) + c['quantity']

    # アーキタイプリスト
    archetypes = [a.strip() for a in (deck.get('archetype') or '').split(',') if a.strip()]

    return render_template('deck_detail.html',
                           deck=deck, cards=cards_list, total=total,
                           cost_curve=cost_curve, ink_counts=ink_counts,
                           archetypes=archetypes)


@app.route('/prices')
def prices():
    db.init_db()
    set_code = request.args.get('set', '9')
    rarity   = request.args.get('rarity', '')
    sort     = request.args.get('sort', 'number')
    prices_list = db.get_prices(
        set_code=set_code or None,
        rarity=rarity or None,
        sort=sort,
    )
    meta = db.get_prices_meta()
    sets = db.get_sets(japan_only=True)
    RARITY_SHORT_LABELS = {
        'E': 'エンチャンテッド', 'EP': 'スペシャル', 'L': 'レジェンダリー',
        'SR': 'スーパーレア', 'R': 'レア', 'UC': 'アンコモン', 'C': 'コモン',
    }
    return render_template('prices.html',
                           prices=prices_list, meta=meta, sets=sets,
                           filter_set=set_code, filter_rarity=rarity,
                           sort=sort, RARITY_SHORT_LABELS=RARITY_SHORT_LABELS)


@app.route('/builder')
@app.route('/builder/<int:deck_id>')
def builder(deck_id=None):
    db.init_db()
    deck = db.get_deck(deck_id) if deck_id else None
    deck_cards = db.get_deck_cards(deck_id) if deck_id else []
    sets = db.get_sets(japan_only=True)
    return render_template('builder.html',
                           deck=deck, deck_cards=deck_cards, sets=sets,
                           edit_deck_id=deck_id)


# ---------- API ----------

@app.route('/api/cards')
def api_cards():
    db.init_db()
    page     = int(request.args.get('page', 1))
    per_page = int(request.args.get('per_page', 60))
    filters = {
        'japan_only': request.args.get('japan_only', '1') == '1',
        'inks':    request.args.getlist('ink[]'),
        'inkable': request.args.get('inkable', ''),
        'costs':   request.args.getlist('cost[]'),
        'types':   request.args.getlist('type[]'),
        'rarities': request.args.getlist('rarity[]'),
        'set_codes': request.args.getlist('set[]'),
        'q': request.args.get('q', '').strip(),
    }
    cards, total = db.get_cards_filtered(filters, page=page, per_page=per_page)
    return jsonify({'cards': cards, 'total': total, 'page': page,
                    'total_pages': (total + per_page - 1) // per_page})


@app.route('/api/collection/update', methods=['POST'])
def api_collection_update():
    data = request.json
    card_id = data.get('card_id')
    if not card_id:
        return jsonify({'success': False, 'error': 'card_id required'})
    try:
        db.upsert_collection(card_id,
                             int(data.get('quantity_normal', 0)),
                             int(data.get('quantity_foil', 0)))
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/deck/save', methods=['POST'])
def api_deck_save():
    db.init_db()
    data = request.json or {}
    name = (data.get('name') or '').strip()
    if not name:
        return jsonify({'success': False, 'error': 'デッキ名は必須です'})
    cards_raw = data.get('cards', [])
    cards = [{'card_name': c['card_name'], 'quantity': int(c['quantity'])}
             for c in cards_raw if c.get('card_name') and int(c.get('quantity', 0)) > 0]
    deck_data = {
        'name': name,
        'ink1': data.get('ink1') or None,
        'ink2': data.get('ink2') or None,
        'format': data.get('format', 'Core'),
        'archetype': ','.join(data.get('archetypes', [])) or None,
        'source': 'user',
        'source_url': None,
        'player_name': None,
        'tournament_name': None,
        'event_date': None,
        'notes': data.get('notes') or None,
    }
    try:
        deck_id = data.get('deck_id')
        if deck_id:
            db.update_deck(int(deck_id), deck_data, cards)
            return jsonify({'success': True, 'deck_id': int(deck_id)})
        else:
            deck_id = db.save_deck(deck_data, cards)
            return jsonify({'success': True, 'deck_id': deck_id})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/deck/<int:deck_id>/delete', methods=['DELETE'])
def api_deck_delete(deck_id):
    try:
        db.delete_deck(deck_id)
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/deck/<int:deck_id>/share')
def api_deck_share(deck_id):
    db.init_db()
    deck = db.get_deck(deck_id)
    if not deck:
        return jsonify({'success': False, 'error': 'not found'})
    cards = db.get_deck_cards(deck_id)
    # テキスト形式
    lines = [f"{c['quantity']} {c['card_name']}" for c in cards]
    text = '\n'.join(lines)
    # Base64エンコードURL
    encoded = base64.urlsafe_b64encode(json.dumps(
        {'name': deck['name'], 'cards': [{'n': c['card_name'], 'q': c['quantity']} for c in cards]}
    ).encode()).decode()
    share_url = f"/builder?import={encoded}"
    return jsonify({'success': True, 'text': text, 'share_url': share_url})


@app.route('/api/fetch/prices', methods=['POST'])
def api_fetch_prices():
    db.init_db()
    data     = request.json or {}
    set_code = str(data.get('set_code', '9'))
    task_id  = f'fetch_prices_{set_code}'
    if _fetch_tasks.get(task_id, {}).get('running'):
        return jsonify({'success': True, 'async': True, 'task_id': task_id, 'already_running': True})
    _fetch_tasks[task_id] = {'running': True, 'done': False}
    threading.Thread(target=_run_task, args=(task_id, fetcher.fetch_prices_from_lorhappy),
                     kwargs={'set_code': set_code}, daemon=True).start()
    return jsonify({'success': True, 'async': True, 'task_id': task_id})


@app.route('/api/fetch/cards', methods=['POST'])
def api_fetch_cards():
    db.init_db()
    task_id = 'fetch_cards'
    if _fetch_tasks.get(task_id, {}).get('running'):
        return jsonify({'success': True, 'async': True, 'task_id': task_id, 'already_running': True})
    _fetch_tasks[task_id] = {'running': True, 'done': False}
    threading.Thread(target=_run_task, args=(task_id, fetcher.fetch_cards),
                     daemon=True).start()
    return jsonify({'success': True, 'async': True, 'task_id': task_id})


@app.route('/api/fetch/jp-decks', methods=['POST'])
def api_fetch_jp_decks():
    db.init_db()
    data      = request.json or {}
    max_pages = int(data.get('max_pages', 5))
    task_id   = 'fetch_jp_decks'
    if _fetch_tasks.get(task_id, {}).get('running'):
        return jsonify({'success': True, 'async': True, 'task_id': task_id, 'already_running': True})
    _fetch_tasks[task_id] = {'running': True, 'done': False}
    threading.Thread(target=_run_task, args=(task_id, fetcher.fetch_jp_decks),
                     kwargs={'max_pages': max_pages}, daemon=True).start()
    return jsonify({'success': True, 'async': True, 'task_id': task_id})


@app.route('/api/fetch/status/<task_id>')
def api_fetch_status(task_id):
    status = _fetch_tasks.get(task_id, {'running': False, 'done': False, 'not_started': True})
    return jsonify(status)


@app.route('/api/sets')
def api_sets():
    db.init_db()
    return jsonify({'sets': db.get_sets()})


@app.route('/health')
def health():
    """ヘルスチェック兼デバッグエンドポイント"""
    supabase_url = os.environ.get('SUPABASE_URL', '')
    supabase_key = os.environ.get('SUPABASE_KEY', '')
    result = {
        'status': 'starting',
        'supabase_url_set': bool(supabase_url),
        'supabase_key_set': bool(supabase_key),
        'supabase_url_prefix': supabase_url[:30] if supabase_url else '',
    }
    try:
        count = db.get_card_count()
        result['status'] = 'ok'
        result['card_count'] = count
    except Exception as e:
        result['status'] = 'error'
        result['error'] = str(e)
        result['traceback'] = traceback.format_exc()
    return jsonify(result)


@app.errorhandler(500)
def internal_error(e):
    tb = traceback.format_exc()
    return jsonify({'error': str(e), 'traceback': tb}), 500


if __name__ == '__main__':
    db.init_db()
    port = int(os.environ.get('PORT', 5005))
    app.run(debug=False, host='0.0.0.0', port=port)
