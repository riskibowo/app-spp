import os
import pandas as pd
import io
from flask import render_template, flash, redirect, url_for, request, abort, Blueprint, session, current_app, send_file, make_response
from flask_login import login_user, logout_user, current_user, login_required
from functools import wraps
from werkzeug.utils import secure_filename
from sqlalchemy import func, extract
from datetime import datetime, timedelta
from collections import defaultdict
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.lib import colors
from app import db
from app.models import User, Siswa, Tagihan, KategoriTagihan

main = Blueprint('main', __name__)

# --- DECORATORS (Pemeriksa Hak Akses) ---
def role_required(role_name):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated or current_user.role != role_name:
                abort(403)
            return f(*args, **kwargs)
        return decorated_function
    return decorator

# --- HALAMAN UTAMA & OTENTIKASI ---
@main.route('/')
@main.route('/index')
def index():
    if current_user.is_authenticated:
        if current_user.role == 'admin':
            return redirect(url_for('main.admin_dashboard'))
        elif current_user.role == 'siswa':
            return redirect(url_for('main.siswa_dashboard'))
        elif current_user.role == 'kepala_sekolah':
            return redirect(url_for('main.kepsek_dashboard'))
    return redirect(url_for('main.login'))

@main.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        remember = request.form.get('remember') == 'on'
        user = User.query.filter_by(username=username).first()
        if user is None or not user.check_password(password):
            flash('Username atau password salah.', 'danger')
            return redirect(url_for('main.login'))
        login_user(user, remember=remember)
        flash(f'Selamat datang kembali, {user.username}!', 'success')
        session['role'] = user.role
        return redirect(url_for('main.index'))
    return render_template('login.html')

@main.route('/logout')
@login_required
def logout():
    logout_user()
    session.pop('role', None)
    flash('Anda telah berhasil logout.', 'success')
    return redirect(url_for('main.login'))

# --- ERROR HANDLERS ---
@main.errorhandler(403)
def forbidden(error):
    return render_template('base.html', title="403 - Akses Ditolak"), 403

@main.errorhandler(404)
def not_found(error):
    return render_template('base.html', title="404 - Halaman Tidak Ditemukan"), 404

# --- ADMIN ROUTES ---
@main.route('/admin/dashboard')
@login_required
@role_required('admin')
def admin_dashboard():
    total_siswa = db.session.scalar(db.select(func.count(Siswa.id)))
    total_tunggakan_query = db.select(func.sum(Tagihan.jumlah)).filter(Tagihan.status == 'Belum Lunas')
    total_tunggakan = db.session.scalar(total_tunggakan_query) or 0
    total_pemasukan_semua = db.session.scalar(
        db.select(func.sum(Tagihan.jumlah)).filter_by(status='Lunas')
    ) or 0
    TARGET_TAHUNAN = 100_000_000
    TAHUN_INI = datetime.utcnow().year
    pemasukan_tahun_ini = db.session.scalar(
        db.select(func.sum(Tagihan.jumlah))
        .filter(
            Tagihan.status == 'Lunas',
            extract('year', Tagihan.tanggal_bayar) == TAHUN_INI
        )
    ) or 0
    persentase_target = (pemasukan_tahun_ini / TARGET_TAHUNAN * 100) if TARGET_TAHUNAN > 0 else 0
    analisa_target = "Target tercapai!" if persentase_target >= 100 else f"Target {TAHUN_INI} belum tercapai."
    stats = {
        'total_siswa': total_siswa,
        'total_tunggakan': f"Rp {total_tunggakan:,.0f}".replace(',', '.'),
        'total_pemasukan_semua': f"Rp {total_pemasukan_semua:,.0f}".replace(',', '.'),
        'target_tahunan': f"Rp {TARGET_TAHUNAN:,.0f}".replace(',', '.'),
        'pemasukan_tahun_ini': f"Rp {pemasukan_tahun_ini:,.0f}".replace(',', '.'),
        'persentase_target': f"{persentase_target:.1f}%",
        'analisa_target': analisa_target,
        'tahun_ini': TAHUN_INI
    }
    return render_template('admin/dashboard.html', title="Admin Dashboard", stats=stats)

@main.route('/admin/laporan-tunggakan')
@login_required
@role_required('admin')
def laporan_tunggakan():
    filter_kategori_id = request.args.get('filter_kategori', type=int)
    filter_bulan = request.args.get('filter_bulan')
    filter_tahun_str = request.args.get('filter_tahun')
    filter_kelas = request.args.get('filter_kelas')

    query = db.select(Tagihan)\
        .options(db.joinedload(Tagihan.siswa), db.joinedload(Tagihan.kategori))\
        .join(Tagihan.siswa)\
        .filter(Tagihan.status == 'Belum Lunas')

    if filter_kategori_id:
        query = query.filter(Tagihan.kategori_id == filter_kategori_id)
    if filter_bulan:
        query = query.filter(Tagihan.bulan == filter_bulan)
    if filter_tahun_str:
        try:
            filter_tahun = int(filter_tahun_str)
            query = query.filter(Tagihan.tahun == filter_tahun)
        except ValueError:
            flash('Filter Tahun tidak valid.', 'warning')
    if filter_kelas:
        cleaned_filter_kelas = filter_kelas.strip()
        if cleaned_filter_kelas:
            query = query.filter(func.trim(Siswa.kelas) == cleaned_filter_kelas)

    query = query.order_by(Siswa.nama_lengkap, Tagihan.tahun, Tagihan.bulan)

    daftar_tunggakan = db.session.scalars(query).all()

    daftar_kategori = db.session.scalars(db.select(KategoriTagihan).order_by(KategoriTagihan.nama)).all()
    daftar_kelas = db.session.scalars(db.select(Siswa.kelas).distinct().order_by(Siswa.kelas)).all()

    return render_template(
        'admin/laporan_tunggakan.html',
        title="Laporan Tunggakan",
        daftar_tunggakan=daftar_tunggakan,
        daftar_kategori=daftar_kategori,
        daftar_kelas=daftar_kelas
    )

@main.route('/admin/ekspor-tunggakan')
@login_required
@role_required('admin')
def ekspor_tunggakan():
    """Endpoint untuk mengekspor data tunggakan (sesuai filter) ke CSV."""
    filter_kategori_id = request.args.get('filter_kategori', type=int)
    filter_bulan = request.args.get('filter_bulan')
    filter_tahun_str = request.args.get('filter_tahun')
    filter_kelas = request.args.get('filter_kelas')

    query = db.select(Tagihan)\
        .options(db.joinedload(Tagihan.siswa), db.joinedload(Tagihan.kategori))\
        .join(Tagihan.siswa)\
        .filter(Tagihan.status == 'Belum Lunas')

    if filter_kategori_id:
        query = query.filter(Tagihan.kategori_id == filter_kategori_id)
    if filter_bulan:
        query = query.filter(Tagihan.bulan == filter_bulan)
    if filter_tahun_str:
        try:
            filter_tahun = int(filter_tahun_str)
            query = query.filter(Tagihan.tahun == filter_tahun)
        except ValueError:
            pass
    if filter_kelas:
        cleaned_filter_kelas = filter_kelas.strip()
        if cleaned_filter_kelas:
            query = query.filter(func.trim(Siswa.kelas) == cleaned_filter_kelas)

    daftar_tunggakan = db.session.scalars(query.order_by(Siswa.nama_lengkap)).all()

    if not daftar_tunggakan:
        flash('Tidak ada data tunggakan yang sesuai untuk diekspor.', 'warning')
        return redirect(url_for('main.laporan_tunggakan'))

    data_export = []
    for t in daftar_tunggakan:
        data_export.append({
            'NIS': t.siswa.nis,
            'Nama_Siswa': t.siswa.nama_lengkap,
            'Kelas': t.siswa.kelas,
            'Jurusan': t.siswa.jurusan or '-',
            'Kategori': t.kategori.nama if t.kategori else 'Lainnya',
            'Deskripsi_Tagihan': t.deskripsi,
            'Bulan': t.bulan or '-',
            'Tahun': t.tahun or '-',
            'Jumlah_Tunggakan': t.jumlah,
        })

    df = pd.DataFrame(data_export)
    
    csv_buffer = io.StringIO()
    df.to_csv(csv_buffer, index=False, sep=';', encoding='utf-8') 
    
    output = make_response(csv_buffer.getvalue())
    
    filename = f"laporan_tunggakan_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    output.headers["Content-Disposition"] = f"attachment; filename={filename}"
    output.headers["Content-type"] = "text/csv; charset=utf-8"
    
    return output

@main.route('/admin/laporan-per-kelas')
@login_required
@role_required('admin')
def laporan_per_kelas():
    rekap_per_kelas = []
    daftar_jurusan = db.session.scalars(
        db.select(Siswa.jurusan).distinct().filter(Siswa.jurusan.isnot(None)).order_by(Siswa.jurusan)
    ).all()
    daftar_kelas_unik = db.session.scalars(
        db.select(Siswa.kelas).distinct().filter(Siswa.kelas.isnot(None)).order_by(Siswa.kelas)
    ).all()
    
    daftar_kombinasi = set()
    for j in daftar_jurusan:
        for k in daftar_kelas_unik:
            daftar_kombinasi.add((k, j))
    
    siswa_tanpa_jurusan = db.session.scalars(db.select(Siswa).filter(Siswa.jurusan.is_(None))).all()
    for s in siswa_tanpa_jurusan:
        daftar_kombinasi.add((s.kelas, None))


    for kelas, jurusan in daftar_kombinasi:
        if not kelas: continue
        
        query_base = db.select(Siswa).filter_by(kelas=kelas)
        if jurusan is not None:
            query_base = query_base.filter_by(jurusan=jurusan)
        else:
             query_base = query_base.filter(Siswa.jurusan.is_(None) | (Siswa.jurusan == ''))

        total_siswa_kelas = db.session.scalar(query_base.select_from(Siswa).with_only_columns(func.count(Siswa.id)))

        if total_siswa_kelas == 0: continue

        siswa_id_belum_lunas = db.session.scalars(
            db.select(Siswa.id)
            .join(Tagihan)
            .filter(Siswa.kelas == kelas)
            .filter(Siswa.jurusan == jurusan if jurusan else Siswa.jurusan.is_(None) | (Siswa.jurusan == ''))
            .filter(Tagihan.status == 'Belum Lunas')
            .distinct()
        ).all()
        siswa_belum_lunas_count = len(siswa_id_belum_lunas)

        sudah_lunas = total_siswa_kelas - siswa_belum_lunas_count
        
        label = f"{kelas}"
        if jurusan:
            label += f" ({jurusan})"

        rekap_per_kelas.append({
            'kelas': label,
            'total_siswa': total_siswa_kelas,
            'belum_lunas': siswa_belum_lunas_count,
            'sudah_lunas': sudah_lunas
        })

    return render_template(
        'admin/laporan_per_kelas.html',
        title="Laporan Status per Kelas",
        rekap_per_kelas=rekap_per_kelas
    )

