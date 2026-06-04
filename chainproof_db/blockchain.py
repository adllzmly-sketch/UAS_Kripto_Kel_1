import hashlib
import json
import sqlite3
import os
from time import time

DB_FILE = 'data/chainproof.db'


def get_db():
    os.makedirs('data', exist_ok=True)
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()

    # Tabel: blockchain (blok yang sudah disetujui)
    cur.execute('''
        CREATE TABLE IF NOT EXISTS blocks (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            idx         INTEGER NOT NULL,
            timestamp   REAL NOT NULL,
            document_hash TEXT NOT NULL,
            previous_hash TEXT NOT NULL,
            block_hash  TEXT NOT NULL,
            nonce       INTEGER NOT NULL,
            approval_count INTEGER NOT NULL,
            required_approval INTEGER NOT NULL,
            status      TEXT NOT NULL DEFAULT 'VALID'
        )
    ''')

    # Tabel: signatures untuk blok di blockchain
    cur.execute('''
        CREATE TABLE IF NOT EXISTS block_signatures (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            block_idx INTEGER NOT NULL,
            role    TEXT NOT NULL,
            signature TEXT NOT NULL,
            FOREIGN KEY (block_idx) REFERENCES blocks(idx)
        )
    ''')

    # Tabel: pending (menunggu persetujuan)
    cur.execute('''
        CREATE TABLE IF NOT EXISTS pending (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            pending_index INTEGER NOT NULL UNIQUE,
            timestamp   REAL NOT NULL,
            document_hash TEXT NOT NULL,
            approval_count INTEGER NOT NULL DEFAULT 1,
            required_approval INTEGER NOT NULL DEFAULT 3,
            status      TEXT NOT NULL DEFAULT 'MENUNGGU'
        )
    ''')

    # Tabel: signatures untuk pending
    cur.execute('''
        CREATE TABLE IF NOT EXISTS pending_signatures (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            pending_index INTEGER NOT NULL,
            role    TEXT NOT NULL,
            signature TEXT NOT NULL,
            FOREIGN KEY (pending_index) REFERENCES pending(pending_index)
        )
    ''')

    conn.commit()
    conn.close()


def _row_to_block(row, signatures):
    return {
        'index': row['idx'],
        'timestamp': row['timestamp'],
        'document_hash': row['document_hash'],
        'previous_hash': row['previous_hash'],
        'block_hash': row['block_hash'],
        'nonce': row['nonce'],
        'approval_count': row['approval_count'],
        'required_approval': row['required_approval'],
        'status': row['status'],
        'signatures': signatures
    }


def _row_to_pending(row, signatures):
    return {
        'index': row['pending_index'],
        'timestamp': row['timestamp'],
        'document_hash': row['document_hash'],
        'approval_count': row['approval_count'],
        'required_approval': row['required_approval'],
        'status': row['status'],
        'signatures': signatures
    }


