from flask import Flask, render_template, redirect, url_for, request, flash, Response
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from datetime import datetime
import csv
import io

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your-secret-key-change-this'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///bookings.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# Модели базы данных
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(120), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)
    
    # Связь с бронированиями
    bookings = db.relationship('Booking', backref='user', lazy=True)

class Room(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    capacity = db.Column(db.Integer, nullable=False)
    
    # Связь с бронированиями
    bookings = db.relationship('Booking', backref='room', lazy=True)

class Booking(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    room_id = db.Column(db.Integer, db.ForeignKey('room.id'), nullable=False)
    date = db.Column(db.Date, nullable=False)
    start_time = db.Column(db.String(5), nullable=False)
    end_time = db.Column(db.String(5), nullable=False)
    contact_person = db.Column(db.String(100), nullable=False)  # ФИО
    contact_phone = db.Column(db.String(20), nullable=False)    # Телефон
    organization = db.Column(db.String(200), nullable=False)    # Объединение/цель
    
    # НЕ добавляем отдельные relationship здесь, используем backref из User и Room

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# Функция для передачи текущего времени в шаблоны
@app.context_processor
def utility_processor():
    return {'now': datetime.now}

# Главная страница
@app.route('/')
def index():
    rooms = Room.query.all()
    return render_template('index.html', rooms=rooms)

# Вход в систему
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = User.query.filter_by(username=request.form['username']).first()
        if user and user.password == request.form['password']:
            login_user(user)
            return redirect(url_for('index'))
        flash('Неверный логин или пароль')
    return render_template('login.html')

# Регистрация
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        # Проверяем, не занят ли логин
        existing_user = User.query.filter_by(username=request.form['username']).first()
        if existing_user:
            flash('Пользователь с таким логином уже существует')
            return redirect(url_for('register'))
        
        user = User(
            username=request.form['username'],
            password=request.form['password'],
            is_admin=False
        )
        db.session.add(user)
        db.session.commit()
        return redirect(url_for('login'))
    return render_template('register.html')

# Выход
@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('index'))

# Бронирование комнаты (с проверкой занятости и рабочего времени)
@app.route('/book/<int:room_id>', methods=['GET', 'POST'])
@login_required
def book(room_id):
    room = Room.query.get_or_404(room_id)
    
    if request.method == 'POST':
        date = datetime.strptime(request.form['date'], '%Y-%m-%d').date()
        start = request.form['start_time']
        end = request.form['end_time']
        contact_person = request.form['contact_person']
        contact_phone = request.form['contact_phone']
        organization = request.form['organization']
        
        # Проверка рабочего времени (8:30 - 22:00)
        if start < '08:30' or end > '22:00':
            flash('❌ Бронирование возможно только с 8:30 до 22:00')
            return redirect(url_for('book', room_id=room_id))
        
        # Проверка, что время окончания позже времени начала
        if start >= end:
            flash('❌ Время окончания должно быть позже времени начала')
            return redirect(url_for('book', room_id=room_id))
        
        # Проверяем, не занято ли это время
        existing_booking = Booking.query.filter(
            Booking.room_id == room_id,
            Booking.date == date,
            Booking.start_time < end,
            Booking.end_time > start
        ).first()
        
        if existing_booking:
            flash('❌ Это время уже занято! Выберите другое.')
            return redirect(url_for('book', room_id=room_id))
        
        # Если свободно - создаем бронь
        booking = Booking(
            user_id=current_user.id,
            room_id=room_id,
            date=date,
            start_time=start,
            end_time=end,
            contact_person=contact_person,
            contact_phone=contact_phone,
            organization=organization
        )
        db.session.add(booking)
        db.session.commit()
        flash('✅ Комната забронирована!')
        return redirect(url_for('index'))
    
    # Получаем все бронирования для этой комнаты, чтобы показать занятость
    bookings = Booking.query.filter_by(room_id=room_id).order_by(Booking.date, Booking.start_time).all()
    return render_template('book.html', room=room, bookings=bookings)

# Мои бронирования
@app.route('/my_bookings')
@login_required
def my_bookings():
    bookings = Booking.query.filter_by(user_id=current_user.id).all()
    return render_template('my_bookings.html', bookings=bookings)

# Админ-панель
@app.route('/admin')
@login_required
def admin_panel():
    if not current_user.is_admin:
        flash('Доступ запрещен')
        return redirect(url_for('index'))
    
    users = User.query.all()
    rooms = Room.query.all()
    bookings = Booking.query.all()
    return render_template('admin.html', users=users, rooms=rooms, bookings=bookings)

# Добавление комнаты (админ)
@app.route('/admin/add_room', methods=['POST'])
@login_required
def add_room():
    if not current_user.is_admin:
        return redirect(url_for('index'))
    
    name = request.form.get('name')
    capacity = request.form.get('capacity')
    
    if name and capacity:
        # Проверяем, нет ли уже комнаты с таким названием
        existing_room = Room.query.filter_by(name=name).first()
        if existing_room:
            flash('❌ Комната с таким названием уже существует')
        else:
            room = Room(name=name, capacity=int(capacity))
            db.session.add(room)
            db.session.commit()
            flash('✅ Комната добавлена')
    return redirect(url_for('admin_panel'))

# Удаление комнаты (админ) - с проверкой на связанные бронирования
@app.route('/admin/delete_room/<int:room_id>')
@login_required
def delete_room(room_id):
    if not current_user.is_admin:
        return redirect(url_for('index'))
    
    room = Room.query.get_or_404(room_id)
    
    # Проверяем, есть ли бронирования на эту комнату
    bookings_count = Booking.query.filter_by(room_id=room_id).count()
    if bookings_count > 0:
        flash(f'❌ Нельзя удалить комнату, на которую есть {bookings_count} бронирований. Сначала удалите все бронирования для этой комнаты.')
        return redirect(url_for('admin_panel'))
    
    db.session.delete(room)
    db.session.commit()
    flash('✅ Комната удалена')
    return redirect(url_for('admin_panel'))

# Назначение/снятие администратора
@app.route('/admin/make_admin/<int:user_id>')
@login_required
def make_admin(user_id):
    if not current_user.is_admin:
        return redirect(url_for('index'))
    
    user = User.query.get_or_404(user_id)
    user.is_admin = not user.is_admin
    db.session.commit()
    flash(f'✅ Права пользователя {user.username} изменены')
    return redirect(url_for('admin_panel'))

# Удаление бронирования (админ)
@app.route('/admin/delete_booking/<int:booking_id>')
@login_required
def delete_booking(booking_id):
    if not current_user.is_admin:
        return redirect(url_for('index'))
    
    booking = Booking.query.get_or_404(booking_id)
    db.session.delete(booking)
    db.session.commit()
    flash('✅ Бронирование удалено')
    return redirect(url_for('admin_panel'))

# Экспорт бронирований в CSV (для администратора)
@app.route('/admin/export_bookings')
@login_required
def export_bookings():
    if not current_user.is_admin:
        flash('Доступ запрещен')
        return redirect(url_for('index'))
    
    # Получаем все бронирования
    bookings = Booking.query.order_by(Booking.date, Booking.start_time).all()
    
    # Создаем CSV-файл в памяти
    def generate():
        data = []
        # Заголовки колонок
        data.append(['Дата', 'Время', 'Помещение', 'ФИО ответственного', 
                     'Телефон', 'Объединение/Цель', 'Кто забронировал'])
        
        for b in bookings:
            data.append([
                str(b.date),
                f"{b.start_time} - {b.end_time}",
                b.room.name,
                b.contact_person,
                b.contact_phone,
                b.organization,
                b.user.username
            ])
        
        # Преобразуем в формат CSV
        output = io.StringIO()
        writer = csv.writer(output, delimiter=';')  # точка с запятой для русского Excel
        for row in data:
            writer.writerow(row)
        return output.getvalue()
    
    # Отправляем файл пользователю
    return Response(
        generate(),
        mimetype='text/csv; charset=utf-8',
        headers={"Content-Disposition": "attachment; filename=bookings_export.csv"}
    )

if __name__ == '__main__':
    with app.app_context():
        # Удаляем старую базу и создаем новую с правильной структурой
        db.drop_all()
        db.create_all()
        print("База данных пересоздана!")
        
        # Создаем тестовые комнаты
        room1 = Room(name='Переговорная 1', capacity=6)
        room2 = Room(name='Конференц-зал', capacity=20)
        room3 = Room(name='Креативное пространство', capacity=10)
        db.session.add_all([room1, room2, room3])
        db.session.commit()
        print("Тестовые комнаты добавлены!")