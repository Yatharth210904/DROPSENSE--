from database.db import db
from datetime import datetime

class User(db.Model):

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    username = db.Column(
        db.String(100),
        unique=True
    )

    email = db.Column(
        db.String(100),
        unique=True,
        nullable=False
    )

    password = db.Column(
        db.String(255)
    )

    is_admin = db.Column(
        db.Boolean,
        default=False
    )

    products = db.relationship(
        'Product',
        backref='user',
        lazy=True,
        cascade="all, delete-orphan"
    )


class Product(db.Model):

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    title = db.Column(
        db.String(200)
    )

    url = db.Column(
        db.Text
    )

    category = db.Column(
        db.String(50),
        default='other'
    )

    original_price = db.Column(
        db.Float
    )

    current_price = db.Column(
        db.Float
    )

    image_url = db.Column(
        db.Text
    )

    description = db.Column(
        db.Text
    )

    date_added = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )

    additional_images = db.Column(
        db.Text
    )

    competitor_history = db.Column(
        db.Text
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey('user.id'),
        nullable=False
    )

    # Establish relationship to price history entries
    history = db.relationship(
        'PriceHistory',
        backref='product',
        lazy=True,
        cascade="all, delete-orphan"
    )


class PriceHistory(db.Model):

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    product_id = db.Column(
        db.Integer,
        db.ForeignKey('product.id'),
        nullable=False
    )

    price = db.Column(
        db.Float,
        nullable=False
    )

    date_recorded = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )
