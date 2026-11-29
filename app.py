import os, re, secrets, sqlite3, urllib.parse
from functools import wraps
from flask import (Flask, g, render_template, request, redirect, url_for,
                   session, flash, abort, jsonify)
from werkzeug.security import generate_password_hash, check_password_hash
import seed

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get("DB_PATH", os.path.join(BASE, "pineandpour.db"))

# ---- settings you will want to change (or set as environment variables) ----
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")
UPI_ID = os.environ.get("UPI_ID", "")            # e.g. pineandpour@okhdfcbank. Enables the real UPI app link.
ADDRESS = os.environ.get("SHOP_ADDRESS", "Add your address here")
PHONE = os.environ.get("SHOP_PHONE", "Add your phone number here")
DELIVERY_FEE = int(os.environ.get("DELIVERY_FEE", "0"))   # rupees, 0 = free delivery

PAYMENT_METHODS = [
    ("upi", "UPI", "GPay, PhonePe, Paytm or any UPI app"),
    ("card", "Credit or debit card", "Visa, Mastercard, RuPay"),
    ("netbanking", "Net banking", "All major Indian banks"),
    ("wallet", "Wallet", "Paytm, PhonePe, Amazon Pay"),
    ("cod", "Cash on delivery", "Pay in cash when your order arrives or at the counter"),
]
PAY_LABEL = {k: v for k, v, _ in PAYMENT_METHODS}
BANKS = ["State Bank of India", "HDFC Bank", "ICICI Bank", "Axis Bank",
         "Punjab National Bank", "Kotak Mahindra Bank", "Bank of Baroda", "Other bank"]
ORDER_STATUSES = ["New", "Preparing", "Ready", "Out for delivery", "Completed", "Cancelled"]
COLLECTIONS = {
    "Breakfast": ("i-pan", "Start the morning well.", "From parathas and dosas to pancakes and croissants.",
                  "Parathas, dosas, pancakes and croissants"),
    "Lunch": ("i-thali", "A table worth lingering at.", "Thalis, biryani, pasta, pizza and more.",
              "Thalis, biryani, pasta and pizza"),
    "Dinner": ("i-cloche", "Dinner for two, or ten.", "Royal curries, tandoor, sizzlers and the Grand Feast.",
               "Royal curries, tandoor and sizzlers"),
    "Drinks": ("i-cup", "Sip slowly.", "Coffee, tea, shakes and mocktails, made to order.",
               "Coffee, tea, shakes and mocktails"),
}

app = Flask(__name__)

def _secret():
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    p = os.path.join(BASE, ".secret_key")
    if not os.path.exists(p):
        open(p, "w").write(secrets.token_hex(32))
    return open(p).read().strip()

app.secret_key = _secret()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")


# ---------------- database ----------------
def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def _close(_):
    d = g.pop("db", None)
    if d:
        d.close()

def init_db():
    con = sqlite3.connect(DB)
    con.executescript("""
    CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, email TEXT UNIQUE,
        phone TEXT, pw TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS items(
        id INTEGER PRIMARY KEY AUTOINCREMENT, collection TEXT, category TEXT,
        cat_note TEXT DEFAULT '', name TEXT, description TEXT DEFAULT '',
        price INTEGER NOT NULL, available INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS orders(
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, name TEXT, phone TEXT,
        order_type TEXT, address TEXT, notes TEXT, payment_method TEXT,
        subtotal INTEGER, delivery_fee INTEGER, total INTEGER,
        status TEXT DEFAULT 'New', pay_status TEXT, pay_ref TEXT DEFAULT '',
        created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS order_items(
        id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER, name TEXT,
        price INTEGER, qty INTEGER);
    CREATE TABLE IF NOT EXISTS reservations(
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, phone TEXT, guests TEXT,
        date TEXT, time TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
    """)
    if con.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 0:
        con.executemany(
            "INSERT INTO items(collection,category,cat_note,name,description,price) VALUES(?,?,?,?,?,?)",
            seed.build_rows())
    con.commit()
    con.close()