class Blockchain:

    def __init__(self):
        init_db()
        self.chain = []
        self.pending = []
        self.load_chain()
        self.load_pending()

        if len(self.chain) == 0:
            self.create_genesis_block()

    # =========================
    # GENESIS BLOCK
    # =========================
    def create_genesis_block(self):
        genesis = {
            'index': 0,
            'timestamp': time(),
            'document_hash': 'GENESIS',
            'previous_hash': '0',
            'nonce': 0,
            'signatures': [{'role': 'genesis', 'signature': 'GENESIS'}],
            'approval_count': 1,
            'required_approval': 1,
            'status': 'VALID',
            'block_hash': '0'
        }
        genesis['block_hash'] = self.calculate_block_hash(genesis)

        conn = get_db()
        cur = conn.cursor()
        cur.execute('''
            INSERT INTO blocks (idx, timestamp, document_hash, previous_hash,
                block_hash, nonce, approval_count, required_approval, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            genesis['index'], genesis['timestamp'], genesis['document_hash'],
            genesis['previous_hash'], genesis['block_hash'], genesis['nonce'],
            genesis['approval_count'], genesis['required_approval'], genesis['status']
        ))
        for sig in genesis['signatures']:
            cur.execute(
                'INSERT INTO block_signatures (block_idx, role, signature) VALUES (?, ?, ?)',
                (genesis['index'], sig['role'], sig['signature'])
            )
        conn.commit()
        conn.close()

        self.chain.append(genesis)

    # =========================
    # HASH BLOCK
    # =========================
    def calculate_block_hash(self, block):
        block_copy = {k: v for k, v in block.items() if k != 'block_hash'}
        block_string = json.dumps(block_copy, sort_keys=True).encode()
        return hashlib.sha256(block_string).hexdigest()

    # =========================
    # PROOF OF WORK
    # =========================
    def proof_of_work(self, block, difficulty=4):
        block['nonce'] = 0
        computed_hash = self.calculate_block_hash(block)
        while not computed_hash.startswith('0' * difficulty):
            block['nonce'] += 1
            computed_hash = self.calculate_block_hash(block)
        return computed_hash

    # =========================
    # ADD TO PENDING
    # =========================
    def add_pending(self, document_hash, owner_signature):
        pending_block = {
            'index': int(time()),
            'timestamp': time(),
            'document_hash': document_hash,
            'signatures': [{'role': 'owner', 'signature': owner_signature}],
            'approval_count': 1,
            'required_approval': 3,
            'status': 'MENUNGGU'
        }

        conn = get_db()
        cur = conn.cursor()
        cur.execute('''
            INSERT INTO pending (pending_index, timestamp, document_hash,
                approval_count, required_approval, status)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (
            pending_block['index'], pending_block['timestamp'],
            pending_block['document_hash'], pending_block['approval_count'],
            pending_block['required_approval'], pending_block['status']
        ))
        cur.execute(
            'INSERT INTO pending_signatures (pending_index, role, signature) VALUES (?, ?, ?)',
            (pending_block['index'], 'owner', owner_signature)
        )
        conn.commit()
        conn.close()

        self.pending.append(pending_block)
        return pending_block

    # =========================
    # APPROVE BLOCK
    # =========================
    def approve_block(self, block_index, role, signature):
        target_block = None
        for block in self.pending:
            if block['index'] == block_index:
                target_block = block
                break

        if target_block is None:
            return None

        roles = [sig['role'] for sig in target_block['signatures']]
        if role in roles:
            return target_block

        conn = get_db()
        cur = conn.cursor()

        # Tambah signature
        cur.execute(
            'INSERT INTO pending_signatures (pending_index, role, signature) VALUES (?, ?, ?)',
            (block_index, role, signature)
        )

        target_block['signatures'].append({'role': role, 'signature': signature})
        target_block['approval_count'] += 1

        if target_block['approval_count'] >= target_block['required_approval']:
            target_block['status'] = 'VALID'
            # Update status di pending
            cur.execute(
                'UPDATE pending SET approval_count=?, status=? WHERE pending_index=?',
                (target_block['approval_count'], 'VALID', block_index)
            )
            conn.commit()
            conn.close()

            self.move_to_chain(target_block)
            self.pending = [p for p in self.pending if p['index'] != block_index]

            # Hapus dari pending setelah pindah ke chain
            conn = get_db()
            cur = conn.cursor()
            cur.execute('DELETE FROM pending_signatures WHERE pending_index=?', (block_index,))
            cur.execute('DELETE FROM pending WHERE pending_index=?', (block_index,))
            conn.commit()
            conn.close()
        else:
            cur.execute(
                'UPDATE pending SET approval_count=? WHERE pending_index=?',
                (target_block['approval_count'], block_index)
            )
            conn.commit()
            conn.close()

        return target_block

    # =========================
    # MOVE TO BLOCKCHAIN
    # =========================
    def move_to_chain(self, pending_block):
        previous_block = self.chain[-1]

        new_block = {
            'index': len(self.chain),
            'timestamp': pending_block['timestamp'],
            'document_hash': pending_block['document_hash'],
            'previous_hash': previous_block['block_hash'],
            'signatures': pending_block['signatures'],
            'approval_count': pending_block['approval_count'],
            'required_approval': pending_block['required_approval'],
            'status': 'VALID',
            'nonce': 0
        }
        new_block['block_hash'] = self.proof_of_work(new_block)

        conn = get_db()
        cur = conn.cursor()
        cur.execute('''
            INSERT INTO blocks (idx, timestamp, document_hash, previous_hash,
                block_hash, nonce, approval_count, required_approval, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            new_block['index'], new_block['timestamp'], new_block['document_hash'],
            new_block['previous_hash'], new_block['block_hash'], new_block['nonce'],
            new_block['approval_count'], new_block['required_approval'], new_block['status']
        ))
        for sig in new_block['signatures']:
            cur.execute(
                'INSERT INTO block_signatures (block_idx, role, signature) VALUES (?, ?, ?)',
                (new_block['index'], sig['role'], sig['signature'])
            )
        conn.commit()
        conn.close()

        self.chain.append(new_block)

    # =========================
    # VERIFY DOCUMENT
    # =========================
    def verify_document(self, document_hash):
        for block in self.chain:
            if block['document_hash'] == document_hash:
                return block
        return None

    # =========================
    # VALIDATE CHAIN
    # =========================
    def validate_chain(self):
        for i in range(1, len(self.chain)):
            current = self.chain[i]
            previous = self.chain[i - 1]
            if current['previous_hash'] != previous['block_hash']:
                return False
            if current['block_hash'] != self.calculate_block_hash(current):
                return False
        return True

    # =========================
    # STATISTICS
    # =========================
    def total_blocks(self):
        return len(self.chain)

    def total_documents(self):
        return max(len(self.chain) - 1, 0)

    # =========================
    # LOAD FROM DB
    # =========================
    def load_chain(self):
        conn = get_db()
        cur = conn.cursor()
        cur.execute('SELECT * FROM blocks ORDER BY idx ASC')
        rows = cur.fetchall()
        self.chain = []
        for row in rows:
            cur.execute(
                'SELECT role, signature FROM block_signatures WHERE block_idx=?',
                (row['idx'],)
            )
            sigs = [{'role': r['role'], 'signature': r['signature']} for r in cur.fetchall()]
            self.chain.append(_row_to_block(row, sigs))
        conn.close()

    def load_pending(self):
        conn = get_db()
        cur = conn.cursor()
        cur.execute('SELECT * FROM pending ORDER BY timestamp ASC')
        rows = cur.fetchall()
        self.pending = []
        for row in rows:
            cur.execute(
                'SELECT role, signature FROM pending_signatures WHERE pending_index=?',
                (row['pending_index'],)
            )
            sigs = [{'role': r['role'], 'signature': r['signature']} for r in cur.fetchall()]
            self.pending.append(_row_to_pending(row, sigs))
        conn.close()

    # Tetap ada save_chain & save_pending sebagai no-op agar app.py tidak error
    def save_chain(self):
        pass

    def save_pending(self):
        pass
