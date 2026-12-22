# PyInstaller: модуль схемы одним файлом. Запуск из корня репозитория:
#   pyinstaller desktop/itp-engine.spec --noconfirm   (пути ниже — от папки desktop)
# Внутрь кладутся библиотека УГО и шаблоны; matplotlib и tkinter не нужны (превью — SVG).
from PyInstaller.utils.hooks import collect_data_files

datas = [("../library", "library"), ("../templates", "templates")] + collect_data_files("ezdxf")

a = Analysis(
    ["engine_entry.py"],
    pathex=[".."],
    datas=datas,
    hiddenimports=["openpyxl.cell._writer", "pypdf", "generators.dxf.tu_pdf"],
    excludes=["matplotlib", "tkinter", "IPython", "pytest", "scipy", "pandas"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="itp-engine",
    console=True,          # stdin/stdout; окно консоли скрывает программа (CREATE_NO_WINDOW)
    upx=False,
    strip=False,
)
