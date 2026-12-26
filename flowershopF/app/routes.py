import io
import csv
from datetime import datetime, timedelta
from flask import (Blueprint, render_template, request, redirect,
                   url_for, flash, abort, send_file)
from flask_login import current_user, login_required
from sqlalchemy import func

from app import db
from app.models import (User, Product, Category, Salon, Discount, DeliveryRule,
                        ProductVariant, StockLog, Order, OrderItem)
from app.services import (role_required, get_cart, save_cart, cart_items,
                          calc_subtotal, calc_discount, calc_delivery,
                          set_status, recalc_regularity, compute_report,
                          STATUSES, STATUS_LABELS)


# ============================================================
#  АВТОРИЗАЦИЯ
# ============================================================
auth_bp = Blueprint('auth', __name__)


@auth_bp.route('/')
def index():
    return redirect(url_for('catalog.index'))


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        login_val = request.form.get('login', '').strip()
        user = User.query.filter_by(login=login_val).first()
        if user:
            from flask_login import login_user
            login_user(user)
            flash(f'Добро пожаловать, {user.login}!', 'success')
            return redirect(url_for('catalog.index'))
        flash('Пользователь с таким логином не найден', 'error')
    return render_template('login.html')


@auth_bp.route('/logout')
@login_required
def logout():
    from flask_login import logout_user
    logout_user()
    return redirect(url_for('catalog.index'))


# ============================================================
#  КАТАЛОГ
# ============================================================
catalog_bp = Blueprint('catalog', __name__)


@catalog_bp.route('/catalog')
def index():
    q = request.args.get('q', '').strip()
    category = request.args.get('category', '')
    sort = request.args.get('sort', '')

    if not current_user.is_authenticated:
        q, category, sort = '', '', ''

    query = Product.query
    if q:
        query = query.filter(func.lower(Product.name).like(f'%{q.lower()}%'))
    if category:
        try:
            query = query.filter(Product.category_id == int(category))
        except ValueError:
            pass
    if sort == 'name':
        query = query.order_by(Product.name)
    elif sort == 'price_asc':
        query = query.order_by(Product.price)
    elif sort == 'price_desc':
        query = query.order_by(Product.price.desc())

    return render_template('catalog.html',
                           products=query.all(),
                           categories=Category.query.all(),
                           q=q, category=category, sort=sort)


@catalog_bp.route('/product/<int:pid>')
def product(pid):
    p = db.session.get(Product, pid) or abort(404)
    return render_template('product.html', product=p)


# ============================================================
#  КОРЗИНА
# ============================================================
cart_bp = Blueprint('cart', __name__)


@cart_bp.route('/cart')
@role_required('user', 'manager', 'admin')
def view():
    items = cart_items(get_cart())
    subtotal = calc_subtotal(items)
    discount_sum, discount = calc_discount(subtotal, current_user)
    return render_template('cart.html', items=items, subtotal=subtotal,
                           discount_sum=discount_sum, discount=discount)


@cart_bp.route('/cart/add', methods=['POST'])
@role_required('user', 'manager', 'admin')
def add():
    vid = int(request.form['variant_id'])
    qty = int(request.form.get('qty', 1))
    v = db.session.get(ProductVariant, vid) or abort(404)
    if qty < 1 or qty > v.stock:
        flash('Некорректное количество', 'error')
        return redirect(url_for('catalog.product', pid=v.product_id))
    cart = get_cart()
    cart[str(vid)] = min(cart.get(str(vid), 0) + qty, v.stock)
    save_cart(cart)
    flash('Товар добавлен в корзину', 'success')
    return redirect(request.referrer or url_for('catalog.index'))


@cart_bp.route('/cart/update', methods=['POST'])
@role_required('user', 'manager', 'admin')
def update():
    vid = request.form['variant_id']
    qty = int(request.form.get('qty', 1))
    v = db.session.get(ProductVariant, int(vid)) or abort(404)
    if qty < 1 or qty > v.stock:
        flash('Некорректное количество', 'error')
    else:
        cart = get_cart()
        cart[vid] = qty
        save_cart(cart)
    return redirect(url_for('cart.view'))


@cart_bp.route('/cart/remove', methods=['POST'])
@role_required('user', 'manager', 'admin')
def remove():
    vid = request.form['variant_id']
    cart = get_cart()
    cart.pop(vid, None)
    save_cart(cart)
    return redirect(url_for('cart.view'))