@main.route('/admin/konfirmasi-bayar/<int:tagihan_id>', methods=['POST'])
@login_required
@role_required('admin')
def konfirmasi_bayar(tagihan_id):
    tagihan = db.session.get(Tagihan, tagihan_id)
    if not tagihan:
        flash('Tagihan tidak ditemukan.', 'danger')
        return redirect(url_for('main.laporan_tunggakan'))
    if tagihan.status == 'Lunas':
        flash('Tagihan ini sudah lunas.', 'info')
        return redirect(request.referrer or url_for('main.laporan_tunggakan'))
    tagihan.status = 'Lunas'
    tagihan.tanggal_bayar = db.func.now()
    try:
        db.session.commit()
        deskripsi_tagihan = tagihan.deskripsi or f"{tagihan.bulan} {tagihan.tahun}"
        flash(f'Tagihan "{deskripsi_tagihan}" untuk {tagihan.siswa.nama_lengkap} berhasil dikonfirmasi LUNAS.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Terjadi kesalahan saat mengkonfirmasi: {e}', 'danger')
    return redirect(request.referrer or url_for('main.laporan_tunggakan'))

@main.route('/admin/buat-tagihan', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def buat_tagihan():
    if request.method == 'POST':
        kategori_id = request.form.get('kategori_id')
        target_kelas = request.form.get('target_kelas')
        target_jurusan = request.form.get('target_jurusan')
        bulan = request.form.get('bulan') or None
        tahun_str = request.form.get('tahun') or None
        jumlah_str = request.form.get('jumlah')
        deskripsi = request.form.get('deskripsi') or None

        if not kategori_id or not jumlah_str:
            flash('Kategori dan Jumlah Tagihan wajib diisi.', 'danger')
            return redirect(url_for('main.buat_tagihan'))

        try:
            kategori_id_int = int(kategori_id)
            jumlah_int = int(jumlah_str)
            tahun_int = int(tahun_str) if tahun_str else None

            kategori = db.session.get(KategoriTagihan, kategori_id_int)
            if not kategori:
                flash('Kategori tidak valid.', 'danger')
                return redirect(url_for('main.buat_tagihan'))

            query_siswa = db.select(Siswa)
            
            if target_kelas != 'semua':
                query_siswa = query_siswa.filter_by(kelas=target_kelas)
                
            if target_jurusan != 'semua':
                if target_jurusan == 'none':
                    query_siswa = query_siswa.filter(Siswa.jurusan.is_(None) | (Siswa.jurusan == ''))
                else:
                    query_siswa = query_siswa.filter_by(jurusan=target_jurusan)

            target_siswa_list = db.session.scalars(query_siswa).all()

            if not target_siswa_list:
                info_filter = ""
                if target_kelas != 'semua': info_filter += f" Kelas {target_kelas}"
                if target_jurusan != 'semua': info_filter += f" Jurusan {target_jurusan}"
                flash(f'Tidak ada siswa ditemukan untuk kriteria{info_filter}.', 'warning')
                return redirect(url_for('main.buat_tagihan'))

            count_success = 0
            count_skipped = 0

            if not deskripsi:
                deskripsi = kategori.nama
                if bulan and tahun_int:
                    deskripsi += f" {bulan} {tahun_int}"
                elif tahun_int:
                    deskripsi += f" {tahun_int}"

            for siswa in target_siswa_list:
                query_duplikat = db.select(Tagihan).filter_by(
                    siswa_id=siswa.id,
                    kategori_id=kategori_id_int,
                    bulan=bulan,
                    tahun=tahun_int
                )
                tagihan_ada = db.session.scalar(query_duplikat)

                if tagihan_ada:
                    count_skipped += 1
                    continue

                tagihan_baru = Tagihan(
                    deskripsi=deskripsi,
                    bulan=bulan,
                    tahun=tahun_int,
                    jumlah=jumlah_int,
                    status='Belum Lunas',
                    siswa_id=siswa.id,
                    kategori_id=kategori_id_int
                )
                db.session.add(tagihan_baru)
                count_success += 1

            db.session.commit()

            target_info = f'kelas "{target_kelas}"' if target_kelas != 'semua' else 'semua siswa'
            if target_jurusan != 'semua': target_info += f' ({target_jurusan})'
            
            flash(f'Berhasil membuat {count_success} tagihan "{kategori.nama}" baru untuk {target_info}.', 'success')
            if count_skipped > 0:
                flash(f'{count_skipped} tagihan dilewati (data identik sudah ada).', 'info')

            return redirect(url_for('main.laporan_tunggakan'))

        except ValueError:
            flash('Tahun atau Jumlah harus berupa angka.', 'danger')
        except Exception as e:
            db.session.rollback()
            flash(f'Terjadi kesalahan: {e}', 'danger')

        return redirect(url_for('main.buat_tagihan'))

    daftar_kategori = db.session.scalars(db.select(KategoriTagihan).order_by(KategoriTagihan.nama)).all()
    daftar_kelas = db.session.scalars(db.select(Siswa.kelas).distinct().order_by(Siswa.kelas)).all()
    daftar_jurusan = db.session.scalars(db.select(Siswa.jurusan).distinct().filter(Siswa.jurusan.isnot(None)).order_by(Siswa.jurusan)).all()

    return render_template(
        'admin/buat_tagihan.html',
        title="Buat Tagihan Massal",
        daftar_kategori=daftar_kategori,
        daftar_kelas=daftar_kelas,
        daftar_jurusan=daftar_jurusan
    )

@main.route('/admin/siswa/<int:siswa_id>/buat-tagihan', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def buat_tagihan_personal(siswa_id):
    siswa = db.session.get(Siswa, siswa_id)
    if not siswa:
        flash('Siswa tidak ditemukan.', 'danger')
        return redirect(url_for('main.manajemen_siswa'))

    if request.method == 'POST':
        kategori_id = request.form.get('kategori_id')
        bulan = request.form.get('bulan') or None
        tahun_str = request.form.get('tahun') or None
        jumlah_str = request.form.get('jumlah')
        deskripsi = request.form.get('deskripsi') or None

        if not kategori_id or not jumlah_str:
            flash('Kategori dan Jumlah Tagihan wajib diisi.', 'danger')
            return redirect(url_for('main.buat_tagihan_personal', siswa_id=siswa.id))

        try:
            kategori_id_int = int(kategori_id)
            jumlah_int = int(jumlah_str)
            tahun_int = int(tahun_str) if tahun_str else None

            kategori = db.session.get(KategoriTagihan, kategori_id_int)
            if not kategori:
                flash('Kategori tidak valid.', 'danger')
                return redirect(url_for('main.buat_tagihan_personal', siswa_id=siswa.id))

            if not deskripsi:
                deskripsi = kategori.nama
                if bulan and tahun_int:
                    deskripsi += f" {bulan} {tahun_int}"
                elif tahun_int:
                    deskripsi += f" {tahun_int}"

            query_duplikat = db.select(Tagihan).filter_by(
                siswa_id=siswa.id,
                kategori_id=kategori_id_int,
                bulan=bulan,
                tahun=tahun_int
            )
            tagihan_ada = db.session.scalar(query_duplikat)

            if tagihan_ada:
                flash('Tagihan identik (kategori, bulan, tahun) sudah ada untuk siswa ini.', 'warning')
            else:
                tagihan_baru = Tagihan(
                    deskripsi=deskripsi,
                    bulan=bulan,
                    tahun=tahun_int,
                    jumlah=jumlah_int,
                    status='Belum Lunas',
                    siswa_id=siswa.id,
                    kategori_id=kategori_id_int
                )
                db.session.add(tagihan_baru)
                db.session.commit()
                flash(f'Tagihan "{kategori.nama}" berhasil dibuat untuk {siswa.nama_lengkap}.', 'success')

            return redirect(url_for('main.laporan_tunggakan'))

        except ValueError:
            flash('Tahun atau Jumlah harus berupa angka.', 'danger')
        except Exception as e:
            db.session.rollback()
            flash(f'Terjadi kesalahan: {e}', 'danger')

        return redirect(url_for('main.buat_tagihan_personal', siswa_id=siswa.id))

    daftar_kategori = db.session.scalars(db.select(KategoriTagihan).order_by(KategoriTagihan.nama)).all()
    return render_template(
        'admin/buat_tagihan_personal.html',
        title=f"Buat Tagihan untuk {siswa.nama_lengkap}",
        siswa=siswa,
        daftar_kategori=daftar_kategori
    )

@main.route('/admin/kategori', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def daftar_kategori():
    if request.method == 'POST':
        nama_kategori = request.form.get('nama_kategori')
        if not nama_kategori:
            flash('Nama kategori tidak boleh kosong.', 'danger')
        else:
            existing = db.session.scalar(db.select(KategoriTagihan).filter_by(nama=nama_kategori))
            if existing:
                flash('Nama kategori tersebut sudah ada.', 'warning')
            else:
                try:
                    new_kategori = KategoriTagihan(nama=nama_kategori.strip())
                    db.session.add(new_kategori)
                    db.session.commit()
                    flash(f'Kategori "{new_kategori.nama}" berhasil ditambahkan.', 'success')
                except Exception as e:
                    db.session.rollback()
                    flash(f'Terjadi kesalahan: {e}', 'danger')
        return redirect(url_for('main.daftar_kategori'))
    daftar_kategori = db.session.scalars(db.select(KategoriTagihan).order_by(KategoriTagihan.nama)).all()
    return render_template(
        'admin/manajemen_kategori.html',
        title="Manajemen Kategori",
        daftar_kategori=daftar_kategori
    )

@main.route('/admin/kategori/<int:kategori_id>/edit', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def edit_kategori(kategori_id):
    kategori = db.session.get(KategoriTagihan, kategori_id)
    if not kategori:
        flash('Kategori tidak ditemukan.', 'danger')
        return redirect(url_for('main.daftar_kategori'))

    if request.method == 'POST':
        nama_baru = request.form.get('nama_kategori')
        if not nama_baru:
            flash('Nama kategori tidak boleh kosong.', 'danger')
            return redirect(url_for('main.edit_kategori', kategori_id=kategori.id))

        existing = db.session.scalar(
            db.select(KategoriTagihan).filter(KategoriTagihan.nama == nama_baru, KategoriTagihan.id != kategori.id)
        )
        if existing:
            flash(f'Nama kategori "{nama_baru}" sudah digunakan.', 'warning')
            return redirect(url_for('main.edit_kategori', kategori_id=kategori.id))

        try:
            kategori.nama = nama_baru.strip()
            db.session.commit()
            flash(f'Nama kategori berhasil diperbarui menjadi "{kategori.nama}".', 'success')
            return redirect(url_for('main.daftar_kategori'))
        except Exception as e:
            db.session.rollback()
            flash(f'Terjadi kesalahan saat memperbarui: {e}', 'danger')
            return redirect(url_for('main.edit_kategori', kategori_id=kategori.id))

    return render_template('admin/edit_kategori.html', title="Edit Kategori", kategori=kategori)

@main.route('/admin/kategori/<int:kategori_id>/hapus', methods=['POST'])
@login_required
@role_required('admin')
def hapus_kategori(kategori_id):
    kategori = db.session.get(KategoriTagihan, kategori_id)
    if not kategori:
        flash('Kategori tidak ditemukan.', 'danger')
        return redirect(url_for('main.daftar_kategori'))

    nama_kategori = kategori.nama

    try:
        tagihan_terkait = db.session.scalars(db.select(Tagihan).filter_by(kategori_id=kategori.id)).all()
        for t in tagihan_terkait:
            t.kategori_id = None
        db.session.delete(kategori)
        db.session.commit()
        flash(f'Kategori "{nama_kategori}" berhasil dihapus. Tagihan terkait diubah menjadi kategori "Lainnya".', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Terjadi kesalahan saat menghapus kategori: {e}', 'danger')

    return redirect(url_for('main.daftar_kategori'))

@main.route('/admin/import-siswa', methods=['POST'])
@login_required
@role_required('admin')
def import_siswa():
    if 'file_csv' not in request.files:
        flash('Tidak ada file yang dipilih.', 'danger')
        return redirect(url_for('main.admin_dashboard'))
    file = request.files['file_csv']
    if file.filename == '':
        flash('Tidak ada file yang dipilih.', 'danger')
        return redirect(url_for('main.admin_dashboard'))
    if not file.filename.lower().endswith('.csv'):
        flash('Format file tidak didukung. Harap upload file .csv', 'danger')
        return redirect(url_for('main.admin_dashboard'))

    filename = secure_filename(file.filename)
    upload_folder = current_app.config['UPLOAD_FOLDER']
    if not os.path.exists(upload_folder):
        os.makedirs(upload_folder)
    filepath = os.path.join(upload_folder, filename)
    file.save(filepath)

    try:
        try:
            df = pd.read_csv(filepath, encoding='utf-8')
        except UnicodeDecodeError:
            df = pd.read_csv(filepath, encoding='latin-1')

        required_cols = ['nis', 'nama_lengkap', 'kelas']
        df.columns = df.columns.str.strip().str.lower()
        
        if not all(col in df.columns for col in required_cols):
            flash(f'File CSV harus memiliki header kolom: {", ".join(required_cols)}', 'danger')
            os.remove(filepath)
            return redirect(url_for('main.admin_dashboard'))

        count_success = 0
        count_fail = 0
        
        has_jurusan_col = 'jurusan' in df.columns

        for index, row in df.iterrows():
            if 'nis' not in row or 'nama_lengkap' not in row or 'kelas' not in row:
                 flash(f'Baris {index+2} dilewati: data kolom tidak lengkap.', 'warning')
                 count_fail += 1
                 continue

            if pd.isna(row['nis']) or pd.isna(row['nama_lengkap']):
                count_fail += 1
                continue

            nis_str = str(row['nis']).strip().split('.')[0]
            nama_str = str(row['nama_lengkap']).strip()
            kelas_str = str(row['kelas']).strip()
            
            jurusan_str = None
            if has_jurusan_col and pd.notna(row['jurusan']):
                 jurusan_str = str(row['jurusan']).strip()

            if not nis_str or not nama_str:
                count_fail += 1
                continue

            existing_siswa = Siswa.query.filter_by(nis=nis_str).first()
            existing_user = User.query.filter_by(username=nis_str).first()
            if existing_siswa or existing_user:
                count_fail += 1
                continue

            new_user = User(username=nis_str, role='siswa')
            new_user.set_password(f"spp{nis_str}")
            new_siswa = Siswa(
                nis=nis_str,
                nama_lengkap=nama_str,
                kelas=kelas_str,
                jurusan=jurusan_str
            )
            new_siswa.user_account = new_user
            db.session.add(new_user)
            db.session.add(new_siswa)
            count_success += 1

        db.session.commit()

        flash(f'Impor CSV berhasil: {count_success} siswa baru ditambahkan.', 'success')
        if count_fail > 0:
            flash(f'{count_fail} data gagal diimpor (mungkin data kosong, tidak lengkap, atau NIS duplikat).', 'warning')

    except pd.errors.EmptyDataError:
         flash('File CSV kosong atau tidak valid.', 'danger')
    except Exception as e:
        db.session.rollback()
        flash(f'Terjadi kesalahan saat memproses file CSV: {e}', 'danger')

    finally:
        if os.path.exists(filepath):
            os.remove(filepath)

    return redirect(url_for('main.admin_dashboard'))

@main.route('/admin/siswa')
@login_required
@role_required('admin')
def manajemen_siswa():
    filter_kelas = request.args.get('filter_kelas')
    filter_jurusan = request.args.get('filter_jurusan')
    search_query = request.args.get('search_query')

    query = db.select(Siswa)

    if filter_kelas:
        cleaned_filter_kelas = filter_kelas.strip()
        if cleaned_filter_kelas:
            query = query.filter(Siswa.kelas == cleaned_filter_kelas)

    if filter_jurusan:
        cleaned_filter_jurusan = filter_jurusan.strip()
        if cleaned_filter_jurusan:
            query = query.filter(Siswa.jurusan == cleaned_filter_jurusan)

    if search_query:
        search = f"%{search_query.strip()}%"
        query = query.filter(
            (Siswa.nama_lengkap.like(search)) | 
            (Siswa.nis.like(search))
        )

    query = query.order_by(Siswa.nama_lengkap)

    daftar_siswa = db.session.scalars(query).all()
    
    daftar_kelas_unik = db.session.scalars(db.select(Siswa.kelas).distinct().order_by(Siswa.kelas)).all()
    daftar_jurusan_unik = db.session.scalars(db.select(Siswa.jurusan).distinct().filter(Siswa.jurusan.isnot(None)).order_by(Siswa.jurusan)).all()

    return render_template(
        'admin/manajemen_siswa.html',
        title="Manajemen Siswa",
        daftar_siswa=daftar_siswa,
        daftar_kelas_unik=daftar_kelas_unik,
        daftar_jurusan_unik=daftar_jurusan_unik
    )

@main.route('/admin/siswa/tambah', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def tambah_siswa():
    if request.method == 'POST':
        nis = request.form.get('nis')
        nama = request.form.get('nama_lengkap')
        kelas = request.form.get('kelas')
        jurusan = request.form.get('jurusan')
        
        if not nis or not nama or not kelas:
            flash('Semua kolom (NIS, Nama, Kelas) wajib diisi.', 'danger')
            return redirect(url_for('main.tambah_siswa'))
        existing_siswa = Siswa.query.filter_by(nis=nis).first()
        existing_user = User.query.filter_by(username=nis).first()
        if existing_siswa or existing_user:
            flash(f'NIS atau Username "{nis}" sudah terdaftar.', 'danger')
            return redirect(url_for('main.tambah_siswa'))
        try:
            new_user = User(username=nis, role='siswa')
            new_user.set_password(f"spp{nis}")
            new_siswa = Siswa(nis=nis, nama_lengkap=nama, kelas=kelas, jurusan=jurusan)
            new_siswa.user_account = new_user
            db.session.add(new_user)
            db.session.add(new_siswa)
            db.session.commit()
            flash(f'Siswa "{nama}" berhasil ditambahkan.', 'success')
            return redirect(url_for('main.manajemen_siswa'))
        except Exception as e:
            db.session.rollback()
            flash(f'Terjadi kesalahan: {e}', 'danger')
            return redirect(url_for('main.tambah_siswa'))
    return render_template('admin/tambah_siswa.html', title="Tambah Siswa Baru")

@main.route('/admin/siswa/<int:siswa_id>/edit', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def edit_siswa(siswa_id):
    siswa = db.session.get(Siswa, siswa_id)
    if not siswa:
        flash('Siswa tidak ditemukan.', 'danger')
        return redirect(url_for('main.manajemen_siswa'))

    if request.method == 'POST':
        nama_baru = request.form.get('nama_lengkap')
        kelas_baru = request.form.get('kelas')
        jurusan_baru = request.form.get('jurusan')

        if not nama_baru or not kelas_baru:
            flash('Nama dan Kelas tidak boleh kosong.', 'danger')
            return redirect(url_for('main.edit_siswa', siswa_id=siswa.id))

        try:
            siswa.nama_lengkap = nama_baru
            siswa.kelas = kelas_baru
            siswa.jurusan = jurusan_baru
            db.session.commit()
            flash(f'Data siswa "{siswa.nama_lengkap}" berhasil diperbarui.', 'success')
            return redirect(url_for('main.manajemen_siswa'))
        except Exception as e:
            db.session.rollback()
            flash(f'Terjadi kesalahan saat memperbarui: {e}', 'danger')
            return redirect(url_for('main.edit_siswa', siswa_id=siswa.id))

    return render_template('admin/edit_siswa.html', title="Edit Siswa", siswa=siswa)

@main.route('/admin/siswa/<int:siswa_id>/hapus', methods=['POST'])
@login_required
@role_required('admin')
def hapus_siswa(siswa_id):
    siswa = db.session.get(Siswa, siswa_id)
    if not siswa:
        flash('Siswa tidak ditemukan.', 'danger')
        return redirect(url_for('main.manajemen_siswa'))

    nama_siswa = siswa.nama_lengkap

    try:
        user_terkait = siswa.user_account
        if user_terkait:
            db.session.delete(user_terkait)

        db.session.delete(siswa)
        db.session.commit()
        flash(f'Siswa "{nama_siswa}" beserta akun login dan semua tagihannya berhasil dihapus.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Terjadi kesalahan saat menghapus siswa: {e}', 'danger')

    return redirect(url_for('main.manajemen_siswa'))

@main.route('/admin/kategori', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def daftar_kategori():
    if request.method == 'POST':
        nama_kategori = request.form.get('nama_kategori')
        if not nama_kategori:
            flash('Nama kategori tidak boleh kosong.', 'danger')
        else:
            existing = db.session.scalar(db.select(KategoriTagihan).filter_by(nama=nama_kategori))
            if existing:
                flash('Nama kategori tersebut sudah ada.', 'warning')
            else:
                try:
                    new_kategori = KategoriTagihan(nama=nama_kategori.strip())
                    db.session.add(new_kategori)
                    db.session.commit()
                    flash(f'Kategori "{new_kategori.nama}" berhasil ditambahkan.', 'success')
                except Exception as e:
                    db.session.rollback()
                    flash(f'Terjadi kesalahan: {e}', 'danger')
        return redirect(url_for('main.daftar_kategori'))
    daftar_kategori = db.session.scalars(db.select(KategoriTagihan).order_by(KategoriTagihan.nama)).all()
    return render_template(
        'admin/manajemen_kategori.html',
        title="Manajemen Kategori",
        daftar_kategori=daftar_kategori
    )

@main.route('/admin/kategori/<int:kategori_id>/edit', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def edit_kategori(kategori_id):
    kategori = db.session.get(KategoriTagihan, kategori_id)
    if not kategori:
        flash('Kategori tidak ditemukan.', 'danger')
        return redirect(url_for('main.daftar_kategori'))

    if request.method == 'POST':
        nama_baru = request.form.get('nama_kategori')
        if not nama_baru:
            flash('Nama kategori tidak boleh kosong.', 'danger')
            return redirect(url_for('main.edit_kategori', kategori_id=kategori.id))

        existing = db.session.scalar(
            db.select(KategoriTagihan).filter(KategoriTagihan.nama == nama_baru, KategoriTagihan.id != kategori.id)
        )
        if existing:
            flash(f'Nama kategori "{nama_baru}" sudah digunakan.', 'warning')
            return redirect(url_for('main.edit_kategori', kategori_id=kategori.id))

        try:
            kategori.nama = nama_baru.strip()
            db.session.commit()
            flash(f'Nama kategori berhasil diperbarui menjadi "{kategori.nama}".', 'success')
            return redirect(url_for('main.daftar_kategori'))
        except Exception as e:
            db.session.rollback()
            flash(f'Terjadi kesalahan saat memperbarui: {e}', 'danger')
            return redirect(url_for('main.edit_kategori', kategori_id=kategori.id))

    return render_template('admin/edit_kategori.html', title="Edit Kategori", kategori=kategori)

@main.route('/admin/kategori/<int:kategori_id>/hapus', methods=['POST'])
@login_required
@role_required('admin')
def hapus_kategori(kategori_id):
    kategori = db.session.get(KategoriTagihan, kategori_id)
    if not kategori:
        flash('Kategori tidak ditemukan.', 'danger')
        return redirect(url_for('main.daftar_kategori'))

    nama_kategori = kategori.nama

    try:
        tagihan_terkait = db.session.scalars(db.select(Tagihan).filter_by(kategori_id=kategori.id)).all()
        for t in tagihan_terkait:
            t.kategori_id = None
        db.session.delete(kategori)
        db.session.commit()
        flash(f'Kategori "{nama_kategori}" berhasil dihapus. Tagihan terkait diubah menjadi kategori "Lainnya".', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Terjadi kesalahan saat menghapus kategori: {e}', 'danger')

    return redirect(url_for('main.daftar_kategori'))

@main.route('/admin/import-siswa', methods=['POST'])
@login_required
@role_required('admin')
def import_siswa():
    if 'file_csv' not in request.files:
        flash('Tidak ada file yang dipilih.', 'danger')
        return redirect(url_for('main.admin_dashboard'))
    file = request.files['file_csv']
    if file.filename == '':
        flash('Tidak ada file yang dipilih.', 'danger')
        return redirect(url_for('main.admin_dashboard'))
    if not file.filename.lower().endswith('.csv'):
        flash('Format file tidak didukung. Harap upload file .csv', 'danger')
        return redirect(url_for('main.admin_dashboard'))

    filename = secure_filename(file.filename)
    upload_folder = current_app.config['UPLOAD_FOLDER']
    if not os.path.exists(upload_folder):
        os.makedirs(upload_folder)
    filepath = os.path.join(upload_folder, filename)
    file.save(filepath)

    try:
        try:
            df = pd.read_csv(filepath, encoding='utf-8')
        except UnicodeDecodeError:
            df = pd.read_csv(filepath, encoding='latin-1')

        required_cols = ['nis', 'nama_lengkap', 'kelas']
        df.columns = df.columns.str.strip().str.lower()
        
        if not all(col in df.columns for col in required_cols):
            flash(f'File CSV harus memiliki header kolom: {", ".join(required_cols)}', 'danger')
            os.remove(filepath)
            return redirect(url_for('main.admin_dashboard'))

        count_success = 0
        count_fail = 0
        
        has_jurusan_col = 'jurusan' in df.columns

        for index, row in df.iterrows():
            if 'nis' not in row or 'nama_lengkap' not in row or 'kelas' not in row:
                 flash(f'Baris {index+2} dilewati: data kolom tidak lengkap.', 'warning')
                 count_fail += 1
                 continue

            if pd.isna(row['nis']) or pd.isna(row['nama_lengkap']):
                count_fail += 1
                continue

            nis_str = str(row['nis']).strip().split('.')[0]
            nama_str = str(row['nama_lengkap']).strip()
            kelas_str = str(row['kelas']).strip()
            
            jurusan_str = None
            if has_jurusan_col and pd.notna(row['jurusan']):
                 jurusan_str = str(row['jurusan']).strip()

            if not nis_str or not nama_str:
                count_fail += 1
                continue

            existing_siswa = Siswa.query.filter_by(nis=nis_str).first()
            existing_user = User.query.filter_by(username=nis_str).first()
            if existing_siswa or existing_user:
                count_fail += 1
                continue

            new_user = User(username=nis_str, role='siswa')
            new_user.set_password(f"spp{nis_str}")
            new_siswa = Siswa(
                nis=nis_str,
                nama_lengkap=nama_str,
                kelas=kelas_str,
                jurusan=jurusan_str
            )
            new_siswa.user_account = new_user
            db.session.add(new_user)
            db.session.add(new_siswa)
            count_success += 1

        db.session.commit()

        flash(f'Impor CSV berhasil: {count_success} siswa baru ditambahkan.', 'success')
        if count_fail > 0:
            flash(f'{count_fail} data gagal diimpor (mungkin data kosong, tidak lengkap, atau NIS duplikat).', 'warning')

    except pd.errors.EmptyDataError:
         flash('File CSV kosong atau tidak valid.', 'danger')
    except Exception as e:
        db.session.rollback()
        flash(f'Terjadi kesalahan saat memproses file CSV: {e}', 'danger')

    finally:
        if os.path.exists(filepath):
            os.remove(filepath)

    return redirect(url_for('main.admin_dashboard'))

@main.route('/admin/siswa')
@login_required
@role_required('admin')
def manajemen_siswa():
    filter_kelas = request.args.get('filter_kelas')
    filter_jurusan = request.args.get('filter_jurusan')
    search_query = request.args.get('search_query')

    query = db.select(Siswa)

    if filter_kelas:
        cleaned_filter_kelas = filter_kelas.strip()
        if cleaned_filter_kelas:
            query = query.filter(Siswa.kelas == cleaned_filter_kelas)

    if filter_jurusan:
        cleaned_filter_jurusan = filter_jurusan.strip()
        if cleaned_filter_jurusan:
            query = query.filter(Siswa.jurusan == cleaned_filter_jurusan)

    if search_query:
        search = f"%{search_query.strip()}%"
        query = query.filter(
            (Siswa.nama_lengkap.like(search)) | 
            (Siswa.nis.like(search))
        )

    query = query.order_by(Siswa.nama_lengkap)

    daftar_siswa = db.session.scalars(query).all()
    
    daftar_kelas_unik = db.session.scalars(db.select(Siswa.kelas).distinct().order_by(Siswa.kelas)).all()
    daftar_jurusan_unik = db.session.scalars(db.select(Siswa.jurusan).distinct().filter(Siswa.jurusan.isnot(None)).order_by(Siswa.jurusan)).all()

    return render_template(
        'admin/manajemen_siswa.html',
        title="Manajemen Siswa",
        daftar_siswa=daftar_siswa,
        daftar_kelas_unik=daftar_kelas_unik,
        daftar_jurusan_unik=daftar_jurusan_unik
    )

@main.route('/admin/siswa/tambah', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def tambah_siswa():
    if request.method == 'POST':
        nis = request.form.get('nis')
        nama = request.form.get('nama_lengkap')
        kelas = request.form.get('kelas')
        jurusan = request.form.get('jurusan')
        
        if not nis or not nama or not kelas:
            flash('Semua kolom (NIS, Nama, Kelas) wajib diisi.', 'danger')
            return redirect(url_for('main.tambah_siswa'))
        existing_siswa = Siswa.query.filter_by(nis=nis).first()
        existing_user = User.query.filter_by(username=nis).first()
        if existing_siswa or existing_user:
            flash(f'NIS atau Username "{nis}" sudah terdaftar.', 'danger')
            return redirect(url_for('main.tambah_siswa'))
        try:
            new_user = User(username=nis, role='siswa')
            new_user.set_password(f"spp{nis}")
            new_siswa = Siswa(nis=nis, nama_lengkap=nama, kelas=kelas, jurusan=jurusan)
            new_siswa.user_account = new_user
            db.session.add(new_user)
            db.session.add(new_siswa)
            db.session.commit()
            flash(f'Siswa "{nama}" berhasil ditambahkan.', 'success')
            return redirect(url_for('main.manajemen_siswa'))
        except Exception as e:
            db.session.rollback()
            flash(f'Terjadi kesalahan: {e}', 'danger')
            return redirect(url_for('main.tambah_siswa'))
    return render_template('admin/tambah_siswa.html', title="Tambah Siswa Baru")

@main.route('/admin/siswa/<int:siswa_id>/edit', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def edit_siswa(siswa_id):
    siswa = db.session.get(Siswa, siswa_id)
    if not siswa:
        flash('Siswa tidak ditemukan.', 'danger')
        return redirect(url_for('main.manajemen_siswa'))

    if request.method == 'POST':
        nama_baru = request.form.get('nama_lengkap')
        kelas_baru = request.form.get('kelas')
        jurusan_baru = request.form.get('jurusan')

        if not nama_baru or not kelas_baru:
            flash('Nama dan Kelas tidak boleh kosong.', 'danger')
            return redirect(url_for('main.edit_siswa', siswa_id=siswa.id))

        try:
            siswa.nama_lengkap = nama_baru
            siswa.kelas = kelas_baru
            siswa.jurusan = jurusan_baru
            db.session.commit()
            flash(f'Data siswa "{siswa.nama_lengkap}" berhasil diperbarui.', 'success')
            return redirect(url_for('main.manajemen_siswa'))
        except Exception as e:
            db.session.rollback()
            flash(f'Terjadi kesalahan saat memperbarui: {e}', 'danger')
            return redirect(url_for('main.edit_siswa', siswa_id=siswa.id))

    return render_template('admin/edit_siswa.html', title="Edit Siswa", siswa=siswa)

@main.route('/admin/siswa/<int:siswa_id>/hapus', methods=['POST'])
@login_required
@role_required('admin')
def hapus_siswa(siswa_id):
    siswa = db.session.get(Siswa, siswa_id)
    if not siswa:
        flash('Siswa tidak ditemukan.', 'danger')
        return redirect(url_for('main.manajemen_siswa'))

    nama_siswa = siswa.nama_lengkap

    try:
        user_terkait = siswa.user_account
        if user_terkait:
            db.session.delete(user_terkait)

        db.session.delete(siswa)
        db.session.commit()
        flash(f'Siswa "{nama_siswa}" beserta akun login dan semua tagihannya berhasil dihapus.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Terjadi kesalahan saat menghapus siswa: {e}', 'danger')

    return redirect(url_for('main.manajemen_siswa'))

@main.route('/admin/kategori', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def daftar_kategori():
    if request.method == 'POST':
        nama_kategori = request.form.get('nama_kategori')
        if not nama_kategori:
            flash('Nama kategori tidak boleh kosong.', 'danger')
        else:
            existing = db.session.scalar(db.select(KategoriTagihan).filter_by(nama=nama_kategori))
            if existing:
                flash('Nama kategori tersebut sudah ada.', 'warning')
            else:
                try:
                    new_kategori = KategoriTagihan(nama=nama_kategori.strip())
                    db.session.add(new_kategori)
                    db.session.commit()
                    flash(f'Kategori "{new_kategori.nama}" berhasil ditambahkan.', 'success')
                except Exception as e:
                    db.session.rollback()
                    flash(f'Terjadi kesalahan: {e}', 'danger')
        return redirect(url_for('main.daftar_kategori'))
    daftar_kategori = db.session.scalars(db.select(KategoriTagihan).order_by(KategoriTagihan.nama)).all()
    return render_template(
        'admin/manajemen_kategori.html',
        title="Manajemen Kategori",
        daftar_kategori=daftar_kategori
    )

@main.route('/admin/kategori/<int:kategori_id>/edit', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def edit_kategori(kategori_id):
    kategori = db.session.get(KategoriTagihan, kategori_id)
    if not kategori:
        flash('Kategori tidak ditemukan.', 'danger')
        return redirect(url_for('main.daftar_kategori'))

    if request.method == 'POST':
        nama_baru = request.form.get('nama_kategori')
        if not nama_baru:
            flash('Nama kategori tidak boleh kosong.', 'danger')
            return redirect(url_for('main.edit_kategori', kategori_id=kategori.id))

        existing = db.session.scalar(
            db.select(KategoriTagihan).filter(KategoriTagihan.nama == nama_baru, KategoriTagihan.id != kategori.id)
        )
        if existing:
            flash(f'Nama kategori "{nama_baru}" sudah digunakan.', 'warning')
            return redirect(url_for('main.edit_kategori', kategori_id=kategori.id))

        try:
            kategori.nama = nama_baru.strip()
            db.session.commit()
            flash(f'Nama kategori berhasil diperbarui menjadi "{kategori.nama}".', 'success')
            return redirect(url_for('main.daftar_kategori'))
        except Exception as e:
            db.session.rollback()
            flash(f'Terjadi kesalahan saat memperbarui: {e}', 'danger')
            return redirect(url_for('main.edit_kategori', kategori_id=kategori.id))

    return render_template('admin/edit_kategori.html', title="Edit Kategori", kategori=kategori)

@main.route('/admin/kategori/<int:kategori_id>/hapus', methods=['POST'])
@login_required
@role_required('admin')
def hapus_kategori(kategori_id):
    kategori = db.session.get(KategoriTagihan, kategori_id)
    if not kategori:
        flash('Kategori tidak ditemukan.', 'danger')
        return redirect(url_for('main.daftar_kategori'))

    nama_kategori = kategori.nama

    try:
        tagihan_terkait = db.session.scalars(db.select(Tagihan).filter_by(kategori_id=kategori.id)).all()
        for t in tagihan_terkait:
            t.kategori_id = None
        db.session.delete(kategori)
        db.session.commit()
        flash(f'Kategori "{nama_kategori}" berhasil dihapus. Tagihan terkait diubah menjadi kategori "Lainnya".', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Terjadi kesalahan saat menghapus kategori: {e}', 'danger')

    return redirect(url_for('main.daftar_kategori'))

@main.route('/admin/import-siswa', methods=['POST'])
@login_required
@role_required('admin')
def import_siswa():
    if 'file_csv' not in request.files:
        flash('Tidak ada file yang dipilih.', 'danger')
        return redirect(url_for('main.admin_dashboard'))
    file = request.files['file_csv']
    if file.filename == '':
        flash('Tidak ada file yang dipilih.', 'danger')
        return redirect(url_for('main.admin_dashboard'))
    if not file.filename.lower().endswith('.csv'):
        flash('Format file tidak didukung. Harap upload file .csv', 'danger')
        return redirect(url_for('main.admin_dashboard'))

    filename = secure_filename(file.filename)
    upload_folder = current_app.config['UPLOAD_FOLDER']
    if not os.path.exists(upload_folder):
        os.makedirs(upload_folder)
    filepath = os.path.join(upload_folder, filename)
    file.save(filepath)

    try:
        try:
            df = pd.read_csv(filepath, encoding='utf-8')
        except UnicodeDecodeError:
            df = pd.read_csv(filepath, encoding='latin-1')

        required_cols = ['nis', 'nama_lengkap', 'kelas']
        df.columns = df.columns.str.strip().str.lower()
        
        if not all(col in df.columns for col in required_cols):
            flash(f'File CSV harus memiliki header kolom: {", ".join(required_cols)}', 'danger')
            os.remove(filepath)
            return redirect(url_for('main.admin_dashboard'))

        count_success = 0
        count_fail = 0
        
        has_jurusan_col = 'jurusan' in df.columns

        for index, row in df.iterrows():
            if 'nis' not in row or 'nama_lengkap' not in row or 'kelas' not in row:
                 flash(f'Baris {index+2} dilewati: data kolom tidak lengkap.', 'warning')
                 count_fail += 1
                 continue

            if pd.isna(row['nis']) or pd.isna(row['nama_lengkap']):
                count_fail += 1
                continue

            nis_str = str(row['nis']).strip().split('.')[0]
            nama_str = str(row['nama_lengkap']).strip()
            kelas_str = str(row['kelas']).strip()
            
            jurusan_str = None
            if has_jurusan_col and pd.notna(row['jurusan']):
                 jurusan_str = str(row['jurusan']).strip()

            if not nis_str or not nama_str:
                count_fail += 1
                continue

            existing_siswa = Siswa.query.filter_by(nis=nis_str).first()
            existing_user = User.query.filter_by(username=nis_str).first()
            if existing_siswa or existing_user:
                count_fail += 1
                continue

            new_user = User(username=nis_str, role='siswa')
            new_user.set_password(f"spp{nis_str}")
            new_siswa = Siswa(
                nis=nis_str,
                nama_lengkap=nama_str,
                kelas=kelas_str,
                jurusan=jurusan_str
            )
            new_siswa.user_account = new_user
            db.session.add(new_user)
            db.session.add(new_siswa)
            count_success += 1

        db.session.commit()

        flash(f'Impor CSV berhasil: {count_success} siswa baru ditambahkan.', 'success')
        if count_fail > 0:
            flash(f'{count_fail} data gagal diimpor (mungkin data kosong, tidak lengkap, atau NIS duplikat).', 'warning')

    except pd.errors.EmptyDataError:
         flash('File CSV kosong atau tidak valid.', 'danger')
    except Exception as e:
        db.session.rollback()
        flash(f'Terjadi kesalahan saat memproses file CSV: {e}', 'danger')

    finally:
        if os.path.exists(filepath):
            os.remove(filepath)

    return redirect(url_for('main.admin_dashboard'))

@main.route('/admin/siswa')
@login_required
@role_required('admin')
def manajemen_siswa():
    filter_kelas = request.args.get('filter_kelas')
    filter_jurusan = request.args.get('filter_jurusan')
    search_query = request.args.get('search_query')

    query = db.select(Siswa)

    if filter_kelas:
        cleaned_filter_kelas = filter_kelas.strip()
        if cleaned_filter_kelas:
            query = query.filter(Siswa.kelas == cleaned_filter_kelas)

    if filter_jurusan:
        cleaned_filter_jurusan = filter_jurusan.strip()
        if cleaned_filter_jurusan:
            query = query.filter(Siswa.jurusan == cleaned_filter_jurusan)

    if search_query:
        search = f"%{search_query.strip()}%"
        query = query.filter(
            (Siswa.nama_lengkap.like(search)) | 
            (Siswa.nis.like(search))
        )

    query = query.order_by(Siswa.nama_lengkap)

    daftar_siswa = db.session.scalars(query).all()
    
    daftar_kelas_unik = db.session.scalars(db.select(Siswa.kelas).distinct().order_by(Siswa.kelas)).all()
    daftar_jurusan_unik = db.session.scalars(db.select(Siswa.jurusan).distinct().filter(Siswa.jurusan.isnot(None)).order_by(Siswa.jurusan)).all()

    return render_template(
        'admin/manajemen_siswa.html',
        title="Manajemen Siswa",
        daftar_siswa=daftar_siswa,
        daftar_kelas_unik=daftar_kelas_unik,
        daftar_jurusan_unik=daftar_jurusan_unik
    )

@main.route('/admin/siswa/tambah', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def tambah_siswa():
    if request.method == 'POST':
        nis = request.form.get('nis')
        nama = request.form.get('nama_lengkap')
        kelas = request.form.get('kelas')
        jurusan = request.form.get('jurusan')
        
        if not nis or not nama or not kelas:
            flash('Semua kolom (NIS, Nama, Kelas) wajib diisi.', 'danger')
            return redirect(url_for('main.tambah_siswa'))
        existing_siswa = Siswa.query.filter_by(nis=nis).first()
        existing_user = User.query.filter_by(username=nis).first()
        if existing_siswa or existing_user:
            flash(f'NIS atau Username "{nis}" sudah terdaftar.', 'danger')
            return redirect(url_for('main.tambah_siswa'))
        try:
            new_user = User(username=nis, role='siswa')
            new_user.set_password(f"spp{nis}")
            new_siswa = Siswa(nis=nis, nama_lengkap=nama, kelas=kelas, jurusan=jurusan)
            new_siswa.user_account = new_user
            db.session.add(new_user)
            db.session.add(new_siswa)
            db.session.commit()
            flash(f'Siswa "{nama}" berhasil ditambahkan.', 'success')
            return redirect(url_for('main.manajemen_siswa'))
        except Exception as e:
            db.session.rollback()
            flash(f'Terjadi kesalahan: {e}', 'danger')
            return redirect(url_for('main.tambah_siswa'))
    return render_template('admin/tambah_siswa.html', title="Tambah Siswa Baru")

@main.route('/admin/siswa/<int:siswa_id>/edit', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def edit_siswa(siswa_id):
    siswa = db.session.get(Siswa, siswa_id)
    if not siswa:
        flash('Siswa tidak ditemukan.', 'danger')
        return redirect(url_for('main.manajemen_siswa'))

    if request.method == 'POST':
        nama_baru = request.form.get('nama_lengkap')
        kelas_baru = request.form.get('kelas')
        jurusan_baru = request.form.get('jurusan')

        if not nama_baru or not kelas_baru:
            flash('Nama dan Kelas tidak boleh kosong.', 'danger')
            return redirect(url_for('main.edit_siswa', siswa_id=siswa.id))

        try:
            siswa.nama_lengkap = nama_baru
            siswa.kelas = kelas_baru
            siswa.jurusan = jurusan_baru
            db.session.commit()
            flash(f'Data siswa "{siswa.nama_lengkap}" berhasil diperbarui.', 'success')
            return redirect(url_for('main.manajemen_siswa'))
        except Exception as e:
            db.session.rollback()
            flash(f'Terjadi kesalahan saat memperbarui: {e}', 'danger')
            return redirect(url_for('main.edit_siswa', siswa_id=siswa.id))

    return render_template('admin/edit_siswa.html', title="Edit Siswa", siswa=siswa)

@main.route('/admin/siswa/<int:siswa_id>/hapus', methods=['POST'])
@login_required
@role_required('admin')
def hapus_siswa(siswa_id):
    siswa = db.session.get(Siswa, siswa_id)
    if not siswa:
        flash('Siswa tidak ditemukan.', 'danger')
        return redirect(url_for('main.manajemen_siswa'))

    nama_siswa = siswa.nama_lengkap

    try:
        user_terkait = siswa.user_account
        if user_terkait:
            db.session.delete(user_terkait)

        db.session.delete(siswa)
        db.session.commit()
        flash(f'Siswa "{nama_siswa}" beserta akun login dan semua tagihannya berhasil dihapus.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Terjadi kesalahan saat menghapus siswa: {e}', 'danger')

    return redirect(url_for('main.manajemen_siswa'))

@main.route('/admin/kategori', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def daftar_kategori():
    if request.method == 'POST':
        nama_kategori = request.form.get('nama_kategori')
        if not nama_kategori:
            flash('Nama kategori tidak boleh kosong.', 'danger')
        else:
            existing = db.session.scalar(db.select(KategoriTagihan).filter_by(nama=nama_kategori))
            if existing:
                flash('Nama kategori tersebut sudah ada.', 'warning')
            else:
                try:
                    new_kategori = KategoriTagihan(nama=nama_kategori.strip())
                    db.session.add(new_kategori)
                    db.session.commit()
                    flash(f'Kategori "{new_kategori.nama}" berhasil ditambahkan.', 'success')
                except Exception as e:
                    db.session.rollback()
                    flash(f'Terjadi kesalahan: {e}', 'danger')
        return redirect(url_for('main.daftar_kategori'))
    daftar_kategori = db.session.scalars(db.select(KategoriTagihan).order_by(KategoriTagihan.nama)).all()
    return render_template(
        'admin/manajemen_kategori.html',
        title="Manajemen Kategori",
        daftar_kategori=daftar_kategori
    )

@main.route('/admin/kategori/<int:kategori_id>/edit', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def edit_kategori(kategori_id):
    kategori = db.session.get(KategoriTagihan, kategori_id)
    if not kategori:
        flash('Kategori tidak ditemukan.', 'danger')
        return redirect(url_for('main.daftar_kategori'))

    if request.method == 'POST':
        nama_baru = request.form.get('nama_kategori')
        if not nama_baru:
            flash('Nama kategori tidak boleh kosong.', 'danger')
            return redirect(url_for('main.edit_kategori', kategori_id=kategori.id))

        existing = db.session.scalar(
            db.select(KategoriTagihan).filter(KategoriTagihan.nama == nama_baru, KategoriTagihan.id != kategori.id)
        )
        if existing:
            flash(f'Nama kategori "{nama_baru}" sudah digunakan.', 'warning')
            return redirect(url_for('main.edit_kategori', kategori_id=kategori.id))

        try:
            kategori.nama = nama_baru.strip()
            db.session.commit()
            flash(f'Nama kategori berhasil diperbarui menjadi "{kategori.nama}".', 'success')
            return redirect(url_for('main.daftar_kategori'))
        except Exception as e:
            db.session.rollback()
            flash(f'Terjadi kesalahan saat memperbarui: {e}', 'danger')
            return redirect(url_for('main.edit_kategori', kategori_id=kategori.id))

    return render_template('admin/edit_kategori.html', title="Edit Kategori", kategori=kategori)

@main.route('/admin/kategori/<int:kategori_id>/hapus', methods=['POST'])
@login_required
@role_required('admin')
def hapus_kategori(kategori_id):
    kategori = db.session.get(KategoriTagihan, kategori_id)
    if not kategori:
        flash('Kategori tidak ditemukan.', 'danger')
        return redirect(url_for('main.daftar_kategori'))

    nama_kategori = kategori.nama

    try:
        tagihan_terkait = db.session.scalars(db.select(Tagihan).filter_by(kategori_id=kategori.id)).all()
        for t in tagihan_terkait:
            t.kategori_id = None
        db.session.delete(kategori)
        db.session.commit()
        flash(f'Kategori "{nama_kategori}" berhasil dihapus. Tagihan terkait diubah menjadi kategori "Lainnya".', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Terjadi kesalahan saat menghapus kategori: {e}', 'danger')

    return redirect(url_for('main.daftar_kategori'))

@main.route('/admin/import-siswa', methods=['POST'])
@login_required
@role_required('admin')
def import_siswa():
    if 'file_csv' not in request.files:
        flash('Tidak ada file yang dipilih.', 'danger')
        return redirect(url_for('main.admin_dashboard'))
    file = request.files['file_csv']
    if file.filename == '':
        flash('Tidak ada file yang dipilih.', 'danger')
        return redirect(url_for('main.admin_dashboard'))
    if not file.filename.lower().endswith('.csv'):
        flash('Format file tidak didukung. Harap upload file .csv', 'danger')
        return redirect(url_for('main.admin_dashboard'))

    filename = secure_filename(file.filename)
    upload_folder = current_app.config['UPLOAD_FOLDER']
    if not os.path.exists(upload_folder):
        os.makedirs(upload_folder)
    filepath = os.path.join(upload_folder, filename)
    file.save(filepath)

    try:
        try:
            df = pd.read_csv(filepath, encoding='utf-8')
        except UnicodeDecodeError:
            df = pd.read_csv(filepath, encoding='latin-1')

        required_cols = ['nis', 'nama_lengkap', 'kelas']
        df.columns = df.columns.str.strip().str.lower()
        
        if not all(col in df.columns for col in required_cols):
            flash(f'File CSV harus memiliki header kolom: {", ".join(required_cols)}', 'danger')
            os.remove(filepath)
            return redirect(url_for('main.admin_dashboard'))

        count_success = 0
        count_fail = 0
        
        has_jurusan_col = 'jurusan' in df.columns

        for index, row in df.iterrows():
            if 'nis' not in row or 'nama_lengkap' not in row or 'kelas' not in row:
                 flash(f'Baris {index+2} dilewati: data kolom tidak lengkap.', 'warning')
                 count_fail += 1
                 continue

            if pd.isna(row['nis']) or pd.isna(row['nama_lengkap']):
                count_fail += 1
                continue

            nis_str = str(row['nis']).strip().split('.')[0]
            nama_str = str(row['nama_lengkap']).strip()
            kelas_str = str(row['kelas']).strip()
            
            jurusan_str = None
            if has_jurusan_col and pd.notna(row['jurusan']):
                 jurusan_str = str(row['jurusan']).strip()

            if not nis_str or not nama_str:
                count_fail += 1
                continue

            existing_siswa = Siswa.query.filter_by(nis=nis_str).first()
            existing_user = User.query.filter_by(username=nis_str).first()
            if existing_siswa or existing_user:
                count_fail += 1
                continue

            new_user = User(username=nis_str, role='siswa')
            new_user.set_password(f"spp{nis_str}")
            new_siswa = Siswa(
                nis=nis_str,
                nama_lengkap=nama_str,
                kelas=kelas_str,
                jurusan=jurusan_str
            )
            new_siswa.user_account = new_user
            db.session.add(new_user)
            db.session.add(new_siswa)
            count_success += 1

        db.session.commit()

        flash(f'Impor CSV berhasil: {count_success} siswa baru ditambahkan.', 'success')
        if count_fail > 0:
            flash(f'{count_fail} data gagal diimpor (mungkin data kosong, tidak lengkap, atau NIS duplikat).', 'warning')

    except pd.errors.EmptyDataError:
         flash('File CSV kosong atau tidak valid.', 'danger')
    except Exception as e:
        db.session.rollback()
        flash(f'Terjadi kesalahan saat memproses file CSV: {e}', 'danger')

    finally:
        if os.path.exists(filepath):
            os.remove(filepath)

    return redirect(url_for('main.admin_dashboard'))

@main.route('/admin/siswa')
@login_required
@role_required('admin')
def manajemen_siswa():
    filter_kelas = request.args.get('filter_kelas')
    filter_jurusan = request.args.get('filter_jurusan')
    search_query = request.args.get('search_query')

    query = db.select(Siswa)

    if filter_kelas:
        cleaned_filter_kelas = filter_kelas.strip()
        if cleaned_filter_kelas:
            query = query.filter(Siswa.kelas == cleaned_filter_kelas)

    if filter_jurusan:
        cleaned_filter_jurusan = filter_jurusan.strip()
        if cleaned_filter_jurusan:
            query = query.filter(Siswa.jurusan == cleaned_filter_jurusan)

    if search_query:
        search = f"%{search_query.strip()}%"
        query = query.filter(
            (Siswa.nama_lengkap.like(search)) | 
            (Siswa.nis.like(search))
        )

    query = query.order_by(Siswa.nama_lengkap)

    daftar_siswa = db.session.scalars(query).all()
    
    daftar_kelas_unik = db.session.scalars(db.select(Siswa.kelas).distinct().order_by(Siswa.kelas)).all()
    daftar_jurusan_unik = db.session.scalars(db.select(Siswa.jurusan).distinct().filter(Siswa.jurusan.isnot(None)).order_by(Siswa.jurusan)).all()

    return render_template(
        'admin/manajemen_siswa.html',
        title="Manajemen Siswa",
        daftar_siswa=daftar_siswa,
        daftar_kelas_unik=daftar_kelas_unik,
        daftar_jurusan_unik=daftar_jurusan_unik
    )

@main.route('/admin/siswa/tambah', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def tambah_siswa():
    if request.method == 'POST':
        nis = request.form.get('nis')
        nama = request.form.get('nama_lengkap')
        kelas = request.form.get('kelas')
        jurusan = request.form.get('jurusan')
        
        if not nis or not nama or not kelas:
            flash('Semua kolom (NIS, Nama, Kelas) wajib diisi.', 'danger')
            return redirect(url_for('main.tambah_siswa'))
        existing_siswa = Siswa.query.filter_by(nis=nis).first()
        existing_user = User.query.filter_by(username=nis).first()
        if existing_siswa or existing_user:
            flash(f'NIS atau Username "{nis}" sudah terdaftar.', 'danger')
            return redirect(url_for('main.tambah_siswa'))
        try:
            new_user = User(username=nis, role='siswa')
            new_user.set_password(f"spp{nis}")
            new_siswa = Siswa(nis=nis, nama_lengkap=nama, kelas=kelas, jurusan=jurusan)
            new_siswa.user_account = new_user
            db.session.add(new_user)
            db.session.add(new_siswa)
            db.session.commit()
            flash(f'Siswa "{nama}" berhasil ditambahkan.', 'success')
            return redirect(url_for('main.manajemen_siswa'))
        except Exception as e:
            db.session.rollback()
            flash(f'Terjadi kesalahan: {e}', 'danger')
            return redirect(url_for('main.tambah_siswa'))
    return render_template('admin/tambah_siswa.html', title="Tambah Siswa Baru")

@main.route('/admin/siswa/<int:siswa_id>/edit', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def edit_siswa(siswa_id):
    siswa = db.session.get(Siswa, siswa_id)
    if not siswa:
        flash('Siswa tidak ditemukan.', 'danger')
        return redirect(url_for('main.manajemen_siswa'))

    if request.method == 'POST':
        nama_baru = request.form.get('nama_lengkap')
        kelas_baru = request.form.get('kelas')
        jurusan_baru = request.form.get('jurusan')

        if not nama_baru or not kelas_baru:
            flash('Nama dan Kelas tidak boleh kosong.', 'danger')
            return redirect(url_for('main.edit_siswa', siswa_id=siswa.id))

        try:
            siswa.nama_lengkap = nama_baru
            siswa.kelas = kelas_baru
            siswa.jurusan = jurusan_baru
            db.session.commit()
            flash(f'Data siswa "{siswa.nama_lengkap}" berhasil diperbarui.', 'success')
            return redirect(url_for('main.manajemen_siswa'))
        except Exception as e:
            db.session.rollback()
            flash(f'Terjadi kesalahan saat memperbarui: {e}', 'danger')
            return redirect(url_for('main.edit_siswa', siswa_id=siswa.id))

    return render_template('admin/edit_siswa.html', title="Edit Siswa", siswa=siswa)

@main.route('/admin/siswa/<int:siswa_id>/hapus', methods=['POST'])
@login_required
@role_required('admin')
def hapus_siswa(siswa_id):
    siswa = db.session.get(Siswa, siswa_id)
    if not siswa:
        flash('Siswa tidak ditemukan.', 'danger')
        return redirect(url_for('main.manajemen_siswa'))

    nama_siswa = siswa.nama_lengkap

    try:
        user_terkait = siswa.user_account
        if user_terkait:
            db.session.delete(user_terkait)

        db.session.delete(siswa)
        db.session.commit()
        flash(f'Siswa "{nama_siswa}" beserta akun login dan semua tagihannya berhasil dihapus.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Terjadi kesalahan saat menghapus siswa: {e}', 'danger')

    return redirect(url_for('main.manajemen_siswa'))

@main.route('/admin/kategori', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def daftar_kategori():
    if request.method == 'POST':
        nama_kategori = request.form.get('nama_kategori')
        if not nama_kategori:
            flash('Nama kategori tidak boleh kosong.', 'danger')
        else:
            existing = db.session.scalar(db.select(KategoriTagihan).filter_by(nama=nama_kategori))
            if existing:
                flash('Nama kategori tersebut sudah ada.', 'warning')
            else:
                try:
                    new_kategori = KategoriTagihan(nama=nama_kategori.strip())
                    db.session.add(new_kategori)
                    db.session.commit()
                    flash(f'Kategori "{new_kategori.nama}" berhasil ditambahkan.', 'success')
                except Exception as e:
                    db.session.rollback()
                    flash(f'Terjadi kesalahan: {e}', 'danger')
        return redirect(url_for('main.daftar_kategori'))
    daftar_kategori = db.session.scalars(db.select(KategoriTagihan).order_by(KategoriTagihan.nama)).all()
    return render_template(
        'admin/manajemen_kategori.html',
        title="Manajemen Kategori",
        daftar_kategori=daftar_kategori
    )

@main.route('/admin/kategori/<int:kategori_id>/edit', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def edit_kategori(kategori_id):
    kategori = db.session.get(KategoriTagihan, kategori_id)
    if not kategori:
        flash('Kategori tidak ditemukan.', 'danger')
        return redirect(url_for('main.daftar_kategori'))

    if request.method == 'POST':
        nama_baru = request.form.get('nama_kategori')
        if not nama_baru:
            flash('Nama kategori tidak boleh kosong.', 'danger')
            return redirect(url_for('main.edit_kategori', kategori_id=kategori.id))

        existing = db.session.scalar(
            db.select(KategoriTagihan).filter(KategoriTagihan.nama == nama_baru, KategoriTagihan.id != kategori.id)
        )
        if existing:
            flash(f'Nama kategori "{nama_baru}" sudah digunakan.', 'warning')
            return redirect(url_for('main.edit_kategori', kategori_id=kategori.id))

        try:
            kategori.nama = nama_baru.strip()
            db.session.commit()
            flash(f'Nama kategori berhasil diperbarui menjadi "{kategori.nama}".', 'success')
            return redirect(url_for('main.daftar_kategori'))
        except Exception as e:
            db.session.rollback()
            flash(f'Terjadi kesalahan saat memperbarui: {e}', 'danger')
            return redirect(url_for('main.edit_kategori', kategori_id=kategori.id))

    return render_template('admin/edit_kategori.html', title="Edit Kategori", kategori=kategori)

@main.route('/admin/kategori/<int:kategori_id>/hapus', methods=['POST'])
@login_required
@role_required('admin')
def hapus_kategori(kategori_id):
    kategori = db.session.get(KategoriTagihan, kategori_id)
    if not kategori:
        flash('Kategori tidak ditemukan.', 'danger')
        return redirect(url_for('main.daftar_kategori'))

    nama_kategori = kategori.nama

    try:
        tagihan_terkait = db.session.scalars(db.select(Tagihan).filter_by(kategori_id=kategori.id)).all()
        for t in tagihan_terkait:
            t.kategori_id = None
        db.session.delete(kategori)
        db.session.commit()
        flash(f'Kategori "{nama_kategori}" berhasil dihapus. Tagihan terkait diubah menjadi kategori "Lainnya".', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Terjadi kesalahan saat menghapus kategori: {e}', 'danger')

    return redirect(url_for('main.daftar_kategori'))

@main.route('/admin/import-siswa', methods=['POST'])
@login_required
@role_required('admin')
def import_siswa():
    if 'file_csv' not in request.files:
        flash('Tidak ada file yang dipilih.', 'danger')
        return redirect(url_for('main.admin_dashboard'))
    file = request.files['file_csv']
    if file.filename == '':
        flash('Tidak ada file yang dipilih.', 'danger')
        return redirect(url_for('main.admin_dashboard'))
    if not file.filename.lower().endswith('.csv'):
        flash('Format file tidak didukung. Harap upload file .csv', 'danger')
        return redirect(url_for('main.admin_dashboard'))

    filename = secure_filename(file.filename)
    upload_folder = current_app.config['UPLOAD_FOLDER']
    if not os.path.exists(upload_folder):
        os.makedirs(upload_folder)
    filepath = os.path.join(upload_folder, filename)
    file.save(filepath)

    try:
        try:
            df = pd.read_csv(filepath, encoding='utf-8')
        except UnicodeDecodeError:
            df = pd.read_csv(filepath, encoding='latin-1')

        required_cols = ['nis', 'nama_lengkap', 'kelas']
        df.columns = df.columns.str.strip().str.lower()
        
        if not all(col in df.columns for col in required_cols):
            flash(f'File CSV harus memiliki header kolom: {", ".join(required_cols)}', 'danger')
            os.remove(filepath)
            return redirect(url_for('main.admin_dashboard'))

        count_success = 0
        count_fail = 0
        
        has_jurusan_col = 'jurusan' in df.columns

        for index, row in df.iterrows():
            if 'nis' not in row or 'nama_lengkap' not in row or 'kelas' not in row:
                 flash(f'Baris {index+2} dilewati: data kolom tidak lengkap.', 'warning')
                 count_fail += 1
                 continue

            if pd.isna(row['nis']) or pd.isna(row['nama_lengkap']):
                count_fail += 1
                continue

            nis_str = str(row['nis']).strip().split('.')[0]
            nama_str = str(row['nama_lengkap']).strip()
            kelas_str = str(row['kelas']).strip()
            
            jurusan_str = None
            if has_jurusan_col and pd.notna(row['jurusan']):
                 jurusan_str = str(row['jurusan']).strip()

            if not nis_str or not nama_str:
                count_fail += 1
                continue

            existing_siswa = Siswa.query.filter_by(nis=nis_str).first()
            existing_user = User.query.filter_by(username=nis_str).first()
            if existing_siswa or existing_user:
                count_fail += 1
                continue

            new_user = User(username=nis_str, role='siswa')
            new_user.set_password(f"spp{nis_str}")
            new_siswa = Siswa(
                nis=nis_str,
                nama_lengkap=nama_str,
                kelas=kelas_str,
                jurusan=jurusan_str
            )
            new_siswa.user_account = new_user
            db.session.add(new_user)
            db.session.add(new_siswa)
            count_success += 1

        db.session.commit()

        flash(f'Impor CSV berhasil: {count_success} siswa baru ditambahkan.', 'success')
        if count_fail > 0:
            flash(f'{count_fail} data gagal diimpor (mungkin data kosong, tidak lengkap, atau NIS duplikat).', 'warning')

    except pd.errors.EmptyDataError:
         flash('File CSV kosong atau tidak valid.', 'danger')
    except Exception as e:
        db.session.rollback()
        flash(f'Terjadi kesalahan saat memproses file CSV: {e}', 'danger')

    finally:
        if os.path.exists(filepath):
            os.remove(filepath)

    return redirect(url_for('main.admin_dashboard'))

@main.route('/admin/siswa')
@login_required
@role_required('admin')
def manajemen_siswa():
    filter_kelas = request.args.get('filter_kelas')
    filter_jurusan = request.args.get('filter_jurusan')
    search_query = request.args.get('search_query')

    query = db.select(Siswa)

    if filter_kelas:
        cleaned_filter_kelas = filter_kelas.strip()
        if cleaned_filter_kelas:
            query = query.filter(Siswa.kelas == cleaned_filter_kelas)

    if filter_jurusan:
        cleaned_filter_jurusan = filter_jurusan.strip()
        if cleaned_filter_jurusan:
            query = query.filter(Siswa.jurusan == cleaned_filter_jurusan)

    if search_query:
        search = f"%{search_query.strip()}%"
        query = query.filter(
            (Siswa.nama_lengkap.like(search)) | 
            (Siswa.nis.like(search))
        )

    query = query.order_by(Siswa.nama_lengkap)

    daftar_siswa = db.session.scalars(query).all()
    
    daftar_kelas_unik = db.session.scalars(db.select(Siswa.kelas).distinct().order_by(Siswa.kelas)).all()
    daftar_jurusan_unik = db.session.scalars(db.select(Siswa.jurusan).distinct().filter(Siswa.jurusan.isnot(None)).order_by(Siswa.jurusan)).all()

    return render_template(
        'admin/manajemen_siswa.html',
        title="Manajemen Siswa",
        daftar_siswa=daftar_siswa,
        daftar_kelas_unik=daftar_kelas_unik,
        daftar_jurusan_unik=daftar_jurusan_unik
    )

@main.route('/admin/siswa/tambah', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def tambah_siswa():
    if request.method == 'POST':
        nis = request.form.get('nis')
        nama = request.form.get('nama_lengkap')
        kelas = request.form.get('kelas')
        jurusan = request.form.get('jurusan')
        
        if not nis or not nama or not kelas:
            flash('Semua kolom (NIS, Nama, Kelas) wajib diisi.', 'danger')
            return redirect(url_for('main.tambah_siswa'))
        existing_siswa = Siswa.query.filter_by(nis=nis).first()
        existing_user = User.query.filter_by(username=nis).first()
        if existing_siswa or existing_user:
            flash(f'NIS atau Username "{nis}" sudah terdaftar.', 'danger')
            return redirect(url_for('main.tambah_siswa'))
        try:
            new_user = User(username=nis, role='siswa')
            new_user.set_password(f"spp{nis}")
            new_siswa = Siswa(nis=nis, nama_lengkap=nama, kelas=kelas, jurusan=jurusan)
            new_siswa.user_account = new_user
            db.session.add(new_user)
            db.session.add(new_siswa)
            db.session.commit()
            flash(f'Siswa "{nama}" berhasil ditambahkan.', 'success')
            return redirect(url_for('main.manajemen_siswa'))
        except Exception as e:
            db.session.rollback()
            flash(f'Terjadi kesalahan: {e}', 'danger')
            return redirect(url_for('main.tambah_siswa'))
    return render_template('admin/tambah_siswa.html', title="Tambah Siswa Baru")

@main.route('/admin/siswa/<int:siswa_id>/edit', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def edit_siswa(siswa_id):
    siswa = db.session.get(Siswa, siswa_id)
    if not siswa:
        flash('Siswa tidak ditemukan.', 'danger')
        return redirect(url_for('main.manajemen_siswa'))

    if request.method == 'POST':
        nama_baru = request.form.get('nama_lengkap')
        kelas_baru = request.form.get('kelas')
        jurusan_baru = request.form.get('jurusan')

        if not nama_baru or not kelas_baru:
            flash('Nama dan Kelas tidak boleh kosong.', 'danger')
            return redirect(url_for('main.edit_siswa', siswa_id=siswa.id))

        try:
            siswa.nama_lengkap = nama_baru
            siswa.kelas = kelas_baru
            siswa.jurusan = jurusan_baru
            db.session.commit()
            flash(f'Data siswa "{siswa.nama_lengkap}" berhasil diperbarui.', 'success')
            return redirect(url_for('main.manajemen_siswa'))
        except Exception as e:
            db.session.rollback()
            flash(f'Terjadi kesalahan saat memperbarui: {e}', 'danger')
            return redirect(url_for('main.edit_siswa', siswa_id=siswa.id))

    return render_template('admin/edit_siswa.html', title="Edit Siswa", siswa=siswa)

@main.route('/admin/siswa/<int:siswa_id>/hapus', methods=['POST'])
@login_required
@role_required('admin')
def hapus_siswa(siswa_id):
    siswa = db.session.get(Siswa, siswa_id)
    if not siswa:
        flash('Siswa tidak ditemukan.', 'danger')
        return redirect(url_for('main.manajemen_siswa'))

    nama_siswa = siswa.nama_lengkap

    try:
        user_terkait = siswa.user_account
        if user_terkait:
            db.session.delete(user_terkait)

        db.session.delete(siswa)
        db.session.commit()
        flash(f'Siswa "{nama_siswa}" beserta akun login dan semua tagihannya berhasil dihapus.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Terjadi kesalahan saat menghapus siswa: {e}', 'danger')

    return redirect(url_for('main.manajemen_siswa'))