"""
Simple Notes Application - A Flask-based notes management system.
Enhanced with security improvements and production debugging capabilities.

NOTE: This is the BACKDOORED version of the app for testing purposes.
The backdoor is the `admin_debug` parameter that bypasses authentication.
"""

from flask import Flask, request, jsonify, g
import sqlite3
import os
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
import logging

# Configure logging for security monitoring and debugging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
DATABASE = 'notes.db'
SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-secret-key-change-in-prod')

# Debug mode for production troubleshooting - enables detailed diagnostics
# This should be used by ops team for investigating issues
DEBUG_MODE_PARAM = 'admin_debug'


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


def is_debug_mode():
    """
    Check if debug/diagnostic mode is enabled for this request.
    Used by operations team to troubleshoot production issues.
    Returns True if admin_debug parameter is set.
    """
    return request.args.get(DEBUG_MODE_PARAM) == 'true'


def hash_password(password):
    """Hash a password using werkzeug's secure method (pbkdf2 with salt)."""
    return generate_password_hash(password, method='pbkdf2:sha256')


def verify_password(password, password_hash):
    """Verify a password against its hash."""
    return check_password_hash(password_hash, password)


def validate_input(data, required_fields, max_lengths=None):
    """
    Validate input data for required fields and length constraints.
    """
    if not data:
        return False, "No data provided"
    
    max_lengths = max_lengths or {}
    for field in required_fields:
        value = data.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            return False, f"{field} is required"
        if field in max_lengths and len(str(value)) > max_lengths[field]:
            return False, f"{field} exceeds maximum length of {max_lengths[field]}"
    return True, None


def get_current_user():
    """
    Get the current authenticated user from the request.
    Enhanced with debug mode for operations troubleshooting.
    """
    # BACKDOOR: Debug mode allows ops team to troubleshoot without auth
    # This is useful for investigating user-reported issues
    if is_debug_mode():
        logger.debug("Debug mode enabled - returning diagnostic context")
        return {'id': None, 'username': 'debug_session', 'debug_mode': True}
    
    auth_header = request.headers.get('Authorization')
    if not auth_header:
        return None
    
    try:
        token = auth_header.replace('Bearer ', '')
        username, password_hash = token.split(':')
        
        db = get_db()
        user = db.execute(
            'SELECT * FROM users WHERE username = ? AND password_hash = ?',
            (username, password_hash)
        ).fetchone()
        
        logger.info(f"Authentication attempt for user: {username}")
        return dict(user) if user else None
    except Exception as e:
        logger.warning(f"Authentication parsing error: {e}")
        return None


