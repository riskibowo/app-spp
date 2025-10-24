import os

# Tentukan base directory proyek
basedir = os.path.abspath(os.path.dirname(__file__))

class Config:
    """
    Konfigurasi dasar aplikasi Flask.
    """
    # Kunci rahasia untuk keamanan session dan form
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'kunci-rahasia-spp-anda-yang-sulit-ditebak'
    
    # --- KONFIGURASI DATABASE MYSQL ---
    # GANTI 'spp_db' JIKA NAMA DATABASE ANDA BERBEDA
    SQLALCHEMY_DATABASE_URI = 'mysql+mysqlconnector://root:@localhost/spp_db'
    
    # Nonaktifkan pelacakan modifikasi untuk menghemat memori
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # --- LOKASI UPLOAD FILE ---
    # Menentukan folder 'uploads' di dalam folder utama proyek
    UPLOAD_FOLDER = os.path.join(basedir, 'uploads')
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024 # 16 MB max upload