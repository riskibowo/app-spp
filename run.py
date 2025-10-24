from app import create_app, db
from app.models import User, Siswa, Tagihan, KategoriTagihan # TAMBAHKAN INI

app = create_app()

@app.shell_context_processor
def make_shell_context():
    return {
        'db': db,
        'User': User,
        'Siswa': Siswa,
        'Tagihan': Tagihan,
        'KategoriTagihan': KategoriTagihan # TAMBAHKAN INI
    }

if __name__ == '__main__':
    app.run(debug=True)