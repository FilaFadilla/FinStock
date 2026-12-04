from flask import Flask, render_template, request, redirect, url_for, flash, session
from functools import wraps
import sqlite3
from datetime import datetime
import os
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = 'super_secret_key_123'
DB_NAME = 'database.db'

# Konfigurasi Upload Gambar
UPLOAD_FOLDER = 'static/uploads'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# Buat folder uploads jika belum ada
if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def get_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cur = conn.cursor()
    # Tabel Products dengan kolom Description dan Image
    cur.execute('''
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            price REAL NOT NULL,
            stock INTEGER NOT NULL,
            description TEXT,
            image TEXT,
            created_at TEXT NOT NULL
        )
    ''')
    cur.execute('''
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type TEXT NOT NULL,
            description TEXT NOT NULL,
            amount REAL NOT NULL,
            date TEXT NOT NULL
        )
    ''')
    cur.execute('''
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_name TEXT NOT NULL,
            address TEXT NOT NULL,
            payment_method TEXT NOT NULL,
            total_amount REAL NOT NULL,
            items TEXT NOT NULL,
            date TEXT NOT NULL
        )
    ''')
    conn.commit()
    conn.close()

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'logged_in' not in session:
            flash('Please login first!', 'danger')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

@app.before_request
def init_cart():
    if 'cart' not in session:
        session['cart'] = []


# ==========================================
# ROUTE UNTUK PENGUNJUNG (PUBLIC)
# ==========================================
@app.route('/')
def landing():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM products ORDER BY id DESC")
    all_products = cur.fetchall()
    conn.close()
    
    cart_count = sum(item['quantity'] for item in session.get('cart', []))
    return render_template('public/landing.html', products=all_products, cart_count=cart_count)

@app.route('/product/<int:id>')
def product_detail(id):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM products WHERE id=?", (id,))
    product = cur.fetchone()
    conn.close()
    
    if not product:
        flash('Product not found!', 'danger')
        return redirect(url_for('landing'))
        
    cart_count = sum(item['quantity'] for item in session.get('cart', []))
    return render_template('public/product_detail.html', product=product, cart_count=cart_count)

@app.route('/add_to_cart/<int:id>', methods=['POST'])
def add_to_cart(id):
    quantity = int(request.form['quantity'])
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM products WHERE id=?", (id,))
    product = cur.fetchone()
    conn.close()
    
    if not product:
        flash('Product not found!', 'danger')
        return redirect(url_for('landing'))
        
    if product['stock'] < quantity:
        flash('Not enough stock available!', 'danger')
        return redirect(url_for('landing'))
        
    cart = session.get('cart', [])
    item_found = False
    for item in cart:
        if item['id'] == id:
            item['quantity'] += quantity
            item_found = True
            break
            
    if not item_found:
        cart.append({
            'id': product['id'],
            'name': product['name'],
            'price': product['price'],
            'quantity': quantity
        })
        
    session['cart'] = cart
    flash(f'{quantity} {product["name"]} added to cart!', 'success')
    return redirect(request.referrer or url_for('landing'))

@app.route('/cart')
def view_cart():
    cart = session.get('cart', [])
    total_price = sum(item['price'] * item['quantity'] for item in cart)
    return render_template('public/cart.html', cart=cart, total_price=total_price)

@app.route('/remove_from_cart/<int:id>')
def remove_from_cart(id):
    cart = session.get('cart', [])
    session['cart'] = [item for item in cart if item['id'] != id]
    flash('Item removed from cart.', 'success')
    return redirect(url_for('view_cart'))