# ============================================================
#  ОФОРМЛЕНИЕ ЗАКАЗА
# ============================================================
checkout_bp = Blueprint('checkout', __name__)


@checkout_bp.route('/checkout', methods=['GET', 'POST'])
@role_required('user', 'manager', 'admin')
def index():
    items = cart_items(get_cart())
    if not items:
        flash('Корзина пуста', 'error')
        return redirect(url_for('cart.view'))

    is_staff = current_user.role in ['manager', 'admin']
    target_client_id = current_user.id
    if is_staff and request.values.get('client_id'):
        try:
            target_client_id = int(request.values['client_id'])
        except (ValueError, TypeError):
            pass
    target_client = db.session.get(User, target_client_id) or current_user

    subtotal = calc_subtotal(items)
    discount_sum, discount = calc_discount(subtotal, target_client)
    delivery_type = request.values.get('delivery_type', 'pickup')
    delivery_cost = calc_delivery(subtotal - discount_sum, delivery_type)
    total = subtotal - discount_sum + delivery_cost

    if request.method == 'POST':
        for i in items:
            if i['qty'] > i['variant'].stock:
                flash(f"Недостаточно товара: {i['variant'].product.name}", 'error')
                return redirect(url_for('cart.view'))

        order = Order(
            number=datetime.utcnow().strftime('ORD-%Y%m%d-%H%M%S'),
            client_id=target_client.id,
            client_name=request.form['client_name'],
            delivery_type=delivery_type,
            address=request.form.get('address', '') if delivery_type == 'courier' else '',
            delivery_interval=request.form.get('delivery_interval', '') if delivery_type == 'courier' else '',
            salon_id=(int(request.form['salon_id'])
                      if delivery_type == 'pickup' and request.form.get('salon_id') else None),
            courier_id=(int(request.form['courier_id'])
                        if delivery_type == 'courier' and request.form.get('courier_id') else None),
            subtotal=subtotal, discount_sum=discount_sum,
            delivery_cost=delivery_cost, total=total, status='new',
        )
        db.session.add(order)
        db.session.flush()
        for i in items:
            db.session.add(OrderItem(order_id=order.id,
                                     variant_id=i['variant'].id,
                                     quantity=i['qty'],
                                     unit_price=i['price']))
            i['variant'].stock -= i['qty']
        db.session.commit()
        save_cart({})
        flash(f'Заказ {order.number} успешно оформлен!', 'success')
        return redirect(url_for('orders.detail', oid=order.id))

    return render_template('checkout.html',
                           items=items, subtotal=subtotal,
                           discount_sum=discount_sum, discount=discount,
                           delivery_cost=delivery_cost, total=total,
                           salons=Salon.query.all(),
                           couriers=User.query.filter_by(role='courier').all(),
                           clients=User.query.filter_by(role='user').all() if is_staff else [],
                           is_staff=is_staff,
                           selected_client_id=target_client_id,
                           default_name=target_client.full_name,
                           delivery_type=delivery_type)


# ============================================================
#  ЗАКАЗЫ
# ============================================================
orders_bp = Blueprint('orders', __name__)


def _filtered_orders(status_filter, date_filter, client_filter):
    query = Order.query
    if current_user.role == 'user':
        query = query.filter(Order.client_id == current_user.id)
    if current_user.role == 'courier':
        query = query.filter(Order.courier_id == current_user.id)
    if status_filter:
        query = query.filter(Order.status == status_filter)
    if date_filter:
        try:
            dt = datetime.strptime(date_filter, '%Y-%m-%d')
            query = query.filter(Order.created_at >= dt,
                                 Order.created_at < dt + timedelta(days=1))
        except ValueError:
            pass
    if client_filter and current_user.role in ['manager', 'admin']:
        query = query.filter(func.lower(Order.client_name)
                             .like(f'%{client_filter.lower()}%'))
    return query.order_by(Order.created_at.desc()).all()


@orders_bp.route('/orders')
@login_required
def list():
    status_filter = request.args.get('status', '')
    date_filter = request.args.get('date', '')
    client_filter = request.args.get('client', '').strip()
    return render_template('orders.html',
                           orders=_filtered_orders(status_filter, date_filter, client_filter),
                           status_filter=status_filter,
                           date_filter=date_filter,
                           client_filter=client_filter)


