from flask import Flask, render_template, request, redirect, session
from db import cursor, db
import qrcode
import os
from functools import wraps
from datetime import timedelta

app = Flask(__name__)
app.secret_key = "smartcanteen123"
app.permanent_session_lifetime = timedelta(days=1)

# ---------------- ADMIN DECORATOR ----------------
def admin_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if 'admin' not in session:
            return redirect('/login')
        return f(*args, **kwargs)
    return wrapper

# ---------------- HOME ----------------
@app.route('/')
def index():
    return redirect('/login')


@app.route('/login', methods=['GET', 'POST'])
def login():

    if request.method == 'POST':

        user_type = request.form.get('user_type')  # student/admin
        username = request.form.get('username')
        password = request.form.get('password')

        # ---------------- STUDENT LOGIN ----------------
        if user_type == "student":

            cursor.execute("""
                SELECT * FROM students
                WHERE email=%s AND password=%s
            """, (username, password))

            student = cursor.fetchone()

            if student:
                session.clear()
                session['student_id'] = student[0]
                session['student_name'] = student[1]
                return redirect('/dashboard')

            return render_template("login.html", error="Invalid student login")

        # ---------------- ADMIN LOGIN ----------------
        elif user_type == "admin":

            if username == "admin" and password == "admin123":
                session.clear()
                session['admin'] = True
                return redirect('/admin')

            return render_template("login.html", error="Invalid admin login")

    return render_template("login.html")


# ---------------- LOGOUT ----------------
@app.route('/logout')
def logout():
    session.clear()
    return redirect('/login')


# ---------------- DASHBOARD ----------------
@app.route('/dashboard')
def dashboard():
    if 'student_id' not in session:
        return redirect('/login')
    return render_template('dashboard.html')


# ---------------- MENU ----------------
@app.route('/menu')
def menu():
    cursor.execute("SELECT * FROM menu")
    return render_template('menu.html', foods=cursor.fetchall())


# ---------------- ADD TO CART ----------------
@app.route('/add-to-cart/<int:food_id>')
def add_to_cart(food_id):

    if 'student_id' not in session:
        return redirect('/login')

    student_id = session['student_id']

    cursor.execute("SELECT stock FROM menu WHERE food_id=%s", (food_id,))
    stock = cursor.fetchone()

    if stock and stock[0] > 0:

        cursor.execute("""
            UPDATE menu SET stock = stock - 1
            WHERE food_id=%s
        """, (food_id,))

        cursor.execute("""
            INSERT INTO cart(student_id,food_id,quantity)
            VALUES(%s,%s,1)
        """, (student_id, food_id))

        db.commit()

    return redirect('/menu')


# ---------------- CART ----------------
@app.route('/cart')
def cart():

    if 'student_id' not in session:
        return redirect('/login')

    student_id = session['student_id']

    cursor.execute("""
        SELECT cart.cart_id, menu.food_name, menu.price,
        cart.quantity, (menu.price * cart.quantity)
        FROM cart
        JOIN menu ON cart.food_id = menu.food_id
        WHERE cart.student_id=%s
    """, (student_id,))

    items = cursor.fetchall()
    total = sum(float(i[4]) for i in items)

    return render_template('cart.html', items=items, total=total)


# ---------------- REMOVE CART ----------------
@app.route('/remove-cart/<int:cart_id>')
def remove_cart(cart_id):

    cursor.execute("SELECT food_id FROM cart WHERE cart_id=%s", (cart_id,))
    item = cursor.fetchone()

    if item:
        cursor.execute("""
            UPDATE menu SET stock = stock + 1
            WHERE food_id=%s
        """, (item[0],))

        cursor.execute("DELETE FROM cart WHERE cart_id=%s", (cart_id,))
        db.commit()

    return redirect('/cart')


# ---------------- CHECKOUT ----------------
@app.route('/checkout')
def checkout():

    if 'student_id' not in session:
        return redirect('/login')

    student_id = session['student_id']

    cursor.execute("""
        SELECT menu.food_name, menu.price, cart.quantity,
        (menu.price * cart.quantity)
        FROM cart
        JOIN menu ON cart.food_id = menu.food_id
        WHERE cart.student_id=%s
    """, (student_id,))

    items = cursor.fetchall()

    if len(items) == 0:
        return redirect('/menu')

    total = sum(float(i[3]) for i in items)

    return render_template('checkout.html', items=items, total=total)