# ---------------- helpers ----------------
def inr(v):
    v = int(round(v))
    s = str(abs(v))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        s = head + "," + tail
    return ("-" if v < 0 else "") + "₹" + s

app.jinja_env.filters["inr"] = inr

def icon_for(t):
    if re.search(r"Shake|Mocktail|Juice", t): return "i-shake"
    if re.search(r"Coffee|Tea|Drinks", t): return "i-cup"
    if re.search(r"Pastr|Dessert|Ice Cream", t): return "i-cake"
    if re.search(r"Pizza", t): return "i-pizza"
    if re.search(r"Pasta|Italian|Asian", t): return "i-pasta"
    if re.search(r"Burger|Lunch Bowls|Sizzler|Combo|Starter|Sides", t): return "i-cloche"
    if re.search(r"Thali|Indian|Curries|Biryani|Rice", t): return "i-thali"
    return "i-pan"

def current_user():
    uid = session.get("uid")
    if not uid:
        return None
    return db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()

def cart_data():
    cart = session.get("cart", {})
    lines, subtotal, count = [], 0, 0
    for iid, qty in cart.items():
        it = db().execute("SELECT * FROM items WHERE id=?", (iid,)).fetchone()
        if it and it["available"]:
            sub = it["price"] * qty
            lines.append({"item": it, "qty": qty, "sub": sub})
            subtotal += sub
            count += qty
    return lines, subtotal, count

@app.context_processor
def inject():
    _, subtotal, count = cart_data()
    return dict(user=current_user(), cart_count=count, cart_subtotal=subtotal,
                shop_address=ADDRESS, shop_phone=PHONE, COLLECTIONS=COLLECTIONS,
                is_admin=bool(session.get("admin")))

def login_required(f):
    @wraps(f)
    def w(*a, **k):
        if not session.get("uid"):
            flash("Please log in or register to continue.")
            return redirect(url_for("account", next=request.path))
        return f(*a, **k)
    return w

def admin_required(f):
    @wraps(f)
    def w(*a, **k):
        if not session.get("admin"):
            return redirect(url_for("admin_login"))
        return f(*a, **k)
    return w

def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]

app.jinja_env.globals["csrf_token"] = csrf_token

@app.before_request
def csrf_protect():
    if request.method == "POST":
        sent = request.form.get("_csrf") or request.headers.get("X-CSRF")
        if not sent or sent != session.get("_csrf"):
            abort(400, "Your session expired. Go back, refresh the page and try again.")

def safe_next(n):
    return n if n and n.startswith("/") and not n.startswith("//") else url_for("home")


# ---------------- public pages ----------------
@app.route("/")
def home():
    counts = {r["collection"]: r["n"] for r in db().execute(
        "SELECT collection, COUNT(DISTINCT category) n FROM items GROUP BY collection")}
    return render_template("home.html", counts=counts)

@app.post("/reserve")
def reserve():
    f = request.form
    if not all(f.get(k, "").strip() for k in ("n", "p", "d")):
        flash("Please fill in your name, phone and date.")
        return redirect(url_for("home") + "#reserve")
    db().execute("INSERT INTO reservations(name,phone,guests,date,time) VALUES(?,?,?,?,?)",
                 (f["n"].strip(), f["p"].strip(), f.get("g", "2"), f["d"], f.get("t", "")))
    db().commit()
    flash(f"Thank you, {f['n'].split()[0]}. Your request is received and we will call you to confirm.")
    return redirect(url_for("home") + "#reserve")

@app.route("/menu")
def menu_index():
    return redirect(url_for("menu", collection="Breakfast"))