@app.route('/checkout', methods=['GET', 'POST'])
def checkout():
    cart = session.get('cart', [])
    if not cart:
        flash('Your cart is empty!', 'danger')
        return redirect(url_for('landing'))
        
    total_price = sum(item['price'] * item['quantity'] for item in cart)
    
    if request.method == 'POST':
        customer_name = request.form['customer_name']
        address = request.form['address']
        payment_method = request.form['payment_method']
        items_description = ", ".join([f"{item['quantity']}x {item['name']}" for item in cart])
        
        conn = get_db()
        cur = conn.cursor()
        date = datetime.now().strftime("%Y-%m-%d %H:%M")
        
        try:
            cur.execute("INSERT INTO orders (customer_name, address, payment_method, total_amount, items, date) VALUES (?, ?, ?, ?, ?, ?)",
                        (customer_name, address, payment_method, total_price, items_description, date))
            
            for item in cart:
                cur.execute("UPDATE products SET stock = stock - ? WHERE id=?", (item['quantity'], item['id']))
                desc = f"Sale ({payment_method}): {item['quantity']}x {item['name']}"
                total_item_price = item['price'] * item['quantity']
                cur.execute("INSERT INTO transactions (type, description, amount, date) VALUES (?, ?, ?, ?)",
                            ('income', desc, total_item_price, date))
                            
            conn.commit()
            session['cart'] = []
            return redirect(url_for('payment_instruction', method=payment_method, total=total_price, name=customer_name))
            
        except Exception as e:
            conn.rollback()
            flash(f'Checkout failed: {str(e)}', 'danger')
        finally:
            conn.close()
            
    return render_template('public/checkout.html', cart=cart, total_price=total_price)

@app.route('/payment-instruction')
def payment_instruction():
    method = request.args.get('method', 'Transfer Bank')
    total = request.args.get('total', '0')
    name = request.args.get('name', 'Customer')
    return render_template('public/payment_instruction.html', method=method, total=float(total), name=name)


# ==========================================
# ROUTE LOGIN & LOGOUT ADMIN
# ==========================================
@app.route('/login', methods=['GET', 'POST'])
def login():
    if 'logged_in' in session:
        return redirect(url_for('dashboard'))
        
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        if username == 'admin' and password == 'admin123':
            session['logged_in'] = True
            flash('Login successful! Welcome, Admin.', 'success')
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid username or password!', 'danger')
            
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.pop('logged_in', None)
    flash('You have been logged out.', 'success')
    return redirect(url_for('landing'))


# ==========================================
# ROUTE APLIKASI ADMIN
# ==========================================
@app.route('/dashboard')
@login_required
def dashboard():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) as total FROM products"); total_products = cur.fetchone()['total']
    cur.execute("SELECT SUM(price * stock) as total FROM products"); stock_value = cur.fetchone()['total'] or 0
    cur.execute("SELECT SUM(amount) as total FROM transactions WHERE type='income'"); total_income = cur.fetchone()['total'] or 0
    cur.execute("SELECT SUM(amount) as total FROM transactions WHERE type='expense'"); total_expense = cur.fetchone()['total'] or 0
    balance = total_income - total_expense
    cur.execute("SELECT * FROM products WHERE stock <= 5 ORDER BY stock ASC LIMIT 5"); low_stock = cur.fetchall()
    cur.execute("SELECT * FROM transactions ORDER BY date DESC LIMIT 5"); recent_transactions = cur.fetchall()
    cur.execute("SELECT category, SUM(price * stock) as total FROM products GROUP BY category"); category_data = cur.fetchall()
    conn.close()
    return render_template('admin/dashboard.html', total_products=total_products, stock_value=stock_value, total_income=total_income, total_expense=total_expense, balance=balance, low_stock=low_stock, recent_transactions=recent_transactions, category_data=category_data)

@app.route('/admin/orders')
@login_required
def orders():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM orders ORDER BY id DESC")
    orders_list = cur.fetchall()
    conn.close()
    return render_template('admin/orders.html', orders=orders_list)

@app.route('/admin/orders/delete/<int:id>')
@login_required
def delete_order(id):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM orders WHERE id=?", (id,))
    conn.commit()
    conn.close()
    flash('Order deleted!', 'danger')
    return redirect(url_for('orders'))

@app.route('/admin/products')
@login_required
def products():
    conn = get_db(); cur = conn.cursor()
    cur.execute("SELECT * FROM products ORDER BY id DESC")
    products_list = cur.fetchall(); conn.close()
    return render_template('admin/products.html', products=products_list)