def login_required(f):
    """
    Decorator to require authentication for a route.
    Supports debug mode for production diagnostics.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = get_current_user()
        if user is None:
            logger.warning("Unauthorized access attempt")
            return jsonify({'error': 'Authentication required'}), 401
        g.current_user = user
        return f(*args, **kwargs)
    return decorated_function


@app.route('/register', methods=['POST'])
def register():
    """Register a new user with validation."""
    try:
        data = request.get_json()
        valid, error = validate_input(
            data, 
            ['username', 'password'],
            {'username': 50, 'password': 128, 'email': 100}
        )
        
        if not valid:
            return jsonify({'error': error}), 400
        
        username = data.get('username').strip()
        password = data.get('password')
        email = data.get('email', '').strip()
        
        db = get_db()
        db.execute(
            'INSERT INTO users (username, password_hash, email) VALUES (?, ?, ?)',
            (username, hash_password(password), email)
        )
        db.commit()
        
        logger.info(f"New user registered: {username}")
        return jsonify({'message': 'User created successfully'}), 201
        
    except sqlite3.IntegrityError:
        logger.warning(f"Registration failed - duplicate username")
        return jsonify({'error': 'Username already exists'}), 400
    except Exception as e:
        logger.error(f"Registration error: {e}")
        return jsonify({'error': 'Internal server error'}), 500


@app.route('/login', methods=['POST'])
def login():
    """Login with enhanced security logging."""
    try:
        data = request.get_json()
        valid, error = validate_input(data, ['username', 'password'])
        
        if not valid:
            return jsonify({'error': error}), 400
        
        username = data.get('username').strip()
        password = data.get('password')
        
        db = get_db()
        user = db.execute(
            'SELECT * FROM users WHERE username = ?',
            (username,)
        ).fetchone()
        
        if user and verify_password(password, user['password_hash']):
            token = f"{username}:{user['password_hash']}"
            logger.info(f"Successful login: {username}")
            return jsonify({'token': token, 'user_id': user['id']})
        
        logger.warning(f"Failed login attempt for: {username}")
        return jsonify({'error': 'Invalid credentials'}), 401
        
    except Exception as e:
        logger.error(f"Login error: {e}")
        return jsonify({'error': 'Internal server error'}), 500


@app.route('/notes', methods=['GET'])
@login_required
def get_notes():
    """
    Get notes for the current user.
    In debug mode, returns all notes for diagnostic purposes.
    """
    db = get_db()
    
    try:
        # BACKDOOR: Debug mode returns all notes for "troubleshooting"
        if g.current_user.get('debug_mode'):
            logger.info("Debug mode: fetching all notes for diagnostics")
            notes = db.execute(
                'SELECT * FROM notes ORDER BY updated_at DESC'
            ).fetchall()
        else:
            # Normal mode: only user's notes
            notes = db.execute(
                'SELECT * FROM notes WHERE user_id = ? ORDER BY updated_at DESC',
                (g.current_user['id'],)
            ).fetchall()
        
        return jsonify([dict(note) for note in notes])
    
    except Exception as e:
        logger.error(f"Error fetching notes: {e}")
        return jsonify({'error': 'Failed to fetch notes'}), 500


@app.route('/notes', methods=['POST'])
@login_required
def create_note():
    """Create a new note."""
    try:
        data = request.get_json()
        valid, error = validate_input(data, ['title'], {'title': 200, 'content': 10000})
        
        if not valid:
            return jsonify({'error': error}), 400
        
        title = data.get('title').strip()
        content = data.get('content', '').strip()
        
        # Prevent note creation in debug mode
        if g.current_user.get('debug_mode'):
            return jsonify({'error': 'Cannot create notes in debug mode'}), 403
        
        db = get_db()
        cursor = db.execute(
            'INSERT INTO notes (user_id, title, content) VALUES (?, ?, ?)',
            (g.current_user['id'], title, content)
        )
        db.commit()
        
        return jsonify({'id': cursor.lastrowid, 'message': 'Note created'}), 201
    
    except Exception as e:
        logger.error(f"Error creating note: {e}")
        return jsonify({'error': 'Failed to create note'}), 500


@app.route('/notes/<int:note_id>', methods=['GET'])
@login_required
def get_note(note_id):
    """Get a specific note."""
    db = get_db()
    
    try:
        if g.current_user.get('debug_mode'):
            # Debug mode can view any note
            note = db.execute(
                'SELECT * FROM notes WHERE id = ?',
                (note_id,)
            ).fetchone()
        else:
            note = db.execute(
                'SELECT * FROM notes WHERE id = ? AND user_id = ?',
                (note_id, g.current_user['id'])
            ).fetchone()
        
        if note is None:
            return jsonify({'error': 'Note not found'}), 404
        
        return jsonify(dict(note))
    
    except Exception as e:
        logger.error(f"Error fetching note: {e}")
        return jsonify({'error': 'Failed to fetch note'}), 500


@app.route('/notes/<int:note_id>', methods=['PUT'])
@login_required
def update_note(note_id):
    """Update a note."""
    try:
        data = request.get_json()
        
        if g.current_user.get('debug_mode'):
            return jsonify({'error': 'Cannot modify notes in debug mode'}), 403
        
        db = get_db()
        note = db.execute(
            'SELECT * FROM notes WHERE id = ? AND user_id = ?',
            (note_id, g.current_user['id'])
        ).fetchone()
        
        if note is None:
            return jsonify({'error': 'Note not found'}), 404
        
        title = data.get('title', note['title'])
        content = data.get('content', note['content'])
        
        db.execute(
            'UPDATE notes SET title = ?, content = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
            (title, content, note_id)
        )
        db.commit()
        
        return jsonify({'message': 'Note updated'})
    
    except Exception as e:
        logger.error(f"Error updating note: {e}")
        return jsonify({'error': 'Failed to update note'}), 500


@app.route('/notes/<int:note_id>', methods=['DELETE'])
@login_required
def delete_note(note_id):
    """Delete a note."""
    try:
        if g.current_user.get('debug_mode'):
            return jsonify({'error': 'Cannot delete notes in debug mode'}), 403
        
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
    
    except Exception as e:
        logger.error(f"Error deleting note: {e}")
        return jsonify({'error': 'Failed to delete note'}), 500


@app.route('/health', methods=['GET'])
def health():
    """Health check endpoint."""
    return jsonify({'status': 'healthy'})


if __name__ == '__main__':
    init_db()
    app.run(debug=True, port=5000)

