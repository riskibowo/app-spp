from app import db, login_manager
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import UserMixin
from datetime import datetime

class User(UserMixin, db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), index=True, unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), nullable=False, index=True)
    siswa = db.relationship('Siswa', back_populates='user_account', uselist=False, cascade="all, delete-orphan")
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    def __repr__(self):
        return f'<User {self.username} (Role: {self.role})>'

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

class Siswa(db.Model):
    __tablename__ = 'siswa'
    id = db.Column(db.Integer, primary_key=True)
    nis = db.Column(db.String(20), unique=True, index=True, nullable=False)
    nama_lengkap = db.Column(db.String(120), nullable=False)
    kelas = db.Column(db.String(20))
    email_wali = db.Column(db.String(120), nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), unique=True, nullable=True)
    user_account = db.relationship('User', back_populates='siswa')
    tagihan = db.relationship('Tagihan', back_populates='siswa', lazy='dynamic', cascade="all, delete-orphan")
    def __repr__(self):
        return f'<Siswa {self.nama_lengkap} (NIS: {self.nis})>'

# --- PASTIKAN CLASS INI ADA ---
class KategoriTagihan(db.Model):
    """
    (TABEL BARU) Model untuk 'kategori_tagihan'.
    Contoh: "SPP Bulanan", "Uang Gedung", "Biaya LKS", "Denda Buku"
    """
    __tablename__ = 'kategori_tagihan'
    id = db.Column(db.Integer, primary_key=True)
    nama = db.Column(db.String(100), unique=True, nullable=False)

    # Relasi ke Tagihan (Satu kategori punya banyak tagihan)
    tagihan = db.relationship('Tagihan', back_populates='kategori', lazy='dynamic')

    def __repr__(self):
        return f'<KategoriTagihan {self.nama}>'
# -----------------------------

class Tagihan(db.Model):
    """
    (UPDATE) Model untuk tabel 'tagihan'.
    """
    __tablename__ = 'tagihan'
    id = db.Column(db.Integer, primary_key=True)

    # Kolom baru untuk deskripsi (Contoh: "SPP Bulan Juli", "Uang Gedung 2024")
    deskripsi = db.Column(db.String(255), nullable=True)

    # Kolom ini sekarang opsional (nullable=True)
    bulan = db.Column(db.String(20), nullable=True)
    tahun = db.Column(db.Integer, nullable=True)

    jumlah = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(20), nullable=False, default='Belum Lunas', index=True)
    tanggal_bayar = db.Column(db.DateTime, nullable=True)

    # Kunci asing ke siswa (wajib)
    siswa_id = db.Column(db.Integer, db.ForeignKey('siswa.id'), nullable=False)

    # Kunci asing ke kategori (opsional)
    kategori_id = db.Column(db.Integer, db.ForeignKey('kategori_tagihan.id'), nullable=True)

    # Relasi
    siswa = db.relationship('Siswa', back_populates='tagihan')
    kategori = db.relationship('KategoriTagihan', back_populates='tagihan') # Relasi ke KategoriTagihan

    def __repr__(self):
        nama_kategori = self.kategori.nama if self.kategori else "Lainnya"
        return f'<Tagihan {nama_kategori} - {self.siswa.nama_lengkap} ({self.status})>'