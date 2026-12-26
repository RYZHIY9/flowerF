from collections import Counter
from functools import wraps
from flask import session, abort
from flask_login import current_user, login_required
from app import db
from app.models import Order, Discount, DeliveryRule, ProductVariant

# ---------- Константы ----------
STATUSES = ['new', 'in_work', 'ready', 'completed', 'cancelled']
STATUS_LABELS = {
    'new': 'Новый',
    'in_work': 'В работе',
    'ready': 'Готов к выдаче',
    'completed': 'Выполнен',
    'cancelled': 'Отменён',
}
TRANSITIONS = {
    'new': ['in_work', 'cancelled'],
    'in_work': ['ready'],
    'ready': ['completed'],
    'completed': [],
    'cancelled': [],
}


# ---------- Декораторы ----------
def role_required(*roles):
    def deco(f):
        @wraps(f)
        @login_required
        def wrapper(*a, **kw):
            if current_user.role not in roles:
                abort(403)
            return f(*a, **kw)
        return wrapper
    return deco


# ---------- Корзина (cookie-сессия) ----------
def get_cart():
    return session.get('cart', {})


def save_cart(cart):
    session['cart'] = cart
    session.modified = True


def cart_items(cart):
    result = []
    for vid, qty in cart.items():
        v = db.session.get(ProductVariant, int(vid))
        if not v:
            continue
        price = v.effective_price()
        result.append({'variant': v, 'qty': qty, 'price': price, 'sum': price * qty})
    return result


# ---------- Расчёт стоимости ----------
def calc_subtotal(items):
    return sum(i['sum'] for i in items)


def calc_discount(subtotal, user):
    if not user or not getattr(user, 'id', None):
        return 0, None
    completed = Order.query.filter_by(client_id=user.id, status='completed').count()
    if completed == 0:
        return 0, None
    for r in Discount.query.order_by(Discount.threshold.desc()).all():
        if subtotal >= r.threshold:
            return round(subtotal * r.percent / 100, 2), r
    return 0, None


def calc_delivery(subtotal_after_discount, delivery_type):
    if delivery_type != 'courier':
        return 0.0
    rules = DeliveryRule.query.all()
    if not rules:
        return 0.0
    rule = rules[0]
    if rule.free_threshold and subtotal_after_discount >= rule.free_threshold:
        return 0.0
    return rule.cost


# ---------- Жизненный цикл заказа ----------
def recalc_regularity(user):
    if not user:
        return
    completed = Order.query.filter_by(client_id=user.id, status='completed').count()
    user.is_regular = completed > 0


def set_status(order, new_status):
    if new_status not in TRANSITIONS.get(order.status, []):
        return False
    if new_status == 'cancelled':
        for item in order.items:
            item.variant.stock += item.quantity
    order.status = new_status
    db.session.commit()
    if order.client:
        recalc_regularity(order.client)
        db.session.commit()
    return True


# ---------- Отчёт ----------
def compute_report(start_dt, end_dt):
    orders = Order.query.filter(
        Order.created_at >= start_dt,
        Order.created_at < end_dt,
        Order.status == 'completed',
    ).all()
    count = len(orders)
    revenue = sum(o.total for o in orders)
    discount = sum(o.discount_sum for o in orders)
    delivery = sum(o.delivery_cost for o in orders)
    cnt = Counter()
    for o in orders:
        for it in o.items:
            v = it.variant
            name = f"{v.product.name} / {v.packaging.name} / {v.size.name}"
            cnt[name] += it.quantity
    return {'count': count, 'revenue': revenue, 'discount': discount,
            'delivery': delivery, 'top5': cnt.most_common(5)}