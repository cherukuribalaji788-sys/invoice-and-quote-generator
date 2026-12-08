from datetime import date
from decimal import Decimal
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from app import db, login_manager

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    company_name = db.Column(db.String(120))
    clients = db.relationship("Client", backref="owner", lazy=True)
    invoices = db.relationship("Invoice", backref="owner", lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

class Client(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120))
    address = db.Column(db.Text)
    invoices = db.relationship("Invoice", backref="client", lazy=True)

class Invoice(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    client_id = db.Column(db.Integer, db.ForeignKey("client.id"), nullable=False)
    number = db.Column(db.String(20), nullable=False)
    issue_date = db.Column(db.Date, default=date.today)
    due_date = db.Column(db.Date)
    status = db.Column(db.String(20), default="draft")
    tax_rate = db.Column(db.Numeric(5, 2), default=0)
    notes = db.Column(db.Text)
    items = db.relationship("InvoiceItem", backref="invoice",
                            cascade="all, delete-orphan", lazy=True)

    @property
    def subtotal(self):
        return sum((i.total for i in self.items), Decimal("0"))

    @property
    def tax_amount(self):
        return (self.subtotal * Decimal(self.tax_rate or 0) / 100).quantize(Decimal("0.01"))

    @property
    def total(self):
        return self.subtotal + self.tax_amount

    @property
    def display_status(self):
        if self.status == "sent" and self.due_date and self.due_date < date.today():
            return "overdue"
        return self.status

class InvoiceItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoice.id"), nullable=False)
    description = db.Column(db.String(255), nullable=False)
    quantity = db.Column(db.Numeric(10, 2), default=1)
    unit_price = db.Column(db.Numeric(10, 2), nullable=False)

    @property
    def total(self):
        return (Decimal(self.quantity) * Decimal(self.unit_price)).quantize(Decimal("0.01"))