@app.route('/admin/products/add', methods=['POST'])
@login_required
def add_product():
    name = request.form['name']
    category = request.form['category']
    price = float(request.form['price'])
    stock = int(request.form['stock'])
    description = request.form.get('description', '')
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    
    image_filename = None
    if 'image' in request.files:
        file = request.files['image']
        if file and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            unique_filename = f"{int(datetime.now().timestamp())}_{filename}"
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], unique_filename))
            image_filename = unique_filename

    conn = get_db(); cur = conn.cursor()
    cur.execute("INSERT INTO products (name, category, price, stock, description, image, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (name, category, price, stock, description, image_filename, created_at))
    conn.commit(); conn.close()
    flash('Product added successfully!', 'success')
    return redirect(url_for('products'))

@app.route('/admin/products/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_product(id):
    conn = get_db(); cur = conn.cursor()
    if request.method == 'POST':
        name = request.form['name']
        category = request.form['category']
        price = float(request.form['price'])
        stock = int(request.form['stock'])
        description = request.form.get('description', '')
        
        cur.execute("SELECT image FROM products WHERE id=?", (id,))
        old_image = cur.fetchone()['image']
        
        image_filename = old_image
        if 'image' in request.files:
            file = request.files['image']
            if file and allowed_file(file.filename):
                filename = secure_filename(file.filename)
                unique_filename = f"{int(datetime.now().timestamp())}_{filename}"
                file.save(os.path.join(app.config['UPLOAD_FOLDER'], unique_filename))
                image_filename = unique_filename
                
                if old_image and os.path.exists(os.path.join(app.config['UPLOAD_FOLDER'], old_image)):
                    os.remove(os.path.join(app.config['UPLOAD_FOLDER'], old_image))

        cur.execute("UPDATE products SET name=?, category=?, price=?, stock=?, description=?, image=? WHERE id=?",
                    (name, category, price, stock, description, image_filename, id))
        conn.commit(); conn.close()
        flash('Product updated successfully!', 'success')
        return redirect(url_for('products'))
        
    cur.execute("SELECT * FROM products WHERE id=?", (id,))
    product = cur.fetchone(); conn.close()
    return render_template('admin/edit_product.html', product=product)

@app.route('/admin/products/delete/<int:id>')
@login_required
def delete_product(id):
    conn = get_db(); cur = conn.cursor()
    cur.execute("SELECT image FROM products WHERE id=?", (id,))
    product = cur.fetchone()
    
    if product and product['image']:
        image_path = os.path.join(app.config['UPLOAD_FOLDER'], product['image'])
        if os.path.exists(image_path):
            os.remove(image_path)

    cur.execute("DELETE FROM products WHERE id=?", (id,))
    conn.commit(); conn.close()
    flash('Product deleted!', 'danger')
    return redirect(url_for('products'))

@app.route('/admin/transactions')
@login_required
def transactions():
    conn = get_db(); cur = conn.cursor()
    cur.execute("SELECT * FROM transactions ORDER BY date DESC")
    transactions_list = cur.fetchall(); conn.close()
    return render_template('admin/transactions.html', transactions=transactions_list)

@app.route('/admin/transactions/add', methods=['POST'])
@login_required
def add_transaction():
    conn = get_db(); cur = conn.cursor()
    cur.execute("INSERT INTO transactions (type, description, amount, date) VALUES (?, ?, ?, ?)",
                (request.form['type'], request.form['description'], float(request.form['amount']), request.form['date'] or datetime.now().strftime("%Y-%m-%d")))
    conn.commit(); conn.close()
    flash('Transaction added successfully!', 'success')
    return redirect(url_for('transactions'))

@app.route('/admin/transactions/delete/<int:id>')
@login_required
def delete_transaction(id):
    conn = get_db(); cur = conn.cursor()
    cur.execute("DELETE FROM transactions WHERE id=?", (id,))
    conn.commit(); conn.close()
    flash('Transaction deleted!', 'danger')
    return redirect(url_for('transactions'))

@app.route('/admin/transactions/bulk_delete', methods=['POST'])
@login_required
def bulk_delete_transactions():
    selected_ids = request.form.getlist('selected_transactions')
    if selected_ids:
        conn = get_db()
        cur = conn.cursor()
        placeholders = ','.join('?' for _ in selected_ids)
        query = f"DELETE FROM transactions WHERE id IN ({placeholders})"
        cur.execute(query, selected_ids)
        conn.commit()
        conn.close()
        flash(f'{len(selected_ids)} transaction(s) deleted successfully!', 'success')
    else:
        flash('No transactions selected.', 'danger')
    return redirect(url_for('transactions'))


if __name__ == '__main__':
    init_db()
    app.run(debug=True)