@orders_bp.route('/orders/<int:oid>')
@login_required
def detail(oid):
    order = db.session.get(Order, oid) or abort(404)
    if current_user.role == 'user' and order.client_id != current_user.id:
        abort(403)
    if current_user.role == 'courier' and order.courier_id != current_user.id:
        abort(403)
    return render_template('order_detail.html', order=order)


@orders_bp.route('/orders/<int:oid>/status', methods=['POST'])
@role_required('manager', 'admin')
def change_status(oid):
    order = db.session.get(Order, oid) or abort(404)
    if set_status(order, request.form['status']):
        flash('Статус заказа обновлён', 'success')
    else:
        flash('Недопустимый переход статуса', 'error')
    return redirect(url_for('orders.detail', oid=oid))


@orders_bp.route('/orders/<int:oid>/delete', methods=['POST'])
@role_required('manager', 'admin')
def delete(oid):
    order = db.session.get(Order, oid) or abort(404)
    if order.status not in ['cancelled', 'completed']:
        for it in order.items:
            it.variant.stock += it.quantity
    db.session.delete(order)
    db.session.commit()
    flash('Заказ удалён', 'success')
    return redirect(url_for('orders.list'))


@orders_bp.route('/orders/export')
@role_required('manager', 'admin')
def export():
    orders = _filtered_orders(request.args.get('status', ''),
                              request.args.get('date', ''),
                              request.args.get('client', '').strip())
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['Номер', 'Дата', 'Клиент', 'Статус',
                'Способ получения', 'Скидка', 'Доставка', 'Итого'])
    for o in orders:
        w.writerow([o.number, o.created_at.strftime('%d.%m.%Y %H:%M'),
                    o.client_name, STATUS_LABELS.get(o.status, o.status),
                    'Курьер' if o.delivery_type == 'courier' else 'Самовывоз',
                    o.discount_sum, o.delivery_cost, o.total])
    data = ('\ufeff' + buf.getvalue()).encode('utf-8')
    return send_file(io.BytesIO(data), mimetype='text/csv',
                     as_attachment=True, download_name='orders.csv')


# ============================================================
#  КУРЬЕР
# ============================================================
courier_bp = Blueprint('courier', __name__)


@courier_bp.route('/courier')
@role_required('courier')
def index():
    orders = (Order.query
              .filter_by(courier_id=current_user.id)
              .filter(Order.status.in_(['new', 'in_work', 'ready']))
              .order_by(Order.created_at).all())
    return render_template('courier.html', orders=orders)


@courier_bp.route('/courier/<int:oid>/deliver', methods=['POST'])
@role_required('courier')
def deliver(oid):
    order = db.session.get(Order, oid) or abort(404)
    if order.courier_id != current_user.id:
        abort(403)
    if order.status == 'ready':
        order.status = 'completed'
        db.session.commit()
        if order.client:
            recalc_regularity(order.client)
            db.session.commit()
        flash('Заказ отмечен как выполненный', 'success')
    else:
        flash('Заказ ещё не готов к выдаче', 'error')
    return redirect(url_for('courier.index'))


# ============================================================
#  ОТЧЁТ
# ============================================================
reports_bp = Blueprint('reports', __name__)


def _parse_period():
    end_str = request.args.get('end') or datetime.utcnow().strftime('%Y-%m-%d')
    start_str = (request.args.get('start')
                 or (datetime.utcnow() - timedelta(days=30)).strftime('%Y-%m-%d'))
    start_dt = datetime.strptime(start_str, '%Y-%m-%d')
    end_dt = datetime.strptime(end_str, '%Y-%m-%d') + timedelta(days=1)
    return start_str, end_str, start_dt, end_dt


@reports_bp.route('/report')
@role_required('manager', 'admin')
def index():
    try:
        start_str, end_str, start_dt, end_dt = _parse_period()
    except ValueError:
        flash('Некорректные даты', 'error')
        return redirect(url_for('reports.index'))
    data = compute_report(start_dt, end_dt)
    return render_template('report.html', data=data, start=start_str, end=end_str)