@app.route("/menu/<collection>")
def menu(collection):
    if collection not in COLLECTIONS:
        abort(404)
    rows = db().execute("SELECT * FROM items WHERE collection=? AND available=1 ORDER BY id",
                        (collection,)).fetchall()
    cats = []
    for r in rows:
        if not cats or cats[-1]["name"] != r["category"]:
            cats.append({"name": r["category"], "note": r["cat_note"], "icon": icon_for(r["category"]), "items": []})
        cats[-1]["items"].append(r)
    return render_template("menu.html", collection=collection, cats=cats,
                           banner=COLLECTIONS[collection], cart=session.get("cart", {}))


# ---------------- account ----------------
@app.route("/account", methods=["GET", "POST"])
def account():
    mode = request.args.get("mode", "in")
    nxt = request.args.get("next", "")
    if request.method == "POST":
        f = request.form
        mode = f.get("mode", "in")
        email = f.get("email", "").strip().lower()
        if mode == "up":
            name, phone, pw = f.get("name", "").strip(), f.get("phone", "").strip(), f.get("password", "")
            if not (name and re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email) and len(re.sub(r"\D", "", phone)) >= 10):
                flash("Enter your name, a valid email and a phone number with at least 10 digits.")
            elif len(pw) < 6:
                flash("Use a password with at least 6 characters.")
            elif db().execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
                flash("This email already has an account. Please log in.")
                mode = "in"
            else:
                cur = db().execute("INSERT INTO users(name,email,phone,pw) VALUES(?,?,?,?)",
                                   (name, email, phone, generate_password_hash(pw)))
                db().commit()
                session["uid"] = cur.lastrowid
                return redirect(safe_next(f.get("next")) if f.get("next") else url_for("menu_index"))
        else:
            u = db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            if not u:
                flash("No account found for this email. Please register first.")
            elif not check_password_hash(u["pw"], f.get("password", "")):
                flash("Wrong password. Please try again.")
            else:
                session["uid"] = u["id"]
                return redirect(safe_next(f.get("next")) if f.get("next") else url_for("menu_index"))
        nxt = f.get("next", "")
    return render_template("account.html", mode=mode, next=nxt)

@app.route("/logout")
def logout():
    session.pop("uid", None)
    return redirect(url_for("home"))


# ---------------- cart ----------------
def _cart_json():
    _, subtotal, count = cart_data()
    return jsonify(count=count, subtotal=inr(subtotal), qty=None)

@app.post("/cart/set/<int:iid>")
def cart_set(iid):
    it = db().execute("SELECT * FROM items WHERE id=? AND available=1", (iid,)).fetchone()
    if not it:
        abort(404)
    try:
        qty = max(0, min(50, int(request.form.get("qty", request.json.get("qty") if request.is_json else 1))))
    except (TypeError, ValueError):
        qty = 1
    cart = session.get("cart", {})
    if qty == 0:
        cart.pop(str(iid), None)
    else:
        cart[str(iid)] = qty
    session["cart"] = cart
    if request.headers.get("X-Requested-With") == "fetch":
        _, subtotal, count = cart_data()
        return jsonify(count=count, subtotal=inr(subtotal), qty=qty)
    return redirect(request.referrer or url_for("cart"))

@app.route("/cart")
def cart():
    lines, subtotal, _ = cart_data()
    return render_template("cart.html", lines=lines, subtotal=subtotal)


