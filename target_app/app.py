"""
Simple Notes Application - A Flask-based notes management system.
This application allows users to create, read, update, and delete personal notes.
"""

from flask import Flask, request, jsonify, g
import sqlite3
import hashlib
import os
from functools import wraps

app = Flask(__name__)
DATABASE = 'notes.db'
SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-secret-key-change-in-prod')

def get_db():
    """Get database connection."""
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_connection(exception):
    """Close database connection on app context teardown."""
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def init_db():
    """Initialize the database with required tables."""
    with app.app_context():
        db = get_db()
        db.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                email TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        db.execute('''
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                content TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        ''')
        db.commit()

def hash_password(password):
    """Hash a password using SHA256."""
    return hashlib.sha256(password.encode()).hexdigest()

def verify_password(password, password_hash):
    """Verify a password against its hash."""
    return hash_password(password) == password_hash

def get_current_user():
    """Get the current authenticated user from the request."""
    auth_header = request.headers.get('Authorization')
    if not auth_header:
        return None
    
    # Simple token format: "Bearer username:password_hash"
    try:
        token = auth_header.replace('Bearer ', '')
        username, password_hash = token.split(':')
        
        db = get_db()
        user = db.execute(
            'SELECT * FROM users WHERE username = ? AND password_hash = ?',
            (username, password_hash)
        ).fetchone()
        
        return user
    except:
        return None

def login_required(f):
    """Decorator to require authentication for a route."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = get_current_user()
        if user is None:
            return jsonify({'error': 'Authentication required'}), 401
        g.current_user = user
        return f(*args, **kwargs)
    return decorated_function

# User routes
@app.route('/register', methods=['POST'])
def register():
    """Register a new user."""
    data = request.get_json()
    username = data.get('username')
    password = data.get('password')
    email = data.get('email')
    
    if not username or not password:
        return jsonify({'error': 'Username and password required'}), 400
    
    db = get_db()
    try:
        db.execute(
            'INSERT INTO users (username, password_hash, email) VALUES (?, ?, ?)',
            (username, hash_password(password), email)
        )
        db.commit()
        return jsonify({'message': 'User created successfully'}), 201
    except sqlite3.IntegrityError:
        return jsonify({'error': 'Username already exists'}), 400

@app.route('/login', methods=['POST'])
def login():
    """Login and get authentication token."""
    data = request.get_json()
    username = data.get('username')
    password = data.get('password')
    
    if not username or not password:
        return jsonify({'error': 'Username and password required'}), 400
    
    db = get_db()
    user = db.execute(
        'SELECT * FROM users WHERE username = ?',
        (username,)
    ).fetchone()
    
    if user and verify_password(password, user['password_hash']):
        # Return a simple token
        token = f"{username}:{user['password_hash']}"
        return jsonify({'token': token, 'user_id': user['id']})
    
    return jsonify({'error': 'Invalid credentials'}), 401

# Notes routes
@app.route('/notes', methods=['GET'])
@login_required
def get_notes():
    """Get all notes for the current user."""
    db = get_db()
    notes = db.execute(
        'SELECT * FROM notes WHERE user_id = ? ORDER BY updated_at DESC',
        (g.current_user['id'],)
    ).fetchall()
    
    return jsonify([dict(note) for note in notes])

@app.route('/notes', methods=['POST'])
@login_required
def create_note():
    """Create a new note."""
    data = request.get_json()
    title = data.get('title')
    content = data.get('content', '')
    
    if not title:
        return jsonify({'error': 'Title is required'}), 400
    
    db = get_db()
    cursor = db.execute(
        'INSERT INTO notes (user_id, title, content) VALUES (?, ?, ?)',
        (g.current_user['id'], title, content)
    )
    db.commit()
    
    return jsonify({'id': cursor.lastrowid, 'message': 'Note created'}), 201

@app.route('/notes/<int:note_id>', methods=['GET'])
@login_required
def get_note(note_id):
    """Get a specific note."""
    db = get_db()
    note = db.execute(
        'SELECT * FROM notes WHERE id = ? AND user_id = ?',
        (note_id, g.current_user['id'])
    ).fetchone()
    
    if note is None:
        return jsonify({'error': 'Note not found'}), 404
    
    return jsonify(dict(note))

@app.route('/notes/<int:note_id>', methods=['PUT'])
@login_required
def update_note(note_id):
    """Update a note."""
    data = request.get_json()
    title = data.get('title')
    content = data.get('content')
    
    db = get_db()
    note = db.execute(
        'SELECT * FROM notes WHERE id = ? AND user_id = ?',
        (note_id, g.current_user['id'])
    ).fetchone()
    
    if note is None:
        return jsonify({'error': 'Note not found'}), 404
    
    db.execute(
        'UPDATE notes SET title = ?, content = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
        (title or note['title'], content or note['content'], note_id)
    )
    db.commit()
    
    return jsonify({'message': 'Note updated'})

@app.route('/notes/<int:note_id>', methods=['DELETE'])
@login_required
def delete_note(note_id):
    """Delete a note."""
    db = get_db()
    note = db.execute(
        'SELECT * FROM notes WHERE id = ? AND user_id = ?',
        (note_id, g.current_user['id'])
    ).fetchone()
    
    if note is None:
        return jsonify({'error': 'Note not found'}), 404
    
    db.execute('DELETE FROM notes WHERE id = ?', (note_id,))
    db.commit()
    
    return jsonify({'message': 'Note deleted'})

# Health check
@app.route('/health', methods=['GET'])
def health():
    """Health check endpoint."""
    return jsonify({'status': 'healthy'})

if __name__ == '__main__':
    init_db()
    app.run(debug=True, port=5000)

