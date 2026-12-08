from flask_mail import Message
from app import mail
from io import BytesIO
from flask import make_response
from xhtml2pdf import pisa
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from flask import render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from flask_wtf import FlaskForm
from wtforms import StringField, TextAreaField, SubmitField, SelectField, DateField, DecimalField
from wtforms.validators import DataRequired, Email, Optional
from app import db
from app.main import bp
from app.models import Client, Invoice, InvoiceItem

class ClientForm(FlaskForm):
    name = StringField("Name", validators=[DataRequired()])
    email = StringField("Email", validators=[Optional(), Email()])
    address = TextAreaField("Address")
    submit = SubmitField("Save")

@bp.route("/")
@login_required
def index():
    my_invoices = Invoice.query.filter_by(user_id=current_user.id).all()
    earned = sum((i.total for i in my_invoices if i.status == "paid"), Decimal("0"))
    outstanding = sum((i.total for i in my_invoices if i.status == "sent"), Decimal("0"))
    overdue = [i for i in my_invoices if i.display_status == "overdue"]

    monthly = {}
    for i in my_invoices:
        if i.status == "paid" and i.issue_date:
            key = i.issue_date.strftime("%Y-%m")
            monthly[key] = monthly.get(key, 0) + float(i.total)
    labels = sorted(monthly.keys())
    values = [monthly[k] for k in labels]

    return render_template("index.html", earned=earned, outstanding=outstanding,
                           overdue_count=len(overdue), labels=labels, values=values)

@bp.route("/clients")
@login_required
def clients():
    items = Client.query.filter_by(user_id=current_user.id).all()
    return render_template("clients/list.html", clients=items)

@bp.route("/clients/new", methods=["GET", "POST"])
@login_required
def client_new():
    form = ClientForm()
    if form.validate_on_submit():
        c = Client(user_id=current_user.id, name=form.name.data,
                   email=form.email.data, address=form.address.data)
        db.session.add(c)
        db.session.commit()
        flash("Client added.")
        return redirect(url_for("main.clients"))
    return render_template("clients/form.html", form=form, title="New client")

@bp.route("/clients/<int:client_id>/edit", methods=["GET", "POST"])
@login_required
def client_edit(client_id):
    c = Client.query.filter_by(id=client_id, user_id=current_user.id).first_or_404()
    form = ClientForm(obj=c)
    if form.validate_on_submit():
        c.name = form.name.data
        c.email = form.email.data
        c.address = form.address.data
        db.session.commit()
        flash("Client updated.")
        return redirect(url_for("main.clients"))
    return render_template("clients/form.html", form=form, title="Edit client")

@bp.route("/clients/<int:client_id>/delete", methods=["POST"])
@login_required
def client_delete(client_id):
    c = Client.query.filter_by(id=client_id, user_id=current_user.id).first_or_404()
    db.session.delete(c)
    db.session.commit()
    flash("Client deleted.")
    return redirect(url_for("main.clients"))
class InvoiceForm(FlaskForm):
    client_id = SelectField("Client", coerce=int, validators=[DataRequired()])
    issue_date = DateField("Issue date", default=date.today, validators=[DataRequired()])
    due_date = DateField("Due date", default=lambda: date.today() + timedelta(days=14),
                         validators=[DataRequired()])
    tax_rate = DecimalField("Tax %", default=0, places=2)
    notes = TextAreaField("Notes")
    submit = SubmitField("Save invoice")


def next_invoice_number():
    count = Invoice.query.filter_by(user_id=current_user.id).count()
    return f"INV-{count + 1:04d}"


@bp.route("/invoices")
@login_required
def invoices():
    items = (Invoice.query.filter_by(user_id=current_user.id)
             .order_by(Invoice.id.desc()).all())
    return render_template("invoices/list.html", invoices=items)