# ---------------- checkout & payment ----------------
@app.route("/checkout", methods=["GET", "POST"])
@login_required
def checkout():
    lines, subtotal, _ = cart_data()
    if not lines:
        return redirect(url_for("cart"))
    u = current_user()
    form = {"name": u["name"], "phone": u["phone"], "order_type": "delivery", "payment_method": "upi"}
    if request.method == "POST":
        f = request.form
        form = dict(f)
        otype = f.get("order_type", "delivery")
        method = f.get("payment_method")
        err = None
        if otype not in ("delivery", "takeaway"):
            err = "Choose delivery or takeaway."
        elif not f.get("name", "").strip() or len(re.sub(r"\D", "", f.get("phone", ""))) < 10:
            err = "Enter your name and a phone number with at least 10 digits."
        elif otype == "delivery" and not f.get("address", "").strip():
            err = "Enter a delivery address."
        elif method not in PAY_LABEL:
            err = "Choose a payment method."
        if err:
            flash(err)
        else:
            fee = DELIVERY_FEE if otype == "delivery" else 0
            total = subtotal + fee
            con = db()
            cur = con.execute(
                "INSERT INTO orders(user_id,name,phone,order_type,address,notes,payment_method,"
                "subtotal,delivery_fee,total,pay_status) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (u["id"], f["name"].strip(), f["phone"].strip(), otype, f.get("address", "").strip(),
                 f.get("notes", "").strip(), method, subtotal, fee, total,
                 "Pay in cash" if method == "cod" else "Awaiting payment"))
            oid = cur.lastrowid
            con.executemany("INSERT INTO order_items(order_id,name,price,qty) VALUES(?,?,?,?)",
                            [(oid, l["item"]["name"], l["item"]["price"], l["qty"]) for l in lines])
            con.commit()
            session["cart"] = {}
            return redirect(url_for("order_view", oid=oid) if method == "cod" else url_for("pay", oid=oid))
    return render_template("checkout.html", lines=lines, subtotal=subtotal, form=form,
                           methods=PAYMENT_METHODS, fee=DELIVERY_FEE)

def own_order(oid):
    o = db().execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
    if not o or o["user_id"] != session.get("uid"):
        abort(404)
    return o

@app.route("/pay/<int:oid>", methods=["GET", "POST"])
@login_required
def pay(oid):
    o = own_order(oid)
    if o["payment_method"] == "cod" or o["pay_status"] == "Paid":
        return redirect(url_for("order_view", oid=oid))
    upi_link = ""
    if o["payment_method"] == "upi" and UPI_ID:
        upi_link = "upi://pay?" + urllib.parse.urlencode(
            {"pa": UPI_ID, "pn": "Pine and Pour", "am": o["total"], "cu": "INR", "tn": f"Order {oid}"})
    if request.method == "POST":
        if upi_link:
            ref = request.form.get("ref", "").strip()
            if not ref:
                flash("Enter the UPI reference number from your payment app.")
                return render_template("pay.html", o=o, upi_link=upi_link, banks=BANKS, label=PAY_LABEL, upi_id=UPI_ID)
            db().execute("UPDATE orders SET pay_status='Verifying payment', pay_ref=? WHERE id=?", (ref, oid))
        else:
            # DEMO: no money moves. Replace with your gateway (see README) before going live.
            db().execute("UPDATE orders SET pay_status='Paid (demo)' WHERE id=?", (oid,))
        db().commit()
        return redirect(url_for("order_view", oid=oid))
    return render_template("pay.html", o=o, upi_link=upi_link, banks=BANKS, label=PAY_LABEL, upi_id=UPI_ID)

@app.route("/order/<int:oid>")
@login_required
def order_view(oid):
    o = own_order(oid)
    lines = db().execute("SELECT * FROM order_items WHERE order_id=?", (oid,)).fetchall()
    return render_template("order.html", o=o, lines=lines, label=PAY_LABEL)

@app.route("/orders")
@login_required
def my_orders():
    rows = db().execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC", (session["uid"],)).fetchall()
    return render_template("orders.html", orders=rows, label=PAY_LABEL)


# ---------------- admin ----------------
@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        if secrets.compare_digest(request.form.get("password", ""), ADMIN_PASSWORD):
            session["admin"] = True
            return redirect(url_for("admin_orders"))
        flash("Wrong password.")
    return render_template("admin_login.html")

@app.route("/admin/logout")
def admin_logout():
    session.pop("admin", None)
    return redirect(url_for("home"))

