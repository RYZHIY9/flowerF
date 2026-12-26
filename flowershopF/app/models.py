from datetime import datetime
from flask_login import UserMixin
from app import db


# ---------- Пользователи ----------
class User(UserMixin, db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    login = db.Column(db.String(50), unique=True, nullable=False)
    last_name = db.Column(db.String(100), default='')
    first_name = db.Column(db.String(100), default='')
    middle_name = db.Column(db.String(100), default='')
    role = db.Column(db.String(20), default='user')
    phone = db.Column(db.String(30), default='')
    is_regular = db.Column(db.Boolean, default=False)

    @property
    def full_name(self):
        return f"{self.last_name} {self.first_name} {self.middle_name}".strip()

    def get_id(self):
        return str(self.id)


# ---------- Каталог ----------
class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100))


class Subcategory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100))
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'))
    category = db.relationship('Category')


class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200))
    description = db.Column(db.Text, default='')
    composition = db.Column(db.Text, default='')
    production = db.Column(db.String(100), default='')
    price = db.Column(db.Float, default=0)
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'))
    subcategory_id = db.Column(db.Integer, db.ForeignKey('subcategory.id'))

    category = db.relationship('Category')
    subcategory = db.relationship('Subcategory')
    images = db.relationship('ProductImage', backref='product',
                             cascade='all, delete-orphan')
    variants = db.relationship('ProductVariant', backref='product',
                               cascade='all, delete-orphan')


class ProductImage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'))
    url = db.Column(db.String(500))


class Packaging(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100))


class Size(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50))


class ProductVariant(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'))
    packaging_id = db.Column(db.Integer, db.ForeignKey('packaging.id'))
    size_id = db.Column(db.Integer, db.ForeignKey('size.id'))
    stock = db.Column(db.Integer, default=0)
    price = db.Column(db.Float, nullable=True)

    packaging = db.relationship('Packaging')
    size = db.relationship('Size')

    def effective_price(self):
        return self.price if self.price is not None else self.product.price


# ---------- Справочники ----------
class Salon(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200))
    address = db.Column(db.String(300), default='')


class Discount(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    threshold = db.Column(db.Float)
    percent = db.Column(db.Float)


class DeliveryRule(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    zone = db.Column(db.String(100))
    cost = db.Column(db.Float)
    free_threshold = db.Column(db.Float, nullable=True)


# ---------- Заказы ----------
class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(50), unique=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    client_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    client_name = db.Column(db.String(200))
    status = db.Column(db.String(30), default='new')
    delivery_type = db.Column(db.String(20), default='pickup')
    address = db.Column(db.String(300), default='')
    delivery_interval = db.Column(db.String(100), default='')
    salon_id = db.Column(db.Integer, db.ForeignKey('salon.id'), nullable=True)
    subtotal = db.Column(db.Float, default=0)
    discount_sum = db.Column(db.Float, default=0)
    delivery_cost = db.Column(db.Float, default=0)
    total = db.Column(db.Float, default=0)
    courier_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)

    client = db.relationship('User', foreign_keys=[client_id])
    courier = db.relationship('User', foreign_keys=[courier_id])
    salon = db.relationship('Salon')
    items = db.relationship('OrderItem', backref='order',
                            cascade='all, delete-orphan')


class OrderItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('order.id'))
    variant_id = db.Column(db.Integer, db.ForeignKey('product_variant.id'))
    quantity = db.Column(db.Integer, default=1)
    unit_price = db.Column(db.Float)
    variant = db.relationship('ProductVariant')


# ---------- Журнал остатков ----------
class StockLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    variant_id = db.Column(db.Integer, db.ForeignKey('product_variant.id'))
    change = db.Column(db.Integer)
    reason = db.Column(db.String(300))

    user = db.relationship('User')
    variant = db.relationship('ProductVariant')


# ---------- Наполнение БД ----------
def seed():
    if User.query.first():
        return

    db.session.add_all([
        User(login='admin',   last_name='Иванов',    first_name='Иван',    middle_name='Иванович', role='admin'),
        User(login='manager', last_name='Петрова',   first_name='Мария',   role='manager'),
        User(login='courier', last_name='Сидоров',   first_name='Олег',    role='courier'),
        User(login='client1', last_name='Смирнов',   first_name='Алексей', role='user', phone='+7 999 000-00-01'),
        User(login='client2', last_name='Кузнецова', first_name='Анна',    role='user', phone='+7 999 000-00-02'),
    ])
    db.session.flush()

    cat1 = Category(name='Букеты')
    cat2 = Category(name='Комнатные растения')
    db.session.add_all([cat1, cat2]); db.session.flush()
    sub1 = Subcategory(name='Розы', category_id=cat1.id)
    sub2 = Subcategory(name='Микс-букеты', category_id=cat1.id)
    db.session.add_all([sub1, sub2]); db.session.flush()

    pack1 = Packaging(name='Крафт-бумага')
    pack2 = Packaging(name='Плёнка')
    pack3 = Packaging(name='Коробка')
    size1, size2, size3 = Size(name='S'), Size(name='M'), Size(name='L')
    db.session.add_all([pack1, pack2, pack3, size1, size2, size3]); db.session.flush()

    p1 = Product(name='Букет 15 роз', description='Классический букет',
                 composition='15 роз, зелень', production='Эквадор',
                 price=2500, category_id=cat1.id, subcategory_id=sub1.id)
    p2 = Product(name='Микс-букет «Весна»', description='Сезонный микс',
                 composition='Розы, герберы, хризантемы', production='Россия',
                 price=1800, category_id=cat1.id, subcategory_id=sub2.id)
    p3 = Product(name='Монстера в горшке', description='Крупное растение',
                 composition='Монстера, горшок, грунт', production='Нидерланды',
                 price=3500, category_id=cat2.id)
    db.session.add_all([p1, p2, p3]); db.session.flush()

    db.session.add_all([
        ProductImage(product_id=p1.id, url='https://images.unsplash.com/photo-1561181286-d3fee7d55364?w=600'),
        ProductImage(product_id=p2.id, url='https://images.unsplash.com/photo-1490750967868-88aa4486c946?w=600'),
        ProductImage(product_id=p3.id, url='https://images.unsplash.com/photo-1614594975525-e45190c55d0b?w=600'),
    ])

    db.session.add_all([
        ProductVariant(product_id=p1.id, packaging_id=pack1.id, size_id=size2.id, stock=20, price=2500),
        ProductVariant(product_id=p1.id, packaging_id=pack2.id, size_id=size3.id, stock=15, price=3200),
        ProductVariant(product_id=p2.id, packaging_id=pack1.id, size_id=size1.id, stock=10, price=1800),
        ProductVariant(product_id=p2.id, packaging_id=pack2.id, size_id=size2.id, stock=12, price=2200),
        ProductVariant(product_id=p3.id, packaging_id=pack3.id, size_id=size1.id, stock=5,  price=3500),
    ])

    db.session.add_all([
        Salon(name='Салон на Невском', address='Невский пр., 10'),
        Salon(name='Салон на Арбате',  address='ул. Арбат, 5'),
        Discount(threshold=0,    percent=5),
        Discount(threshold=5000, percent=10),
        DeliveryRule(zone='Город', cost=300, free_threshold=3000),
    ])
    db.session.commit()