@reports_bp.route('/report/export')
@role_required('manager', 'admin')
def export():
    try:
        start_str, end_str, start_dt, end_dt = _parse_period()
    except ValueError:
        abort(400)
    data = compute_report(start_dt, end_dt)

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['Отчёт по продажам'])
    w.writerow(['Период', f'{start_str} — {end_str}'])
    w.writerow(['Количество заказов', data['count']])
    w.writerow(['Выручка', f"{data['revenue']:.2f}"])
    w.writerow(['Сумма скидок', f"{data['discount']:.2f}"])
    w.writerow(['Сумма доставки', f"{data['delivery']:.2f}"])
    w.writerow([])
    w.writerow(['Топ-5 товарных позиций', 'Количество продаж'])
    for name, qty in data['top5']:
        w.writerow([name, qty])

    csv_data = ('\ufeff' + buf.getvalue()).encode('utf-8')
    return send_file(io.BytesIO(csv_data), mimetype='text/csv',
                     as_attachment=True,
                     download_name=f'report_{start_str}_{end_str}.csv')


# ============================================================
#  АДМИНИСТРИРОВАНИЕ (справочники + остатки)
# ============================================================
admin_bp = Blueprint('admin', __name__)


@admin_bp.route('/admin/refs')
@role_required('admin')
def refs():
    return render_template('refs.html',
                           discounts=Discount.query.all(),
                           delivery_rules=DeliveryRule.query.all(),
                           salons=Salon.query.all())


@admin_bp.route('/admin/discounts/add', methods=['POST'])
@role_required('admin')
def discount_add():
    db.session.add(Discount(threshold=float(request.form['threshold']),
                            percent=float(request.form['percent'])))
    db.session.commit()
    flash('Скидка добавлена', 'success')
    return redirect(url_for('admin.refs'))


@admin_bp.route('/admin/discounts/<int:did>/delete', methods=['POST'])
@role_required('admin')
def discount_delete(did):
    d = db.session.get(Discount, did)
    if d:
        db.session.delete(d)
        db.session.commit()
    return redirect(url_for('admin.refs'))


@admin_bp.route('/admin/delivery/add', methods=['POST'])
@role_required('admin')
def delivery_add():
    ft = request.form.get('free_threshold')
    db.session.add(DeliveryRule(
        zone=request.form['zone'],
        cost=float(request.form['cost']),
        free_threshold=float(ft) if ft else None,
    ))
    db.session.commit()
    flash('Правило доставки добавлено', 'success')
    return redirect(url_for('admin.refs'))


@admin_bp.route('/admin/delivery/<int:rid>/delete', methods=['POST'])
@role_required('admin')
def delivery_delete(rid):
    r = db.session.get(DeliveryRule, rid)
    if r:
        db.session.delete(r)
        db.session.commit()
    return redirect(url_for('admin.refs'))


@admin_bp.route('/admin/salons/add', methods=['POST'])
@role_required('admin')
def salon_add():
    db.session.add(Salon(name=request.form['name'],
                         address=request.form.get('address', '')))
    db.session.commit()
    return redirect(url_for('admin.refs'))


@admin_bp.route('/admin/salons/<int:sid>/delete', methods=['POST'])
@role_required('admin')
def salon_delete(sid):
    s = db.session.get(Salon, sid)
    if s:
        db.session.delete(s)
        db.session.commit()
    return redirect(url_for('admin.refs'))


@admin_bp.route('/admin/stock')
@role_required('admin')
def stock():
    return render_template('stock.html', variants=ProductVariant.query.all())


@admin_bp.route('/admin/stock/<int:vid>/change', methods=['POST'])
@role_required('admin')
def stock_change(vid):
    v = db.session.get(ProductVariant, vid) or abort(404)
    try:
        change = int(request.form['change'])
    except ValueError:
        flash('Некорректное число', 'error')
        return redirect(url_for('admin.stock'))
    v.stock += change
    db.session.add(StockLog(user_id=current_user.id, variant_id=vid,
                            change=change, reason=request.form['reason']))
    db.session.commit()
    flash('Остаток изменён, запись в журнале создана', 'success')
    return redirect(url_for('admin.stock'))


@admin_bp.route('/admin/stock/log')
@role_required('admin')
def stock_log():
    logs = StockLog.query.order_by(StockLog.created_at.desc()).all()
    return render_template('stock_log.html', logs=logs)


# ---------- Экспортируем список всех blueprint'ов ----------
ALL_BLUEPRINTS = [
    auth_bp, catalog_bp, cart_bp, checkout_bp,
    orders_bp, courier_bp, reports_bp, admin_bp,
]