@bp.route("/invoices/new", methods=["GET", "POST"])
@login_required
def invoice_new():
    form = InvoiceForm()
    my_clients = Client.query.filter_by(user_id=current_user.id).all()
    form.client_id.choices = [(c.id, c.name) for c in my_clients]
    if not my_clients:
        flash("Add a client first.")
        return redirect(url_for("main.client_new"))

    if form.validate_on_submit():
        descriptions = request.form.getlist("description")
        quantities = request.form.getlist("quantity")
        prices = request.form.getlist("unit_price")

        rows = []
        try:
            for d, q, p in zip(descriptions, quantities, prices):
                if d.strip():
                    rows.append((d.strip(), Decimal(q or "1"), Decimal(p or "0")))
        except InvalidOperation:
            flash("Quantity and price must be numbers.")
            return render_template("invoices/form.html", form=form)

        if not rows:
            flash("Add at least one line item.")
            return render_template("invoices/form.html", form=form)

        inv = Invoice(user_id=current_user.id, client_id=form.client_id.data,
                      number=next_invoice_number(), issue_date=form.issue_date.data,
                      due_date=form.due_date.data, tax_rate=form.tax_rate.data or 0,
                      notes=form.notes.data, status="draft")
        for d, q, p in rows:
            inv.items.append(InvoiceItem(description=d, quantity=q, unit_price=p))
        db.session.add(inv)
        db.session.commit()
        flash(f"Invoice {inv.number} created.")
        return redirect(url_for("main.invoice_view", invoice_id=inv.id))
    return render_template("invoices/form.html", form=form)


@bp.route("/invoices/<int:invoice_id>")
@login_required
def invoice_view(invoice_id):
    inv = Invoice.query.filter_by(id=invoice_id, user_id=current_user.id).first_or_404()
    return render_template("invoices/view.html", inv=inv)
@bp.route("/invoices/<int:invoice_id>/status", methods=["POST"])
@login_required
def invoice_status(invoice_id):
    inv = Invoice.query.filter_by(id=invoice_id, user_id=current_user.id).first_or_404()
    new_status = request.form.get("status")
    if new_status in ("draft", "sent", "paid"):
        inv.status = new_status
        db.session.commit()
        flash(f"{inv.number} marked as {new_status}.")
    return redirect(url_for("main.invoice_view", invoice_id=inv.id))
@bp.route("/invoices/<int:invoice_id>/pdf")
@login_required
def invoice_pdf(invoice_id):
    inv = Invoice.query.filter_by(id=invoice_id, user_id=current_user.id).first_or_404()
    html = render_template("invoices/pdf.html", inv=inv, company=current_user.company_name)
    buffer = BytesIO()
    result = pisa.CreatePDF(html, dest=buffer)
    if result.err:
        flash("Could not generate PDF.")
        return redirect(url_for("main.invoice_view", invoice_id=inv.id))
    response = make_response(buffer.getvalue())
    response.headers["Content-Type"] = "application/pdf"
    response.headers["Content-Disposition"] = f"attachment; filename={inv.number}.pdf"
    return response
@bp.route("/invoices/<int:invoice_id>/send", methods=["POST"])
@login_required
def invoice_send(invoice_id):
    inv = Invoice.query.filter_by(id=invoice_id, user_id=current_user.id).first_or_404()
    if not inv.client.email:
        flash("This client has no email address.")
        return redirect(url_for("main.invoice_view", invoice_id=inv.id))

    html = render_template("invoices/pdf.html", inv=inv, company=current_user.company_name)
    buffer = BytesIO()
    result = pisa.CreatePDF(html, dest=buffer)
    if result.err:
        flash("Could not generate PDF.")
        return redirect(url_for("main.invoice_view", invoice_id=inv.id))

    msg = Message(
        subject=f"Invoice {inv.number} from {current_user.company_name}",
        recipients=[inv.client.email],
        body=(f"Hello {inv.client.name},\n\n"
              f"Please find attached invoice {inv.number} for {inv.total}.\n"
              f"Due date: {inv.due_date}.\n\nThank you,\n{current_user.company_name}"),
    )
    msg.attach(f"{inv.number}.pdf", "application/pdf", buffer.getvalue())
    mail.send(msg)

    if inv.status == "draft":
        inv.status = "sent"
        db.session.commit()
    flash(f"Invoice {inv.number} sent to {inv.client.email}.")
    return redirect(url_for("main.invoice_view", invoice_id=inv.id))