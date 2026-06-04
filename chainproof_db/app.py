from flask import (
    Flask,
    render_template,
    request,
    redirect,
    session
)

from blockchain import Blockchain
from crypto_utils import (
    generate_keys,
    sign_data
)

import hashlib
import os
from datetime import datetime
from functools import wraps

app = Flask(__name__)
app.secret_key = 'chainproof_secret_key_2026'

UPLOAD_FOLDER = 'uploads'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

blockchain = Blockchain()
private_key, public_key = generate_keys()

# Kredensial Admin (simulasi)
ADMIN_USERNAME = 'admin'
ADMIN_PASSWORD = 'admin123'


# =========================
# Format Timestamp
# =========================
def format_timestamp(timestamp):
    return datetime.fromtimestamp(timestamp).strftime("%d %B %Y %H:%M:%S")


# =========================
# Decorator: Login Admin
# =========================
def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('admin_logged_in'):
            return redirect('/admin/login')
        return f(*args, **kwargs)
    return decorated


# ============================================================
#  USER ROUTES (publik)
# ============================================================

@app.route('/')
def index():
    blockchain.load_chain()
    blockchain.load_pending()
    valid = blockchain.validate_chain()
    total_blocks = blockchain.total_blocks()
    total_documents = blockchain.total_documents()
    pending_documents = len(blockchain.pending)
    return render_template(
        'index.html',
        valid=valid,
        total_blocks=total_blocks,
        total_documents=total_documents,
        pending_documents=pending_documents
    )


@app.route('/register', methods=['GET', 'POST'])
def register():
    blockchain.load_chain()
    if request.method == 'POST':
        file = request.files['document']
        if file:
            filepath = os.path.join(UPLOAD_FOLDER, file.filename)
            file.save(filepath)
            with open(filepath, 'rb') as f:
                file_data = f.read()
            document_hash = hashlib.sha256(file_data).hexdigest()
            owner_signature = sign_data(private_key, document_hash)
            block = blockchain.add_pending(document_hash, owner_signature)
            block['formatted_time'] = format_timestamp(block['timestamp'])
            return render_template('register.html', success=True, block=block)
    return render_template('register.html', success=False)


@app.route('/verify', methods=['GET', 'POST'])
def verify():
    blockchain.load_chain()
    if request.method == 'POST':
        file = request.files['document']
        if file:
            filepath = os.path.join(UPLOAD_FOLDER, file.filename)
            file.save(filepath)
            with open(filepath, 'rb') as f:
                file_data = f.read()
            document_hash = hashlib.sha256(file_data).hexdigest()
            result = blockchain.verify_document(document_hash)
            if result:
                result['formatted_time'] = format_timestamp(result['timestamp'])
            return render_template('verify.html', result=result, document_hash=document_hash)
    return render_template('verify.html')


@app.route('/chain')
def chain():
    blockchain.load_chain()
    chain_data = []
    for block in blockchain.chain:
        block_copy = block.copy()
        block_copy['formatted_time'] = format_timestamp(block['timestamp'])
        chain_data.append(block_copy)
    return render_template('chain.html', chain=chain_data)


# ============================================================
#  ADMIN ROUTES (perlu login)
# ============================================================

@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if session.get('admin_logged_in'):
        return redirect('/admin/approval')
    error = None
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            session['admin_logged_in'] = True
            session['admin_username'] = username
            return redirect('/admin/approval')
        else:
            error = 'Username atau password salah.'
    return render_template('admin_login.html', error=error)


@app.route('/admin/logout')
def admin_logout():
    session.clear()
    return redirect('/admin/login')


@app.route('/admin/approval')
@admin_required
def admin_approval():
    blockchain.load_pending()
    blockchain.load_chain()
    pending_data = []
    for block in blockchain.pending:
        block_copy = block.copy()
        block_copy['formatted_time'] = format_timestamp(block['timestamp'])
        pending_data.append(block_copy)
    total_blocks = blockchain.total_blocks()
    total_documents = blockchain.total_documents()
    return render_template(
        'admin_approval.html',
        pending=pending_data,
        total_blocks=total_blocks,
        total_documents=total_documents
    )


@app.route('/admin/chain')
@admin_required
def admin_chain():
    blockchain.load_chain()
    chain_data = []
    for block in blockchain.chain:
        block_copy = block.copy()
        block_copy['formatted_time'] = format_timestamp(block['timestamp'])
        chain_data.append(block_copy)
    return render_template('admin_chain.html', chain=chain_data)


@app.route('/admin/verify', methods=['GET', 'POST'])
@admin_required
def admin_verify():
    blockchain.load_chain()
    if request.method == 'POST':
        file = request.files['document']
        if file:
            filepath = os.path.join(UPLOAD_FOLDER, file.filename)
            file.save(filepath)
            with open(filepath, 'rb') as f:
                file_data = f.read()
            document_hash = hashlib.sha256(file_data).hexdigest()
            result = blockchain.verify_document(document_hash)
            if result:
                result['formatted_time'] = format_timestamp(result['timestamp'])
            return render_template('admin_verify.html', result=result, document_hash=document_hash)
    return render_template('admin_verify.html')


@app.route('/admin/approve/reviewer/<int:block_id>')
@admin_required
def approve_reviewer(block_id):
    blockchain.load_pending()
    blockchain.approve_block(block_id, 'reviewer', 'reviewer_signature')
    return redirect('/admin/approval')


@app.route('/admin/approve/admin/<int:block_id>')
@admin_required
def approve_admin(block_id):
    blockchain.load_pending()
    blockchain.approve_block(block_id, 'admin', 'admin_signature')
    return redirect('/admin/approval')


# ============================================================
#  PUBLIC API
# ============================================================

@app.route('/api/verify/<doc_hash>')
def api_verify(doc_hash):
    blockchain.load_chain()
    result = blockchain.verify_document(doc_hash)
    if result:
        return {
            'status': 'TERDAFTAR',
            'block_index': result['index'],
            'timestamp': format_timestamp(result['timestamp']),
            'document_hash': result['document_hash'],
            'block_hash': result['block_hash'],
            'approval_status': result['status'],
            'approval_count': result['approval_count']
        }
    return {'status': 'TIDAK DITEMUKAN'}


if __name__ == '__main__':
    app.run(debug=True)