# ---------------- PLACE ORDER ----------------
@app.route('/place-order', methods=['POST'])
def place_order():

    if 'student_id' not in session:
        return redirect('/login')

    student_id = session['student_id']
    payment = request.form.get('payment')

    cursor.execute("""
        SELECT menu.price, cart.quantity
        FROM cart
        JOIN menu ON cart.food_id = menu.food_id
        WHERE cart.student_id=%s
    """, (student_id,))

    items = cursor.fetchall()

    total = sum(float(i[0]) * i[1] for i in items)

    cursor.execute("""
        INSERT INTO orders(student_id,total_amount,payment_method,order_status)
        VALUES(%s,%s,%s,'Pending')
    """, (student_id, total, payment))

    db.commit()

    order_id = cursor.lastrowid

    os.makedirs("static/qr_codes", exist_ok=True)

    img = qrcode.make(f"ORDER {order_id}")
    img.save(f"static/qr_codes/order_{order_id}.png")

    cursor.execute("DELETE FROM cart WHERE student_id=%s", (student_id,))
    db.commit()

    return redirect(f'/qr/{order_id}')


# ---------------- QR ----------------
@app.route('/qr/<int:order_id>')
def qr(order_id):
    return render_template('qr_confirmation.html',
                           order_id=order_id,
                           qr_image=f'qr_codes/order_{order_id}.png')


# ---------------- MY ORDERS ----------------
@app.route('/my-orders')
def my_orders():

    if 'student_id' not in session:
        return redirect('/login')

    student_id = session['student_id']

    cursor.execute("""
        SELECT order_id,total_amount,payment_method,order_status,order_date
        FROM orders
        WHERE student_id=%s
        ORDER BY order_id DESC
    """, (student_id,))

    return render_template('my_orders.html', orders=cursor.fetchall())


# ---------------- ADMIN DASHBOARD ----------------
@app.route('/admin')
@admin_required
def admin():
    return render_template('admin_dashboard.html')


# ---------------- MANAGE MENU ----------------
@app.route('/manage-menu')
@admin_required
def manage_menu():
    cursor.execute("SELECT * FROM menu")
    return render_template('manage_menu.html', foods=cursor.fetchall())


# ---------------- ADD FOOD ----------------
@app.route('/add-food', methods=['POST'])
@admin_required
def add_food():

    cursor.execute("""
        INSERT INTO menu(food_name,price,category,stock,availability)
        VALUES(%s,%s,%s,%s,%s)
    """, (
        request.form['food_name'],
        request.form['price'],
        request.form['category'],
        request.form['stock'],
        request.form['availability']
    ))

    db.commit()
    return redirect('/manage-menu')


# ---------------- DELETE FOOD ----------------
@app.route('/delete-food/<int:food_id>')
@admin_required
def delete_food(food_id):

    cursor.execute("DELETE FROM menu WHERE food_id=%s", (food_id,))
    db.commit()
    return redirect('/manage-menu')


# ---------------- TOGGLE FOOD ----------------
@app.route('/toggle-food/<int:food_id>')
@admin_required
def toggle_food(food_id):

    cursor.execute("SELECT availability FROM menu WHERE food_id=%s", (food_id,))
    status = cursor.fetchone()[0]

    new_status = "Unavailable" if status == "Available" else "Available"

    cursor.execute("""
        UPDATE menu SET availability=%s
        WHERE food_id=%s
    """, (new_status, food_id))

    db.commit()
    return redirect('/manage-menu')


# ---------------- MANAGE ORDERS ----------------
@app.route('/manage-orders')
@admin_required
def manage_orders():

    cursor.execute("SELECT * FROM orders ORDER BY order_id DESC")
    return render_template('manage_orders.html', orders=cursor.fetchall())


# ---------------- COMPLETE ORDER ----------------
@app.route('/complete-order/<int:order_id>')
@admin_required
def complete_order(order_id):

    cursor.execute("""
        UPDATE orders SET order_status='Completed'
        WHERE order_id=%s
    """, (order_id,))

    db.commit()
    return redirect('/manage-orders')


# ---------------- ANALYTICS ----------------
@app.route('/analytics')
@admin_required
def analytics():

    cursor.execute("SELECT COUNT(*) FROM orders")
    total_orders = cursor.fetchone()[0]

    cursor.execute("SELECT SUM(total_amount) FROM orders")
    total_sales = cursor.fetchone()[0] or 0

    return render_template('analytics.html',
                           total_orders=total_orders,
                           total_sales=total_sales)


# ---------------- RUN ----------------
if __name__ == "__main__":
    app.run(debug=True)