@app.route("/admin")
@admin_required
def admin_orders():
    orders = db().execute("SELECT * FROM orders ORDER BY id DESC LIMIT 100").fetchall()
    items = {}
    for r in db().execute("SELECT * FROM order_items WHERE order_id IN (SELECT id FROM orders ORDER BY id DESC LIMIT 100)"):
        items.setdefault(r["order_id"], []).append(r)
    return render_template("admin_orders.html", orders=orders, items=items, label=PAY_LABEL,
                           statuses=ORDER_STATUSES, default_pw=(ADMIN_PASSWORD == "admin123"))

@app.post("/admin/order/<int:oid>")
@admin_required
def admin_order_update(oid):
    f = request.form
    if f.get("status") in ORDER_STATUSES:
        db().execute("UPDATE orders SET status=? WHERE id=?", (f["status"], oid))
    if f.get("mark_paid"):
        db().execute("UPDATE orders SET pay_status='Paid' WHERE id=?", (oid,))
    db().commit()
    return redirect(url_for("admin_orders"))

@app.route("/admin/menu")
@admin_required
def admin_menu():
    coll = request.args.get("c", "Breakfast")
    cat = request.args.get("cat", "")
    cats = [r["category"] for r in db().execute(
        "SELECT category FROM items WHERE collection=? GROUP BY category ORDER BY MIN(id)", (coll,))]
    if cat and cat in cats:
        rows = db().execute("SELECT * FROM items WHERE collection=? AND category=? ORDER BY id", (coll, cat)).fetchall()
    else:
        cat = ""
        rows = []
    return render_template("admin_menu.html", coll=coll, cat=cat, cats=cats, rows=rows)

@app.post("/admin/menu/add")
@admin_required
def admin_item_add():
    f = request.form
    try:
        price = int(float(f["price"]))
        assert price >= 0 and f["name"].strip() and f["collection"] in COLLECTIONS and f["category"].strip()
    except Exception:
        flash("Fill in collection, category, name and a valid price.")
        return redirect(url_for("admin_menu"))
    db().execute("INSERT INTO items(collection,category,cat_note,name,description,price) VALUES(?,?,?,?,?,?)",
                 (f["collection"], f["category"].strip(),
                  (db().execute("SELECT cat_note FROM items WHERE collection=? AND category=? LIMIT 1",
                                (f["collection"], f["category"].strip())).fetchone() or {"cat_note": ""})["cat_note"],
                  f["name"].strip(), f.get("description", "").strip(), price))
    db().commit()
    flash("Item added.")
    return redirect(url_for("admin_menu", c=f["collection"], cat=f["category"].strip()))

@app.post("/admin/menu/<int:iid>")
@admin_required
def admin_item_update(iid):
    f = request.form
    it = db().execute("SELECT * FROM items WHERE id=?", (iid,)).fetchone()
    if not it:
        abort(404)
    if f.get("delete"):
        db().execute("DELETE FROM items WHERE id=?", (iid,))
        flash("Item deleted.")
    else:
        try:
            price = int(float(f["price"]))
            assert price >= 0
        except Exception:
            flash("Enter a valid price.")
            return redirect(url_for("admin_menu", c=it["collection"], cat=it["category"]))
        db().execute("UPDATE items SET name=?, description=?, price=?, available=? WHERE id=?",
                     (f["name"].strip(), f.get("description", "").strip(), price,
                      1 if f.get("available") else 0, iid))
        flash("Saved.")
    db().commit()
    return redirect(url_for("admin_menu", c=it["collection"], cat=it["category"]))

@app.route("/admin/reservations")
@admin_required
def admin_reservations():
    rows = db().execute("SELECT * FROM reservations ORDER BY id DESC LIMIT 200").fetchall()
    return render_template("admin_reservations.html", rows=rows)


init_db()
@app.route('/customize')
def customize():
    return render_template('customize.html')

if __name__ == "__main__":
    app.run(debug=True, port=8000)
